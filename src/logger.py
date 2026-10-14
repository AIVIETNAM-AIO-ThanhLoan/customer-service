"""
logger.py
Ghi lại mọi query/response vào bảng query_logs (Postgres) để phục vụ debug,
đánh giá accuracy, và theo dõi độ ổn định của hệ thống theo thời gian.
"""

from src.db import connect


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
    ):
        """route, faq_id, router_error: xem migrations/0005. customer_id để xóa log cùng cuộc trò chuyện."""
        with connect() as conn:
            conn.execute(
                "INSERT INTO query_logs (query, source, confidence, response, latency_ms, "
                "route, faq_id, router_error, customer_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (query, source, confidence, response, latency_ms, route, faq_id, router_error, customer_id),
            )
