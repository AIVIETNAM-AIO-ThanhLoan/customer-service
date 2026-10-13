"""
logger.py
Ghi lại mọi query/response vào bảng query_logs (Postgres) để phục vụ debug,
đánh giá accuracy, và theo dõi độ ổn định của hệ thống theo thời gian.
"""

from src.db import connect, init_schema


class QueryLogger:
    def __init__(self):
        init_schema()

    def log(self, query: str, source: str, confidence, response: str, latency_ms: float):
        with connect() as conn:
            conn.execute(
                "INSERT INTO query_logs (query, source, confidence, response, latency_ms) "
                "VALUES (%s, %s, %s, %s, %s)",
                (query, source, confidence, response, latency_ms),
            )
