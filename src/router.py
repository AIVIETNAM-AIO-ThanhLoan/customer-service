import json

from src.config import settings
from src.llm import LLMClient

NONE = "NONE"
ERROR = "ERROR"
CLOCK = "clock"  # mục đặc biệt: hỏi giờ hoặc ngày hiện tại, trả lời bằng đồng hồ hệ thống

_CLOCK_DESCRIPTION = "Hỏi giờ hoặc ngày hiện tại, bằng bất kỳ cách diễn đạt nào"

ESCALATE = "escalate"  # mục đặc biệt: khách muốn nói chuyện với người thật
_ESCALATE_DESCRIPTION = (
    "Khách muốn gặp nhân viên, tư vấn viên hoặc người thật, "
    "hoặc yêu cầu được chuyển máy, gọi người (ví dụ: gặp nhân viên, nói chuyện với người)"
)


class FAQRouter:
    """Dùng LLM chọn mục FAQ khớp với câu hỏi, không dựa vào câu mẫu."""

    def __init__(self, llm_client: LLMClient | None = None):
        with open(settings.DATA_FAQ_PATH, "r", encoding="utf-8") as f:
            self.faq = json.load(f)["faq"]
        self.by_id = {item["id"]: item for item in self.faq}
        self.llm_client = llm_client or LLMClient()

    def _build_prompt(self, query: str) -> str:
        menu_lines = [f"{item['id']}: {item['cau_hoi']}" for item in self.faq]
        menu_lines.append(f"{CLOCK}: {_CLOCK_DESCRIPTION}")
        menu_lines.append(f"{ESCALATE}: {_ESCALATE_DESCRIPTION}")
        menu = "\n".join(menu_lines)
        return f"""Bạn chọn mục FAQ phù hợp nhất cho câu hỏi của khách hàng shop đồ điện tử.
Hiểu ý nghĩa câu hỏi, không cần khớp từng chữ. Ví dụ "lúc mấy giờ", "giờ bây giờ" và "time" đều là cùng một ý.

DANH SÁCH FAQ:
{menu}

Chỉ trả lời NONE khi câu hỏi rõ ràng không liên quan đến shop (ví dụ thời tiết, giá coin, kiến thức chung).
Nếu câu hỏi gần đúng với một mục, dù không khớp từng chữ (ví dụ chào tạm biệt, hỏi việc làm, hợp tác), hãy chọn mục đó.
Chỉ trả lời đúng một mã (ví dụ faq_012) hoặc NONE, không giải thích.

CÂU HỎI: {query}
MÃ:"""

    def route(self, query: str) -> str:
        """Trả về id của mục FAQ, NONE nếu ngoài phạm vi, hoặc ERROR nếu LLM lỗi."""
        reply = self.llm_client.generate(self._build_prompt(query)).strip()
        token = reply.split()[0].strip(".,:;!`'\"") if reply.split() else ""

        if token.upper() == NONE:
            return NONE
        if token.lower() in (CLOCK, ESCALATE) or token.lower() in self.by_id:
            return token.lower()
        return ERROR
