"""
Cấu hình chung cho test.

- Mỗi lần chạy tạo một database Postgres tạm (tên ngẫu nhiên), chạy migration thật, và xóa khi xong.
  Cần Postgres đang chạy: `make up` hoặc `docker compose up -d db`.
- LLM được thay bằng bản giả có luật cố định: test không gọi DeepSeek và không tốn phí.
- Bảng dữ liệu được làm trống trước mỗi test, nên các test không ảnh hưởng nhau.
"""

import json
import struct
import uuid
import zlib

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from src.config import settings
from src.llm import LLMClient, LLMError
from src.router import NEW_MESSAGE_MARKER

# Bản gọi DeepSeek thật của LLMClient, giữ lại trước khi fixture thay bằng bản giả (dùng cho test_llm.py)
REAL_COMPLETE = LLMClient.complete

STAFF_TOKEN = "staff-test-token"
STAFF_HEADERS = {"X-Staff-Token": STAFF_TOKEN}
PASSWORD = "matkhau123"

# Các mục FAQ mà LLM giả chọn
SHIP_FAQ_ID = "faq_003"
HOTLINE_FAQ_ID = "faq_045"
COMPLAINT_FAQ_ID = "faq_049"  # có cờ chuyen_nhan_vien
with open(settings.DATA_FAQ_PATH, encoding="utf-8") as _f:
    FAQ_BY_ID = {i["id"]: i for i in json.load(_f)["faq"]}
SHIP_ANSWER = FAQ_BY_ID[SHIP_FAQ_ID]["tra_loi"]

APP_TABLES = "query_logs, attachments, ticket_messages, tickets, customer_sessions, customers"


def tool_message(name: str, **args) -> dict:
    """Message của assistant có một tool_call, đúng định dạng DeepSeek trả về."""
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
        ],
    }


def fake_complete(self, system: str, user: str, tools=None) -> dict:
    """Thay cho LLM router: chọn công cụ theo từ khóa trong tin nhắn mới của khách (bỏ qua phần lịch sử)."""
    query = user.rsplit(NEW_MESSAGE_MARKER, 1)[-1].lower()
    if "#llm-error" in query:
        raise LLMError("giả lập mất mạng")
    if "#no-tool" in query:
        return {"role": "assistant", "content": SHIP_FAQ_ID}
    if "#bad-faq" in query:
        return tool_message("tra_loi_faq", ma="faq_999")
    if "#unknown-tool" in query:
        return tool_message("xoa_du_lieu")
    if "khiếu nại" in query:
        return tool_message("tra_loi_faq", ma=COMPLAINT_FAQ_ID)
    if "hotline" in query:
        return tool_message("tra_loi_faq", ma=HOTLINE_FAQ_ID)
    if "nhân viên" in query:
        return tool_message("chuyen_nhan_vien", ly_do="Khách muốn gặp người thật")
    if "mấy giờ" in query:
        return tool_message("xem_gio")
    if "giao hàng" in query or "ship" in query:
        return tool_message("tra_loi_faq", ma=SHIP_FAQ_ID)
    return tool_message("ngoai_pham_vi")


def create_database(admin_url: str, name: str) -> None:
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


def drop_database(admin_url: str, name: str) -> None:
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture(scope="session")
def admin_url() -> str:
    return make_conninfo(settings.database_url, dbname="postgres")


@pytest.fixture(scope="session", autouse=True)
def test_database(admin_url):
    name = f"cs_test_{uuid.uuid4().hex[:10]}"
    try:
        create_database(admin_url, name)
    except psycopg.OperationalError as err:
        pytest.exit(f"Không kết nối được Postgres để chạy test ({err}). Hãy chạy `make up` trước.", 2)

    original = (settings.DATABASE_URL, settings.STAFF_TOKEN)
    settings.DATABASE_URL = make_conninfo(settings.database_url, dbname=name)
    settings.STAFF_TOKEN = STAFF_TOKEN
    patcher = pytest.MonkeyPatch()
    patcher.setattr(LLMClient, "complete", fake_complete)
    yield settings.DATABASE_URL

    patcher.undo()
    settings.DATABASE_URL, settings.STAFF_TOKEN = original
    drop_database(admin_url, name)


@pytest.fixture(scope="session")
def app(test_database):
    from backend.main import app

    # Vào context để chạy lifespan một lần: migration + nạp engine
    with TestClient(app):
        yield app


@pytest.fixture(autouse=True)
def clean_tables(app):
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(f"TRUNCATE {APP_TABLES} RESTART IDENTITY CASCADE")


@pytest.fixture
def new_client(app):
    """Tạo client mới, mỗi client giữ cookie riêng như một trình duyệt."""
    return lambda: TestClient(app)


@pytest.fixture
def staff(app):
    return TestClient(app, headers=STAFF_HEADERS)


def register(client: TestClient, email: str, full_name: str = "Khách Test") -> dict:
    res = client.post(
        "/api/auth/register", json={"email": email, "full_name": full_name, "password": PASSWORD}
    )
    assert res.status_code == 201, res.text
    return res.json()["customer"]


@pytest.fixture
def customer(new_client):
    """Client đã đăng ký và đăng nhập."""
    client = new_client()
    client.info = register(client, "khach@shop.vn", "Nguyễn Văn An")
    return client


def png_bytes(color=(200, 80, 60)) -> bytes:
    """Ảnh PNG 1x1 hợp lệ, tạo bằng thư viện chuẩn để test không cần thêm thư viện ảnh."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)  # 1x1, RGB 8 bit
    pixels = zlib.compress(b"\x00" + bytes(color))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def ticket_of(client: TestClient, staff: TestClient) -> dict:
    """Cuộc trò chuyện của khách, xem từ phía nhân viên."""
    tickets = staff.get("/api/staff/tickets").json()["tickets"]
    mine = [t for t in tickets if t["customer_id"] == client.info["id"]]
    assert len(mine) == 1, mine
    return staff.get(f"/api/staff/tickets/{mine[0]['id']}").json()
