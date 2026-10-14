"""
Chạy migration SQL trong thư mục migrations/ theo thứ tự tên file.

Mỗi file chỉ chạy một lần; tên file đã chạy được ghi vào bảng schema_migrations.
Toàn bộ lượt chạy nằm trong một transaction: lỗi ở file nào thì không file nào được áp dụng.

Chạy tay từ thư mục gốc:
    ./.venv/bin/python -m src.migrate
Backend cũng tự chạy khi khởi động.
"""

import psycopg

from src.config import settings

MIGRATIONS_DIR = settings.BASE_DIR / "migrations"
# Khóa advisory để nhiều tiến trình backend khởi động cùng lúc không chạy migration chồng nhau
_LOCK_ID = 7_420_031


def run_migrations() -> list[str]:
    """Áp dụng các migration chưa chạy và trả về tên các file vừa áp dụng."""
    applied_now = []
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_ID,))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " version TEXT PRIMARY KEY,"
            " applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
        done = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}

        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.stem in done:
                continue
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.stem,))
            applied_now.append(path.stem)
    return applied_now


if __name__ == "__main__":
    applied = run_migrations()
    print("Đã áp dụng: " + ", ".join(applied) if applied else "Database đã ở phiên bản mới nhất.")
