"""Các bản vá bảo mật: che dữ liệu khi lưu, khóa tạm, đồng ý quyền riêng tư, mật khẩu, nhật ký kiểm toán."""

import hashlib

import psycopg
import pytest
from psycopg.rows import dict_row

from backend import audit, passwords
from src.config import settings
from tests.conftest import (
    PASSWORD, REVEAL_TOKEN, STAFF_HEADERS, last_message, link_token, otp_code, register, ticket_of,
)

CARD = "4111 1111 1111 1111"
PHONE = "0912 345 678"


def db_rows(sql, params=()):
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        return conn.execute(sql, params).fetchall()


def audit_actions():
    return [r["action"] for r in db_rows("SELECT action FROM audit_log ORDER BY id")]


def chat(client, message):
    return client.post("/api/chat", json={"message": message})


# ---------- Che dữ liệu trước khi lưu ----------

def test_personal_data_is_masked_in_messages_and_logs(customer, staff):
    res = chat(customer, f"thẻ của tôi {CARD}, gọi {PHONE}")
    assert res.json()["messages"][0]["text"] == "thẻ của tôi [số thẻ], gọi [số điện thoại]"

    stored = db_rows("SELECT text, text_encrypted FROM ticket_messages WHERE sender = 'customer'")[0]
    assert "4111" not in stored["text"] and "345" not in stored["text"]
    assert b"4111" not in bytes(stored["text_encrypted"])  # bản gốc được mã hóa, không phải chữ rõ
    logged = db_rows("SELECT query FROM query_logs")[0]["query"]
    assert "4111" not in logged and "345" not in logged

    # Nhân viên và ô tìm kiếm chỉ thấy bản đã che
    ticket = ticket_of(customer, staff)
    assert ticket["messages"][0]["text"] == "thẻ của tôi [số thẻ], gọi [số điện thoại]"
    assert ticket["messages"][0]["has_original"] is True
    assert staff.get("/api/staff/tickets", params={"q": "4111"}).json()["tickets"] == []


def test_message_without_personal_data_has_no_encrypted_copy(customer):
    chat(customer, "phí ship bao nhiêu")
    assert db_rows("SELECT text_encrypted FROM ticket_messages WHERE sender = 'customer'")[0]["text_encrypted"] is None


def test_without_encryption_key_only_the_masked_text_is_kept(customer, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ENCRYPTION_KEY", "")
    chat(customer, f"gọi tôi {PHONE}")
    row = db_rows("SELECT text, text_encrypted FROM ticket_messages WHERE sender = 'customer'")[0]
    assert row == {"text": "gọi tôi [số điện thoại]", "text_encrypted": None}


def _first_message_id(customer, staff):
    return ticket_of(customer, staff)["messages"][0]["id"]


def test_reveal_needs_the_separate_token_and_never_shows_the_full_card(customer, staff):
    chat(customer, f"thẻ của tôi {CARD}, gọi {PHONE}")
    mid = _first_message_id(customer, staff)

    assert staff.post(f"/api/staff/messages/{mid}/reveal").status_code == 403
    assert staff.post(f"/api/staff/messages/{mid}/reveal", headers={"X-Reveal-Token": "sai"}).status_code == 403
    res = staff.post(f"/api/staff/messages/{mid}/reveal", headers={"X-Reveal-Token": REVEAL_TOKEN})
    assert res.status_code == 200
    assert res.json()["text"] == f"thẻ của tôi [số thẻ ****1111], gọi {PHONE}"

    actions = audit_actions()
    assert actions.count("staff.reveal_denied") == 2 and actions.count("staff.reveal_message") == 1


def test_reveal_is_off_without_a_configured_token(customer, staff, monkeypatch):
    chat(customer, f"gọi tôi {PHONE}")
    monkeypatch.setattr(settings, "STAFF_REVEAL_TOKEN", "")
    mid = _first_message_id(customer, staff)
    assert staff.post(f"/api/staff/messages/{mid}/reveal", headers={"X-Reveal-Token": ""}).status_code == 403


def test_encrypted_copy_cannot_be_moved_to_another_conversation(customer, staff):
    from backend import tickets
    from src.crypto import DecryptError

    chat(customer, f"gọi tôi {PHONE}")
    mid = _first_message_id(customer, staff)
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("INSERT INTO tickets (status) VALUES ('bot')")
        conn.execute("UPDATE ticket_messages SET ticket_id = (SELECT max(id) FROM tickets) WHERE id = %s", (mid,))
    with pytest.raises(DecryptError):
        tickets.reveal_message(mid)


# ---------- Khóa tạm ----------

def test_login_locks_after_repeated_failures_even_with_the_right_password(customer, new_client):
    client = new_client()
    for _ in range(settings.LOGIN_MAX_FAILURES - 1):
        assert client.post("/api/auth/login", json={"email": "khach@shop.vn", "password": "sai"}).status_code == 401
    locked = client.post("/api/auth/login", json={"email": "khach@shop.vn", "password": "sai"})
    assert locked.status_code == 429 and "Retry-After" in locked.headers
    right = client.post("/api/auth/login", json={"email": "khach@shop.vn", "password": PASSWORD})
    assert right.status_code == 429
    assert "customer.login_failed" in audit_actions()


def test_one_ip_trying_many_emails_is_locked(new_client, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_IP_MAX_FAILURES", 3)
    client = new_client()
    for i in range(2):
        assert client.post("/api/auth/login", json={"email": f"x{i}@shop.vn", "password": "sai"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "x9@shop.vn", "password": "sai"}).status_code == 429
    assert client.post("/api/auth/login", json={"email": "khac@shop.vn", "password": "sai"}).status_code == 429


def test_success_resets_the_email_counter(customer, new_client):
    client = new_client()
    for _ in range(settings.LOGIN_MAX_FAILURES - 1):
        client.post("/api/auth/login", json={"email": "khach@shop.vn", "password": "sai"})
    assert client.post("/api/auth/login", json={"email": "khach@shop.vn", "password": PASSWORD}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "khach@shop.vn", "password": "sai"}).status_code == 401


def test_guessing_the_staff_password_locks_the_ip(new_client):
    client = new_client()
    for _ in range(9):
        assert client.get("/api/staff/login", headers={"X-Staff-Token": "doan"}).status_code == 401
    assert client.get("/api/staff/login", headers={"X-Staff-Token": "doan"}).status_code == 429
    assert client.get("/api/staff/login", headers=STAFF_HEADERS).status_code == 429


def test_chat_is_rate_limited_per_customer(customer, monkeypatch):
    monkeypatch.setattr(settings, "CHAT_MAX_PER_MINUTE", 3)
    for _ in range(3):
        assert chat(customer, "phí ship bao nhiêu").status_code == 200
    assert chat(customer, "phí ship bao nhiêu").status_code == 429


# ---------- Thông báo và đồng ý ----------

def test_registration_requires_consent(new_client):
    res = new_client().post("/api/auth/register", json={
        "email": "a@shop.vn", "full_name": "Khách", "phone": "0911111111", "password": PASSWORD,
    })
    assert res.status_code == 422


def test_new_notice_version_asks_for_consent_again(customer, monkeypatch):
    monkeypatch.setattr(settings, "PRIVACY_NOTICE_VERSION", "2027-01-01")
    assert customer.get("/api/auth/me").json()["customer"]["consent_required"] is True
    assert chat(customer, "phí ship").status_code == 403
    assert customer.post("/api/auth/consent", json={"version": "2026-10-25"}).status_code == 409
    assert customer.post("/api/auth/consent", json={"version": "2027-01-01"}).status_code == 200
    assert chat(customer, "phí ship").status_code == 200
    assert "customer.consent" in audit_actions()


# ---------- Mật khẩu ----------

@pytest.mark.parametrize("password,reason", [
    ("ngan123", "ít nhất"),
    ("matkhau123", "phổ biến"),
    ("aaaaaaaaaaaa", "phổ biến"),
    ("tuananh-2026-xyz", "email"),
])
def test_weak_passwords_are_rejected(new_client, password, reason):
    res = new_client().post("/api/auth/register", json={
        "email": "tuananh@shop.vn", "full_name": "Tuấn Anh", "phone": "0911111111", "password": password,
        "accept_privacy": True,
    })
    assert res.status_code == 422 and reason in res.json()["detail"]


class _Range:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


def test_breached_password_is_rejected_using_only_a_hash_prefix(new_client, monkeypatch):
    sha1 = hashlib.sha1(PASSWORD.encode()).hexdigest().upper()
    seen = []

    def fake_get(url, **kw):
        seen.append(url)
        return _Range(f"0000000000000000000000000000000000A:0\r\n{sha1[5:]}:42")

    monkeypatch.setattr(settings, "PASSWORD_BREACH_CHECK", True)
    monkeypatch.setattr(passwords.requests, "get", fake_get)
    res = new_client().post("/api/auth/register", json={
        "email": "a@shop.vn", "full_name": "Khách", "phone": "0911111111", "password": PASSWORD,
        "accept_privacy": True,
    })
    assert res.status_code == 422 and "rò rỉ" in res.json()["detail"]
    assert seen == [passwords.HIBP_RANGE_URL + sha1[:5]]  # chỉ 5 ký tự đầu của mã băm rời máy chủ


def test_breach_check_failure_does_not_block_registration(new_client, monkeypatch):
    def broken(url, **kw):
        raise passwords.requests.ConnectionError("mất mạng")

    monkeypatch.setattr(settings, "PASSWORD_BREACH_CHECK", True)
    monkeypatch.setattr(passwords.requests, "get", broken)
    register(new_client(), "a@shop.vn")


def test_old_scrypt_hash_still_logs_in_and_is_upgraded(customer, new_client):
    import secrets

    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(PASSWORD.encode(), salt=salt, n=2**14, r=8, p=1, dklen=64)
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("UPDATE customers SET password_hash = %s", (f"scrypt${salt.hex()}${digest.hex()}",))
    res = new_client().post("/api/auth/login", json={"email": "khach@shop.vn", "password": PASSWORD})
    assert res.status_code == 200
    assert db_rows("SELECT password_hash FROM customers")[0]["password_hash"].startswith("$argon2id$")


def test_password_may_contain_the_name(new_client):
    res = new_client().post("/api/auth/register", json={
        "email": "khach@shop.vn", "full_name": "Tuấn Anh", "phone": "0911111111", "password": "tuananh-2026-xyz",
        "accept_privacy": True,
    })
    assert res.status_code == 201, res.text


# ---------- Xác minh email, quên mật khẩu ----------

def test_email_link_works_once(new_client, outbox):
    client = new_client()
    register(client, "an@shop.vn")
    assert client.get("/api/auth/me").json()["customer"]["email_verified"] is False
    token = link_token(last_message(outbox, "email", "an@shop.vn"))
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 400
    assert client.get("/api/auth/me").json()["customer"]["email_verified"] is True


def test_resending_emails_is_limited(new_client):
    client = new_client()
    register(client, "an@shop.vn")
    codes = [client.post("/api/auth/verify-email/resend").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_forgot_password_does_not_reveal_which_emails_exist(customer, new_client, outbox):
    client = new_client()
    known = client.post("/api/auth/forgot-password", json={"email": "khach@shop.vn"})
    unknown = client.post("/api/auth/forgot-password", json={"email": "khong-co@shop.vn"})
    assert known.status_code == unknown.status_code == 200 and known.json() == unknown.json()
    assert [m["to"] for m in outbox if "Đặt lại" in m["subject"]] == ["khach@shop.vn"]


def test_reset_password_signs_out_every_device_and_link_is_single_use(customer, new_client, outbox):
    new_client().post("/api/auth/forgot-password", json={"email": "khach@shop.vn"})
    token = link_token(last_message(outbox, "email", "khach@shop.vn"))
    new_password = "Mot-Mat-Khau-Moi-99"

    client = new_client()
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "matkhau123"}).status_code == 422
    assert client.post("/api/auth/reset-password", json={"token": token, "password": new_password}).status_code == 200
    assert client.post("/api/auth/reset-password", json={"token": token, "password": new_password}).status_code == 400

    assert customer.get("/api/auth/me").json()["customer"] is None  # phiên cũ đã bị thu hồi
    assert client.post("/api/auth/login", json={"email": "khach@shop.vn", "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "khach@shop.vn", "password": new_password}).status_code == 200


def test_expired_reset_link_is_rejected(customer, new_client, outbox):
    new_client().post("/api/auth/forgot-password", json={"email": "khach@shop.vn"})
    token = link_token(last_message(outbox, "email", "khach@shop.vn"))
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("UPDATE account_tokens SET expires_at = now() - interval '1 minute'")
    res = new_client().post("/api/auth/reset-password", json={"token": token, "password": "Mot-Mat-Khau-Moi-99"})
    assert res.status_code == 400


# ---------- Số điện thoại ----------

def test_changing_phone_needs_password_and_otp_when_verification_is_required(customer, outbox, monkeypatch):
    monkeypatch.setattr(settings, "ORDER_LOOKUP_REQUIRE_VERIFIED", True)
    assert customer.post("/api/auth/phone", json={"phone": "0933333333", "password": "sai"}).status_code == 401
    assert customer.post("/api/auth/phone", json={"phone": "0933333333", "password": PASSWORD}).status_code == 200
    # Chưa nhập mã thì vẫn giữ số cũ đã xác minh
    assert customer.get("/api/auth/me").json()["customer"]["phone"] == "0901000001"
    code = otp_code(last_message(outbox, "sms", "0933333333"))
    assert customer.post("/api/auth/phone/verify", json={"code": code}).status_code == 200
    assert customer.get("/api/auth/me").json()["customer"]["phone"] == "0933333333"


def test_changing_phone_without_required_verification_applies_at_once(customer, new_client, outbox):
    assert customer.post("/api/auth/phone", json={"phone": "0933333333", "password": "sai"}).status_code == 401
    assert customer.post("/api/auth/phone", json={"phone": "0933333333", "password": PASSWORD}).status_code == 200
    me = customer.get("/api/auth/me").json()["customer"]
    assert (me["phone"], me["phone_verified"]) == ("0933333333", False)
    # Mã OTP vẫn gửi, để khách xác minh thêm nếu muốn
    code = otp_code(last_message(outbox, "sms", "0933333333"))
    assert customer.post("/api/auth/phone/verify", json={"code": code}).status_code == 200


def test_without_required_verification_a_phone_belongs_to_one_account(customer, new_client):
    res = new_client().post("/api/auth/register", json={
        "email": "khac@shop.vn", "full_name": "Khác", "phone": "+84901000001", "password": PASSWORD,
        "accept_privacy": True,
    })
    assert res.status_code == 409
    other = new_client()
    register(other, "khac@shop.vn")
    assert other.post("/api/auth/phone", json={"phone": "0901000001", "password": PASSWORD}).status_code == 409


def test_a_verified_phone_belongs_to_one_account(customer, new_client, outbox, monkeypatch):
    monkeypatch.setattr(settings, "ORDER_LOOKUP_REQUIRE_VERIFIED", True)
    other = new_client()
    register(other, "khac@shop.vn", phone="0901000001")  # khai số của người khác: không xác minh được
    code = otp_code(last_message(outbox, "sms", "0901000001"))
    res = other.post("/api/auth/phone/verify", json={"code": code})
    assert res.status_code == 409
    assert other.get("/api/auth/me").json()["customer"]["phone_verified"] is False


def test_wrong_otp_attempts_are_limited(new_client):
    client = new_client()
    register(client, "an@shop.vn")
    codes = [client.post("/api/auth/phone/verify", json={"code": "000000"}).status_code for _ in range(5)]
    assert codes == [400, 400, 400, 400, 429]


# ---------- Nhật ký kiểm toán ----------

def test_staff_actions_are_audited_without_message_content(customer, staff):
    chat(customer, f"tôi muốn gặp nhân viên, số tôi {PHONE}")
    staff.get("/api/staff/login")
    ticket = ticket_of(customer, staff)
    ticket_of(customer, staff)  # trang nhân viên tự tải lại: chỉ ghi một lần xem
    staff.post(f"/api/staff/tickets/{ticket['id']}/reply", json={"text": "Mình gọi lại ngay"})
    staff.post(f"/api/staff/tickets/{ticket['id']}/close")
    staff.post(f"/api/staff/tickets/{ticket['id']}/reopen")
    staff.post(f"/api/staff/tickets/{ticket['id']}/close")
    staff.delete(f"/api/staff/tickets/{ticket['id']}")

    rows = db_rows("SELECT * FROM audit_log WHERE actor_type = 'staff' ORDER BY id")
    assert [r["action"] for r in rows] == [
        "staff.login", "staff.view_ticket", "staff.reply", "staff.close_ticket", "staff.reopen_ticket",
        "staff.close_ticket", "staff.delete_ticket",
    ]
    assert all(r["ip"] and r["actor_label"] == "nhân viên (mật khẩu chung)" for r in rows)
    # Cột băm là hex nên có thể tình cờ chứa chữ số; chỉ xét các cột chữ
    text = str(db_rows("SELECT actor_label, user_agent, action, target_id, details FROM audit_log"))
    assert "345" not in text and "gọi lại" not in text


def test_audit_log_cannot_be_changed_or_deleted(customer):
    assert db_rows("SELECT count(*) AS n FROM audit_log")[0]["n"] > 0
    for statement in ("UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
        with pytest.raises(psycopg.errors.RaiseException, match="chỉ được thêm"):
            with psycopg.connect(settings.database_url) as conn:
                conn.execute(statement)


def test_hash_chain_detects_tampering_even_with_triggers_disabled(customer):
    assert audit.verify()[1] is None
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_update_delete")
        conn.execute("UPDATE audit_log SET actor_label = 'người khác' WHERE id = 1")
        conn.execute("ALTER TABLE audit_log ENABLE TRIGGER audit_log_no_update_delete")
    assert audit.verify() == (0, 1)


# ---------- Header ----------

def test_api_responses_are_not_cached_or_sniffed(customer):
    res = customer.get("/api/chat/messages")
    assert res.headers["Cache-Control"] == "no-store" and res.headers["X-Content-Type-Options"] == "nosniff"


def test_existing_raw_data_can_be_masked_afterwards(customer):
    from backend.mask_existing import run
    from backend import tickets

    chat(customer, "phí ship bao nhiêu")
    # Giả lập dữ liệu cũ: lưu nguyên văn như trước bản vá
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(f"UPDATE ticket_messages SET text = 'thẻ {CARD}' WHERE sender = 'customer'")
        conn.execute(f"UPDATE query_logs SET query = 'gọi {PHONE}'")

    assert run(dry_run=True) == {"messages": 1, "logs": 1, "encrypted": 1}
    assert "4111" in db_rows("SELECT text FROM ticket_messages WHERE sender = 'customer'")[0]["text"]  # chưa đổi

    assert run() == {"messages": 1, "logs": 1, "encrypted": 1}
    row = db_rows("SELECT id, text FROM ticket_messages WHERE sender = 'customer'")[0]
    assert row["text"] == "thẻ [số thẻ]"
    assert tickets.reveal_message(row["id"])["text"] == "thẻ [số thẻ ****1111]"
    assert db_rows("SELECT query FROM query_logs")[0]["query"] == "gọi [số điện thoại]"
    assert run() == {"messages": 0, "logs": 0, "encrypted": 0}  # chạy lại không làm gì
    assert "system.mask_existing_data" in audit_actions()
