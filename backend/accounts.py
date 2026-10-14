"""
Tài khoản khách hàng: băm mật khẩu, tạo phiên đăng nhập, và truy vấn trong Postgres.

Chỉ dùng thư viện chuẩn: hashlib.scrypt cho mật khẩu, secrets cho token.
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from psycopg import errors as pg_errors

from src.db import connect

SESSION_DAYS = 30
SCRYPT_PARAMS = {"n": 2**14, "r": 8, "p": 1, "dklen": 64}


class EmailTaken(Exception):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, **SCRYPT_PARAMS)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    digest = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), **SCRYPT_PARAMS)
    return hmac.compare_digest(digest.hex(), digest_hex)


# Băm một chuỗi cố định khi email không tồn tại, để thời gian phản hồi không lộ email có sẵn hay không
_DUMMY_HASH = hash_password("khong-co-tai-khoan")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_customer(email: str, full_name: str, phone: str | None, password: str) -> int:
    try:
        with connect() as conn:
            row = conn.execute(
                "INSERT INTO customers (email, full_name, phone, password_hash) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (email, full_name, phone or None, hash_password(password)),
            ).fetchone()
            return row["id"]
    except pg_errors.UniqueViolation:
        raise EmailTaken from None


def authenticate(email: str, password: str) -> dict | None:
    with connect() as conn:
        customer = conn.execute(
            "SELECT id, email, full_name, phone, password_hash FROM customers WHERE email = %s",
            (email,),
        ).fetchone()
        if customer is None:
            verify_password(password, _DUMMY_HASH)
            return None
        if not verify_password(password, customer["password_hash"]):
            return None
        conn.execute("UPDATE customers SET last_login_at = now() WHERE id = %s", (customer["id"],))
        customer.pop("password_hash")
        return customer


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
            (_token_hash(token), customer_id, expires),
        )
    return token


def customer_from_token(token: str) -> dict | None:
    with connect() as conn:
        return conn.execute(
            "SELECT c.id, c.email, c.full_name, c.phone "
            "FROM customer_sessions s JOIN customers c ON c.id = s.customer_id "
            "WHERE s.token_hash = %s AND s.expires_at > now()",
            (_token_hash(token),),
        ).fetchone()


def delete_session(token: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM customer_sessions WHERE token_hash = %s", (_token_hash(token),))
