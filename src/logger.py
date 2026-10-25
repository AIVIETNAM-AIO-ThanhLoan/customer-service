"""
logger.py
Ghi lại mọi query/response vào bảng query_logs (Postgres) để phục vụ debug,
đánh giá accuracy, và theo dõi độ ổn định của hệ thống theo thời gian.
"""

from src.db import connect
from src.safety import mask_personal_data


class QueryLogger:
    def log(
        self,
        query: str,
        source: str,
        confidence,
        response: str,
        latency_ms: float,
        route: str | None = None,
        faq_id: str | None = None,
        router_error: str | None = None,
        customer_id: int | None = None,
        lookup_error: str | None = None,
    ):
        """route, faq_id, router_error: xem migrations/0005; lookup_error: migrations/0006.
        customer_id để xóa log cùng cuộc trò chuyện.
        Câu hỏi được che dữ liệu cá nhân trước khi lưu; nhật ký không giữ bản gốc."""
        with connect() as conn:
            conn.execute(
                "INSERT INTO query_logs (query, source, confidence, response, latency_ms, "
                "route, faq_id, router_error, customer_id, lookup_error) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (mask_personal_data(query), source, confidence, response, latency_ms, route, faq_id, router_error, customer_id,
                 lookup_error),
            )
