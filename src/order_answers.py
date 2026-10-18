"""
Câu trả lời cho khách về một đơn hàng, ghép từ dữ liệu của hệ thống đơn hàng theo mẫu cố định.

Không dùng LLM viết lời: mọi con số và ngày trong câu trả lời đều lấy nguyên từ dữ liệu đơn, nên bot không bịa.
Chỉ nói những gì dữ liệu cho biết. Không đưa số điện thoại, tổng tiền hay địa chỉ chi tiết vào câu trả lời, vì
hiện tra đơn chỉ bằng mã (chưa xác minh người hỏi có phải chủ đơn không).
"""

from datetime import date, datetime

from src.clock import VN_TZ

HUMAN_HINT = 'gõ "gặp nhân viên" để mình chuyển nhân viên hỗ trợ'


def _date(value) -> str | None:
    if not value:
        return None
    return date.fromisoformat(str(value)[:10]).strftime("%d/%m/%Y")


def _money(amount) -> str:
    return f"{int(amount):,}".replace(",", ".") + "đ"


def _products(order: dict) -> str:
    items = order.get("san_pham") or []
    return ", ".join(items) if items else "sản phẩm trong đơn"


def _refund(order: dict) -> str:
    refund = order.get("hoan_tien")
    if not refund or refund.get("so_tien") is None:
        return ""
    state = {"dang_xu_ly": "đang được xử lý", "da_hoan": "đã được hoàn"}.get(refund.get("trang_thai"), "đã ghi nhận")
    return f" Khoản hoàn tiền {_money(refund['so_tien'])} {state}."


def describe_order(order: dict, today: date | None = None) -> str:
    """Câu trả lời về trạng thái đơn. `today` để test; mặc định là ngày hiện tại theo giờ Việt Nam."""
    today = today or datetime.now(VN_TZ).date()
    code = order["ma_don_hang"]
    status = order.get("trang_thai")
    products = _products(order)
    tracking = f" Mã vận đơn: {order['ma_van_don']}." if order.get("ma_van_don") else ""

    if status == "cho_xac_nhan":
        text = f"Đơn {code} ({products}) đang chờ shop xác nhận. Ngày đặt: {_date(order.get('ngay_dat')) or 'chưa rõ'}."
        if order.get("co_the_huy"):
            text += f" Đơn này vẫn có thể hủy hoặc đổi thông tin, bạn muốn vậy thì {HUMAN_HINT}."
        return text

    if status == "dang_van_chuyen":
        expected = order.get("ngay_giao_du_kien")
        where = f" đến {order['tinh_nhan']}" if order.get("tinh_nhan") else ""
        text = f"Đơn {code} ({products}) đang trên đường giao{where}.{tracking}"
        if expected:
            text += f" Dự kiến giao ngày {_date(expected)}."
            if date.fromisoformat(str(expected)[:10]) < today:
                text += f" Đơn đang chậm so với dự kiến. Bạn cần mình kiểm tra thì {HUMAN_HINT}."
        return text

    if status == "da_giao":
        delivered = _date(order.get("ngay_giao_thuc_te"))
        text = f"Đơn {code} ({products}) đã giao{f' ngày {delivered}' if delivered else ''}.{tracking}"
        if order.get("khach_xac_nhan_da_nhan"):
            text += " Bạn đã xác nhận nhận hàng."
        else:
            text += f" Nếu bạn chưa nhận được hàng, {HUMAN_HINT} kiểm tra."
        return text + _refund(order)

    if status == "da_huy":
        return f"Đơn {code} ({products}) đã được hủy.{_refund(order)}"

    return f"Đơn {code} ({products}) có trạng thái: {status or 'chưa rõ'}. Bạn cần hỗ trợ thêm thì {HUMAN_HINT}."
