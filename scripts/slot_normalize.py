"""Chuẩn hoá và trích xuất slot từ tin nhắn của khách.

Xử lý các cách viết mà regex chuẩn bỏ sót:
  - mã đơn có khoảng trắng: "DH 12345678", "dh-12345678"
  - số điện thoại có dấu cách, dấu chấm, dấu gạch: "0912 345 678", "0912.345.678", "+84 912 345 678"
  - tên tỉnh/thành không dấu hoặc viết hoa/thường: "ha noi", "DA NANG"

Chạy kiểm tra: python scripts/slot_normalize.py
"""
import re
import unicodedata

# Mã đơn: DH + 8 chữ số, cho phép khoảng trắng hoặc gạch ngang giữa các phần
ORDER_CANDIDATE = re.compile(r"\bDH[\s\-]?(?:\d[\s]?){8}(?!\d)", re.IGNORECASE)
ORDER_CODE = re.compile(r"^DH\d{8}$")

# Số điện thoại Việt Nam: 0 hoặc +84, theo sau là 9 chữ số, có thể cách bởi khoảng trắng, dấu chấm, dấu gạch
PHONE_CANDIDATE = re.compile(r"(?<![\d+])(?:\+84|0)(?:[\s.\-]?\d){9}(?!\d)")
PHONE_NUMBER = re.compile(r"^(?:\+84|0)(?:3|5|7|8|9)\d{8}$")


def strip_accents(s: str) -> str:
    """Bỏ dấu tiếng Việt để so khớp: 'Đà Nẵng' -> 'da nang'."""
    s = s.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").lower()


def extract_order_code(text: str) -> str | None:
    """Trả về mã đơn dạng DH12345678, hoặc None nếu không có."""
    for m in ORDER_CANDIDATE.finditer(text):
        code = re.sub(r"[\s\-]", "", m.group(0)).upper()
        if ORDER_CODE.match(code):
            return code
    return None


def extract_phone(text: str) -> str | None:
    """Trả về số điện thoại đã bỏ dấu cách, dạng 0xxxxxxxxx hoặc +84xxxxxxxxx, hoặc None."""
    for m in PHONE_CANDIDATE.finditer(text):
        number = re.sub(r"[\s.\-]", "", m.group(0))
        if PHONE_NUMBER.match(number):
            return number
    return None


def extract_province(text: str, names: list[str]) -> str | None:
    """Tìm tên tỉnh/thành trong danh sách, không phân biệt dấu và hoa thường.

    Trả về tên gốc trong danh sách. Nếu có nhiều tên khớp, lấy tên dài nhất
    (tránh 'Hà Nội' bị hiểu thành 'Hà' khi có 'Hà Nội' và 'Hà Tĩnh').
    """
    haystack = " " + re.sub(r"\s+", " ", strip_accents(text)) + " "
    best = None
    for name in names:
        needle = " " + strip_accents(name) + " "
        if needle in haystack and (best is None or len(name) > len(best)):
            best = name
    return best


def _selftest() -> None:
    order_cases = {
        "đơn DH12345678 đâu rồi": "DH12345678",
        "mã DH 12345678 của mình": "DH12345678",
        "dh-12345678": "DH12345678",
        "đơn 12345678 không có tiền tố": None,
        "DH1234567 thiếu số": None,
    }
    for text, expected in order_cases.items():
        assert extract_order_code(text) == expected, (text, extract_order_code(text))

    phone_cases = {
        "số mình 0912345678": "0912345678",
        "số mình 0912 345 678": "0912345678",
        "gọi 0912.345.678 giúp": "0912345678",
        "+84 912 345 678": "+84912345678",
        "0112345678 không phải đầu số VN": None,  # đầu số 01 không hợp lệ
        "mã DH12345678": None,
    }
    for text, expected in phone_cases.items():
        assert extract_phone(text) == expected, (text, extract_phone(text))

    names = ["Hà Nội", "Hà Tĩnh", "Đà Nẵng", "TP.HCM"]
    province_cases = {
        "giao về ha noi được không": "Hà Nội",
        "shop ở DA NANG": "Đà Nẵng",
        "ha tinh co ship không": "Hà Tĩnh",
        "giao về Huế": None,
    }
    for text, expected in province_cases.items():
        assert extract_province(text, names) == expected, (text, extract_province(text, names))

    print("slot_normalize: tất cả kiểm tra đều đạt")


if __name__ == "__main__":
    _selftest()
