"""
API cho giao diện khách hàng và nhân viên.

Chạy từ thư mục gốc dự án:
    ./.venv/bin/uvicorn backend.main:app --reload --port 8000
"""

import secrets
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend import tickets
from backend.attachments import MAX_IMAGE_BYTES, safe_filename, sniff_image_type
from backend.auth_routes import require_customer, router as auth_router
from src.config import settings
from src.engine import ChatbotEngine

ESCALATE = "ESCALATE_TO_HUMAN"
HANDOFF = "STAFF_HANDOFF"  # khách nhắn khi nhân viên đang xử lý; bot không trả lời
IMAGE_ESCALATE_MESSAGE = (
    "Mình đã nhận ảnh của bạn và chuyển cho nhân viên xem. "
    "Bạn vui lòng chờ trong giây lát."
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Nạp model một lần khi khởi động, dùng chung cho mọi request
    app.state.engine = ChatbotEngine()
    tickets.init_db()
    yield


app = FastAPI(title="Customer Support Bot API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # địa chỉ dev của Vite
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)


# ---------- Schemas ----------

class ChatIn(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    message: str = Field(min_length=1, max_length=1000)


class ChatOut(BaseModel):
    response: str
    source: str
    ticket_id: int | None = None


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


# ---------- Khách hàng ----------

@app.post("/api/chat", response_model=ChatOut)
def chat(body: ChatIn, customer: dict = Depends(require_customer)):
    paused = tickets.paused_ticket_id(body.session_id)
    if paused is not None:
        # Nhân viên đang xử lý: tin chỉ đi tới nhân viên, bot không trả lời
        tickets.add_customer_message(
            paused, body.message, customer_id=customer["id"]
        )
        app.state.engine.logger.log(
            query=body.message, source=HANDOFF, confidence=None, response="", latency_ms=0.0
        )
        return ChatOut(response="", source=HANDOFF, ticket_id=paused)

    result = app.state.engine.process_query(body.message)

    ticket_id = tickets.record_turn(
        body.session_id,
        body.message,
        result["response"],
        escalate=result["source"] == ESCALATE,
        customer_id=customer["id"],
    )
    return ChatOut(response=result["response"], source=result["source"], ticket_id=ticket_id)


@app.post("/api/chat/image", response_model=ChatOut)
async def chat_image(
    session_id: str = Form(min_length=8, max_length=64),
    message: str = Form(default="", max_length=1000),
    file: UploadFile = File(...),
    customer: dict = Depends(require_customer),
):
    """Khách gửi ảnh: bot không đọc được ảnh nên tạo ticket để nhân viên xem."""
    start = time.time()
    data = await file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Ảnh vượt quá 5 MB")
    content_type = sniff_image_type(data)
    if content_type is None:
        raise HTTPException(status_code=415, detail="Chỉ nhận ảnh JPEG, PNG, GIF hoặc WebP")

    question = message.strip() or "[Khách gửi ảnh]"
    paused = tickets.paused_ticket_id(session_id)
    if paused is not None:
        tickets.add_customer_message(
            paused,
            question,
            customer_id=customer["id"],
            attachment=(safe_filename(file.filename), content_type, data),
        )
        app.state.engine.logger.log(
            query=question, source=HANDOFF, confidence=None, response="", latency_ms=0.0
        )
        return ChatOut(response="", source=HANDOFF, ticket_id=paused)

    ticket_id = tickets.record_turn(
        session_id,
        question,
        IMAGE_ESCALATE_MESSAGE,
        escalate=True,
        attachment=(safe_filename(file.filename), content_type, data),
        customer_id=customer["id"],
    )

    app.state.engine.logger.log(
        query=question,
        source=ESCALATE,
        confidence=None,
        response=IMAGE_ESCALATE_MESSAGE,
        latency_ms=round((time.time() - start) * 1000, 2),
    )
    return ChatOut(response=IMAGE_ESCALATE_MESSAGE, source=ESCALATE, ticket_id=ticket_id)


@app.get("/api/chat/{session_id}/replies")
def customer_replies(session_id: str, after_id: int = 0, customer: dict = Depends(require_customer)):
    """Khách hàng hỏi lại để nhận tin nhắn nhân viên đã gửi."""
    return {"replies": tickets.staff_replies_for_session(session_id, after_id)}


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
def list_tickets(status: str | None = None):
    return {"tickets": tickets.list_tickets(status)}


@app.get("/api/staff/tickets/{ticket_id}", dependencies=[Depends(require_staff)])
def get_ticket(ticket_id: int):
    ticket = tickets.get_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    return ticket


@app.get("/api/attachments/{attachment_id}", dependencies=[Depends(require_staff)])
def get_attachment(attachment_id: int):
    att = tickets.get_attachment(attachment_id)
    if att is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh")
    return Response(
        content=bytes(att["data"]),
        media_type=att["content_type"],
        headers={"Cache-Control": "private, max-age=3600"},
    )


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


@app.post("/api/staff/tickets/{ticket_id}/close", dependencies=[Depends(require_staff)])
def close(ticket_id: int):
    if not tickets.close_ticket(ticket_id):
        raise HTTPException(status_code=404, detail="Không tìm thấy ticket")
    return {"ok": True}
