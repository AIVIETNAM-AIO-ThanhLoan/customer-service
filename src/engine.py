import re
import time
from dataclasses import dataclass

from src.clock import now_vn_text
from src.logger import QueryLogger
from src.retrievers import InternalRetriever, fold_vi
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

# Khách xin gặp người thật. Chỉ dùng khi LLM router lỗi, để yêu cầu này vẫn tới được nhân viên
# thay vì phụ thuộc vào việc TF-IDF có tình cờ khớp một mục FAQ nào đó hay không. So khớp trên chữ bỏ dấu.
HUMAN_REQUEST = re.compile(
    r"\bnguoi that\b|\b(?:gap|noi chuyen|chuyen may|chuyen cho|goi)\b.{0,25}\b(?:nhan vien|tu van vien)\b"
)

# Lý do ghi cho nhân viên khi chuyển vì kết quả của bộ lọc an toàn
RISK_REASONS = {
    "personal_data": "Tin nhắn có dữ liệu cá nhân (số điện thoại, email, giấy tờ, thẻ hoặc tài khoản ngân hàng)",
    "policy": "Tin nhắn có nội dung vi phạm chính sách",
    "abuse": "Khách dùng lời lẽ thô tục hoặc xúc phạm",
}
UNKNOWN_REASON = "Bot không xác định được câu hỏi của khách"
HUMAN_REQUEST_REASON = "Khách yêu cầu gặp nhân viên (bot không gọi được LLM nên nhận ra bằng từ khóa)"

ESCALATE_SOURCE = "ESCALATE_TO_HUMAN"


@dataclass
class _Turn:
    """Một lượt hỏi: những gì cần để ghi log, gom lại để không phải truyền từng giá trị."""

    query: str
    start: float
    customer_id: int | None = None


class ChatbotEngine:

    def __init__(self):
        self.faq_router = FAQRouter()
        self.internal_retriever = InternalRetriever()  # dự phòng khi LLM router lỗi
        self.logger = QueryLogger()

    def process_query(
        self, query: str, history: list[dict] | None = None, customer_id: int | None = None
    ) -> dict:
        """
        Trả về {response, source, confidence, latency_ms, reason}.
        reason chỉ có khi source là ESCALATE_TO_HUMAN: lý do ghi lại cho nhân viên.

        history: các tin gần nhất của cuộc trò chuyện (cũ đến mới, không gồm câu đang hỏi), chỉ đưa cho LLM
        router để hiểu câu hỏi nối tiếp. customer_id chỉ dùng để gắn dòng log với khách.
        """
        turn = _Turn(query, time.time(), customer_id)

        # 0. Dữ liệu cá nhân, vi phạm chính sách hoặc chửi bậy: chuyển nhân viên, không gọi API
        risk = check_risk(query)
        if risk:
            return self._escalate(turn, RISK_REASONS[risk], route="safety")

        # 1. Mã đơn hàng: mã tự nhận ra, không cần LLM
        order = ORDER_CODE.search(query)
        if order:
            code = order.group(0).upper()
            return self._escalate(
                turn,
                f"Khách hỏi về đơn hàng {code}",
                route="order_code",
                response=f"Mình đã chuyển mã đơn {code} cho nhân viên tra giúp, bạn vui lòng chờ trong giây lát.",
            )

        # 2. LLM chọn một công cụ; mã chạy công cụ và trả lời bằng nội dung cố định
        route = self.faq_router.route(query, history)

        if route.kind == CLOCK:
            # Giờ lấy từ đồng hồ hệ thống, không để LLM nói
            return self._finish(turn, "TIME_CLOCK", now_vn_text(), route=route.tool)
        if route.kind == ESCALATE:
            return self._escalate(turn, route.reason, route=route.tool)
        if route.kind == FAQ:
            return self._answer_faq(turn, self.faq_router.by_id[route.faq_id], route=route.tool)
        if route.kind == OUT_OF_SCOPE:
            return self._finish(turn, "OUT_OF_SCOPE", REFUSE_MESSAGE, route=route.tool)
        assert route.kind == ERROR
        return self._fallback(turn, route.error)

    def _fallback(self, turn: _Turn, router_error: str) -> dict:
        """LLM lỗi hoặc trả kết quả không hợp lệ: dùng từ khóa và TF-IDF. Lỗi được ghi vào log để thống kê."""
        # Yêu cầu gặp người thật không được phụ thuộc vào điểm TF-IDF
        if HUMAN_REQUEST.search(fold_vi(turn.query)):
            return self._escalate(turn, HUMAN_REQUEST_REASON, route="tfidf", router_error=router_error)

        found = self.internal_retriever.search(turn.query)
        if found["matched"]:
            item = self.faq_router.by_id[found["faq_id"]]
            return self._answer_faq(turn, item, route="tfidf", confidence=found["confidence"], router_error=router_error)

        # Không xác định được: chuyển nhân viên thay vì đoán
        return self._escalate(
            turn, UNKNOWN_REASON, route="tfidf", confidence=found["confidence"], router_error=router_error
        )

    def _answer_faq(self, turn: _Turn, item: dict, **log) -> dict:
        """Trả nguyên văn câu trả lời của FAQ. Mục có cờ chuyen_nhan_vien còn đánh dấu cần nhân viên."""
        if item.get("chuyen_nhan_vien"):
            # Câu trả lời của mục này nói "đã chuyển cho nhân viên", nên phải thật sự chuyển
            return self._escalate(
                turn,
                f"Khách hỏi về mục FAQ cần nhân viên xử lý: {item['cau_hoi']}",
                response=item["tra_loi"],
                faq_id=item["id"],
                **log,
            )
        return self._finish(turn, "INTERNAL_DB", item["tra_loi"], faq_id=item["id"], **log)

    def _escalate(self, turn: _Turn, reason: str, response: str = ESCALATE_MESSAGE, **log) -> dict:
        return self._finish(turn, ESCALATE_SOURCE, response, reason=reason, **log)

    def _finish(
        self, turn: _Turn, source: str, response: str, reason=None, confidence=None, **log
    ) -> dict:
        latency = round((time.time() - turn.start) * 1000, 2)
        self.logger.log(
            query=turn.query,
            source=source,
            confidence=confidence,
            response=response,
            latency_ms=latency,
            customer_id=turn.customer_id,
            **log,  # route, faq_id, router_error
        )
        return {
            "response": response,
            "source": source,
            "confidence": confidence,
            "latency_ms": latency,
            "reason": reason,
        }
