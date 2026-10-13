"""
Ticket hỗ trợ: mỗi khách (session) chỉ có một cuộc trò chuyện, tức một ticket.

- Khi cần người thật, ticket được mở. Nhân viên trả lời thì bot tạm dừng (bot_paused),
  mọi tin của khách chỉ đi tới nhân viên cho đến khi ticket đóng.
- Khi khách nhắn lại sau khi ticket đã đóng, chính ticket đó được mở lại, kèm toàn bộ lịch sử.
"""

from psycopg import errors as pg_errors

from src.db import connect, init_schema


def init_db() -> None:
    # Bảng ticket nằm trong cùng schema với query_logs (src/db.py)
    init_schema()


def _insert_attachment(conn, ticket_id: int, filename: str, content_type: str, data: bytes) -> None:
    conn.execute(
        "INSERT INTO attachments (ticket_id, filename, content_type, size_bytes, data) "
        "VALUES (%s, %s, %s, %s, %s)",
        (ticket_id, filename, content_type, len(data), data),
    )


def paused_ticket_id(session_id: str) -> int | None:
    """Trả về ticket đang mở mà bot đang bị tạm dừng vì nhân viên đã trả lời, nếu có."""
    with connect() as conn:
        row = conn.execute(
            "SELECT id FROM tickets WHERE session_id = %s AND status = 'open' AND bot_paused",
            (session_id,),
        ).fetchone()
        return row["id"] if row else None


def add_customer_message(
    ticket_id: int,
    text: str,
    customer_id: int | None = None,
    attachment: tuple[str, str, bytes] | None = None,
) -> int:
    """Ghi tin của khách vào ticket đang bị tạm dừng bot. Bot không trả lời."""
    with connect() as conn:
        conn.execute(
            "INSERT INTO ticket_messages (ticket_id, sender, text) VALUES (%s, 'customer', %s)",
            (ticket_id, text),
        )
        conn.execute(
            "UPDATE tickets SET staff_unread = true, last_activity_at = now(), "
            "customer_id = COALESCE(customer_id, %s) WHERE id = %s",
            (customer_id, ticket_id),
        )
        if attachment is not None:
            filename, content_type, data = attachment
            _insert_attachment(conn, ticket_id, filename, content_type, data)
    return ticket_id


def record_turn(
    session_id: str,
    customer_text: str,
    bot_text: str,
    escalate: bool,
    attachment: tuple[str, str, bytes] | None = None,
    customer_id: int | None = None,
) -> int | None:
    """
    Ghi một lượt hỏi-đáp của bot vào ticket của khách và trả về ticket_id.

    - Ticket đang mở: thêm tin khách và tin bot, đánh dấu chưa đọc.
    - Ticket đã đóng gần nhất: mở lại đúng ticket đó, giữ nguyên lịch sử.
    - Chưa có ticket nào: chỉ tạo mới khi cần nhân viên (escalate) hoặc có ảnh.
    - Trả về None khi không cần ticket (câu hỏi FAQ bình thường, chưa có ticket).
    """
    # Hai yêu cầu cùng lúc có thể cùng tạo ticket; ràng buộc unique làm một bên thất bại,
    # khi đó thử lại để gộp vào ticket vừa được tạo.
    try:
        return _record_turn(session_id, customer_text, bot_text, escalate, attachment, customer_id)
    except pg_errors.UniqueViolation:
        return _record_turn(session_id, customer_text, bot_text, escalate, attachment, customer_id)


def _record_turn(
    session_id: str,
    customer_text: str,
    bot_text: str,
    escalate: bool,
    attachment: tuple[str, str, bytes] | None,
    customer_id: int | None,
) -> int | None:
    with connect() as conn:
        open_ticket = conn.execute(
            "SELECT id FROM tickets WHERE session_id = %s AND status = 'open'",
            (session_id,),
        ).fetchone()

        if open_ticket is not None:
            ticket_id = open_ticket["id"]
        else:
            closed_ticket = conn.execute(
                "SELECT id FROM tickets WHERE session_id = %s AND status = 'closed' "
                "ORDER BY id DESC LIMIT 1",
                (session_id,),
            ).fetchone()
            if closed_ticket is not None:
                # Khách nhắn lại sau khi đóng: mở lại đúng ticket cũ, bot trả lời lại từ đầu
                ticket_id = closed_ticket["id"]
                conn.execute(
                    "UPDATE tickets SET status = 'open', bot_paused = false WHERE id = %s",
                    (ticket_id,),
                )
            else:
                if not escalate and attachment is None:
                    return None
                # Lượt đầu tiên của ticket: câu hỏi và trả lời của bot nằm ở cột tickets
                ticket_id = conn.execute(
                    "INSERT INTO tickets (session_id, question, bot_response, staff_unread, customer_id) "
                    "VALUES (%s, %s, %s, true, %s) RETURNING id",
                    (session_id, customer_text, bot_text, customer_id),
                ).fetchone()["id"]
                if attachment is not None:
                    filename, content_type, data = attachment
                    _insert_attachment(conn, ticket_id, filename, content_type, data)
                return ticket_id

        conn.execute(
            "INSERT INTO ticket_messages (ticket_id, sender, text) VALUES (%s, 'customer', %s), "
            "(%s, 'bot', %s)",
            (ticket_id, customer_text, ticket_id, bot_text),
        )
        # Khách đăng nhập sau khi đã chat thì gắn tài khoản vào ticket
        conn.execute(
            "UPDATE tickets SET staff_unread = true, last_activity_at = now(), "
            "customer_id = COALESCE(customer_id, %s) WHERE id = %s",
            (customer_id, ticket_id),
        )
        if attachment is not None:
            filename, content_type, data = attachment
            _insert_attachment(conn, ticket_id, filename, content_type, data)
        return ticket_id


def get_attachment(attachment_id: int) -> dict | None:
    with connect() as conn:
        return conn.execute(
            "SELECT id, filename, content_type, data FROM attachments WHERE id = %s",
            (attachment_id,),
        ).fetchone()


def list_tickets(status: str | None = None) -> list[dict]:
    # Ticket chưa đọc lên đầu, sau đó theo hoạt động gần nhất.
    # Kèm tên tài khoản để danh sách hiện đúng tên khách (None nếu khách chưa đăng nhập)
    sql = (
        "SELECT t.*, c.full_name AS customer_name, c.email AS customer_email "
        "FROM tickets t LEFT JOIN customers c ON c.id = t.customer_id"
    )
    params: tuple = ()
    if status:
        sql += " WHERE t.status = %s"
        params = (status,)
    sql += " ORDER BY t.staff_unread DESC, t.last_activity_at DESC, t.id DESC"
    with connect() as conn:
        return conn.execute(sql, params).fetchall()


def get_ticket(ticket_id: int) -> dict | None:
    with connect() as conn:
        ticket = conn.execute("SELECT * FROM tickets WHERE id = %s", (ticket_id,)).fetchone()
        if ticket is None:
            return None
        ticket["messages"] = conn.execute(
            "SELECT * FROM ticket_messages WHERE ticket_id = %s ORDER BY id",
            (ticket_id,),
        ).fetchall()
        ticket["customer"] = conn.execute(
            "SELECT c.id, c.email, c.full_name, c.phone FROM customers c WHERE c.id = %s",
            (ticket["customer_id"],),
        ).fetchone()
        # Chỉ trả thông tin ảnh, không kèm dữ liệu nhị phân; ảnh tải qua /api/attachments/{id}
        ticket["attachments"] = conn.execute(
            "SELECT id, filename, content_type, size_bytes, created_at "
            "FROM attachments WHERE ticket_id = %s ORDER BY id",
            (ticket_id,),
        ).fetchall()
        return ticket


def mark_read(ticket_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute("UPDATE tickets SET staff_unread = false WHERE id = %s", (ticket_id,))
        return cur.rowcount > 0


def add_staff_reply(ticket_id: int, text: str) -> bool:
    with connect() as conn:
        # Nhân viên đã trả lời: bot tạm dừng cho đến khi ticket đóng
        cur = conn.execute(
            "UPDATE tickets SET last_activity_at = now(), bot_paused = true WHERE id = %s",
            (ticket_id,),
        )
        if cur.rowcount == 0:
            return False
        conn.execute(
            "INSERT INTO ticket_messages (ticket_id, sender, text) VALUES (%s, 'staff', %s)",
            (ticket_id, text),
        )
        return True


def close_ticket(ticket_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute(
            "UPDATE tickets SET status = 'closed', bot_paused = false WHERE id = %s", (ticket_id,)
        )
        return cur.rowcount > 0


def staff_replies_for_session(session_id: str, after_id: int = 0) -> list[dict]:
    """Trả về các tin nhắn nhân viên gửi cho một phiên chat, sau after_id."""
    sql = """
        SELECT m.id, m.ticket_id, m.text, m.created_at
        FROM ticket_messages m
        JOIN tickets t ON t.id = m.ticket_id
        WHERE t.session_id = %s AND m.sender = 'staff' AND m.id > %s
        ORDER BY m.id
    """
    with connect() as conn:
        return conn.execute(sql, (session_id, after_id)).fetchall()
