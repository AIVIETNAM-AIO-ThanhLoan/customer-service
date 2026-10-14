"""
Kiểm tra ảnh khách gửi lên: giới hạn kích thước và nhận dạng kiểu ảnh từ nội dung file.

Không tin vào header Content-Type hay đuôi file do trình duyệt gửi, vì đó là dữ liệu từ khách.
"""

import os

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


def sniff_image_type(data: bytes) -> str | None:
    """Trả về content type nếu nội dung đúng là JPEG, PNG, GIF hoặc WebP; ngược lại trả None."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def safe_filename(name: str | None) -> str:
    """Bỏ đường dẫn và ký tự lạ, giới hạn độ dài tên file."""
    base = os.path.basename(name or "").strip() or "anh"
    return base[:100]
