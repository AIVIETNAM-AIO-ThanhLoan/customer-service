"""
Che dữ liệu cá nhân trong tin nhắn và nhật ký câu hỏi đã lưu trước khi có bản vá che-khi-lưu.

- Tin của khách: cột text thay bằng bản đã che; bản gốc (đã cắt số thẻ còn 4 số cuối) được mã hóa vào
  text_encrypted nếu có DATA_ENCRYPTION_KEY. Không có khóa thì bản gốc bị bỏ hẳn.
- query_logs: chỉ giữ bản đã che, không giữ bản gốc.
Chạy được nhiều lần: lần sau không còn gì để che. SAO LƯU DATABASE TRƯỚC (`make backup`).

    python -m backend.mask_existing --dry-run   # chỉ đếm
    python -m backend.mask_existing
"""

import sys

from backend import audit
from backend.tickets import protect_text
from src import crypto
from src.db import connect
from src.safety import mask_personal_data


def run(dry_run: bool = False) -> dict:
    counts = {"messages": 0, "logs": 0, "encrypted": 0}
    with connect() as conn:
        messages = conn.execute(
            "SELECT id, ticket_id, text FROM ticket_messages WHERE sender = 'customer' AND text_encrypted IS NULL "
            "FOR UPDATE"
        ).fetchall()
        for m in messages:
            masked, encrypted = protect_text(m["ticket_id"], m["text"])
            if masked == m["text"]:
                continue
            counts["messages"] += 1
            counts["encrypted"] += encrypted is not None
            if not dry_run:
                conn.execute(
                    "UPDATE ticket_messages SET text = %s, text_encrypted = %s WHERE id = %s",
                    (masked, encrypted, m["id"]),
                )

        for row in conn.execute("SELECT id, query FROM query_logs FOR UPDATE").fetchall():
            masked = mask_personal_data(row["query"])
            if masked != row["query"]:
                counts["logs"] += 1
                if not dry_run:
                    conn.execute("UPDATE query_logs SET query = %s WHERE id = %s", (masked, row["id"]))

        if dry_run:
            conn.rollback()
        else:
            audit.record("system.mask_existing_data", audit.SYSTEM, details=counts, conn=conn)
    return counts


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv
    if not crypto.enabled():
        print("Chưa có DATA_ENCRYPTION_KEY: bản gốc sẽ không được giữ lại (chỉ còn bản đã che).")
    result = run(dry)
    verb = "Sẽ che" if dry else "Đã che"
    print(f"{verb} {result['messages']} tin nhắn (mã hóa bản gốc {result['encrypted']}) và {result['logs']} dòng nhật ký.")
