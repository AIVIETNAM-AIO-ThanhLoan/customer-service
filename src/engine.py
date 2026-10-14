import re
import time

from src.clock import now_vn_text
from src.logger import QueryLogger
from src.retrievers import InternalRetriever
from src.router import CLOCK, ERROR, ESCALATE, FAQ, OUT_OF_SCOPE, FAQRouter
from src.safety import check_risk

ESCALATE_MESSAGE = (
    "Yêu cầu của bạn cần nhân viên hỗ trợ. Mình đã chuyển cho nhân viên, "
    "bạn vui lòng chờ trong giây lát."
)

REFUSE_MESSAGE = (
    "Xin lỗi, mình chỉ hỗ trợ các câu hỏi về đơn hàng, giao hàng, đổi trả, "
    "thanh toán và sản phẩm của shop. Bạn có thể hỏi mình về những nội dung đó, "
    "hoặc gõ \"gặp nhân viên\" để được hỗ trợ thêm."
)

# Mã đơn dạng DH + 8 chữ số: mã nhận ra chắc chắn được thì không cần hỏi LLM, chuyển nhân viên tra giúp
ORDER_CODE = re.compile(r"(?<![A-Za-z0-9])DH\d{8}(?!\d)", re.IGNORECASE)

# Lý do ghi cho nhân viên khi chuyển vì kết quả của bộ lọc an toàn
RISK_REASONS = {
    "personal_data": "Tin nhắn có dữ liệu cá nhân (số điện thoại, email, CCCD hoặc số thẻ)",
    "policy": "Tin nhắn có nội dung vi phạm chính sách",
}
UNKNOWN_REASON = "Bot không xác định được câu hỏi của khách"

ESCALATE_SOURCE = "ESCALATE_TO_HUMAN"


class ChatbotEngine:

    def __init__(self):
        self.faq_router = FAQRouter()
        self.internal_retriever = InternalRetriever()  # dự phòng khi LLM router lỗi
        self.logger = QueryLogger()

    def process_query(self, query: str) -> dict:
        """
        Trả về {response, source, confidence, latency_ms, reason}.
        reason chỉ có khi source là ESCALATE_TO_HUMAN: lý do ghi lại cho nhân viên.
        """
        start = time.time()

        # 0. Dữ liệu cá nhân hoặc vi phạm chính sách: chuyển nhân viên, không gọi API
        risk = check_risk(query)
        if risk:
            return self._escalate(query, start, RISK_REASONS[risk])

        # 1. Mã đơn hàng: mã tự nhận ra, không cần LLM
        order = ORDER_CODE.search(query)
        if order:
            code = order.group(0).upper()
            return self._escalate(
                query,
                start,
                f"Khách hỏi về đơn hàng {code}",
                response=f"Mình đã chuyển mã đơn {code} cho nhân viên tra giúp, bạn vui lòng chờ trong giây lát.",
            )

        # 2. LLM chọn một công cụ; mã chạy công cụ và trả lời bằng nội dung cố định
        route = self.faq_router.route(query)

        if route.kind == CLOCK:
            # Giờ lấy từ đồng hồ hệ thống, không để LLM nói
            return self._finish(query, "TIME_CLOCK", now_vn_text(), start)
        if route.kind == ESCALATE:
            return self._escalate(query, start, route.reason)
        if route.kind == FAQ:
            return self._answer_faq(query, self.faq_router.by_id[route.faq_id], start)
        if route.kind == OUT_OF_SCOPE:
            return self._finish(query, "OUT_OF_SCOPE", REFUSE_MESSAGE, start)
        assert route.kind == ERROR

        # 3. LLM lỗi hoặc trả kết quả không hợp lệ: dùng TF-IDF làm dự phòng
        found = self.internal_retriever.search(query)
        if found["matched"]:
            item = self.faq_router.by_id[found["faq_id"]]
            return self._answer_faq(query, item, start, confidence=found["confidence"])

        # Không xác định được: chuyển nhân viên thay vì đoán
        return self._escalate(query, start, UNKNOWN_REASON, confidence=found["confidence"])

    def _answer_faq(self, query: str, item: dict, start: float, confidence=None) -> dict:
        """Trả nguyên văn câu trả lời của FAQ. Mục có cờ chuyen_nhan_vien còn đánh dấu cần nhân viên."""
        if item.get("chuyen_nhan_vien"):
            # Câu trả lời của mục này nói "đã chuyển cho nhân viên", nên phải thật sự chuyển
            return self._escalate(
                query,
                start,
                f"Khách hỏi về mục FAQ cần nhân viên xử lý: {item['cau_hoi']}",
                response=item["tra_loi"],
                confidence=confidence,
            )
        return self._finish(query, "INTERNAL_DB", item["tra_loi"], start, confidence=confidence)

    def _escalate(self, query, start, reason, response=ESCALATE_MESSAGE, confidence=None) -> dict:
        return self._finish(query, ESCALATE_SOURCE, response, start, confidence=confidence, reason=reason)

    def _finish(self, query, source, response, start, confidence=None, reason=None) -> dict:
        latency = round((time.time() - start) * 1000, 2)
        self.logger.log(
            query=query,
            source=source,
            confidence=confidence,
            response=response,
            latency_ms=latency,
        )
        return {
            "response": response,
            "source": source,
            "confidence": confidence,
            "latency_ms": latency,
            "reason": reason,
        }
