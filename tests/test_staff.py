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
