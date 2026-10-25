"""
Cấu hình chung cho test.

- Mỗi lần chạy tạo một database Postgres tạm (tên ngẫu nhiên), chạy migration thật, và xóa khi xong.
  Cần Postgres đang chạy: `make up` hoặc `docker compose up -d db`.
- LLM được thay bằng bản giả có luật cố định: test không gọi DeepSeek và không tốn phí.
- Bảng dữ liệu được làm trống trước mỗi test, nên các test không ảnh hưởng nhau.
- Email và SMS không được gửi đi mà được giữ trong `outbox`, để test đọc link xác minh và mã OTP.
"""

import itertools
import json
from pathlib import Path
import re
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
from src.orders import OrderLookupError
from src.router import NEW_MESSAGE_MARKER

# Bản gọi DeepSeek thật của LLMClient, giữ lại trước khi fixture thay bằng bản giả (dùng cho test_llm.py)
REAL_COMPLETE = LLMClient.complete

STAFF_TOKEN = "staff-test-token"
STAFF_HEADERS = {"X-Staff-Token": STAFF_TOKEN}
REVEAL_TOKEN = "reveal-test-token"
TEST_ENCRYPTION_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="  # 32 byte, chỉ dùng cho test
PASSWORD = "Lua-Ngo-Xanh-2026"
CUSTOMER_PHONE = "0901000001"  # số của khách `customer`, là chủ các đơn mẫu (xem FakeOrders)

# Các mục FAQ mà LLM giả chọn
SHIP_FAQ_ID = "faq_003"
HOTLINE_FAQ_ID = "faq_045"
COMPLAINT_FAQ_ID = "faq_049"  # có cờ chuyen_nhan_vien
with open(settings.DATA_FAQ_PATH, encoding="utf-8") as _f:
    FAQ_BY_ID = {i["id"]: i for i in json.load(_f)["faq"]}
SHIP_ANSWER = FAQ_BY_ID[SHIP_FAQ_ID]["tra_loi"]

APP_TABLES = (
    "query_logs, attachments, ticket_messages, tickets, customer_sessions, account_tokens, auth_throttle, customers"
)


def tool_message(name: str, **args) -> dict:
    """Message của assistant có một tool_call, đúng định dạng DeepSeek trả về."""
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
        ],
    }


class FakeOrders:
    """
    Hệ thống đơn hàng giả: dùng đúng 15 đơn mẫu của mock API, che số điện thoại như API thật, và chỉ trả
    đơn đặt bằng số điện thoại được gửi kèm. Để test gọn, mọi đơn mẫu thuộc khách `customer` (CUSTOMER_PHONE),
    trừ OTHER_ORDER thuộc người khác.
    Mã đặc biệt để giả lập lỗi: DH00000500 và FAIL1234 làm hệ thống đơn hàng không phản hồi.
    Ghi lại các mã đã tra (calls) và số điện thoại gửi kèm (phones) để test kiểm tra.
    """

    FAIL_ORDER = "DH00000500"
    FAIL_TRACKING = "FAIL1234"
    OTHER_ORDER, OTHER_TRACKING, OTHER_PHONE = "DH10000012", "OPLUNG7765", "0909999912"

    def __init__(self):
        path = Path(__file__).resolve().parent.parent / "mock_api" / "seed" / "orders.json"
        orders = json.loads(path.read_text(encoding="utf-8"))["orders"]
        for o in orders:
            o["so_dien_thoai"] = self.OTHER_PHONE if o["ma_don_hang"] == self.OTHER_ORDER else CUSTOMER_PHONE
        self.by_code = {o["ma_don_hang"]: o for o in orders}
        self.by_tracking = {o["ma_van_don"]: o for o in orders if o.get("ma_van_don")}
        self.calls = []
        self.phones = []

    @staticmethod
    def _public(order, phone):
        if order is None or order["so_dien_thoai"] != phone:
            return None  # đơn của người khác trông như không có đơn
        return {**order, "so_dien_thoai": order["so_dien_thoai"][:3] + "xxxxxxx"}

    def get_by_code(self, code, phone):
        self.calls.append(code)
        self.phones.append(phone)
        if code == self.FAIL_ORDER:
            raise OrderLookupError("giả lập hệ thống đơn hàng không phản hồi")
        return self._public(self.by_code.get(code), phone)

    def get_by_tracking(self, code, phone):
        self.calls.append(code)
        self.phones.append(phone)
        if code == self.FAIL_TRACKING:
            raise OrderLookupError("giả lập hệ thống đơn hàng không phản hồi")
        return self._public(self.by_tracking.get(code), phone)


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

    patcher = pytest.MonkeyPatch()
    patcher.setattr(settings, "DATABASE_URL", make_conninfo(settings.database_url, dbname=name))
    patcher.setattr(settings, "STAFF_TOKEN", STAFF_TOKEN)
    patcher.setattr(settings, "STAFF_REVEAL_TOKEN", REVEAL_TOKEN)
    patcher.setattr(settings, "DATA_ENCRYPTION_KEY", TEST_ENCRYPTION_KEY)
    patcher.setattr(settings, "COOKIE_SECURE", False)  # TestClient gọi bằng http
    patcher.setattr(settings, "PASSWORD_BREACH_CHECK", False)  # không gọi Have I Been Pwned
    patcher.setattr(LLMClient, "complete", fake_complete)
    yield settings.DATABASE_URL

    patcher.undo()
    drop_database(admin_url, name)


@pytest.fixture(scope="session")
def app(test_database):
    from backend.main import app

    # Vào context để chạy lifespan một lần: migration + nạp engine
    with TestClient(app):
        yield app


@pytest.fixture(autouse=True)
def fake_orders(app):
    """Mọi test dùng hệ thống đơn hàng giả: không gọi mạng, dù .env có đặt ORDER_API_URL."""
    orders = FakeOrders()
    app.state.engine.orders = orders
    return orders


@pytest.fixture(autouse=True)
def clean_tables(app):
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(f"TRUNCATE {APP_TABLES} RESTART IDENTITY CASCADE")
        # Nhật ký kiểm toán chặn TRUNCATE; chỉ test (chủ bảng) mới tắt tạm được trigger để làm trống
        conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_truncate")
        conn.execute("TRUNCATE audit_log RESTART IDENTITY")
        conn.execute("ALTER TABLE audit_log ENABLE TRIGGER audit_log_no_truncate")


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    """Email và SMS đã gửi: danh sách dict {kind, to, subject, body}."""
    from backend import notify

    sent = []
    monkeypatch.setattr(notify, "send_email", lambda to, subject, body: sent.append(
        {"kind": "email", "to": to, "subject": subject, "body": body}))
    monkeypatch.setattr(notify, "send_sms", lambda to, text: sent.append(
        {"kind": "sms", "to": to, "subject": "", "body": text}))
    return sent


@pytest.fixture
def new_client(app):
    """Tạo client mới, mỗi client giữ cookie riêng như một trình duyệt."""
    return lambda: TestClient(app)


@pytest.fixture
def staff(app):
    return TestClient(app, headers=STAFF_HEADERS)


_phones = itertools.count(1)


def last_message(outbox: list, kind: str, to: str) -> str:
    return [m for m in outbox if m["kind"] == kind and m["to"] == to][-1]["body"]


def link_token(body: str) -> str:
    return re.search(r"token=([\w-]+)", body).group(1)


def otp_code(body: str) -> str:
    return re.search(r"\b(\d{6})\b", body).group(1)


def register(
    client: TestClient, email: str, full_name: str = "Khách Test", phone: str | None = None,
    outbox: list | None = None,
) -> dict:
    """
    Đăng ký (đồng ý quyền riêng tư) và đăng nhập. Truyền outbox thì xác minh luôn email và số điện thoại,
    như khách đã mở link trong email và nhập mã OTP.
    """
    phone = phone or f"098{next(_phones):07d}"  # không trùng số của các đơn mẫu
    res = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": full_name, "phone": phone, "password": PASSWORD, "accept_privacy": True},
    )
    assert res.status_code == 201, res.text
    if outbox is not None:
        email = res.json()["customer"]["email"]
        token = link_token(last_message(outbox, "email", email))
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
        code = otp_code(last_message(outbox, "sms", phone))
        assert client.post("/api/auth/phone/verify", json={"code": code}).status_code == 200, "OTP"
    return client.get("/api/auth/me").json()["customer"]


@pytest.fixture
def customer(new_client, outbox):
    """Client đã đăng ký, đăng nhập, xác minh email và số điện thoại (chủ các đơn mẫu)."""
    client = new_client()
    client.info = register(client, "khach@shop.vn", "Nguyễn Văn An", CUSTOMER_PHONE, outbox)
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
