"""
Đếm số lần thử và khóa tạm, lưu trong Postgres (bảng auth_throttle) để mọi tiến trình backend dùng chung.

Mỗi khóa (ví dụ "login:an@shop.vn" hay "login-ip:1.2.3.4") có một cửa sổ đếm. Đếm đến giới hạn thì khóa
trong lock_minutes và đếm lại từ đầu. nginx giới hạn thêm số yêu cầu mỗi giây theo IP (frontend/nginx.conf).
"""

import math

from src.db import connect


def retry_after(key: str) -> int:
    """Số giây còn bị khóa, 0 nếu không bị khóa."""
    with connect() as conn:
        row = conn.execute(
            "SELECT extract(epoch FROM locked_until - now()) AS left FROM auth_throttle "
            "WHERE key = %s AND locked_until > now()",
            (key,),
        ).fetchone()
    return math.ceil(row["left"]) if row else 0


def hit(key: str, limit: int, window_minutes: int, lock_minutes: int | None = None) -> bool:
    """
    Đếm một lần thử (đăng nhập sai, gửi email...). Trả về True nếu lần này chạm giới hạn và khóa bắt đầu.
    Lần thử đầu tiên sau khi cửa sổ hết hạn được đếm lại từ 1.
    """
    lock_minutes = lock_minutes or window_minutes
    with connect() as conn:
        row = conn.execute(
            """
            INSERT INTO auth_throttle AS t (key, failures, window_start) VALUES (%(key)s, 1, now())
            ON CONFLICT (key) DO UPDATE SET
                failures = CASE WHEN t.window_start < now() - make_interval(mins => %(window)s)
                                THEN 1 ELSE t.failures + 1 END,
                window_start = CASE WHEN t.window_start < now() - make_interval(mins => %(window)s)
                                    THEN now() ELSE t.window_start END
            RETURNING failures
            """,
            {"key": key, "window": window_minutes},
        ).fetchone()
        if row["failures"] < limit:
            return False
        conn.execute(
            "UPDATE auth_throttle SET locked_until = now() + make_interval(mins => %s), failures = 0, "
            "window_start = now() WHERE key = %s",
            (lock_minutes, key),
        )
        return True


def reset(key: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM auth_throttle WHERE key = %s", (key,))
