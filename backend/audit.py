"""
Nhật ký kiểm toán: ai xem, sửa, xóa dữ liệu nào, lúc nào.

- Không chứa nội dung tin nhắn hay mật khẩu, chỉ ghi hành động và đối tượng (ví dụ ticket 12).
- Bảng audit_log chỉ thêm được dòng: trigger trong migrations/0007 chặn UPDATE, DELETE và TRUNCATE.
- Mỗi dòng lưu mã băm của dòng trước (chuỗi băm SHA-256). Ai đó có quyền chủ bảng tắt trigger rồi sửa
  hay xóa một dòng thì `make audit-verify` sẽ chỉ ra dòng đầu tiên bị sai.

Nhân viên hiện đăng nhập bằng một mật khẩu chung nên nhật ký chỉ biết "nhân viên" và địa chỉ IP,
không biết là người nào. Cần biết từng người thì phải có tài khoản riêng cho mỗi nhân viên.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone

from psycopg.types.json import Jsonb

from src.db import connect

GENESIS = "0" * 64
# Khóa advisory: các lần ghi lần lượt, để mỗi dòng nối đúng vào dòng ngay trước nó
_LOCK_ID = 7_420_032


@dataclass(frozen=True)
class Actor:
    type: str  # customer | staff | system | anonymous
    id: int | None = None
    label: str | None = None
    ip: str | None = None
    user_agent: str | None = None


SYSTEM = Actor("system", label="hệ thống")


def _digest(prev_hash: str, row: dict) -> str:
    payload = json.dumps(
        {**row, "created_at": row["created_at"].astimezone(timezone.utc).isoformat(timespec="microseconds")},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256((prev_hash + payload).encode("utf-8")).hexdigest()


_FIELDS = ("created_at", "actor_type", "actor_id", "actor_label", "ip", "user_agent",
           "action", "target_type", "target_id", "details")


def record(
    action: str,
    actor: Actor,
    target_type: str | None = None,
    target_id=None,
    details: dict | None = None,
    conn=None,
) -> None:
    """
    Ghi một dòng. Truyền conn để ghi trong cùng transaction với thao tác: thao tác lỗi thì không có dòng
    nhật ký, và không có thao tác nào thành công mà thiếu nhật ký.
    """
    if conn is None:
        with connect() as own:
            return record(action, actor, target_type, target_id, details, conn=own)

    conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_ID,))
    last = conn.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    prev_hash = last["hash"] if last else GENESIS
    row = {
        "created_at": datetime.now(timezone.utc),
        "actor_type": actor.type,
        "actor_id": actor.id,
        "actor_label": actor.label,
        "ip": actor.ip,
        "user_agent": (actor.user_agent or "")[:300] or None,
        "action": action,
        "target_type": target_type,
        "target_id": None if target_id is None else str(target_id),
        "details": details or {},
    }
    digest = _digest(prev_hash, row)
    conn.execute(
        f"INSERT INTO audit_log ({', '.join(_FIELDS)}, prev_hash, hash) "
        f"VALUES ({', '.join(['%s'] * len(_FIELDS))}, %s, %s)",
        (*[Jsonb(row[f]) if f == "details" else row[f] for f in _FIELDS], prev_hash, digest),
    )


def record_view(action: str, actor: Actor, target_type: str, target_id, minutes: int = 10) -> None:
    """
    Ghi lần xem dữ liệu. Trang nhân viên tự tải lại vài giây một lần, nên cùng một người (IP) xem cùng
    một đối tượng chỉ được ghi một lần mỗi `minutes` phút.
    """
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_ID,))
        seen = conn.execute(
            "SELECT 1 FROM audit_log WHERE target_type = %s AND target_id = %s AND action = %s "
            "AND actor_type = %s AND ip IS NOT DISTINCT FROM %s "
            "AND created_at > now() - make_interval(mins => %s) LIMIT 1",
            (target_type, str(target_id), action, actor.type, actor.ip, minutes),
        ).fetchone()
        if seen is None:
            record(action, actor, target_type, target_id, conn=conn)


def verify() -> tuple[int, int | None]:
    """Kiểm tra chuỗi băm. Trả về (số dòng đã kiểm, id dòng đầu tiên bị sai hoặc None nếu nguyên vẹn)."""
    prev_hash = GENESIS
    checked = 0
    with connect() as conn:
        cur = conn.cursor(name="audit_verify")  # đọc dần, không nạp cả bảng vào bộ nhớ
        cur.execute(f"SELECT id, {', '.join(_FIELDS)}, prev_hash, hash FROM audit_log ORDER BY id")
        for row in cur:
            fields = {f: row[f] for f in _FIELDS}
            if row["prev_hash"] != prev_hash or _digest(prev_hash, fields) != row["hash"]:
                return checked, row["id"]
            prev_hash = row["hash"]
            checked += 1
    return checked, None


if __name__ == "__main__":
    total, broken = verify()
    if broken is None:
        print(f"Nhật ký kiểm toán nguyên vẹn ({total} dòng).")
    else:
        print(f"CẢNH BÁO: nhật ký bị sửa hoặc xóa tại dòng id={broken} (đã kiểm {total} dòng trước đó).")
        raise SystemExit(1)
