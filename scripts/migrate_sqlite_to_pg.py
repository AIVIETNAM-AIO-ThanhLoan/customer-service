"""
Chuyển dữ liệu cũ từ logs/tickets.db và logs/chatbot_logs.db (SQLite) sang Postgres.

Chạy một lần từ thư mục gốc, sau khi Postgres đã lên (docker compose up -d db):
    ./.venv/bin/python scripts/migrate_sqlite_to_pg.py

Script từ chối chạy nếu các bảng Postgres đã có dữ liệu, để tránh nhân đôi.
Các file SQLite gốc không bị sửa hay xóa.
"""

import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.db import connect, init_schema  # noqa: E402

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
TICKETS_SQLITE = LOGS_DIR / "tickets.db"
LOGS_SQLITE = LOGS_DIR / "chatbot_logs.db"

# Dữ liệu SQLite lưu giờ local không có múi giờ; hệ thống chạy ở giờ Việt Nam
LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def _local(ts: str) -> datetime:
    return datetime.fromisoformat(ts).replace(tzinfo=LOCAL_TZ)


def _rows(path: Path, sql: str) -> list[sqlite3.Row]:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def main() -> None:
    init_schema()

    with connect() as conn:
        for table in ("tickets", "ticket_messages", "query_logs"):
            count = conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
            if count:
                sys.exit(f"Bảng {table} đã có {count} dòng, dừng để tránh nhân đôi dữ liệu.")

        tickets = _rows(TICKETS_SQLITE, "SELECT * FROM tickets ORDER BY id") if TICKETS_SQLITE.exists() else []
        messages = _rows(TICKETS_SQLITE, "SELECT * FROM ticket_messages ORDER BY id") if TICKETS_SQLITE.exists() else []
        logs = _rows(LOGS_SQLITE, "SELECT * FROM logs ORDER BY rowid") if LOGS_SQLITE.exists() else []

        # Giữ nguyên id để ticket_messages.ticket_id vẫn trỏ đúng
        for t in tickets:
            conn.execute(
                "INSERT INTO tickets (id, session_id, question, bot_response, status, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (t["id"], t["session_id"], t["question"], t["bot_response"],
                 t["status"], _local(t["created_at"])),
            )
        for m in messages:
            conn.execute(
                "INSERT INTO ticket_messages (id, ticket_id, sender, text, created_at) "
                "VALUES (%s, %s, %s, %s, %s)",
                (m["id"], m["ticket_id"], m["sender"], m["text"], _local(m["created_at"])),
            )
        for r in logs:
            conn.execute(
                "INSERT INTO query_logs (created_at, query, source, confidence, response, latency_ms) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (_local(r["ts"]), r["query"], r["source"], r["confidence"],
                 r["response"], r["latency_ms"]),
            )

        # Đồng bộ identity để ticket mới không trùng id cũ
        for table in ("tickets", "ticket_messages"):
            conn.execute(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"COALESCE((SELECT max(id) FROM {table}), 1), "
                f"(SELECT count(*) > 0 FROM {table}))"
            )

    print(f"Đã chuyển {len(tickets)} ticket, {len(messages)} tin nhắn, {len(logs)} log.")


if __name__ == "__main__":
    main()
