"""
API cho giao diện khách hàng và nhân viên.

Chạy từ thư mục gốc dự án:
    ./.venv/bin/uvicorn backend.main:app --reload --port 8000
"""

import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend import audit, throttle, tickets
from backend.attachments import MAX_IMAGE_BYTES, safe_filename, sniff_image_type
from backend.auth_routes import (
    can_look_up_orders, client_ip, require_consent, require_customer, router as auth_router, too_many,
)
from src.config import settings
from src.crypto import DecryptError
from src.engine import ChatbotEngine
from src.migrate import run_migrations
from src.safety import mask_personal_data

ESCALATE = "ESCALATE_TO_HUMAN"
HANDOFF = "STAFF_HANDOFF"  # khách nhắn khi nhân viên đang xử lý; bot không trả lời
IMAGE_ESCALATE_MESSAGE = (
    "Mình đã nhận ảnh của bạn và chuyển cho nhân viên xem. "
    "Bạn vui lòng chờ trong giây lát."
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Cập nhật schema trước, rồi nạp model một lần, dùng chung cho mọi request
    run_migrations()
    app.state.engine = ChatbotEngine()
    yield


app = FastAPI(title="Customer Support Bot API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # địa chỉ dev của Vite
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)


@app.middleware("http")
async def no_store(request: Request, call_next):
    """Trình duyệt và proxy không được lưu bản sao câu trả lời API (có tin nhắn và dữ liệu cá nhân)."""
    response = await call_next(request)
    if request.url.path.startswith("/api/") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# ---------- Schemas ----------

class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


class AttachmentOut(BaseModel):
    id: int
    filename: str
    content_type: str


class MessageOut(BaseModel):
    id: int
    sender: str  # customer | bot | staff
    text: str
    created_at: datetime
    attachments: list[AttachmentOut] = []


class ChatOut(BaseModel):
    source: str
    status: str  # trạng thái cuộc trò chuyện: bot | open | closed
    messages: list[MessageOut]  # tin vừa ghi: tin của khách, và tin của bot nếu bot trả lời


class HistoryOut(BaseModel):
    messages: list[MessageOut]


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


# ---------- Khách hàng ----------
# Mọi endpoint xác định cuộc trò chuyện theo tài khoản đang đăng nhập, không nhận mã từ trình duyệt.

def _log(query: str, source: str, response: str, start: float, customer_id: int) -> None:
    app.state.engine.logger.log(
        query=query,
        source=source,
        confidence=None,
        response=response,
        latency_ms=round((time.time() - start) * 1000, 2),
        route="staff_handoff" if source == HANDOFF else "image",
        customer_id=customer_id,
    )


def require_chat_customer(customer: dict = Depends(require_consent)) -> dict:
    """Khách đã đăng nhập, đã đồng ý quyền riêng tư, và chưa gửi quá CHAT_MAX_PER_MINUTE tin trong một phút."""
    if tickets.recent_customer_messages(customer["id"]) >= settings.CHAT_MAX_PER_MINUTE:
        raise HTTPException(
            status_code=429, detail="Bạn gửi tin hơi nhanh. Vui lòng chờ một chút rồi gửi tiếp.",
            headers={"Retry-After": "60"},
        )
    return customer


def _owner_phone(customer: dict) -> str | None:
    return customer["phone"] if can_look_up_orders(customer) else None


@app.post("/api/chat", response_model=ChatOut)
def chat(body: ChatIn, customer: dict = Depends(require_chat_customer)):
    start = time.time()
    if tickets.is_bot_paused(customer["id"]):
        # Nhân viên đang xử lý. Bot chỉ chen vào để tra đơn (việc nó làm chắc chắn đúng, giảm việc cho nhân viên);
        # lượt đó không báo "chưa đọc" vì nhân viên không cần làm gì. Mọi tin khác chỉ đi tới nhân viên.
        answer = app.state.engine.answer_order_during_handoff(
            body.message,
            history=tickets.recent_history(customer["id"]),
            customer_id=customer["id"],
            owner_phone=_owner_phone(customer),
        )
        if answer is not None:
            turn = tickets.add_turn(
                customer["id"], body.message, bot_text=answer["response"], notify_staff=False
            )
            return ChatOut(source=answer["source"], status=turn["status"], messages=turn["messages"])

        turn = tickets.add_turn(customer["id"], body.message)
        _log(body.message, HANDOFF, "", start, customer["id"])
        return ChatOut(source=HANDOFF, status=turn["status"], messages=turn["messages"])

    # Vài tin gần nhất giúp router hiểu câu hỏi nối tiếp; lấy trước khi ghi tin mới nên không gồm câu đang hỏi
    result = app.state.engine.process_query(
        body.message,
        history=tickets.recent_history(customer["id"]),
        customer_id=customer["id"],
        owner_phone=_owner_phone(customer),
    )
    turn = tickets.add_turn(
        customer["id"],
        body.message,
        bot_text=result["response"],
        needs_staff=result["source"] == ESCALATE,
        escalation_reason=result["reason"],
    )
    return ChatOut(source=result["source"], status=turn["status"], messages=turn["messages"])


@app.post("/api/chat/image", response_model=ChatOut)
async def chat_image(
    message: str = Form(default="", max_length=1000),
    file: UploadFile = File(...),
    customer: dict = Depends(require_chat_customer),
):
    """Khách gửi ảnh: bot không đọc được ảnh nên chuyển cho nhân viên xem."""
    start = time.time()
    data = await file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Ảnh vượt quá 5 MB")
    content_type = sniff_image_type(data)
    if content_type is None:
        raise HTTPException(status_code=415, detail="Chỉ nhận ảnh JPEG, PNG, GIF hoặc WebP")

    text = message.strip()
    attachment = (safe_filename(file.filename), content_type, data)
    paused = tickets.is_bot_paused(customer["id"])
    bot_text = None if paused else IMAGE_ESCALATE_MESSAGE
    turn = tickets.add_turn(
        customer["id"],
        text,
        bot_text=bot_text,
        needs_staff=True,
        attachment=attachment,
        escalation_reason="Khách gửi ảnh",
    )
    source = HANDOFF if paused else ESCALATE
    _log(text or "[Khách gửi ảnh]", source, bot_text or "", start, customer["id"])
    return ChatOut(source=source, status=turn["status"], messages=turn["messages"])


@app.get("/api/chat/messages", response_model=HistoryOut)
def chat_messages(after_id: int = 0, customer: dict = Depends(require_customer)):
    """Lịch sử trò chuyện của khách. after_id > 0 để chỉ lấy tin mới (ví dụ tin nhân viên)."""
    return HistoryOut(messages=tickets.history(customer["id"], after_id))


def _image_response(att: dict | None) -> Response:
    if att is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh")
    return Response(
        content=bytes(att["data"]),
        media_type=att["content_type"],
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.get("/api/chat/attachments/{attachment_id}")
def customer_attachment(attachment_id: int, customer: dict = Depends(require_customer)):
    """Khách chỉ xem được ảnh trong cuộc trò chuyện của chính mình."""
    return _image_response(tickets.get_attachment(attachment_id, customer_id=customer["id"]))


# ---------- Nhân viên ----------

STAFF_MAX_FAILURES = 10  # sai mật khẩu nhân viên từ một IP thì khóa tạm IP đó


def _token_ok(given: str | None, expected: str) -> bool:
    return bool(given) and secrets.compare_digest(given.encode(), expected.encode())


def require_staff(request: Request, x_staff_token: str | None = Header(default=None)) -> audit.Actor:
    """
    Nhân viên dùng chung một mật khẩu, nên nhật ký kiểm toán chỉ biết "nhân viên" và IP, không biết người nào.
    Dò mật khẩu: sai STAFF_MAX_FAILURES lần từ một IP thì khóa IP đó LOGIN_LOCK_MINUTES phút.
    """
    if not settings.STAFF_TOKEN:
        raise HTTPException(status_code=503, detail="Chưa cấu hình STAFF_TOKEN trong .env")
    key = f"staff-ip:{client_ip(request)}"
    wait = throttle.retry_after(key)
    if wait:
        raise too_many(wait)
    actor = audit.Actor("staff", label="nhân viên (mật khẩu chung)", ip=client_ip(request),
                        user_agent=request.headers.get("user-agent"))
    if not _token_ok(x_staff_token, settings.STAFF_TOKEN):
        locked = throttle.hit(key, STAFF_MAX_FAILURES, settings.LOGIN_LOCK_MINUTES)
        audit.record("staff.login_failed", audit.Actor("anonymous", ip=actor.ip, user_agent=actor.user_agent),
                     details={"locked": locked})
        if locked:
            raise too_many(settings.LOGIN_LOCK_MINUTES * 60)
        raise HTTPException(status_code=401, detail="Sai mật khẩu nhân viên")
    return actor


@app.get("/api/staff/login")
def staff_login(actor: audit.Actor = Depends(require_staff)):
    throttle.reset(f"staff-ip:{actor.ip}")
    audit.record("staff.login", actor)
    return {"ok": True}


@app.get("/api/staff/tickets")
def list_tickets(
    status: Literal["bot", "open", "closed"] | None = None,
    unread: bool = False,
    q: str = Query(default="", max_length=100),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: audit.Actor = Depends(require_staff),
):
    if q.strip():
        audit.record_view("staff.search", actor, "search", mask_personal_data(q.strip()))
    rows, total = tickets.list_tickets(status, unread=unread, q=q, limit=limit, offset=offset)
    return {"tickets": rows, "total": total, "counts": tickets.counts()}


@app.get("/api/staff/tickets/{ticket_id}")
def get_ticket(ticket_id: int, actor: audit.Actor = Depends(require_staff)):
    ticket = tickets.get_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    audit.record_view("staff.view_ticket", actor, "ticket", ticket_id)
    return ticket


@app.get("/api/staff/attachments/{attachment_id}")
def staff_attachment(attachment_id: int, actor: audit.Actor = Depends(require_staff)):
    response = _image_response(tickets.get_attachment(attachment_id))
    audit.record_view("staff.view_attachment", actor, "attachment", attachment_id)
    return response


@app.post("/api/staff/messages/{message_id}/reveal")
def reveal_message(
    message_id: int,
    actor: audit.Actor = Depends(require_staff),
    x_reveal_token: str | None = Header(default=None),
):
    """
    Xem bản gốc của một tin đã bị che dữ liệu cá nhân. Cần thêm mật khẩu riêng STAFF_REVEAL_TOKEN (ví dụ chỉ
    quản lý có), sai nhiều lần thì khóa IP; mỗi lần xem, kể cả lần bị từ chối, đều ghi vào nhật ký kiểm toán.
    Số thẻ không bao giờ có trong bản gốc (chỉ còn 4 số cuối).
    """
    if not settings.STAFF_REVEAL_TOKEN:
        raise HTTPException(status_code=403, detail="Chưa bật quyền xem bản gốc (STAFF_REVEAL_TOKEN)")
    key = f"reveal-ip:{actor.ip}"
    wait = throttle.retry_after(key)
    if wait:
        raise too_many(wait)
    if not _token_ok(x_reveal_token, settings.STAFF_REVEAL_TOKEN):
        locked = throttle.hit(key, settings.LOGIN_MAX_FAILURES, settings.LOGIN_LOCK_MINUTES)
        audit.record("staff.reveal_denied", actor, "message", message_id, {"locked": locked})
        raise HTTPException(status_code=403, detail="Sai mật khẩu xem bản gốc")
    try:
        found = tickets.reveal_message(message_id)
    except DecryptError as err:
        audit.record("staff.reveal_failed", actor, "message", message_id, {"error": str(err)})
        raise HTTPException(status_code=500, detail="Không giải mã được bản gốc (sai khóa hoặc dữ liệu bị sửa)")
    if found is None:
        raise HTTPException(status_code=404, detail="Tin này không có bản gốc")
    audit.record("staff.reveal_message", actor, "message", message_id, {"ticket_id": found["ticket_id"]})
    return found


@app.post("/api/staff/tickets/{ticket_id}/read")
def mark_read(ticket_id: int, actor: audit.Actor = Depends(require_staff)):
    if not tickets.mark_read(ticket_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    return {"ok": True}


@app.post("/api/staff/tickets/{ticket_id}/reply")
def reply(ticket_id: int, body: ReplyIn, actor: audit.Actor = Depends(require_staff)):
    if not tickets.add_staff_reply(ticket_id, body.text):
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    audit.record("staff.reply", actor, "ticket", ticket_id, {"length": len(body.text)})
    return {"ok": True}


@app.delete("/api/staff/tickets/{ticket_id}")
def delete(ticket_id: int, actor: audit.Actor = Depends(require_staff)):
    """Xóa vĩnh viễn một cuộc trò chuyện đã đóng, kèm tin nhắn và ảnh. Nhật ký kiểm toán vẫn giữ dấu vết."""
    result = tickets.delete_ticket(ticket_id)
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    if result == "not_closed":
        raise HTTPException(status_code=409, detail="Chỉ xóa được cuộc trò chuyện đã đóng. Hãy đóng ticket trước.")
    audit.record("staff.delete_ticket", actor, "ticket", ticket_id)
    return {"ok": True}


@app.post("/api/staff/tickets/{ticket_id}/reopen")
def reopen(ticket_id: int, actor: audit.Actor = Depends(require_staff)):
    if not tickets.reopen_ticket(ticket_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    audit.record("staff.reopen_ticket", actor, "ticket", ticket_id)
    return {"ok": True}


@app.post("/api/staff/tickets/{ticket_id}/close")
def close(ticket_id: int, actor: audit.Actor = Depends(require_staff)):
    if not tickets.close_ticket(ticket_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    audit.record("staff.close_ticket", actor, "ticket", ticket_id)
    return {"ok": True}
