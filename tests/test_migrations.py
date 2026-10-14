import uuid

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from src.config import settings
from src.migrate import MIGRATIONS_DIR, run_migrations
from tests.conftest import create_database, drop_database


def test_running_again_applies_nothing():
    assert run_migrations() == []


@pytest.fixture
def legacy_db(admin_url, monkeypatch):
    """Database ở trạng thái trước migration 0002, với dữ liệu giống dữ liệu thật đã có."""
    name = f"cs_legacy_{uuid.uuid4().hex[:10]}"
    create_database(admin_url, name)
    url = make_conninfo(settings.database_url, dbname=name)
    with psycopg.connect(url) as conn:
        conn.execute((MIGRATIONS_DIR / "0001_baseline.sql").read_text(encoding="utf-8"))
        conn.execute(
            "CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now());"
            "INSERT INTO schema_migrations (version) VALUES ('0001_baseline');"
            "INSERT INTO customers (id, email, full_name, password_hash) VALUES (1, 'an@shop.vn', 'An', 'x');"
            # Ticket của khách chưa đăng nhập: giữ nguyên để tra cứu
            "INSERT INTO tickets (id, session_id, question, bot_response, status, created_at)"
            " VALUES (1, 'guest', 'câu của khách vãng lai', 'bot trả lời', 'closed', '2026-10-01 10:00+07');"
            # Hai ticket của cùng một khách: cần gộp thành một
            "INSERT INTO tickets (id, session_id, customer_id, question, bot_response, status, created_at, last_activity_at)"
            " VALUES (2, 's1', 1, 'tôi muốn gặp nhân viên', 'đã chuyển nhân viên', 'closed',"
            "         '2026-10-02 10:00+07', '2026-10-02 10:01+07');"
            "INSERT INTO ticket_messages (ticket_id, sender, text, created_at)"
            " VALUES (2, 'staff', 'chào bạn', '2026-10-02 10:01+07');"
            "INSERT INTO tickets (id, session_id, customer_id, question, bot_response, status, bot_paused,"
            "                     staff_unread, created_at, last_activity_at)"
            " VALUES (3, 's1', 1, '[Khách gửi ảnh]', 'đã nhận ảnh', 'open', true, true,"
            "         '2026-10-03 10:00+07', '2026-10-03 10:00+07');"
            "INSERT INTO attachments (ticket_id, filename, content_type, size_bytes, data, created_at)"
            " VALUES (3, 'a.png', 'image/png', 3, 'abc', '2026-10-03 10:00+07');"
            # Log cũ: một dòng ghép được với tin nhắn của khách 1, một dòng không ghép được
            "INSERT INTO query_logs (id, created_at, query, source, response) VALUES"
            " (1, '2026-10-02 10:00:02+07', 'tôi muốn gặp nhân viên', 'ESCALATE_TO_HUMAN', 'x'),"
            " (2, '2026-10-02 12:00:00+07', 'câu lạ không có tin nhắn tương ứng', 'OUT_OF_SCOPE', 'y');"
        )
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    yield url
    drop_database(admin_url, name)


def test_0005_links_old_logs_to_customers_when_unambiguous(legacy_db):
    run_migrations()
    with psycopg.connect(legacy_db) as conn:
        rows = conn.execute(
            "SELECT id, customer_id, route, faq_id, router_error FROM query_logs ORDER BY id"
        ).fetchall()
    # Dòng 1 ghép được với tin của khách 1; dòng 2 không ghép được nên không có chủ. Cột mới của log cũ để trống.
    assert rows == [(1, 1, None, None, None), (2, None, None, None, None)]


def test_0002_merges_tickets_and_moves_first_messages(legacy_db):
    assert run_migrations()[:2] == ["0002_conversation_per_account", "0003_ticket_closed_at"]
    assert run_migrations() == []  # chạy lại không áp dụng gì thêm

    with psycopg.connect(legacy_db) as conn:
        tickets = conn.execute(
            "SELECT id, customer_id, status, bot_paused, staff_unread FROM tickets ORDER BY id"
        ).fetchall()
        # Khách 1 còn đúng một cuộc trò chuyện: giữ ticket đang mở (#3)
        assert tickets == [(1, None, "closed", False, False), (3, 1, "open", True, True)]
        # 0003: cuộc trò chuyện đã đóng từ trước có thời điểm đóng, cuộc đang mở thì không
        closed_at = dict(conn.execute("SELECT id, closed_at IS NOT NULL FROM tickets").fetchall())
        assert closed_at == {1: True, 3: False}

        messages = conn.execute(
            "SELECT sender, text FROM ticket_messages WHERE ticket_id = 3 ORDER BY created_at, id"
        ).fetchall()
        assert messages == [
            ("customer", "tôi muốn gặp nhân viên"),
            ("bot", "đã chuyển nhân viên"),
            ("staff", "chào bạn"),
            ("customer", "[Khách gửi ảnh]"),
            ("bot", "đã nhận ảnh"),
        ]

        # Ảnh cũ được gắn vào đúng tin của khách gửi cùng lúc
        linked = conn.execute(
            "SELECT m.text FROM attachments a JOIN ticket_messages m ON m.id = a.message_id"
        ).fetchone()
        assert linked == ("[Khách gửi ảnh]",)

        guest = conn.execute("SELECT sender FROM ticket_messages WHERE ticket_id = 1 ORDER BY created_at").fetchall()
        assert guest == [("customer",), ("bot",)]

        columns = {r[0] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'tickets'"
        )}
        assert "question" not in columns and "bot_response" not in columns

        # Ràng buộc mới: không thể tạo cuộc trò chuyện thứ hai cho cùng tài khoản
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute("INSERT INTO tickets (customer_id) VALUES (1)")
