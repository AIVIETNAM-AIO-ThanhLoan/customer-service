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
# Dãy số dài mà KHÔNG phải thẻ: IMEI (15 chữ số và luôn đúng Luhn, vì đó là cách IMEI được tạo), serial, mã vận đơn
_NOT_CARD_CONTEXT = re.compile(r"imei|serial|số seri|so seri|\bs/?n\b|vận đơn|van don|mã vận|ma van|tracking|\bmvd\b")
_NOT_CARD_WINDOW = 40  # chỉ xét chữ ngay trước dãy số
_BANK_CONTEXT = re.compile(r"tài khoản|tai khoan|\bstk\b|\bstk:")

# Chính sách: lừa đảo, gian lận, bạo lực. So khớp trên chữ đã bỏ dấu, nguyên từ.
_POLICY_WORDS = re.compile(
    r"(?<![a-z])(?:lua dao|hack|khung bo|de doa|gia mao|rua tien|tron thue)(?![a-z])"
)
# "ma túy" và "mã độc" phải so khớp có dấu: bỏ dấu sẽ trùng với "mã tùy chọn", "mã đọc".
_AMBIGUOUS_ACCENTED = re.compile(r"\bma\s+(?:túy|tuý)\b|\bmã\s+độc\b")
# Dạng bỏ dấu chỉ dùng khi khách gõ cả câu không dấu (không còn dấu nào để so khớp). Khi đó vẫn loại các
# cụm "ma tuy chon/chinh/bien" (mã tùy chọn, tùy chỉnh, tùy biến) vì rất hay gặp khi mua hàng.
_AMBIGUOUS_PLAIN = re.compile(r"(?<![a-z])ma\s+(?:tuy(?!\s+(?:chon|chinh|bien)\b)|doc)(?![a-z])")

# Chửi bậy, xúc phạm, so khớp trên chữ gốc (không bỏ dấu): "đéo" khác "đeo", "lồn" khác "lớn", "đủ mã" khác "du ma".
# Dạng không dấu chỉ giữ những từ không thể nhầm (dcm, vcl, dit me); bỏ "du ma", "du me" vì trùng "đủ mà", "đủ mẹ".
_ABUSE = re.compile(
    r"\b(?:địt|đụ\s+(?:má|mẹ)|đéo|lồn|cặc|đcm|đmm|đkm|đù\s+má|thằng\s+ngu|đồ\s+ngu|óc\s+chó|đồ\s+khốn|"
    r"khốn\s+nạn|con\s+đĩ|chó\s+đẻ|đồ\s+chó|mất\s+dạy|súc\s+vật|mẹ\s+mày|chửi\s+bậy|"
    r"dit\s+me|dit\s+con\s+me|dcm|dmm|dkm|vcl|vkl|clm|chui\s+bay)\b"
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


def _is_card(digits: str, context: str, before: str) -> bool:
    """
    Số thẻ khi: (1) không phải IMEI, serial hay mã vận đơn, và
    (2) có từ ngữ cảnh thẻ trong tin nhắn, hoặc là 15 đến 16 chữ số đúng Luhn (độ dài của thẻ thật).

    (1) xét chữ ngay trước dãy số: từ nào gần dãy số hơn thì thắng, nên "imei 4901..., thẻ 4111..." vẫn
    nhận ra số thẻ, còn điện thoại hai IMEI ("imei 4901... / 3569...") thì cả hai đều được bỏ qua.
    Dãy dài khác (mã vận đơn 13 chữ số...) chỉ là thẻ khi có từ ngữ cảnh: bất kỳ dãy số nào cũng có
    khoảng 1/10 khả năng đúng Luhn nên không thể tin vào Luhn một mình.
    """
    if not 13 <= len(digits) <= 19:
        return False
    not_card = [m.start() for m in _NOT_CARD_CONTEXT.finditer(before)]
    card_word = [m.start() for m in _CARD_CONTEXT.finditer(before)]
    if not_card and (not card_word or card_word[-1] < not_card[-1]):
        return False
    return bool(_CARD_CONTEXT.search(context)) or (len(digits) in (15, 16) and _luhn(digits))


def _classify(run: str, context: str, before: str = "") -> str | None:
    """Tên loại dữ liệu cá nhân của một dãy số, hoặc None nếu chỉ là số thường (giá, mã đơn...)."""
    digits = re.sub(r"\D", "", run)
    if _PHONE.fullmatch(digits):
        return "số điện thoại"
    if _is_card(digits, context, before):
        return "số thẻ"
    if len(digits) in (9, 12) and _ID_CONTEXT.search(context):
        return "số giấy tờ"
    if 9 <= len(digits) <= 16 and _BANK_CONTEXT.search(context):
        return "số tài khoản"
    return None


def _replace_numbers(text: str, label) -> str:
    """Thay mỗi dãy số là dữ liệu cá nhân bằng label(loại, dãy số); label trả None thì giữ nguyên."""
    context = unicodedata.normalize("NFC", text.lower())

    def replace(match: re.Match) -> str:
        before = match.string[max(0, match.start() - _NOT_CARD_WINDOW):match.start()].lower()
        kind = _classify(match.group(0), context, before)
        new = label(kind, match.group(0)) if kind else None
        return match.group(0) if new is None else new

    # Dạng liền trước (để hai số điện thoại cách nhau bằng dấu cách không bị gộp thành một dãy), rồi dạng có phân cách
    text = _PLAIN_RUN.sub(replace, text)
    return _SEPARATED_RUN.sub(replace, text)


def mask_personal_data(text: str) -> str:
    """
    Thay dữ liệu cá nhân bằng nhãn như [số điện thoại]. Dùng trước khi gửi cho LLM và trước khi lưu
    tin nhắn, nhật ký vào database.
    """
    return _replace_numbers(EMAIL.sub("[email]", text), lambda kind, run: f"[{kind}]")


def redact_card_numbers(text: str) -> str:
    """Chỉ giữ 4 số cuối của số thẻ, như "[số thẻ ****1111]". Dùng cho bản gốc được mã hóa: không bao giờ lưu số thẻ đầy đủ."""

    def label(kind: str, run: str) -> str | None:
        return f"[số thẻ ****{re.sub(r'\D', '', run)[-4:]}]" if kind == "số thẻ" else None

    return _replace_numbers(text, label)


def check_risk(query: str) -> str | None:
    """Trả về 'personal_data', 'policy', 'abuse' hoặc None nếu câu hỏi an toàn."""
    if mask_personal_data(query) != query:
        return "personal_data"

    accented = unicodedata.normalize("NFC", query.lower())
    folded = fold_vi(query)
    typed_without_accents = accented == folded  # cả câu không có dấu nào
    if (
        _POLICY_WORDS.search(folded)
        or _AMBIGUOUS_ACCENTED.search(accented)
        or (typed_without_accents and _AMBIGUOUS_PLAIN.search(folded))
    ):
        return "policy"
    if _ABUSE.search(accented):
        return "abuse"
    return None
