"""
Mã hóa bản gốc tin nhắn có dữ liệu cá nhân (AES-256-GCM).

Khóa lấy từ DATA_ENCRYPTION_KEY (32 byte, base64), không nằm trong database: lấy được bản sao
database mà không có khóa thì không đọc được bản gốc. Tạo khóa: `make key`.

Định dạng: 1 byte phiên bản + 12 byte nonce + bản mã (kèm tag xác thực 16 byte).
aad gắn bản mã với nơi lưu (ví dụ "ticket:12"): chép bản mã sang cuộc trò chuyện khác thì không giải mã được.
"""

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.config import settings

_VERSION = b"\x01"
_NONCE_BYTES = 12


class DecryptError(Exception):
    """Sai khóa, dữ liệu bị sửa, hoặc bản mã không thuộc nơi đang đọc."""


def _key() -> bytes | None:
    if not settings.DATA_ENCRYPTION_KEY:
        return None
    try:
        key = base64.b64decode(settings.DATA_ENCRYPTION_KEY, validate=True)
    except binascii.Error:
        raise ValueError("DATA_ENCRYPTION_KEY không phải base64") from None
    if len(key) != 32:
        raise ValueError("DATA_ENCRYPTION_KEY phải là 32 byte (base64 của 32 byte ngẫu nhiên)")
    return key


def enabled() -> bool:
    return _key() is not None


def new_key() -> str:
    return base64.b64encode(os.urandom(32)).decode()


def encrypt(text: str, aad: str) -> bytes:
    key = _key()
    if key is None:
        raise ValueError("chưa cấu hình DATA_ENCRYPTION_KEY")
    nonce = os.urandom(_NONCE_BYTES)
    return _VERSION + nonce + AESGCM(key).encrypt(nonce, text.encode("utf-8"), aad.encode())


def decrypt(blob: bytes, aad: str) -> str:
    key = _key()
    if key is None:
        raise DecryptError("chưa cấu hình DATA_ENCRYPTION_KEY")
    blob = bytes(blob)
    if blob[:1] != _VERSION:
        raise DecryptError("phiên bản bản mã không hỗ trợ")
    nonce, data = blob[1:1 + _NONCE_BYTES], blob[1 + _NONCE_BYTES:]
    try:
        return AESGCM(key).decrypt(nonce, data, aad.encode()).decode("utf-8")
    except InvalidTag:
        raise DecryptError("không giải mã được: sai khóa hoặc dữ liệu đã bị sửa") from None


if __name__ == "__main__":
    print(new_key())
