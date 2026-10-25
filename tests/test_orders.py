"""Tra đơn hàng: câu trả lời theo trạng thái, client gọi hệ thống đơn hàng, và luồng trong bot."""

from datetime import date

import psycopg
import pytest
import requests

import src.orders as orders_module
from src.config import settings
from src.order_answers import describe_order
from src.orders import OrderClient, OrderLookupError
from tests.conftest import CUSTOMER_PHONE, PASSWORD, FakeOrders, register, ticket_of

TODAY = date(2026, 10, 18)


def order(code):
    return FakeOrders().by_code[code]


# ---------- Câu trả lời theo trạng thái ----------

def test_shipping_order_shows_tracking_destination_and_expected_date():
    text = describe_order(order("DH10000001"), today=TODAY)  # dự kiến 25/10, chưa trễ
    assert "đang trên đường giao đến Hà Nội" in text and "ROBOT3044" in text and "25/10/2026" in text
    assert "chậm" not in text


def test_late_shipping_order_says_so_and_offers_staff():
    text = describe_order(order("DH10000002"), today=TODAY)  # dự kiến 10/10
    assert "chậm so với dự kiến" in text and "gặp nhân viên" in text


def test_delivered_but_not_confirmed_offers_a_check():
    text = describe_order(order("DH10000003"), today=TODAY)
    assert "đã giao ngày 12/10/2026" in text and "chưa nhận được hàng" in text


def test_delivered_and_confirmed_with_refund_in_progress():
    text = describe_order(order("DH10000005"), today=TODAY)
    assert "Bạn đã xác nhận nhận hàng" in text and "250.000đ đang được xử lý" in text
    assert "chưa nhận được hàng" not in text


def test_refund_already_paid():
    assert "230.000đ đã được hoàn" in describe_order(order("DH10000011"), today=TODAY)


def test_cancelled_and_pending_orders():
    assert "đã được hủy" in describe_order(order("DH10000004"), today=TODAY)
    pending = describe_order(order("DH10000007"), today=TODAY)
    assert "chờ shop xác nhận" in pending and "có thể hủy" in pending


def test_unknown_status_still_gives_a_safe_answer():
    text = describe_order({"ma_don_hang": "DH10000099", "trang_thai": "dang_bao_tri"}, today=TODAY)
    assert "DH10000099" in text and "dang_bao_tri" in text and "gặp nhân viên" in text


@pytest.mark.parametrize("code", sorted(FakeOrders().by_code))
def test_answers_never_include_phone_total_or_street_details(code):
    o = order(code)
    text = describe_order(o, today=TODAY)
    assert o["so_dien_thoai"] not in text and o["so_dien_thoai"][:3] + "xxxxxxx" not in text
    # Khoản hoàn tiền được nói rõ; tổng tiền của đơn thì không
    without_refund = describe_order({**o, "hoan_tien": None}, today=TODAY)
    assert f"{o['tong_tien']:,}".replace(",", ".") not in without_refund


# ---------- OrderClient ----------

class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("không phải JSON")
        return self._body


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "ORDER_API_URL", "http://don-hang.test/")
    monkeypatch.setattr(settings, "ORDER_API_TIMEOUT_SECONDS", 2.5)
    return OrderClient()


def patch_get(monkeypatch, outcome):
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(orders_module.requests, "get", get)
    return calls


def test_client_calls_the_right_paths_with_uppercase_codes_and_a_short_timeout(client, monkeypatch):
    calls = patch_get(monkeypatch, FakeResponse(200, {"ma_don_hang": "DH10000001"}))
    assert client.get_by_code("dh10000001", CUSTOMER_PHONE)["ma_don_hang"] == "DH10000001"
    client.get_by_tracking("robot3044", CUSTOMER_PHONE)
    assert [c[0] for c in calls] == [
        "http://don-hang.test/v1/orders/DH10000001",
        "http://don-hang.test/v1/orders/tracking/ROBOT3044",
    ]
    assert all(c[1]["timeout"] == 2.5 for c in calls)
    # Luôn gửi số điện thoại của tài khoản để hệ thống đơn hàng chỉ trả đơn của chính khách
    assert all(c[1]["headers"] == {"X-Customer-Phone": CUSTOMER_PHONE} for c in calls)


def test_client_never_looks_up_without_an_owner_phone(client, monkeypatch):
    calls = patch_get(monkeypatch, FakeResponse(200, {}))
    with pytest.raises(OrderLookupError, match="chủ đơn"):
        client.get_by_code("DH10000001", "")
    assert calls == []


@pytest.mark.parametrize("status", [404, 400])
def test_no_such_order_is_none_not_an_error(client, monkeypatch, status):
    patch_get(monkeypatch, FakeResponse(status, {"loi": "không tìm thấy"}))
    assert client.get_by_code("DH99999999", CUSTOMER_PHONE) is None


@pytest.mark.parametrize(
    "outcome",
    [FakeResponse(500, {}), FakeResponse(504, {}), FakeResponse(200, None), requests.Timeout("quá lâu"), requests.ConnectionError("từ chối kết nối")],
)
def test_system_failures_raise_order_lookup_error(client, monkeypatch, outcome):
    patch_get(monkeypatch, outcome)
    with pytest.raises(OrderLookupError):
        client.get_by_code("DH10000001", CUSTOMER_PHONE)


def test_client_is_off_without_a_configured_url(monkeypatch):
    monkeypatch.setattr(settings, "ORDER_API_URL", "")
    calls = patch_get(monkeypatch, FakeResponse(200, {}))
    with pytest.raises(OrderLookupError, match="ORDER_API_URL"):
        OrderClient().get_by_code("DH10000001", CUSTOMER_PHONE)
    assert calls == []


# ---------- Tích hợp với mock API thật (chạy trong bộ nhớ, không cần mạng hay database) ----------

@pytest.fixture
def mock_api_client(client, monkeypatch):
    from fastapi.testclient import TestClient

    # mock API chọn kho dữ liệu theo biến môi trường khi nạp: ép dùng bộ nhớ tạm
    monkeypatch.delenv("DATABASE_URL", raising=False)
    import importlib
    import mock_api.app as mock_app

    importlib.reload(mock_app)
    api = TestClient(mock_app.app)
    monkeypatch.setattr(
        orders_module.requests, "get",
        lambda url, headers=None, **kw: api.get(url.removeprefix("http://don-hang.test"), headers=headers),
    )
    return client


def test_client_works_against_the_real_mock_api(mock_api_client):
    owner = "0901000001"  # số của đơn DH10000001 trong dữ liệu mẫu của mock API
    found = mock_api_client.get_by_code("DH10000001", owner)
    assert found["trang_thai"] == "dang_van_chuyen" and found["so_dien_thoai"] == "090xxxxxxx"
    assert mock_api_client.get_by_tracking("ROBOT3044", owner)["ma_don_hang"] == "DH10000001"
    assert mock_api_client.get_by_code("DH99999999", owner) is None
    assert mock_api_client.get_by_tracking("NOPE0000", owner) is None
    assert "đang trên đường giao" in describe_order(found, today=TODAY)
    # Đơn của người khác: như không có đơn
    assert mock_api_client.get_by_code("DH10000002", owner) is None
    assert mock_api_client.get_by_tracking("BUPBE2038", owner) is None


# ---------- Luồng trong bot ----------

def chat(client, message):
    return client.post("/api/chat", json={"message": message}).json()


def test_bot_looks_up_the_order_and_answers_without_involving_staff(customer, staff, fake_orders):
    res = chat(customer, "đơn DH10000001 đâu rồi")
    assert res["source"] == "ORDER_LOOKUP" and res["status"] == "bot"
    assert "đang trên đường giao đến Hà Nội" in res["messages"][1]["text"]
    assert fake_orders.calls == ["DH10000001"] and fake_orders.phones == [CUSTOMER_PHONE]
    assert staff.get("/api/staff/tickets?status=open").json()["tickets"] == []


# ---------- Chỉ trả lời đơn thuộc tài khoản ----------

def test_someone_elses_order_looks_like_no_order(customer, fake_orders):
    res = chat(customer, f"đơn {FakeOrders.OTHER_ORDER} đâu")
    assert res["source"] == "ORDER_LOOKUP" and f"không tìm thấy đơn {FakeOrders.OTHER_ORDER}" in res["messages"][1]["text"]
    # Mã vận đơn của người khác: như mã không tồn tại, bot không tiết lộ gì về đơn
    res = chat(customer, f"bán cho mình {FakeOrders.OTHER_TRACKING}")
    assert res["source"] != "ORDER_LOOKUP" and FakeOrders.OTHER_ORDER not in res["messages"][1]["text"]


def test_another_customer_cannot_look_up_my_order(new_client, fake_orders, outbox):
    other = new_client()
    register(other, "khac@shop.vn", "Trần Bình", "0912345678", outbox)  # đã xác minh, nhưng không phải chủ đơn
    res = chat(other, "đơn DH10000001 đâu rồi")
    assert "không tìm thấy đơn DH10000001" in res["messages"][1]["text"]
    assert "ROBOT3044" not in res["messages"][1]["text"]
    assert fake_orders.phones == ["0912345678"]


@pytest.mark.parametrize("verify", ["none", "email_only"])
def test_when_verification_is_required_unverified_accounts_get_nothing(new_client, fake_orders, outbox, verify, monkeypatch):
    monkeypatch.setattr(settings, "ORDER_LOOKUP_REQUIRE_VERIFIED", True)
    client = new_client()
    register(client, "moi@shop.vn", "Lê Chi", CUSTOMER_PHONE)  # chưa xác minh gì
    if verify == "email_only":
        from tests.conftest import last_message, link_token

        client.post("/api/auth/verify-email", json={"token": link_token(last_message(outbox, "email", "moi@shop.vn"))})
    res = chat(client, "đơn DH10000001 đâu rồi")
    text = res["messages"][1]["text"]
    assert "số điện thoại của tài khoản" in text and "ROBOT3044" not in text
    assert fake_orders.calls == []  # không gửi yêu cầu nào tới hệ thống đơn hàng


def test_by_default_the_account_phone_is_enough_without_verification(new_client, fake_orders):
    client = new_client()
    register(client, "moi@shop.vn", "Lê Chi", CUSTOMER_PHONE)  # chưa xác minh email hay số
    res = chat(client, "đơn DH10000001 đâu rồi")
    assert res["source"] == "ORDER_LOOKUP" and "ROBOT3044" in res["messages"][1]["text"]
    assert fake_orders.phones == [CUSTOMER_PHONE]
    # Đơn không đặt bằng số của tài khoản thì vẫn như không có đơn
    assert "không tìm thấy" in chat(client, f"đơn {FakeOrders.OTHER_ORDER} đâu")["messages"][1]["text"]


def test_account_without_a_phone_is_asked_to_add_one(new_client, fake_orders):
    client = new_client()
    register(client, "moi@shop.vn")
    with psycopg.connect(settings.database_url) as conn:  # tài khoản cũ, đăng ký khi số chưa bắt buộc
        conn.execute("UPDATE customers SET phone = NULL")
    text = chat(client, "đơn DH10000001 đâu rồi")["messages"][1]["text"]
    assert "thêm số điện thoại" in text and fake_orders.calls == []


def test_lowercase_code_and_surrounding_words(customer):
    res = chat(customer, "cho mình hỏi dh10000003 giờ ra sao nhé")
    assert res["source"] == "ORDER_LOOKUP" and "đã giao ngày 12/10/2026" in res["messages"][1]["text"]


def test_unknown_order_asks_to_recheck_the_code(customer, staff):
    res = chat(customer, "đơn DH99999999 đâu")
    assert res["source"] == "ORDER_LOOKUP" and res["status"] == "bot"
    assert "không tìm thấy đơn DH99999999" in res["messages"][1]["text"]
    assert staff.get("/api/staff/tickets?status=open").json()["tickets"] == []


def test_order_system_failure_hands_over_to_staff_without_technical_error(customer, staff):
    res = chat(customer, f"đơn {FakeOrders.FAIL_ORDER} đâu rồi")
    assert res["source"] == "ESCALATE_TO_HUMAN" and res["status"] == "open"
    text = res["messages"][1]["text"]
    assert FakeOrders.FAIL_ORDER in text and "chuyển cho nhân viên" in text
    assert "giả lập" not in text and "lỗi" not in text.lower()  # khách không thấy chi tiết kỹ thuật
    assert FakeOrders.FAIL_ORDER in ticket_of(customer, staff)["escalation_reason"]


def test_failure_details_are_logged_separately_from_llm_errors(customer):
    from tests.test_engine import log_rows

    chat(customer, "đơn DH10000001 đâu rồi")
    chat(customer, f"đơn {FakeOrders.FAIL_ORDER} đâu rồi")
    ok, failed = log_rows()
    assert (ok["route"], ok["source"], ok["lookup_error"]) == ("order_lookup", "ORDER_LOOKUP", None)
    assert failed["route"] == "order_lookup" and "giả lập" in failed["lookup_error"]
    assert failed["router_error"] is None  # LLM không lỗi


def test_without_order_system_configured_the_bot_still_hands_over(customer, staff, app, monkeypatch):
    from tests.test_engine import log_rows

    monkeypatch.setattr(settings, "ORDER_API_URL", "")
    app.state.engine.orders = OrderClient()
    res = chat(customer, "đơn DH10000001 đâu rồi")
    assert res["source"] == "ESCALATE_TO_HUMAN"
    assert "ORDER_API_URL" in log_rows()[0]["lookup_error"]


@pytest.mark.parametrize(
    "message",
    ["tôi muốn gặp nhân viên về đơn DH10000001", "tôi muốn khiếu nại đơn DH10000001"],
)
def test_customer_asking_for_a_person_or_complaining_goes_to_staff_not_lookup(customer, staff, fake_orders, message):
    res = chat(customer, message)
    assert res["source"] == "ESCALATE_TO_HUMAN" and res["status"] == "open"
    assert fake_orders.calls == []  # ưu tiên người thật, không tra đơn


def test_tracking_code_is_looked_up(customer, fake_orders):
    res = chat(customer, "mã vận đơn ROBOT3044 đang ở đâu")
    assert res["source"] == "ORDER_LOOKUP" and "DH10000001" in res["messages"][1]["text"]
    assert fake_orders.calls == ["ROBOT3044"]


def test_word_that_looks_like_a_tracking_code_but_is_not_one_is_answered_normally(customer, fake_orders):
    res = chat(customer, "bán cho mình cái USB2024")
    assert fake_orders.calls == ["USB2024"]  # đã thử tra
    assert res["source"] == "OUT_OF_SCOPE"  # không có vận đơn nên luồng thường xử lý tiếp


def test_tracking_lookup_failure_does_not_escalate(customer):
    res = chat(customer, f"bán cho mình cái {FakeOrders.FAIL_TRACKING}")
    assert res["source"] != "ESCALATE_TO_HUMAN"


def test_lookup_still_works_when_the_llm_is_down(customer):
    from tests.test_engine import log_rows

    res = chat(customer, "#llm-error đơn DH10000001 đâu rồi")
    assert res["source"] == "ORDER_LOOKUP" and "đang trên đường giao" in res["messages"][1]["text"]
    row = log_rows()[0]
    assert row["route"] == "order_lookup" and row["router_error"]  # lỗi LLM vẫn được ghi để thống kê


def test_human_request_wins_over_lookup_even_when_the_llm_is_down(customer, fake_orders):
    res = chat(customer, "#llm-error cho tôi gặp nhân viên về đơn DH10000001")
    assert res["source"] == "ESCALATE_TO_HUMAN" and fake_orders.calls == []


def test_the_answer_is_part_of_the_conversation_history(customer):
    chat(customer, "đơn DH10000001 đâu rồi")
    history = customer.get("/api/chat/messages").json()["messages"]
    assert [m["sender"] for m in history] == ["customer", "bot"]
    assert "ROBOT3044" in history[1]["text"]


def test_order_answers_do_not_leak_private_details(customer):
    text = chat(customer, "đơn DH10000004 đâu rồi")["messages"][1]["text"]
    assert "0901000004" not in text and "090xxxxxxx" not in text and "99.000" not in text


# ---------- Tra đơn khi nhân viên đang xử lý ----------

@pytest.fixture
def handled_by_staff(customer, staff):
    """Khách đã được chuyển cho nhân viên và nhân viên đã trả lời: bot đang tạm dừng; nhân viên đã đọc."""
    chat(customer, "tôi muốn gặp nhân viên")
    ticket = ticket_of(customer, staff)
    staff.post(f"/api/staff/tickets/{ticket['id']}/reply", json={"text": "Mình hỗ trợ bạn đây"})
    staff.post(f"/api/staff/tickets/{ticket['id']}/read")
    assert ticket_of(customer, staff)["bot_paused"] is True
    return ticket["id"]


def state(customer, staff):
    t = ticket_of(customer, staff)
    return t["status"], t["bot_paused"], t["staff_unread"], [m["sender"] for m in t["messages"]]


def test_bot_answers_an_order_lookup_while_staff_is_handling(customer, staff, handled_by_staff, fake_orders):
    res = chat(customer, "à còn đơn DH10000001 đang ở đâu vậy")
    assert res["source"] == "ORDER_LOOKUP" and res["status"] == "open"
    assert [m["sender"] for m in res["messages"]] == ["customer", "bot"]
    assert "đang trên đường giao đến Hà Nội" in res["messages"][1]["text"]
    assert fake_orders.calls == ["DH10000001"]

    status, paused, unread, senders = state(customer, staff)
    assert (status, paused) == ("open", True)  # nhân viên vẫn đang xử lý, bot không tiếp quản
    assert unread is False  # bot đã trả lời xong nên không gọi nhân viên
    assert senders[-2:] == ["customer", "bot"]  # nhân viên vẫn thấy cả hai tin trong hội thoại


def test_tracking_code_is_answered_during_handoff_too(customer, handled_by_staff):
    res = chat(customer, "mã vận đơn ROBOT3044 thì sao")
    assert res["source"] == "ORDER_LOOKUP" and "DH10000001" in res["messages"][1]["text"]


def test_other_messages_still_go_only_to_staff(customer, staff, handled_by_staff, monkeypatch):
    from src.llm import LLMClient

    # Không có mã đơn thì không tốn lần gọi LLM nào
    monkeypatch.setattr(LLMClient, "complete", lambda *a, **k: (_ for _ in ()).throw(AssertionError("không được gọi LLM")))
    for text in ("dạ cảm ơn bạn", "phí ship bao nhiêu", "ok bạn"):
        res = chat(customer, text)
        assert res["source"] == "STAFF_HANDOFF" and [m["sender"] for m in res["messages"]] == ["customer"]
    assert state(customer, staff)[2] is True  # tin gửi cho nhân viên thì báo chưa đọc


@pytest.mark.parametrize(
    "message",
    ["tôi muốn gặp nhân viên về đơn DH10000001", "tôi muốn khiếu nại đơn DH10000002"],
)
def test_asking_for_a_person_or_complaining_is_left_to_staff(customer, staff, handled_by_staff, fake_orders, message):
    res = chat(customer, message)
    assert res["source"] == "STAFF_HANDOFF" and [m["sender"] for m in res["messages"]] == ["customer"]
    assert fake_orders.calls == [] and state(customer, staff)[2] is True


def test_unknown_order_is_left_to_staff(customer, staff, handled_by_staff, fake_orders):
    res = chat(customer, "đơn DH99999999 đâu")
    assert res["source"] == "STAFF_HANDOFF" and [m["sender"] for m in res["messages"]] == ["customer"]
    assert fake_orders.calls == ["DH99999999"] and state(customer, staff)[2] is True


def test_order_system_failure_is_left_to_staff_without_a_new_escalation(customer, staff, handled_by_staff):
    res = chat(customer, f"đơn {FakeOrders.FAIL_ORDER} đâu")
    assert res["source"] == "STAFF_HANDOFF" and [m["sender"] for m in res["messages"]] == ["customer"]
    assert state(customer, staff)[:2] == ("open", True) and state(customer, staff)[2] is True


def test_personal_data_next_to_a_code_is_left_to_staff(customer, staff, handled_by_staff, fake_orders):
    res = chat(customer, "đơn DH10000001, gọi tôi số 090 123 4567")
    assert res["source"] == "STAFF_HANDOFF" and fake_orders.calls == []


def test_handoff_lookups_are_logged_separately_from_normal_ones(customer, handled_by_staff):
    from tests.test_engine import log_rows

    chat(customer, "đơn DH10000001 đang ở đâu")
    routes = [r["route"] for r in log_rows()]
    assert routes[-1] == "order_lookup_handoff"
    assert "order_lookup" not in routes


def test_bot_takes_over_again_after_the_conversation_is_closed(customer, staff, handled_by_staff):
    staff.post(f"/api/staff/tickets/{handled_by_staff}/close")
    res = chat(customer, "phí ship bao nhiêu")
    assert res["source"] == "INTERNAL_DB"  # đóng rồi thì bot trả lời mọi thứ như thường
