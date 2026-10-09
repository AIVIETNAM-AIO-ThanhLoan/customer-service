"""
logger.py
Ghi lại mọi query/response vào SQLite để phục vụ debug, đánh giá accuracy,
và theo dõi độ ổn định của hệ thống theo thời gian.
"""

import sqlite3
from datetime import datetime
from pathlib import Path

from src.config import settings


class QueryLogger:
    def __init__(self, db_path: str = str(settings.LOGS_DB_PATH)):
        self.db_path = db_path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_table()

    def _init_table(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS logs (
                ts TEXT,
                query TEXT,
                source TEXT,
                confidence REAL,
                response TEXT,
                latency_ms REAL
            )
            """
        )
        conn.commit()
        conn.close()

    def log(self, query: str, source: str, confidence, response: str, latency_ms: float):
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT INTO logs VALUES (?, ?, ?, ?, ?, ?)",
            (datetime.now().isoformat(), query, source, confidence, response, latency_ms),
        )
        conn.commit()
        conn.close()