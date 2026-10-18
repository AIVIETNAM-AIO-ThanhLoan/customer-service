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

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend import tickets
from backend.attachments import MAX_IMAGE_BYTES, safe_filename, sniff_image_type
from backend.auth_routes import require_customer, router as auth_router
from src.config import settings
from src.engine import ChatbotEngine
from src.migrate import run_migrations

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


@app.post("/api/chat", response_model=ChatOut)
def chat(body: ChatIn, customer: dict = Depends(require_customer)):
    start = time.time()
    if tickets.is_bot_paused(customer["id"]):
        # Nhân viên đang xử lý. Bot chỉ chen vào để tra đơn (việc nó làm chắc chắn đúng, giảm việc cho nhân viên);
        # lượt đó không báo "chưa đọc" vì nhân viên không cần làm gì. Mọi tin khác chỉ đi tới nhân viên.
        answer = app.state.engine.answer_order_during_handoff(
            body.message,
            history=tickets.recent_history(customer["id"]),
            customer_id=customer["id"],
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
    customer: dict = Depends(require_customer),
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

def require_staff(x_staff_token: str | None = Header(default=None)) -> None:
    if not settings.STAFF_TOKEN:
        raise HTTPException(status_code=503, detail="Chưa cấu hình STAFF_TOKEN trong .env")
    if not x_staff_token or not secrets.compare_digest(x_staff_token, settings.STAFF_TOKEN):
        raise HTTPException(status_code=401, detail="Sai mật khẩu nhân viên")


@app.get("/api/staff/login", dependencies=[Depends(require_staff)])
def staff_login():
    return {"ok": True}


@app.get("/api/staff/tickets", dependencies=[Depends(require_staff)])
def list_tickets(
    status: Literal["bot", "open", "closed"] | None = None,
    unread: bool = False,
    q: str = Query(default="", max_length=100),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    rows, total = tickets.list_tickets(status, unread=unread, q=q, limit=limit, offset=offset)
    return {"tickets": rows, "total": total, "counts": tickets.counts()}


@app.get("/api/staff/tickets/{ticket_id}", dependencies=[Depends(require_staff)])
def get_ticket(ticket_id: int):
    ticket = tickets.get_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    return ticket


@app.get("/api/staff/attachments/{attachment_id}", dependencies=[Depends(require_staff)])
def staff_attachment(attachment_id: int):
    return _image_response(tickets.get_attachment(attachment_id))


@app.post("/api/staff/tickets/{ticket_id}/read", dependencies=[Depends(require_staff)])
def mark_read(ticket_id: int):
    if not tickets.mark_read(ticket_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    return {"ok": True}


@app.post("/api/staff/tickets/{ticket_id}/reply", dependencies=[Depends(require_staff)])
def reply(ticket_id: int, body: ReplyIn):
    if not tickets.add_staff_reply(ticket_id, body.text):
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    return {"ok": True}


@app.delete("/api/staff/tickets/{ticket_id}", dependencies=[Depends(require_staff)])
def delete(ticket_id: int):
    """Xóa vĩnh viễn một cuộc trò chuyện đã đóng, kèm tin nhắn và ảnh."""
    result = tickets.delete_ticket(ticket_id)
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    if result == "not_closed":
        raise HTTPException(status_code=409, detail="Chỉ xóa được cuộc trò chuyện đã đóng. Hãy đóng ticket trước.")
    return {"ok": True}


@app.post("/api/staff/tickets/{ticket_id}/reopen", dependencies=[Depends(require_staff)])
def reopen(ticket_id: int):
    if not tickets.reopen_ticket(ticket_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    return {"ok": True}


@app.post("/api/staff/tickets/{ticket_id}/close", dependencies=[Depends(require_staff)])
def close(ticket_id: int):
    if not tickets.close_ticket(ticket_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    return {"ok": True}
