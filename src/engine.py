import re
import time
from dataclasses import dataclass

from src.clock import now_vn_text
from src.logger import QueryLogger
from src.order_answers import HUMAN_HINT, describe_order
from src.orders import ORDER_CODE, TRACKING_CODE, OrderClient, OrderLookupError
from src.retrievers import InternalRetriever, fold_vi
from src.router import CLOCK, ERROR, ESCALATE, FAQ, OUT_OF_SCOPE, FAQRouter, Route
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

# Bot chỉ tra đơn của chính khách: hệ thống đơn hàng đối chiếu số điện thoại đã xác minh của tài khoản với đơn
VERIFY_TO_LOOK_UP = (
    "Để bảo vệ thông tin đơn hàng, mình chỉ tra đơn đặt bằng số điện thoại của tài khoản bạn. "
    "Bạn thêm số điện thoại ở menu ⋯ > Đổi số điện thoại giúp mình nhé, "
    "hoặc {hint}."
)


@dataclass
class _Turn:
    """Một lượt hỏi: những gì cần để ghi log, gom lại để không phải truyền từng giá trị."""

    query: str
    start: float
    customer_id: int | None = None
    owner_phone: str | None = None  # số đã xác minh của tài khoản; None thì không tra đơn


class ChatbotEngine:

    def __init__(self):
        self.faq_router = FAQRouter()
        self.internal_retriever = InternalRetriever()  # dự phòng khi LLM router lỗi
        self.orders = OrderClient()  # tra đơn qua hệ thống đơn hàng
        self.logger = QueryLogger()

    def process_query(
        self,
        query: str,
        history: list[dict] | None = None,
        customer_id: int | None = None,
        owner_phone: str | None = None,
    ) -> dict:
        """
        Trả về {response, source, confidence, latency_ms, reason}.
        reason chỉ có khi source là ESCALATE_TO_HUMAN: lý do ghi lại cho nhân viên.

        history: các tin gần nhất của cuộc trò chuyện (cũ đến mới, không gồm câu đang hỏi), chỉ đưa cho LLM
        router để hiểu câu hỏi nối tiếp. customer_id chỉ dùng để gắn dòng log với khách.
        owner_phone: số điện thoại đã xác minh của tài khoản, để chỉ tra đơn của chính khách.
        """
        turn = _Turn(query, time.time(), customer_id, owner_phone)

        # 0. Dữ liệu cá nhân, vi phạm chính sách hoặc chửi bậy: chuyển nhân viên, không gọi API
        risk = check_risk(query)
        if risk:
            return self._escalate(turn, RISK_REASONS[risk], route="safety")

        # 1. LLM chọn một công cụ. Chạy một lần cho mọi trường hợp bên dưới (kể cả tin có mã đơn: cần biết
        #    khách có đang đòi gặp người hay khiếu nại không).
        route = self.faq_router.route(query, history)

        # 2. Tin có mã đơn hoặc mã vận đơn: tra đơn và trả lời bằng nội dung cố định
        answer = self._answer_order(turn, route)
        if answer:
            return answer

        return self._dispatch(turn, route)

    def _dispatch(self, turn: _Turn, route: Route) -> dict:
        """Chạy công cụ mà router đã chọn. Mã chạy công cụ và trả lời bằng nội dung cố định."""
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

    def _wants_human(self, query: str, route: Route) -> bool:
        """Khách đòi gặp người hoặc đang khiếu nại: việc này ưu tiên hơn tra đơn."""
        if route.kind == ESCALATE:
            return True
        if route.kind == FAQ:
            return bool(self.faq_router.by_id[route.faq_id].get("chuyen_nhan_vien"))
        # LLM lỗi: không có kết quả để dựa vào nên nhận ra bằng từ khóa
        return route.kind == ERROR and bool(HUMAN_REQUEST.search(fold_vi(query)))

    def answer_order_during_handoff(
        self,
        query: str,
        history: list[dict] | None = None,
        customer_id: int | None = None,
        owner_phone: str | None = None,
    ) -> dict | None:
        """
        Lúc nhân viên đang xử lý, bot vẫn tự trả lời việc nó làm chắc chắn đúng: tra đơn bằng mã đơn hoặc mã
        vận đơn. Mọi việc khác trả None, tin chỉ đi tới nhân viên.

        Thận trọng hơn luồng thường: chỉ trả lời khi tìm thấy đơn. Không có đơn, hệ thống đơn hàng lỗi,
        khách đòi gặp người hoặc khiếu nại, hay tin có dữ liệu cá nhân thì để nhân viên xử lý.
        """
        if not (ORDER_CODE.search(query) or TRACKING_CODE.search(query)):
            return None  # không có mã thì không tốn một lần gọi LLM
        if check_risk(query) or owner_phone is None:
            return None
        turn = _Turn(query, time.time(), customer_id, owner_phone)
        route = self.faq_router.route(query, history)  # để biết khách có đang đòi gặp người hay khiếu nại không
        return self._answer_order(turn, route, handoff=True)

    def _answer_order(self, turn: _Turn, route: Route, handoff: bool = False) -> dict | None:
        """
        Tra đơn khi tin có mã đơn (DH + 8 chữ số) hoặc mã vận đơn (tên hàng + 4 chữ số). Trả về None khi
        không phải việc của tra đơn, để luồng thường xử lý tiếp.

        handoff=True (nhân viên đang xử lý): chỉ trả lời khi tìm thấy đơn; mọi trường hợp khác trả None.

        Chỉ trả lời đơn thuộc tài khoản: gửi kèm số điện thoại đã xác minh, hệ thống đơn hàng chỉ trả đơn đặt
        bằng số đó. Đơn của người khác trông giống như không có đơn, để không lộ là mã đó có tồn tại.

        - Khách đòi gặp người hoặc khiếu nại: None, router sẽ chuyển nhân viên.
        - Hệ thống đơn hàng lỗi: với mã đơn thì chuyển nhân viên tra giúp (không báo lỗi kỹ thuật cho khách).
          Mã vận đơn chỉ là chữ cộng bốn chữ số nên có thể không phải mã vận đơn ("USB2024"): để bot trả lời như thường.
        """
        if self._wants_human(turn.query, route):
            return None
        match = ORDER_CODE.search(turn.query)
        by_code = match is not None
        match = match or TRACKING_CODE.search(turn.query)
        if match is None:
            return None
        code = match.group(0).upper()
        router_error = route.error  # LLM lỗi nhưng tra đơn không cần LLM: vẫn ghi lỗi để thống kê

        if turn.owner_phone is None:
            if not by_code or handoff:
                return None
            return self._finish(
                turn,
                "ORDER_LOOKUP",
                VERIFY_TO_LOOK_UP.format(hint=HUMAN_HINT),
                route="order_lookup_unverified",
                router_error=router_error,
            )

        try:
            if by_code:
                order = self.orders.get_by_code(code, turn.owner_phone)
            else:
                order = self.orders.get_by_tracking(code, turn.owner_phone)
        except OrderLookupError as err:
            if not by_code or handoff:
                return None
            return self._escalate(
                turn,
                f"Khách hỏi về đơn hàng {code} nhưng hệ thống đơn hàng không phản hồi",
                response=f"Hiện mình chưa tra được đơn {code}. Mình đã chuyển cho nhân viên tra giúp, "
                         "bạn vui lòng chờ trong giây lát.",
                route="order_lookup",
                lookup_error=str(err)[:500],
                router_error=router_error,
            )

        if order is None:
            if not by_code or handoff:
                return None
            return self._finish(
                turn,
                "ORDER_LOOKUP",
                f"Mình không tìm thấy đơn {code} trong các đơn đặt bằng số điện thoại của tài khoản bạn. "
                f"Bạn kiểm tra lại mã giúp mình nhé, hoặc {HUMAN_HINT}.",
                route="order_lookup",
                router_error=router_error,
            )
        return self._finish(
            turn,
            "ORDER_LOOKUP",
            describe_order(order),
            route="order_lookup_handoff" if handoff else "order_lookup",
            router_error=router_error,
        )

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
