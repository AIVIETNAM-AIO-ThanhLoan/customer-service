"""
db.py
Kết nối Postgres. Mọi module khác dùng connect() để truy vấn.

Schema nằm trong thư mục migrations/ và được áp dụng bởi src/migrate.py.
"""

from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from src.config import settings


@contextmanager
def connect():
    """Mở một kết nối; commit khi thành công, rollback khi có lỗi, luôn đóng kết nối."""
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        yield conn
