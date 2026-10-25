import psycopg

from src.config import settings
from tests.conftest import PASSWORD, register


def test_register_login_logout(new_client):
    client = new_client()
    info = register(client, "An@Shop.vn", "Nguyễn Văn An")
    assert info["email"] == "an@shop.vn"  # email được chuẩn hóa chữ thường
    assert client.get("/api/auth/me").json()["customer"]["full_name"] == "Nguyễn Văn An"

    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").json()["customer"] is None

    res = client.post("/api/auth/login", json={"email": "AN@shop.vn", "password": PASSWORD})
    assert res.status_code == 200
    assert client.get("/api/auth/me").json()["customer"]["email"] == "an@shop.vn"


def test_duplicate_email_ignores_case(new_client):
    register(new_client(), "an@shop.vn")
    res = new_client().post(
        "/api/auth/register",
        json={"email": "AN@SHOP.VN", "full_name": "Khác", "phone": "0911111111", "password": PASSWORD,
              "accept_privacy": True},
    )
    assert res.status_code == 409


def test_rejects_invalid_input(new_client):
    client = new_client()
    base = {"email": "a@shop.vn", "full_name": "Khách", "phone": "0911111111", "password": PASSWORD,
            "accept_privacy": True}
    assert client.post("/api/auth/register", json={**base, "password": "123"}).status_code == 422
    assert client.post("/api/auth/register", json={**base, "email": "khong-phai-email"}).status_code == 422
    for phone in ("abc", "0211234567", "12345678901"):  # số bàn, số lạ không nhận được OTP
        assert client.post("/api/auth/register", json={**base, "phone": phone}).status_code == 422
    missing_phone = {k: v for k, v in base.items() if k != "phone"}
    assert client.post("/api/auth/register", json=missing_phone).status_code == 422


def test_wrong_password_and_unknown_email_look_the_same(new_client):
    register(new_client(), "an@shop.vn")
    client = new_client()
    wrong = client.post("/api/auth/login", json={"email": "an@shop.vn", "password": "sai-mat-khau"})
    unknown = client.post("/api/auth/login", json={"email": "ai@shop.vn", "password": "sai-mat-khau"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_password_and_session_token_are_stored_hashed(new_client):
    client = new_client()
    register(client, "an@shop.vn")
    token = client.cookies.get("cs_session")
    with psycopg.connect(settings.database_url) as conn:
        password_hash = conn.execute("SELECT password_hash FROM customers").fetchone()[0]
        token_hash = conn.execute("SELECT token_hash FROM customer_sessions").fetchone()[0]
    assert password_hash.startswith("$argon2id$") and PASSWORD not in password_hash
    assert token and token != token_hash and len(token_hash) == 64


def test_expired_session_is_rejected_and_cleaned_on_login(new_client):
    client = new_client()
    register(client, "an@shop.vn")
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("UPDATE customer_sessions SET expires_at = now() - interval '1 day'")
    assert client.get("/api/auth/me").json()["customer"] is None
    assert client.post("/api/chat", json={"message": "phí ship"}).status_code == 401

    client.post("/api/auth/login", json={"email": "an@shop.vn", "password": PASSWORD})
    with psycopg.connect(settings.database_url) as conn:
        count = conn.execute("SELECT count(*) FROM customer_sessions").fetchone()[0]
    assert count == 1  # phiên hết hạn đã bị dọn, chỉ còn phiên mới
