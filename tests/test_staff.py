from tests.conftest import ticket_of


def test_staff_endpoints_require_token(new_client):
    client = new_client()
    assert client.get("/api/staff/tickets").status_code == 401
    assert client.get("/api/staff/tickets", headers={"X-Staff-Token": "sai"}).status_code == 401


def test_list_shows_customer_name_and_latest_message(customer, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    customer.post("/api/chat", json={"message": "giao hàng mất bao lâu"})

    [row] = staff.get("/api/staff/tickets?status=open").json()["tickets"]
    assert row["customer_name"] == "Nguyễn Văn An"
    assert row["customer_email"] == "khach@shop.vn"
    assert row["preview"] == "giao hàng mất bao lâu"


def test_unread_flag_clears_on_read_and_returns_on_new_message(customer, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    ticket = ticket_of(customer, staff)
    assert ticket["staff_unread"] is True

    assert staff.post(f"/api/staff/tickets/{ticket['id']}/read").status_code == 200
    assert ticket_of(customer, staff)["staff_unread"] is False

    customer.post("/api/chat", json={"message": "bạn ơi"})
    assert ticket_of(customer, staff)["staff_unread"] is True


def test_unknown_ticket_returns_404(staff):
    assert staff.get("/api/staff/tickets/999").status_code == 404
    assert staff.post("/api/staff/tickets/999/reply", json={"text": "x"}).status_code == 404
    assert staff.post("/api/staff/tickets/999/read").status_code == 404
    assert staff.post("/api/staff/tickets/999/close").status_code == 404
    assert staff.get("/api/staff/attachments/999").status_code == 404


def close(staff, ticket_id):
    assert staff.post(f"/api/staff/tickets/{ticket_id}/close").status_code == 200


def test_closed_conversations_are_kept_in_closed_tab(customer, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    ticket = ticket_of(customer, staff)
    close(staff, ticket["id"])

    open_list = staff.get("/api/staff/tickets?status=open").json()
    assert open_list["tickets"] == []
    assert open_list["counts"] == {"all": 1, "bot": 0, "open": 0, "unread": 0, "closed": 1}

    [row] = staff.get("/api/staff/tickets?status=closed").json()["tickets"]
    assert row["id"] == ticket["id"] and row["closed_at"] is not None
    # Vẫn đọc lại được toàn bộ hội thoại
    assert len(staff.get(f"/api/staff/tickets/{ticket['id']}").json()["messages"]) == 2


def test_staff_reply_to_closed_conversation_reopens_it(customer, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    ticket = ticket_of(customer, staff)
    close(staff, ticket["id"])

    staff.post(f"/api/staff/tickets/{ticket['id']}/reply", json={"text": "Mình hỏi thêm chút nhé"})
    reopened = ticket_of(customer, staff)
    assert reopened["status"] == "open" and reopened["closed_at"] is None
    assert reopened["bot_paused"] is True

    # Khách nhận được tin và bot không chen vào
    res = customer.post("/api/chat", json={"message": "dạ bạn hỏi đi"}).json()
    assert res["source"] == "STAFF_HANDOFF"


def test_reopen_button_lets_bot_answer_until_staff_replies(customer, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    ticket = ticket_of(customer, staff)
    close(staff, ticket["id"])

    assert staff.post(f"/api/staff/tickets/{ticket['id']}/reopen").status_code == 200
    reopened = ticket_of(customer, staff)
    assert reopened["status"] == "open" and reopened["closed_at"] is None
    assert reopened["bot_paused"] is False
    assert customer.post("/api/chat", json={"message": "phí ship"}).json()["source"] == "INTERNAL_DB"
    assert staff.post("/api/staff/tickets/999/reopen").status_code == 404


def test_invalid_status_filter_is_rejected(staff):
    assert staff.get("/api/staff/tickets?status=xoa").status_code == 422


def make_customers(new_client, count):
    from tests.conftest import register

    clients = []
    for i in range(count):
        client = new_client()
        client.info = register(client, f"khach{i}@shop.vn", f"Khách số {i}")
        clients.append(client)
    return clients


def test_all_tab_includes_bot_only_conversations(customer, staff):
    customer.post("/api/chat", json={"message": "phí ship bao nhiêu"})
    assert staff.get("/api/staff/tickets?status=open").json()["tickets"] == []

    data = staff.get("/api/staff/tickets").json()
    assert [t["status"] for t in data["tickets"]] == ["bot"]
    assert data["total"] == 1
    assert data["counts"]["bot"] == 1 and data["counts"]["all"] == 1
    assert [t["id"] for t in staff.get("/api/staff/tickets?status=bot").json()["tickets"]] == [data["tickets"][0]["id"]]


def test_search_by_name_email_and_message_text(new_client, staff):
    an, binh = make_customers(new_client, 2)
    an.post("/api/chat", json={"message": "phí ship bao nhiêu"})
    binh.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})

    def search(q):
        return staff.get("/api/staff/tickets", params={"q": q}).json()

    assert [t["customer_name"] for t in search("số 0")["tickets"]] == ["Khách số 0"]
    assert [t["customer_email"] for t in search("KHACH1@")["tickets"]] == ["khach1@shop.vn"]
    assert [t["customer_name"] for t in search("gặp nhân viên")["tickets"]] == ["Khách số 1"]
    assert search("không có gì khớp")["total"] == 0
    # Ký tự đặc biệt của LIKE chỉ là chữ thường, không khớp mọi thứ
    assert search("%")["total"] == 0 and search("_")["total"] == 0


def test_unread_filter_and_pagination(new_client, staff):
    clients = make_customers(new_client, 5)
    for c in clients:
        c.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    first = staff.get("/api/staff/tickets?status=open").json()["tickets"][0]
    staff.post(f"/api/staff/tickets/{first['id']}/read")

    unread = staff.get("/api/staff/tickets?unread=true").json()
    assert unread["total"] == 4 and all(t["staff_unread"] for t in unread["tickets"])

    page1 = staff.get("/api/staff/tickets?limit=2&offset=0").json()
    page2 = staff.get("/api/staff/tickets?limit=2&offset=2").json()
    page3 = staff.get("/api/staff/tickets?limit=2&offset=4").json()
    ids = [t["id"] for p in (page1, page2, page3) for t in p["tickets"]]
    assert page1["total"] == 5 and len(ids) == 5 and len(set(ids)) == 5
    assert staff.get("/api/staff/tickets?limit=0").status_code == 422


def test_delete_requires_closed_and_removes_everything(customer, staff):
    from tests.conftest import png_bytes
    import psycopg
    from src.config import settings

    customer.post("/api/chat/image", data={"message": "xem giúp"}, files={"file": ("a.png", png_bytes(), "image/png")})
    ticket = ticket_of(customer, staff)

    # Chưa đóng thì không xóa được
    assert staff.delete(f"/api/staff/tickets/{ticket['id']}").status_code == 409
    assert staff.get(f"/api/staff/tickets/{ticket['id']}").status_code == 200

    close(staff, ticket["id"])
    assert staff.delete(f"/api/staff/tickets/{ticket['id']}").status_code == 200
    assert staff.get(f"/api/staff/tickets/{ticket['id']}").status_code == 404
    assert staff.delete(f"/api/staff/tickets/{ticket['id']}").status_code == 404

    with psycopg.connect(settings.database_url) as conn:
        for table in ("tickets", "ticket_messages", "attachments"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
    assert staff.get("/api/staff/tickets").json()["counts"]["all"] == 0


def test_customer_starts_fresh_after_conversation_is_deleted(customer, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    ticket = ticket_of(customer, staff)
    close(staff, ticket["id"])
    staff.delete(f"/api/staff/tickets/{ticket['id']}")

    assert customer.get("/api/chat/messages").json()["messages"] == []
    res = customer.post("/api/chat", json={"message": "phí ship bao nhiêu"}).json()
    assert [m["sender"] for m in res["messages"]] == ["customer", "bot"]
    assert ticket_of(customer, staff)["id"] != ticket["id"]


# ---------- Gửi trùng ----------

def reply_texts(client, staff):
    return [m["text"] for m in ticket_of(client, staff)["messages"] if m["sender"] == "staff"]


def test_identical_reply_within_seconds_is_stored_once(customer, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    tid = ticket_of(customer, staff)["id"]

    for _ in range(3):
        assert staff.post(f"/api/staff/tickets/{tid}/reply", json={"text": "bạn cần gửi lại"}).status_code == 200
    assert reply_texts(customer, staff) == ["bạn cần gửi lại"]

    # Nội dung khác thì vẫn là tin mới
    staff.post(f"/api/staff/tickets/{tid}/reply", json={"text": "cảm ơn bạn"})
    assert reply_texts(customer, staff) == ["bạn cần gửi lại", "cảm ơn bạn"]


def test_concurrent_identical_replies_are_stored_once(customer, staff, app):
    from concurrent.futures import ThreadPoolExecutor

    from fastapi.testclient import TestClient

    from tests.conftest import STAFF_HEADERS

    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    tid = ticket_of(customer, staff)["id"]

    def reply(_):
        return TestClient(app, headers=STAFF_HEADERS).post(
            f"/api/staff/tickets/{tid}/reply", json={"text": "mã đơn hàng của bạn đang sai"}
        ).status_code

    # Đúng tình huống đã xảy ra: hai yêu cầu cách nhau chưa tới 1 mili giây
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(reply, range(6))) == [200] * 6
    assert reply_texts(customer, staff) == ["mã đơn hàng của bạn đang sai"]


def test_same_text_after_the_window_is_a_new_reply(customer, staff):
    import psycopg

    from src.config import settings

    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    tid = ticket_of(customer, staff)["id"]
    staff.post(f"/api/staff/tickets/{tid}/reply", json={"text": "vâng ạ"})
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("UPDATE ticket_messages SET created_at = created_at - interval '10 seconds' WHERE sender = 'staff'")

    staff.post(f"/api/staff/tickets/{tid}/reply", json={"text": "vâng ạ"})
    assert reply_texts(customer, staff) == ["vâng ạ", "vâng ạ"]
