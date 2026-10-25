"""
Cuộc trò chuyện của khách hàng: mỗi tài khoản có đúng một dòng tickets chứa toàn bộ tin nhắn.

Server xác định cuộc trò chuyện theo customer_id của tài khoản đang đăng nhập, không theo dữ liệu
trình duyệt gửi lên, nên khách này không đọc hay ghi được vào cuộc trò chuyện của khách khác.

Trạng thái (cột status):
- bot    : chỉ bot trả lời; nhân viên không thấy trong danh sách.
- open   : cần nhân viên, hoặc nhân viên đang xử lý. Khi nhân viên đã trả lời (bot_paused),
           bot im lặng và mọi tin của khách chỉ đi tới nhân viên.
- closed : nhân viên đã đóng. Tin nhắn mới của khách mở lại chính cuộc trò chuyện này.

Dữ liệu cá nhân trong tin của khách (số điện thoại, email, số thẻ...) được che trước khi lưu: cột text chỉ có
bản đã che, là bản mà nhân viên, ô tìm kiếm và bot nhìn thấy. Bản gốc (đã cắt số thẻ còn 4 số cuối) được mã hóa
vào cột text_encrypted; chỉ người có STAFF_REVEAL_TOKEN mới xem được, và mỗi lần xem được ghi vào nhật ký kiểm toán.
"""

from src import crypto
from src.db import connect
from src.safety import mask_personal_data, redact_card_numbers

_MESSAGE_COLUMNS = "id, sender, text, created_at, (text_encrypted IS NOT NULL) AS has_original"

# Hai tin cùng nội dung của nhân viên trong khoảng này là gửi trùng chứ không phải hai lần trả lời
DUPLICATE_WINDOW_SECONDS = 3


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


def protect_text(ticket_id: int, text: str) -> tuple[str, bytes | None]:
    """(bản đã che để lưu vào text, bản gốc đã mã hóa hoặc None nếu tin không có dữ liệu cá nhân hay chưa có khóa)."""
    masked = mask_personal_data(text)
    if masked == text or not crypto.enabled():
        return masked, None
    return masked, crypto.encrypt(redact_card_numbers(text), f"ticket:{ticket_id}")


def _insert_message(conn, ticket_id: int, sender: str, text: str) -> dict:
    # Tin của bot và nhân viên không che: bot trả lời bằng mẫu cố định, nhân viên có thể cần ghi số hotline
    encrypted = None
    if sender == "customer":
        text, encrypted = protect_text(ticket_id, text)
    return conn.execute(
        f"INSERT INTO ticket_messages (ticket_id, sender, text, text_encrypted) VALUES (%s, %s, %s, %s) "
        f"RETURNING {_MESSAGE_COLUMNS}",
        (ticket_id, sender, text, encrypted),
    ).fetchone()


def reveal_message(message_id: int) -> dict | None:
    """Bản gốc của một tin (số thẻ vẫn chỉ còn 4 số cuối). None nếu không có tin hoặc tin không có bản gốc."""
    with connect() as conn:
        row = conn.execute(
            "SELECT id, ticket_id, text_encrypted FROM ticket_messages WHERE id = %s AND text_encrypted IS NOT NULL",
            (message_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "ticket_id": row["ticket_id"],
        "text": crypto.decrypt(row["text_encrypted"], f"ticket:{row['ticket_id']}"),
    }


def recent_customer_messages(customer_id: int, seconds: int = 60) -> int:
    """Số tin khách đã gửi trong khoảng vừa qua, để giới hạn tần suất chat."""
    with connect() as conn:
        return conn.execute(
            "SELECT count(*) AS n FROM ticket_messages m JOIN tickets t ON t.id = m.ticket_id "
            "WHERE t.customer_id = %s AND m.sender = 'customer' "
            "AND m.created_at > now() - make_interval(secs => %s)",
            (customer_id, seconds),
        ).fetchone()["n"]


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
    escalation_reason: str | None = None,
    notify_staff: bool = True,
) -> dict:
    """
    Ghi một lượt của khách (và câu trả lời của bot, nếu có) vào cuộc trò chuyện.

    needs_staff: lượt này cần nhân viên (khách yêu cầu, câu hỏi nhạy cảm, hoặc có ảnh).
    attachment: (tên file, content type, dữ liệu) của ảnh gửi kèm tin của khách.
    escalation_reason: lý do chuyển nhân viên, hiện cho nhân viên ở đầu cuộc trò chuyện.
    notify_staff: False khi bot đã tự trả lời xong (tra đơn lúc nhân viên đang xử lý): lượt này không làm
    cuộc trò chuyện hiện "chưa đọc", vì nhân viên không cần làm gì.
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
            "UPDATE tickets SET status = %s, last_activity_at = now(), closed_at = NULL, "
            # Chỉ báo chưa đọc khi nhân viên nhìn thấy cuộc trò chuyện (trạng thái open)
            " staff_unread = staff_unread OR %s, "
            # Lần chuyển gần nhất ghi đè lý do cũ; lượt không chuyển thì giữ nguyên
            " escalation_reason = COALESCE(%s, escalation_reason), "
            # Mở lại sau khi đóng: bot trả lời lại từ đầu
            " bot_paused = CASE WHEN status = 'closed' THEN false ELSE bot_paused END "
            "WHERE id = %s",
            (status, status == "open" and notify_staff, escalation_reason if needs_staff else None, ticket_id),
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


def recent_history(customer_id: int, limit: int = 6) -> list[dict]:
    """
    Các tin gần nhất của khách và bot (cũ đến mới) để router hiểu câu hỏi nối tiếp.
    Gọi trước khi ghi tin mới nên không gồm câu đang hỏi. Bỏ tin của nhân viên.
    """
    with connect() as conn:
        rows = conn.execute(
            "SELECT m.sender, m.text FROM ticket_messages m JOIN tickets t ON t.id = m.ticket_id "
            "WHERE t.customer_id = %s AND m.sender IN ('customer', 'bot') "
            "ORDER BY m.created_at DESC, m.id DESC LIMIT %s",
            (customer_id, limit),
        ).fetchall()
    return rows[::-1]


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


def _like_pattern(text: str) -> str:
    """Chuỗi tìm kiếm an toàn cho ILIKE: ký tự % và _ do người dùng gõ chỉ là chữ thường."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def list_tickets(
    status: str | None = None,
    unread: bool = False,
    q: str = "",
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict], int]:
    """
    Danh sách cho nhân viên và tổng số dòng khớp bộ lọc (để phân trang).

    q tìm theo tên, email khách hoặc nội dung bất kỳ tin nhắn nào trong cuộc trò chuyện.
    Tab "Đã đóng" xếp theo lúc đóng; các tab còn lại để chưa đọc lên đầu rồi theo hoạt động gần nhất.
    """
    where, params = [], []
    if status:
        where.append("t.status = %s")
        params.append(status)
    if unread:
        where.append("t.staff_unread")
    q = q.strip()
    if q:
        pattern = _like_pattern(q)
        where.append(
            "(c.full_name ILIKE %s OR c.email ILIKE %s OR EXISTS ("
            "SELECT 1 FROM ticket_messages mq WHERE mq.ticket_id = t.id AND mq.text ILIKE %s))"
        )
        params += [pattern, pattern, pattern]
    where_sql = f" WHERE {' AND '.join(where)}" if where else ""

    order = (
        "t.closed_at DESC NULLS LAST, t.id DESC"
        if status == "closed"
        else "t.staff_unread DESC, t.last_activity_at DESC, t.id DESC"
    )
    sql = f"""
        SELECT t.id, t.session_id, t.customer_id, t.status, t.staff_unread, t.bot_paused,
               t.created_at, t.last_activity_at, t.closed_at,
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
        {where_sql}
        ORDER BY {order}
        LIMIT %s OFFSET %s
    """
    count_sql = (
        "SELECT count(*) AS n FROM tickets t LEFT JOIN customers c ON c.id = t.customer_id"
        + where_sql
    )
    with connect() as conn:
        rows = conn.execute(sql, (*params, limit, offset)).fetchall()
        total = conn.execute(count_sql, params).fetchone()["n"]
    return rows, total


def counts() -> dict:
    """Số cuộc trò chuyện ở mỗi tab của trang nhân viên."""
    with connect() as conn:
        return conn.execute(
            "SELECT count(*) AS all, "
            "       count(*) FILTER (WHERE status = 'bot') AS bot, "
            "       count(*) FILTER (WHERE status = 'open') AS open, "
            "       count(*) FILTER (WHERE staff_unread) AS unread, "
            "       count(*) FILTER (WHERE status = 'closed') AS closed "
            "FROM tickets"
        ).fetchone()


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
        # Nhân viên đã trả lời: cuộc trò chuyện mở (kể cả khi đã đóng trước đó),
        # bot tạm dừng cho đến khi đóng
        cur = conn.execute(
            "UPDATE tickets SET status = 'open', closed_at = NULL, bot_paused = true, "
            "last_activity_at = now() WHERE id = %s",
            (ticket_id,),
        )
        if cur.rowcount == 0:
            return False
        # Gửi trùng (bấm đúp, hai tab, mạng chập chờn gửi lại): cùng nội dung của nhân viên trong vài giây trước
        # thì bỏ qua. UPDATE ở trên đã khóa dòng ticket nên hai yêu cầu đồng thời được xử lý lần lượt, yêu cầu
        # sau thấy tin của yêu cầu trước.
        duplicate = conn.execute(
            "SELECT 1 FROM ticket_messages WHERE ticket_id = %s AND sender = 'staff' AND text = %s "
            "AND created_at > now() - make_interval(secs => %s) LIMIT 1",
            (ticket_id, text, DUPLICATE_WINDOW_SECONDS),
        ).fetchone()
        if duplicate is None:
            _insert_message(conn, ticket_id, "staff", text)
        return True


def close_ticket(ticket_id: int) -> bool:
    """Đóng nhưng không xóa: cuộc trò chuyện chuyển sang tab "Đã đóng" để xem lại hoặc mở lại."""
    with connect() as conn:
        cur = conn.execute(
            "UPDATE tickets SET status = 'closed', closed_at = now(), bot_paused = false, "
            "staff_unread = false WHERE id = %s",
            (ticket_id,),
        )
        return cur.rowcount > 0


def delete_ticket(ticket_id: int) -> str:
    """
    Xóa vĩnh viễn một cuộc trò chuyện cùng toàn bộ tin nhắn và ảnh (ON DELETE CASCADE).

    Xóa luôn nhật ký câu hỏi (query_logs) gắn với khách, vì ở đó cũng có nguyên văn câu hỏi và câu trả lời.
    Dòng log từ trước khi có cột customer_id mà không ghép được với khách thì không xóa được (xem migrations/0005).

    Chỉ xóa được cuộc trò chuyện đã đóng, để không xóa nhầm khách đang được hỗ trợ.
    Trả về "deleted", "not_found" hoặc "not_closed". Lần nhắn sau, khách bắt đầu cuộc trò chuyện mới.
    """
    with connect() as conn:
        row = conn.execute(
            "SELECT status, customer_id FROM tickets WHERE id = %s FOR UPDATE", (ticket_id,)
        ).fetchone()
        if row is None:
            return "not_found"
        if row["status"] != "closed":
            return "not_closed"
        if row["customer_id"] is not None:
            conn.execute("DELETE FROM query_logs WHERE customer_id = %s", (row["customer_id"],))
        conn.execute("DELETE FROM tickets WHERE id = %s", (ticket_id,))
        return "deleted"


def reopen_ticket(ticket_id: int) -> bool:
    """Nhân viên mở lại để tiếp tục hỗ trợ. Bot vẫn trả lời cho đến khi nhân viên nhắn."""
    with connect() as conn:
        cur = conn.execute(
            "UPDATE tickets SET status = 'open', closed_at = NULL, last_activity_at = now() "
            "WHERE id = %s",
            (ticket_id,),
        )
        return cur.rowcount > 0
