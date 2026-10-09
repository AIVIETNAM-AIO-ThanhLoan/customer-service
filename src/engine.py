import time
from src.clock import now_vn_text
from src.llm import LLMClient, PromptBuilder
from src.logger import QueryLogger
from src.retrievers import InternalRetriever
from src.router import CLOCK, ERROR, ESCALATE, NONE, FAQRouter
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


class ChatbotEngine:

    def __init__(self):
        self.faq_router = FAQRouter()
        self.internal_retriever = InternalRetriever()  # dự phòng khi LLM router lỗi
        self.llm_client = LLMClient()
        self.prompt_builder = PromptBuilder()
        self.logger = QueryLogger()

    def process_query(self, query: str) -> dict:
        start_time = time.time()

        # 0. Vi phạm chính sách hoặc có dữ liệu cá nhân: chuyển nhân viên, không gọi API
        if check_risk(query):
            return self._escalate(query, start_time, confidence=None)

        # 1. LLM chọn mục FAQ, mục giờ hiện tại, hoặc NONE nếu ngoài phạm vi
        route = self.faq_router.route(query)

        if route == CLOCK:
            # Giờ lấy từ đồng hồ hệ thống, không dùng web hay LLM viết lại
            return self._finish(query, "TIME_CLOCK", None, now_vn_text(), start_time)

        if route == ESCALATE:
            # Khách muốn gặp người thật: tạo ticket cho nhân viên
            return self._escalate(query, start_time, confidence=None)

        if route not in (NONE, ERROR):
            # Trả đúng câu trả lời gốc của FAQ, không để LLM viết lại
            answer = self.faq_router.by_id[route]["tra_loi"]
            return self._finish(query, "INTERNAL_DB", None, answer, start_time)

        if route == NONE:
            # Ngoài phạm vi shop: từ chối lịch sự, không tìm web
            return self._finish(query, "OUT_OF_SCOPE", None, REFUSE_MESSAGE, start_time)

        # route == ERROR: LLM router lỗi, dùng TF-IDF làm dự phòng
        res = self.internal_retriever.search(query)
        if res["matched"]:
            return self._finish(
                query, "INTERNAL_DB", res["confidence"], res["context"], start_time
            )

        # Không xác định được phạm vi: chuyển nhân viên thay vì đoán
        return self._escalate(query, start_time, confidence=res["confidence"])

    def _escalate(self, query: str, start_time: float, confidence) -> dict:
        return self._finish(
            query, "ESCALATE_TO_HUMAN", confidence, ESCALATE_MESSAGE, start_time
        )

    def _finish(self, query, source, confidence, response, start_time) -> dict:
        latency = round((time.time() - start_time) * 1000, 2)

        # Ghi Log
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
        }
