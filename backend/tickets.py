"""
Cuộc trò chuyện của khách hàng: mỗi tài khoản có đúng một dòng tickets chứa toàn bộ tin nhắn.

Server xác định cuộc trò chuyện theo customer_id của tài khoản đang đăng nhập, không theo dữ liệu
trình duyệt gửi lên, nên khách này không đọc hay ghi được vào cuộc trò chuyện của khách khác.

Trạng thái (cột status):
- bot    : chỉ bot trả lời; nhân viên không thấy trong danh sách.
- open   : cần nhân viên, hoặc nhân viên đang xử lý. Khi nhân viên đã trả lời (bot_paused),
           bot im lặng và mọi tin của khách chỉ đi tới nhân viên.
- closed : nhân viên đã đóng. Tin nhắn mới của khách mở lại chính cuộc trò chuyện này.
"""

from src.db import connect

_MESSAGE_COLUMNS = "id, sender, text, created_at"


def _with_attachments(conn, messages: list[dict]) -> list[dict]:
    """Gắn danh sách ảnh (chỉ thông tin, không kèm dữ liệu) vào từng tin nhắn."""
    by_message: dict[int, list[dict]] = {}
    if messages:
        rows = conn.execute(
            "SELECT id, message_id, filename, content_type FROM attachments "
            "WHERE message_id = ANY(%s) ORDER BY id",
            ([m["id"] for m in messages],),
        ).fetchall()
        for row in rows:
            by_message.setdefault(row.pop("message_id"), []).append(row)
    for m in messages:
        m["attachments"] = by_message.get(m["id"], [])
    return messages


def _lock_conversation(conn, customer_id: int) -> dict:
    """Lấy (hoặc tạo) cuộc trò chuyện của khách và khóa dòng đến hết transaction."""
    query = "SELECT id, status, bot_paused FROM tickets WHERE customer_id = %s FOR UPDATE"
    row = conn.execute(query, (customer_id,)).fetchone()
    if row is None:
        # ON CONFLICT: hai yêu cầu đầu tiên cùng lúc chỉ tạo một dòng
        conn.execute(
            "INSERT INTO tickets (customer_id, status) VALUES (%s, 'bot') "
            "ON CONFLICT (customer_id) DO NOTHING",
            (customer_id,),
        )
        row = conn.execute(query, (customer_id,)).fetchone()
    return row


def _insert_message(conn, ticket_id: int, sender: str, text: str) -> dict:
    return conn.execute(
        f"INSERT INTO ticket_messages (ticket_id, sender, text) VALUES (%s, %s, %s) "
        f"RETURNING {_MESSAGE_COLUMNS}",
        (ticket_id, sender, text),
    ).fetchone()


def is_bot_paused(customer_id: int) -> bool:
    """True khi nhân viên đang xử lý cuộc trò chuyện của khách, nên bot không được trả lời."""
    with connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM tickets WHERE customer_id = %s AND status = 'open' AND bot_paused",
            (customer_id,),
        ).fetchone()
        return row is not None


def add_turn(
    customer_id: int,
    customer_text: str,
    bot_text: str | None = None,
    needs_staff: bool = False,
    attachment: tuple[str, str, bytes] | None = None,
) -> dict:
    """
    Ghi một lượt của khách (và câu trả lời của bot, nếu có) vào cuộc trò chuyện.

    needs_staff: lượt này cần nhân viên (khách yêu cầu, câu hỏi nhạy cảm, hoặc có ảnh).
    attachment: (tên file, content type, dữ liệu) của ảnh gửi kèm tin của khách.
    Trả về trạng thái mới và các tin vừa ghi, để giao diện hiển thị ngay.
    """
    with connect() as conn:
        conv = _lock_conversation(conn, customer_id)
        ticket_id = conv["id"]

        # Đã đóng thì mở lại chính cuộc trò chuyện này; cần nhân viên thì chuyển sang open
        if conv["status"] == "closed" or needs_staff:
            status = "open"
        else:
            status = conv["status"]

        new_messages = [_insert_message(conn, ticket_id, "customer", customer_text)]
        if attachment is not None:
            filename, content_type, data = attachment
            conn.execute(
                "INSERT INTO attachments (ticket_id, message_id, filename, content_type, size_bytes, data) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (ticket_id, new_messages[0]["id"], filename, content_type, len(data), data),
            )
        if bot_text:
            new_messages.append(_insert_message(conn, ticket_id, "bot", bot_text))

        conn.execute(
            "UPDATE tickets SET status = %s, last_activity_at = now(), "
            # Chỉ báo chưa đọc khi nhân viên nhìn thấy cuộc trò chuyện (trạng thái open)
            " staff_unread = staff_unread OR %s, "
            # Mở lại sau khi đóng: bot trả lời lại từ đầu
            " bot_paused = CASE WHEN status = 'closed' THEN false ELSE bot_paused END "
            "WHERE id = %s",
            (status, status == "open", ticket_id),
        )
        return {
            "ticket_id": ticket_id,
            "status": status,
            "messages": _with_attachments(conn, new_messages),
        }


def history(customer_id: int, after_id: int = 0) -> list[dict]:
    """Tin nhắn trong cuộc trò chuyện của khách, sau after_id (0 là toàn bộ lịch sử)."""
    with connect() as conn:
        messages = conn.execute(
            "SELECT m.id, m.sender, m.text, m.created_at "
            "FROM ticket_messages m JOIN tickets t ON t.id = m.ticket_id "
            "WHERE t.customer_id = %s AND m.id > %s "
            "ORDER BY m.created_at, m.id",
            (customer_id, after_id),
        ).fetchall()
        return _with_attachments(conn, messages)


def get_attachment(attachment_id: int, customer_id: int | None = None) -> dict | None:
    """Lấy ảnh. Truyền customer_id để chỉ trả ảnh thuộc cuộc trò chuyện của khách đó."""
    sql = (
        "SELECT a.id, a.filename, a.content_type, a.data "
        "FROM attachments a JOIN tickets t ON t.id = a.ticket_id WHERE a.id = %s"
    )
    params: tuple = (attachment_id,)
    if customer_id is not None:
        sql += " AND t.customer_id = %s"
        params = (attachment_id, customer_id)
    with connect() as conn:
        return conn.execute(sql, params).fetchone()


def list_tickets(status: str | None = None) -> list[dict]:
    """Danh sách cho nhân viên: chưa đọc lên đầu, kèm tên khách và tin gần nhất của khách."""
    sql = """
        SELECT t.id, t.session_id, t.customer_id, t.status, t.staff_unread, t.bot_paused,
               t.created_at, t.last_activity_at,
               c.full_name AS customer_name, c.email AS customer_email,
               last_msg.preview
        FROM tickets t
        LEFT JOIN customers c ON c.id = t.customer_id
        LEFT JOIN LATERAL (
            SELECT COALESCE(NULLIF(m.text, ''), '[Ảnh]') AS preview
            FROM ticket_messages m
            WHERE m.ticket_id = t.id AND m.sender = 'customer'
            ORDER BY m.created_at DESC, m.id DESC
            LIMIT 1
        ) last_msg ON true
    """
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
        ticket["messages"] = _with_attachments(
            conn,
            conn.execute(
                f"SELECT {_MESSAGE_COLUMNS} FROM ticket_messages WHERE ticket_id = %s "
                "ORDER BY created_at, id",
                (ticket_id,),
            ).fetchall(),
        )
        ticket["customer"] = conn.execute(
            "SELECT id, email, full_name, phone FROM customers WHERE id = %s",
            (ticket["customer_id"],),
        ).fetchone()
        return ticket


def mark_read(ticket_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute("UPDATE tickets SET staff_unread = false WHERE id = %s", (ticket_id,))
        return cur.rowcount > 0


def add_staff_reply(ticket_id: int, text: str) -> bool:
    with connect() as conn:
        # Nhân viên đã trả lời: bot tạm dừng cho đến khi đóng
        cur = conn.execute(
            "UPDATE tickets SET last_activity_at = now(), bot_paused = true WHERE id = %s",
            (ticket_id,),
        )
        if cur.rowcount == 0:
            return False
        _insert_message(conn, ticket_id, "staff", text)
        return True


def close_ticket(ticket_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute(
            "UPDATE tickets SET status = 'closed', bot_paused = false, staff_unread = false "
            "WHERE id = %s",
            (ticket_id,),
        )
        return cur.rowcount > 0
