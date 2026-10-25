"""
Băm và kiểm tra mật khẩu.

- Băm bằng Argon2id (time_cost=2, memory 19 MiB, parallelism 1: mức tối thiểu OWASP khuyến nghị).
  Mật khẩu cũ băm bằng scrypt vẫn đăng nhập được và được băm lại bằng Argon2id ngay lần đăng nhập đó.
- Từ chối mật khẩu phổ biến, mật khẩu chứa email, và mật khẩu đã lộ trong các vụ rò rỉ
  (Have I Been Pwned, cách k-anonymity: chỉ gửi 5 ký tự đầu của mã băm SHA-1, không gửi mật khẩu).
"""

import hashlib
import hmac
import logging

import requests
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from src.config import settings

log = logging.getLogger(__name__)

MIN_LENGTH = 10
HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
HIBP_RANGE_URL = "https://api.pwnedpasswords.com/range/"

# Mật khẩu hay gặp nhất (gồm các mật khẩu tiếng Việt phổ biến). Kiểm tra cả khi không gọi được HIBP.
COMMON = {
    "123456789", "1234567890", "12345678910", "123456789a", "1234567890a", "0123456789", "9876543210",
    "1111111111", "0000000000", "1234512345", "1122334455", "1qaz2wsx3edc", "qwertyuiop", "qwerty1234",
    "qwerty123456", "asdfghjkl1", "password", "password1", "password12", "password123", "passw0rd123",
    "iloveyou12", "iloveyou123", "abc1234567", "abcd123456", "abcdef1234", "a123456789", "aa12345678",
    "matkhau123", "matkhau1234", "matkhau12345", "matkhaucuatoi", "anhyeuem123", "emyeuanh123",
    "anhyeuem1234", "yeuem123456", "vietnam123", "vietnam1234", "hanoi12345", "saigon12345",
    "admin12345", "administrator", "welcome123", "letmein123", "dragon1234", "football12",
    "baseball12", "sunshine12", "princess12", "monkey1234", "shadow1234", "master1234", "superman12",
    "trustno1234", "zaq12wsxcde", "khongcomatkhau", "matkhaumoi1", "doimatkhau1", "taikhoan123",
}


def hash_password(password: str) -> str:
    return HASHER.hash(password)


def _verify_scrypt(stored: str, password: str) -> bool:
    _, salt_hex, digest_hex = stored.split("$")
    digest = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=64)
    return hmac.compare_digest(digest.hex(), digest_hex)


def verify_password(stored: str, password: str) -> bool:
    if stored.startswith("scrypt$"):
        return _verify_scrypt(stored, password)
    try:
        return HASHER.verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(stored: str) -> bool:
    return stored.startswith("scrypt$") or HASHER.check_needs_rehash(stored)


# Dùng khi email không tồn tại, để thời gian trả lời giống như khi sai mật khẩu
DUMMY_HASH = hash_password("dummy-password-không-dùng")


def breached_count(password: str) -> int | None:
    """Số lần mật khẩu xuất hiện trong các vụ rò rỉ; None nếu không kiểm tra được (bỏ qua, không chặn đăng ký)."""
    sha1 = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    prefix, suffix = sha1[:5], sha1[5:]
    try:
        res = requests.get(HIBP_RANGE_URL + prefix, headers={"Add-Padding": "true"}, timeout=3)
        res.raise_for_status()
    except requests.RequestException as err:
        log.warning("Không kiểm tra được mật khẩu rò rỉ: %s", err)
        return None
    for line in res.text.splitlines():
        candidate, _, count = line.partition(":")
        if candidate.strip() == suffix:
            return int(count.strip() or 0)  # dòng đệm (Add-Padding) có số lần 0
    return 0


def password_problem(password: str, email: str = "") -> str | None:
    """Lý do mật khẩu không dùng được (để hiện cho khách), hoặc None nếu dùng được."""
    lowered = password.lower()
    if len(password) < MIN_LENGTH:
        return f"Mật khẩu cần ít nhất {MIN_LENGTH} ký tự"
    if lowered in COMMON or len(set(lowered)) <= 2:
        return "Mật khẩu này quá phổ biến, dễ bị đoán. Hãy chọn mật khẩu khác"
    local = email.split("@")[0].lower()
    # Tên được phép (nhiều người quen đặt mật khẩu theo tên); chỉ chặn phần trước @ của email
    if len(local) >= 4 and local in lowered:
        return "Mật khẩu không được chứa email của bạn"
    if settings.PASSWORD_BREACH_CHECK and (breached_count(password) or 0) > 0:
        return "Mật khẩu này đã bị lộ trong các vụ rò rỉ dữ liệu trên mạng. Hãy chọn mật khẩu khác"
    return None
