"""
Bộ lọc an toàn cho tin nhắn của khách.

- check_risk(): trả về loại rủi ro để chuyển nhân viên mà không gọi LLM.
- mask_personal_data(): che dữ liệu cá nhân trước khi đưa văn bản vào prompt của LLM.

Nguyên tắc: báo nhầm làm khách bị chuyển nhân viên vô lý, bỏ sót làm lộ dữ liệu, nên dãy số chỉ bị coi là
dữ liệu cá nhân khi có dấu hiệu rõ ràng (đúng dạng số điện thoại, đúng thuật toán Luhn của số thẻ, hoặc
đi kèm từ như "cccd", "stk"). Giá tiền, mã đơn hàng và số lượng không bị chặn.
"""

import re
import unicodedata

from src.retrievers import fold_vi

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

# Dãy từ 8 chữ số trở lên. Dạng liền: "0901234567". Dạng có phân cách đơn (cách, chấm, gạch): "090 123 4567".
# Không nằm trong từ (nên "DH12345678" là mã đơn, không phải số điện thoại).
_PLAIN_RUN = re.compile(r"(?<![\w])\+?\d{8,}(?![\w])")
_SEPARATED_RUN = re.compile(r"(?<![\w])\+?\d(?:[ .\-]?\d){7,}(?![\w])")

_PHONE = re.compile(r"(?:84|0)[35789]\d{8}")  # đầu số di động Việt Nam, đã bỏ dấu cộng

# Từ ngữ cảnh: dãy số bình thường chỉ bị coi là giấy tờ, thẻ hoặc tài khoản khi đi kèm các từ này
_ID_CONTEXT = re.compile(r"cccd|cmnd|\bcmt\b|căn cước|can cuoc|chứng minh|chung minh|định danh|dinh danh|hộ chiếu|ho chieu|passport")
_CARD_CONTEXT = re.compile(r"thẻ|\bso the\b|visa|master ?card|\batm\b")
_BANK_CONTEXT = re.compile(r"tài khoản|tai khoan|\bstk\b|\bstk:")

# Chính sách: lừa đảo, gian lận, bạo lực. So khớp trên chữ đã bỏ dấu, nguyên từ.
_POLICY_WORDS = re.compile(
    r"(?<![a-z])(?:lua dao|hack|ma doc|khung bo|de doa|gia mao|rua tien|tron thue)(?![a-z])"
)
# "ma túy" phải so khớp có dấu: bỏ dấu sẽ trùng với "mã tùy chọn"
_DRUGS = re.compile(r"\bma\s+(?:túy|tuý)\b")

# Chửi bậy, xúc phạm, so khớp trên chữ gốc (không bỏ dấu): "đéo" khác "đeo", "lồn" khác "lớn", "đủ mã" khác "du ma".
# Chỉ thêm dạng không dấu khi khách thật sự hay gõ như vậy và không nhầm được với từ thường.
_ABUSE = re.compile(
    r"\b(?:địt|đụ\s+(?:má|mẹ)|đéo|lồn|cặc|đcm|đmm|đkm|đù\s+má|thằng\s+ngu|đồ\s+ngu|óc\s+chó|đồ\s+khốn|"
    r"khốn\s+nạn|con\s+đĩ|chó\s+đẻ|đồ\s+chó|mất\s+dạy|súc\s+vật|mẹ\s+mày|chửi\s+bậy|"
    r"dit\s+me|dit\s+con\s+me|du\s+ma|du\s+me|dcm|dmm|dkm|vcl|vkl|clm|chui\s+bay)\b"
)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _classify(run: str, context: str) -> str | None:
    """Tên loại dữ liệu cá nhân của một dãy số, hoặc None nếu chỉ là số thường (giá, mã đơn...)."""
    digits = re.sub(r"\D", "", run)
    if _PHONE.fullmatch(digits):
        return "số điện thoại"
    if 13 <= len(digits) <= 19 and (_luhn(digits) or _CARD_CONTEXT.search(context)):
        return "số thẻ"
    if len(digits) in (9, 12) and _ID_CONTEXT.search(context):
        return "số giấy tờ"
    if 9 <= len(digits) <= 16 and _BANK_CONTEXT.search(context):
        return "số tài khoản"
    return None


def mask_personal_data(text: str) -> str:
    """Thay dữ liệu cá nhân bằng nhãn như [số điện thoại], để không gửi chúng cho LLM."""
    context = unicodedata.normalize("NFC", text.lower())

    def replace(match: re.Match) -> str:
        kind = _classify(match.group(0), context)
        return f"[{kind}]" if kind else match.group(0)

    text = EMAIL.sub("[email]", text)
    # Dạng liền trước (để hai số điện thoại cách nhau bằng dấu cách không bị gộp thành một dãy), rồi dạng có phân cách
    text = _PLAIN_RUN.sub(replace, text)
    return _SEPARATED_RUN.sub(replace, text)


def check_risk(query: str) -> str | None:
    """Trả về 'personal_data', 'policy', 'abuse' hoặc None nếu câu hỏi an toàn."""
    if mask_personal_data(query) != query:
        return "personal_data"

    accented = unicodedata.normalize("NFC", query.lower())
    folded = fold_vi(query)
    if _POLICY_WORDS.search(folded) or _DRUGS.search(accented):
        return "policy"
    if _ABUSE.search(accented):
        return "abuse"
    return None
