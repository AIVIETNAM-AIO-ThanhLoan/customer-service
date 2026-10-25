"""
Tài khoản khách hàng: mật khẩu, phiên đăng nhập, xác minh email và số điện thoại, đặt lại mật khẩu.

Mật khẩu băm bằng Argon2id (backend/passwords.py). Token phiên, token trong link email và mã OTP chỉ lưu
mã băm SHA-256: lấy được bản sao database cũng không dùng được để đăng nhập hay xác minh.
"""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from psycopg import errors as pg_errors

from backend import passwords
from src.db import connect

SESSION_DAYS = 30
VERIFY_EMAIL_MINUTES = 24 * 60
RESET_PASSWORD_MINUTES = 30
OTP_MINUTES = 10

# Thông tin tài khoản trả cho giao diện và dùng trong backend; không có mã băm mật khẩu
_PUBLIC = "c.id, c.email, c.full_name, c.phone, c.email_verified_at, c.phone_verified_at, c.consent_version"

_MOBILE = re.compile(r"0[35789]\d{8}")  # di động Việt Nam, dạng 0xxxxxxxxx


class EmailTaken(Exception):
    pass


class PhoneTaken(Exception):
    """Số điện thoại đã được một tài khoản khác xác minh."""


def normalize_phone(raw: str) -> str | None:
    """Đưa số di động về dạng 0xxxxxxxxx (bỏ dấu cách, chấm, gạch, đầu +84 hay 84); None nếu không hợp lệ."""
    digits = re.sub(r"[\s.\-()]", "", raw or "")
    if digits.startswith("+84"):
        digits = "0" + digits[3:]
    elif digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits if _MOBILE.fullmatch(digits) else None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_customer(email: str, full_name: str, phone: str, password: str, consent_version: str) -> dict:
    """Số điện thoại lưu ở trạng thái chưa xác minh; bot chưa tra đơn cho đến khi khách nhập đúng mã OTP."""
    try:
        with connect() as conn:
            return conn.execute(
                "INSERT INTO customers AS c (email, full_name, phone, password_hash, consent_version, consent_at) "
                f"VALUES (%s, %s, %s, %s, %s, now()) RETURNING {_PUBLIC}",
                (email, full_name, phone, passwords.hash_password(password), consent_version),
            ).fetchone()
    except pg_errors.UniqueViolation:
        raise EmailTaken from None


def authenticate(email: str, password: str) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            f"SELECT {_PUBLIC}, c.password_hash FROM customers c WHERE c.email = %s", (email,)
        ).fetchone()
        if row is None:
            passwords.verify_password(passwords.DUMMY_HASH, password)
            return None
        stored = row.pop("password_hash")
        if not passwords.verify_password(stored, password):
            return None
        new_hash = passwords.hash_password(password) if passwords.needs_rehash(stored) else stored
        conn.execute(
            "UPDATE customers SET last_login_at = now(), password_hash = %s WHERE id = %s", (new_hash, row["id"])
        )
        return row


def check_password(customer_id: int, password: str) -> bool:
    with connect() as conn:
        row = conn.execute("SELECT password_hash FROM customers WHERE id = %s", (customer_id,)).fetchone()
    return row is not None and passwords.verify_password(row["password_hash"], password)


def get_customer(customer_id: int) -> dict | None:
    with connect() as conn:
        return conn.execute(f"SELECT {_PUBLIC} FROM customers c WHERE c.id = %s", (customer_id,)).fetchone()


def find_by_email(email: str) -> dict | None:
    with connect() as conn:
        return conn.execute(f"SELECT {_PUBLIC} FROM customers c WHERE c.email = %s", (email,)).fetchone()


# ---------- Phiên đăng nhập ----------

def create_session(customer_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    with connect() as conn:
        # Dọn các phiên đã hết hạn của khách này mỗi lần đăng nhập, để bảng không phình mãi
        conn.execute(
            "DELETE FROM customer_sessions WHERE customer_id = %s AND expires_at <= now()",
            (customer_id,),
        )
        conn.execute(
            "INSERT INTO customer_sessions (token_hash, customer_id, expires_at) VALUES (%s, %s, %s)",
            (_hash(token), customer_id, expires),
        )
    return token


def customer_from_token(token: str) -> dict | None:
    with connect() as conn:
        return conn.execute(
            f"SELECT {_PUBLIC} FROM customer_sessions s JOIN customers c ON c.id = s.customer_id "
            "WHERE s.token_hash = %s AND s.expires_at > now()",
            (_hash(token),),
        ).fetchone()


def delete_session(token: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM customer_sessions WHERE token_hash = %s", (_hash(token),))


# ---------- Token dùng một lần: link xác minh email, link đặt lại mật khẩu, mã OTP ----------

def _issue(conn, customer_id: int, purpose: str, secret: str, minutes: int, payload: str | None = None) -> None:
    # Mỗi lần gửi mới thì link hoặc mã cũ cùng mục đích hết hiệu lực
    conn.execute(
        "DELETE FROM account_tokens WHERE customer_id = %s AND purpose = %s", (customer_id, purpose)
    )
    conn.execute(
        "INSERT INTO account_tokens (token_hash, customer_id, purpose, payload, expires_at) "
        "VALUES (%s, %s, %s, %s, now() + make_interval(mins => %s))",
        (_hash(secret), customer_id, purpose, payload, minutes),
    )


def _consume(conn, secret: str, purpose: str) -> dict | None:
    """Đánh dấu đã dùng và trả về dòng token; None nếu sai, đã dùng hoặc hết hạn. Hai yêu cầu cùng lúc chỉ một cái thắng."""
    return conn.execute(
        "UPDATE account_tokens SET used_at = now() "
        "WHERE token_hash = %s AND purpose = %s AND used_at IS NULL AND expires_at > now() "
        "RETURNING customer_id, payload",
        (_hash(secret), purpose),
    ).fetchone()


def issue_email_token(customer_id: int, purpose: str) -> str:
    """purpose: verify_email hoặc reset_password. Trả về token để đặt vào link."""
    token = secrets.token_urlsafe(32)
    minutes = VERIFY_EMAIL_MINUTES if purpose == "verify_email" else RESET_PASSWORD_MINUTES
    with connect() as conn:
        _issue(conn, customer_id, purpose, token, minutes)
    return token


def verify_email(token: str) -> int | None:
    with connect() as conn:
        row = _consume(conn, token, "verify_email")
        if row is None:
            return None
        conn.execute(
            "UPDATE customers SET email_verified_at = COALESCE(email_verified_at, now()) WHERE id = %s",
            (row["customer_id"],),
        )
        return row["customer_id"]


def reset_password(token: str, new_password: str) -> int | None:
    """
    Đặt mật khẩu mới và đăng xuất mọi thiết bị (kẻ đã lấy được phiên cũ cũng bị đẩy ra).
    Mở được link trong email nghĩa là khách sở hữu email, nên email được coi là đã xác minh.
    """
    with connect() as conn:
        row = _consume(conn, token, "reset_password")
        if row is None:
            return None
        cid = row["customer_id"]
        conn.execute(
            "UPDATE customers SET password_hash = %s, email_verified_at = COALESCE(email_verified_at, now()) "
            "WHERE id = %s",
            (passwords.hash_password(new_password), cid),
        )
        conn.execute("DELETE FROM customer_sessions WHERE customer_id = %s", (cid,))
        conn.execute(
            "DELETE FROM account_tokens WHERE customer_id = %s AND purpose = 'reset_password'", (cid,)
        )
        return cid


def _otp_secret(customer_id: int, code: str) -> str:
    # Gắn mã với tài khoản: hai khách cùng nhận một mã 6 số không đụng nhau
    return f"otp:{customer_id}:{code}"


def issue_phone_otp(customer_id: int, phone: str) -> str:
    """Mã 6 số gửi tới số mới. Số chỉ được ghi vào tài khoản khi khách nhập đúng mã."""
    code = f"{secrets.randbelow(10**6):06d}"
    with connect() as conn:
        _issue(conn, customer_id, "verify_phone", _otp_secret(customer_id, code), OTP_MINUTES, payload=phone)
    return code


def verify_phone(customer_id: int, code: str) -> str | None:
    """Trả về số đã xác minh, hoặc None nếu mã sai hay hết hạn. Ném PhoneTaken nếu tài khoản khác đã xác minh số này."""
    try:
        with connect() as conn:
            row = _consume(conn, _otp_secret(customer_id, code), "verify_phone")
            if row is None:
                return None
            conn.execute(
                "UPDATE customers SET phone = %s, phone_verified_at = now() WHERE id = %s",
                (row["payload"], customer_id),
            )
            return row["payload"]
    except pg_errors.UniqueViolation:
        raise PhoneTaken from None


def phone_in_use(phone: str, exclude_id: int | None = None) -> bool:
    """Số đã thuộc một tài khoản khác (đã xác minh hay chưa)."""
    with connect() as conn:
        return conn.execute(
            "SELECT 1 FROM customers WHERE phone = %s AND id IS DISTINCT FROM %s LIMIT 1", (phone, exclude_id)
        ).fetchone() is not None


def set_phone(customer_id: int, phone: str) -> None:
    """Đổi số ngay, ở trạng thái chưa xác minh (dùng khi không bắt buộc xác minh để tra đơn)."""
    with connect() as conn:
        conn.execute(
            "UPDATE customers SET phone = %s, phone_verified_at = NULL WHERE id = %s", (phone, customer_id)
        )


def record_consent(customer_id: int, version: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE customers SET consent_version = %s, consent_at = now() WHERE id = %s", (version, customer_id)
        )
