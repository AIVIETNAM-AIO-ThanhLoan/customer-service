from concurrent.futures import ThreadPoolExecutor

import psycopg

from src.config import settings
from tests.conftest import PASSWORD, SHIP_ANSWER, register, ticket_of


def senders(messages):
    return [m["sender"] for m in messages]


def test_chat_requires_login(new_client):
    client = new_client()
    assert client.post("/api/chat", json={"message": "phí ship"}).status_code == 401
    assert client.get("/api/chat/messages").status_code == 401


def test_faq_answer_is_saved_and_hidden_from_staff(customer, staff):
    res = customer.post("/api/chat", json={"message": "Phí giao hàng bao nhiêu?"}).json()
    assert res["source"] == "INTERNAL_DB"
    assert res["status"] == "bot"
    assert senders(res["messages"]) == ["customer", "bot"]
    assert res["messages"][1]["text"] == SHIP_ANSWER

    history = customer.get("/api/chat/messages").json()["messages"]
    assert [m["id"] for m in history] == [m["id"] for m in res["messages"]]
    # Chỉ bot trả lời: nhân viên không thấy trong danh sách đang mở
    assert staff.get("/api/staff/tickets?status=open").json()["tickets"] == []


def test_history_is_kept_across_devices(customer, new_client):
    customer.post("/api/chat", json={"message": "phí ship bao nhiêu"})

    other_device = new_client()
    other_device.post("/api/auth/login", json={"email": "khach@shop.vn", "password": PASSWORD})
    history = other_device.get("/api/chat/messages").json()["messages"]
    assert senders(history) == ["customer", "bot"]
    assert history[0]["text"] == "phí ship bao nhiêu"


def test_customers_cannot_see_or_write_each_others_conversation(customer, new_client, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    ticket = ticket_of(customer, staff)
    staff.post(f"/api/staff/tickets/{ticket['id']}/reply", json={"text": "Đơn của An ở kho Hà Nội"})

    other = new_client()
    register(other, "khac@shop.vn", "Khách Khác")
    assert other.get("/api/chat/messages").json()["messages"] == []
    other.post("/api/chat", json={"message": "tin của khách khác"})

    texts = [m["text"] for m in customer.get("/api/chat/messages").json()["messages"]]
    assert "tin của khách khác" not in texts
    assert "Đơn của An ở kho Hà Nội" not in [
        m["text"] for m in other.get("/api/chat/messages").json()["messages"]
    ]


def test_escalation_opens_ticket_with_full_history(customer, staff):
    customer.post("/api/chat", json={"message": "phí ship bao nhiêu"})
    res = customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"}).json()
    assert res["source"] == "ESCALATE_TO_HUMAN"
    assert res["status"] == "open"

    ticket = ticket_of(customer, staff)
    assert ticket["staff_unread"] is True
    assert ticket["customer"]["full_name"] == "Nguyễn Văn An"
    # Nhân viên thấy cả câu hỏi FAQ trước khi khách xin gặp người
    assert senders(ticket["messages"]) == ["customer", "bot", "customer", "bot"]


def test_bot_is_silent_after_staff_replies(customer, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    ticket = ticket_of(customer, staff)
    staff.post(f"/api/staff/tickets/{ticket['id']}/reply", json={"text": "Mình hỗ trợ đây"})

    res = customer.post("/api/chat", json={"message": "phí ship bao nhiêu"}).json()
    assert res["source"] == "STAFF_HANDOFF"
    assert senders(res["messages"]) == ["customer"]  # bot không trả lời

    history = customer.get("/api/chat/messages").json()["messages"]
    assert senders(history) == ["customer", "bot", "staff", "customer"]


def test_closed_conversation_reopens_on_next_message(customer, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    ticket = ticket_of(customer, staff)
    staff.post(f"/api/staff/tickets/{ticket['id']}/reply", json={"text": "Đã xử lý xong"})
    staff.post(f"/api/staff/tickets/{ticket['id']}/close")

    res = customer.post("/api/chat", json={"message": "phí ship bao nhiêu"}).json()
    assert res["status"] == "open"
    assert res["source"] == "INTERNAL_DB"  # đóng rồi mở lại: bot trả lời lại từ đầu

    reopened = ticket_of(customer, staff)
    assert reopened["id"] == ticket["id"]
    assert reopened["bot_paused"] is False
    assert reopened["staff_unread"] is True
    assert len(reopened["messages"]) == 5  # giữ toàn bộ lịch sử


def test_after_id_returns_only_new_messages(customer, staff):
    first = customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"}).json()
    last_id = first["messages"][-1]["id"]
    assert customer.get(f"/api/chat/messages?after_id={last_id}").json()["messages"] == []

    ticket = ticket_of(customer, staff)
    staff.post(f"/api/staff/tickets/{ticket['id']}/reply", json={"text": "Chào bạn"})
    new = customer.get(f"/api/chat/messages?after_id={last_id}").json()["messages"]
    assert [(m["sender"], m["text"]) for m in new] == [("staff", "Chào bạn")]


def test_routing_out_of_scope_clock_and_llm_fallback(customer):
    out = customer.post("/api/chat", json={"message": "thời tiết hôm nay thế nào"}).json()
    assert out["source"] == "OUT_OF_SCOPE"

    clock = customer.post("/api/chat", json={"message": "bây giờ là mấy giờ"}).json()
    assert clock["source"] == "TIME_CLOCK"

    # LLM lỗi: dùng TF-IDF trên chính câu hỏi trong FAQ làm dự phòng
    fallback = customer.post(
        "/api/chat", json={"message": "#llm-error Thời gian giao hàng mất bao lâu?"}
    ).json()
    assert fallback["source"] == "INTERNAL_DB"
    assert fallback["messages"][1]["text"] == SHIP_ANSWER


def test_simultaneous_first_messages_create_one_conversation(customer, app):
    from fastapi.testclient import TestClient

    cookie = customer.cookies.get("cs_session")

    def send(i):
        client = TestClient(app)
        client.cookies.set("cs_session", cookie)
        return client.post("/api/chat", json={"message": f"phí ship lần {i}"}).status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert list(pool.map(send, range(5))) == [200] * 5

    with psycopg.connect(settings.database_url) as conn:
        assert conn.execute("SELECT count(*) FROM tickets").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM ticket_messages").fetchone()[0] == 10
