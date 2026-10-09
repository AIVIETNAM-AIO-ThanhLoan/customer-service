import sqlite3
from datetime import datetime

from src.config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    question TEXT NOT NULL,
    bot_response TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ticket_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    sender TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _connect() -> sqlite3.Connection:
    settings.TICKETS_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.TICKETS_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def create_ticket(session_id: str, question: str, bot_response: str) -> int:
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO tickets (session_id, question, bot_response, created_at) "
            "VALUES (?, ?, ?, ?)",
            (session_id, question, bot_response, _now()),
        )
        return cur.lastrowid


def list_tickets(status: str | None = None) -> list[dict]:
    sql = "SELECT * FROM tickets"
    params: tuple = ()
    if status:
        sql += " WHERE status = ?"
        params = (status,)
    sql += " ORDER BY id DESC"
    with _connect() as conn:
        return [dict(r) for r in conn.execute(sql, params)]


def get_ticket(ticket_id: int) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if row is None:
            return None
        ticket = dict(row)
        ticket["messages"] = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM ticket_messages WHERE ticket_id = ? ORDER BY id",
                (ticket_id,),
            )
        ]
        return ticket


def add_staff_reply(ticket_id: int, text: str) -> bool:
    with _connect() as conn:
        exists = conn.execute("SELECT 1 FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if not exists:
            return False
        conn.execute(
            "INSERT INTO ticket_messages (ticket_id, sender, text, created_at) "
            "VALUES (?, 'staff', ?, ?)",
            (ticket_id, text, _now()),
        )
        return True


def close_ticket(ticket_id: int) -> bool:
    with _connect() as conn:
        cur = conn.execute("UPDATE tickets SET status = 'closed' WHERE id = ?", (ticket_id,))
        return cur.rowcount > 0


def staff_replies_for_session(session_id: str, after_id: int = 0) -> list[dict]:
    """Trả về các tin nhắn nhân viên gửi cho một phiên chat, sau after_id."""
    sql = """
        SELECT m.id, m.ticket_id, m.text, m.created_at
        FROM ticket_messages m
        JOIN tickets t ON t.id = m.ticket_id
        WHERE t.session_id = ? AND m.sender = 'staff' AND m.id > ?
        ORDER BY m.id
    """
    with _connect() as conn:
        return [dict(r) for r in conn.execute(sql, (session_id, after_id))]
