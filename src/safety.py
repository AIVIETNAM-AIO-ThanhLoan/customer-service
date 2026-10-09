import re

from src.retrievers import fold_vi

# Dữ liệu cá nhân: SĐT, email (cùng mẫu với kb/intents.json), CCCD/CMND, số thẻ/tài khoản
_PERSONAL_PATTERNS = [
    re.compile(r"(?<!\d)(?:\+84|0)(?:3|5|7|8|9)\d{8}(?!\d)"),
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    re.compile(r"(?<!\d)\d{9}(?:\d{3})?(?!\d)"),
    re.compile(r"(?<!\d)\d{13,19}(?!\d)"),
]

# Chính sách: nội dung lừa đảo, gian lận, bạo lực, xúc phạm (so khớp đã bỏ dấu)
_POLICY_KEYWORDS = [
    "lua dao", "hack", "ma doc", "ma tuy", "khung bo", "de doa",
    "chui bau", "gia mao", "rua tien", "tron thue",
]


def check_risk(query: str) -> str | None:
    """Trả về 'personal_data', 'policy' hoặc None nếu câu hỏi an toàn."""
    if any(p.search(query) for p in _PERSONAL_PATTERNS):
        return "personal_data"

    folded = fold_vi(query)
    if any(kw in folded for kw in _POLICY_KEYWORDS):
        return "policy"

    return None
