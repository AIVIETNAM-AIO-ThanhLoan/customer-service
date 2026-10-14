"""Engine và API: công cụ router, cờ chuyen_nhan_vien, mã đơn, lý do chuyển nhân viên."""

from tests.conftest import FAQ_BY_ID, png_bytes, ticket_of


def chat(client, message):
    return client.post("/api/chat", json={"message": message}).json()


def test_escalation_reason_comes_from_the_tool_and_staff_sees_it(customer, staff):
    res = chat(customer, "tôi muốn gặp nhân viên")
    assert res["source"] == "ESCALATE_TO_HUMAN"
    assert ticket_of(customer, staff)["escalation_reason"] == "Khách muốn gặp người thật"


def test_hotline_question_is_answered_not_escalated(customer, staff):
    res = chat(customer, "cho mình xin hotline")
    assert res["source"] == "INTERNAL_DB"
    assert res["status"] == "bot"
    assert res["messages"][1]["text"] == FAQ_BY_ID["faq_045"]["tra_loi"]
    assert staff.get("/api/staff/tickets?status=open").json()["tickets"] == []


def test_flagged_faq_answers_and_really_hands_over_to_staff(customer, staff):
    res = chat(customer, "tôi muốn khiếu nại dịch vụ")
    assert res["source"] == "ESCALATE_TO_HUMAN" and res["status"] == "open"
    assert res["messages"][1]["text"] == FAQ_BY_ID["faq_049"]["tra_loi"]  # nguyên văn câu trả lời của FAQ

    ticket = ticket_of(customer, staff)
    assert ticket["status"] == "open" and ticket["staff_unread"] is True
    assert FAQ_BY_ID["faq_049"]["cau_hoi"] in ticket["escalation_reason"]


def test_order_code_goes_to_staff_without_asking_the_llm(customer, staff, monkeypatch):
    from src.llm import LLMClient

    def forbidden(*args, **kwargs):
        raise AssertionError("Mã đơn không được hỏi LLM")

    monkeypatch.setattr(LLMClient, "complete", forbidden)
    res = chat(customer, "đơn dh12345678 của mình giao tới đâu rồi")
    assert res["source"] == "ESCALATE_TO_HUMAN"
    assert "DH12345678" in res["messages"][1]["text"]
    assert "DH12345678" in ticket_of(customer, staff)["escalation_reason"]


def test_order_code_pattern_needs_exactly_eight_digits_and_a_word_boundary():
    from src.engine import ORDER_CODE

    for text in ("DH12345678", "dh12345678", "đơn (DH12345678) giao chưa", "mã DH12345678."):
        assert ORDER_CODE.search(text), text
    # 7 hoặc 9 chữ số, hoặc dính vào chữ hay số khác: không phải mã đơn
    for text in ("DH1234567", "DH123456789", "ABDH12345678", "1DH12345678", "DH 12345678", "12345678"):
        assert not ORDER_CODE.search(text), text


def test_safety_filter_records_its_reason(customer, staff):
    chat(customer, "số của tôi là 0901234567")
    assert "dữ liệu cá nhân" in ticket_of(customer, staff)["escalation_reason"]


def test_image_records_reason(customer, staff):
    customer.post("/api/chat/image", data={"message": ""}, files={"file": ("a.png", png_bytes(), "image/png")})
    assert ticket_of(customer, staff)["escalation_reason"] == "Khách gửi ảnh"


def test_latest_reason_replaces_the_previous_one(customer, staff):
    chat(customer, "số của tôi là 0901234567")
    chat(customer, "tôi muốn gặp nhân viên")
    assert ticket_of(customer, staff)["escalation_reason"] == "Khách muốn gặp người thật"


def test_invalid_router_results_fall_back_to_tfidf(customer):
    # Mỗi kiểu lỗi của LLM đều không làm hỏng cuộc trò chuyện: chuyển sang TF-IDF trên câu hỏi
    question = "Thời gian giao hàng mất bao lâu?"
    for marker in ("#llm-error", "#no-tool", "#bad-faq", "#unknown-tool"):
        res = chat(customer, f"{marker} {question}")
        assert res["source"] == "INTERNAL_DB", marker
        assert res["messages"][1]["text"] == FAQ_BY_ID["faq_003"]["tra_loi"], marker


def test_unrecognised_question_after_router_error_escalates_with_reason(customer, staff):
    res = chat(customer, "#llm-error xyzxyz qwerty")
    assert res["source"] == "ESCALATE_TO_HUMAN"
    assert "không xác định" in ticket_of(customer, staff)["escalation_reason"]


# ---------- Lịch sử hội thoại gửi cho router ----------

def test_router_receives_masked_history_of_the_conversation(customer, monkeypatch):
    from src.llm import LLMClient
    from src.router import NEW_MESSAGE_MARKER
    from tests.conftest import fake_complete

    seen = []

    def spy(self, system, user, tools=None):
        seen.append(user)
        return fake_complete(self, system, user, tools)

    monkeypatch.setattr(LLMClient, "complete", spy)

    chat(customer, "số mình 090 123 4567")  # bộ lọc an toàn chặn trước, chưa gọi LLM
    assert seen == []
    chat(customer, "phí ship bao nhiêu")

    [user] = seen
    history, new_message = user.split(NEW_MESSAGE_MARKER)
    assert "Khách: số mình [số điện thoại]" in history and "0901234567" not in user
    assert "Bot: Yêu cầu của bạn cần nhân viên" in history
    assert new_message.strip() == "phí ship bao nhiêu"  # câu đang hỏi không nằm trong lịch sử


def test_first_message_has_no_history_block(customer, monkeypatch):
    from src.llm import LLMClient
    from tests.conftest import fake_complete

    seen = []
    monkeypatch.setattr(LLMClient, "complete", lambda self, s, u, t=None: (seen.append(u), fake_complete(self, s, u, t))[1])
    chat(customer, "phí ship bao nhiêu")
    assert seen == ["phí ship bao nhiêu"]


def test_recent_history_excludes_staff_and_only_covers_this_customer(new_client, staff):
    from backend import tickets
    from tests.conftest import register

    an, binh = new_client(), new_client()
    an.info = register(an, "an@shop.vn", "An")
    binh.info = register(binh, "binh@shop.vn", "Bình")
    chat(an, "tôi muốn gặp nhân viên")
    chat(binh, "phí ship bao nhiêu")
    staff.post(f"/api/staff/tickets/{ticket_of(an, staff)['id']}/reply", json={"text": "mã nội bộ"})

    history = tickets.recent_history(an.info["id"])
    assert [m["sender"] for m in history] == ["customer", "bot"]
    assert all("ship" not in m["text"] and "nội bộ" not in m["text"] for m in history)


# ---------- Nhật ký câu hỏi ----------

def log_rows():
    import psycopg
    from psycopg.rows import dict_row
    from src.config import settings

    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        return conn.execute("SELECT * FROM query_logs ORDER BY id").fetchall()


def test_log_records_route_faq_and_customer(customer):
    chat(customer, "phí ship bao nhiêu")
    chat(customer, "mấy giờ rồi")
    chat(customer, "thời tiết hôm nay")
    chat(customer, "tôi muốn gặp nhân viên")
    chat(customer, "đơn DH12345678 đâu rồi")
    chat(customer, "số mình 0901234567")

    rows = log_rows()
    assert [r["route"] for r in rows] == [
        "tra_loi_faq", "xem_gio", "ngoai_pham_vi", "chuyen_nhan_vien", "order_code", "safety",
    ]
    assert rows[0]["faq_id"] == "faq_003" and rows[1]["faq_id"] is None
    assert all(r["router_error"] is None for r in rows)
    assert {r["customer_id"] for r in rows} == {customer.info["id"]}


def test_router_failures_are_logged_so_they_can_be_counted(customer):
    chat(customer, "phí ship bao nhiêu")
    chat(customer, "#llm-error Thời gian giao hàng mất bao lâu?")
    chat(customer, "#bad-faq Thời gian giao hàng mất bao lâu?")
    chat(customer, "#no-tool Thời gian giao hàng mất bao lâu?")

    rows = log_rows()
    failed = [r for r in rows if r["router_error"]]
    assert len(failed) == 3
    # Câu trả lời từ TF-IDF phân biệt được với câu LLM chọn, không cần đoán qua confidence
    assert {r["route"] for r in failed} == {"tfidf"} and rows[0]["route"] == "tra_loi_faq"
    assert "giả lập mất mạng" in failed[0]["router_error"]
    assert "faq_999" in failed[1]["router_error"]
    assert "không gọi công cụ" in failed[2]["router_error"]
    assert all(r["confidence"] is not None for r in failed)


def test_handoff_and_image_turns_are_logged_with_the_customer(customer, staff):
    from tests.conftest import png_bytes

    customer.post("/api/chat/image", data={"message": ""}, files={"file": ("a.png", png_bytes(), "image/png")})
    staff.post(f"/api/staff/tickets/{ticket_of(customer, staff)['id']}/reply", json={"text": "chào"})
    chat(customer, "dạ vâng")

    rows = log_rows()
    assert [(r["route"], r["source"]) for r in rows] == [
        ("image", "ESCALATE_TO_HUMAN"), ("staff_handoff", "STAFF_HANDOFF"),
    ]
    assert {r["customer_id"] for r in rows} == {customer.info["id"]}


# ---------- Xóa vĩnh viễn xóa cả nhật ký ----------

def test_deleting_a_conversation_also_deletes_that_customers_logs(customer, new_client, staff):
    from tests.conftest import register

    other = new_client()
    other.info = register(other, "khac@shop.vn", "Khách Khác")
    chat(customer, "phí ship bao nhiêu")
    chat(customer, "tôi muốn gặp nhân viên")
    chat(other, "phí ship bao nhiêu")
    assert len(log_rows()) == 3

    ticket = ticket_of(customer, staff)
    staff.post(f"/api/staff/tickets/{ticket['id']}/close")
    assert staff.delete(f"/api/staff/tickets/{ticket['id']}").status_code == 200

    remaining = log_rows()
    assert [r["customer_id"] for r in remaining] == [other.info["id"]]  # chỉ còn log của khách khác


def test_not_closed_conversation_keeps_its_logs(customer, staff):
    chat(customer, "tôi muốn gặp nhân viên")
    assert staff.delete(f"/api/staff/tickets/{ticket_of(customer, staff)['id']}").status_code == 409
    assert len(log_rows()) == 1


# ---------- LLM lỗi: yêu cầu gặp người thật vẫn tới nhân viên ----------

def test_human_request_still_escalates_when_the_llm_fails(customer, staff):
    res = chat(customer, "#llm-error cho tôi gặp nhân viên")
    assert res["source"] == "ESCALATE_TO_HUMAN" and res["status"] == "open"
    assert "từ khóa" in ticket_of(customer, staff)["escalation_reason"]
    [row] = log_rows()
    assert row["route"] == "tfidf" and row["router_error"]


def test_human_request_does_not_depend_on_the_tfidf_score(customer, app, monkeypatch):
    # Nếu sau này FAQ có câu giống "gặp nhân viên", TF-IDF sẽ khớp nhưng bot vẫn phải chuyển nhân viên
    monkeypatch.setattr(
        app.state.engine.internal_retriever,
        "search",
        lambda q: {"matched": True, "faq_id": "faq_003", "context": "", "confidence": 0.99},
    )
    res = chat(customer, "#llm-error cho tôi gặp nhân viên")
    assert res["source"] == "ESCALATE_TO_HUMAN"
    # Câu thường vẫn được TF-IDF trả lời như bình thường
    assert chat(customer, "#llm-error giao hàng mất bao lâu")["source"] == "INTERNAL_DB"


def test_human_request_pattern():
    from src.engine import HUMAN_REQUEST
    from src.retrievers import fold_vi

    for text in ("cho tôi gặp nhân viên", "muốn nói chuyện với người thật", "chuyển máy cho tư vấn viên giúp mình",
                 "gọi nhân viên hỗ trợ", "tôi cần người thật"):
        assert HUMAN_REQUEST.search(fold_vi(text)), text
    # Nhắc đến nhân viên nhưng không xin gặp: không chuyển
    for text in ("nhân viên giao hàng thái độ tệ", "shop có tuyển nhân viên không", "phí ship bao nhiêu"):
        assert not HUMAN_REQUEST.search(fold_vi(text)), text


def test_abuse_goes_to_staff_without_asking_the_llm(customer, staff, monkeypatch):
    from src.llm import LLMClient

    monkeypatch.setattr(LLMClient, "complete", lambda *a, **k: (_ for _ in ()).throw(AssertionError("không được gọi LLM")))
    res = chat(customer, "địt mẹ shop bán hàng tệ")
    assert res["source"] == "ESCALATE_TO_HUMAN"
    assert "thô tục" in ticket_of(customer, staff)["escalation_reason"]
    assert log_rows()[0]["route"] == "safety"


def test_prices_and_ordinary_words_reach_the_bot_instead_of_staff(customer):
    # Các câu từng bị chuyển nhân viên vô lý
    for text in ("laptop giá 150000000 có trả góp không", "có áp mã tùy chọn được không", "đơn hàng 123456789 của tôi đâu"):
        assert chat(customer, text)["source"] != "ESCALATE_TO_HUMAN", text
    # Qua được bộ lọc an toàn nên mới tới LLM router
    assert {r["route"] for r in log_rows()} == {"ngoai_pham_vi"}
