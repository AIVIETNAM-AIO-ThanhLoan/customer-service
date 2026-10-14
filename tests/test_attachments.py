from tests.conftest import png_bytes, register, ticket_of


def upload(client, data: bytes, message: str = "", name: str = "loi.png"):
    return client.post(
        "/api/chat/image", data={"message": message}, files={"file": (name, data, "image/png")}
    )


def test_image_goes_to_staff_and_shows_in_history(customer, staff):
    image = png_bytes()
    res = upload(customer, image, "màn hình bị sọc").json()
    assert res["status"] == "open"
    assert res["source"] == "ESCALATE_TO_HUMAN"
    sent, bot = res["messages"]
    assert sent["text"] == "màn hình bị sọc" and len(sent["attachments"]) == 1
    assert bot["sender"] == "bot"

    # Tải lại trang: ảnh vẫn nằm đúng trong tin đã gửi
    history = customer.get("/api/chat/messages").json()["messages"]
    att_id = history[0]["attachments"][0]["id"]
    got = customer.get(f"/api/chat/attachments/{att_id}")
    assert got.status_code == 200 and got.content == image
    assert got.headers["content-type"] == "image/png"

    # Nhân viên thấy ảnh trong tin của khách và tải được bằng token
    ticket = ticket_of(customer, staff)
    assert ticket["messages"][0]["attachments"][0]["id"] == att_id
    assert staff.get(f"/api/staff/attachments/{att_id}").content == image


def test_other_customer_cannot_open_image(customer, new_client):
    res = upload(customer, png_bytes()).json()
    att_id = res["messages"][0]["attachments"][0]["id"]

    other = new_client()
    register(other, "khac@shop.vn")
    assert other.get(f"/api/chat/attachments/{att_id}").status_code == 404
    assert new_client().get(f"/api/staff/attachments/{att_id}").status_code == 401


def test_rejects_fake_and_oversized_images(customer):
    fake = upload(customer, b"<html>khong phai anh</html>")
    assert fake.status_code == 415

    big = upload(customer, b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024 + 1))
    assert big.status_code == 413
    assert customer.get("/api/chat/messages").json()["messages"] == []


def test_image_while_staff_is_handling_gets_no_bot_reply(customer, staff):
    customer.post("/api/chat", json={"message": "tôi muốn gặp nhân viên"})
    ticket = ticket_of(customer, staff)
    staff.post(f"/api/staff/tickets/{ticket['id']}/reply", json={"text": "Bạn gửi ảnh giúp mình"})

    res = upload(customer, png_bytes()).json()
    assert res["source"] == "STAFF_HANDOFF"
    assert [m["sender"] for m in res["messages"]] == ["customer"]
