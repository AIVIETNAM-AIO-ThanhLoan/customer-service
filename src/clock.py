from datetime import datetime
from zoneinfo import ZoneInfo

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def now_vn_text() -> str:
    now = datetime.now(VN_TZ)
    return (
        f"Bây giờ là {now:%H:%M} ngày {now:%d/%m/%Y} (giờ Việt Nam). "
        "Bạn cần hỗ trợ gì về sản phẩm hoặc đơn hàng của shop không ạ?"
    )
