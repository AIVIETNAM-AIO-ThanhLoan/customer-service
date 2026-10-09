"""
API cho giao diện khách hàng và nhân viên.

Chạy từ thư mục gốc dự án:
    ./.venv/bin/uvicorn backend.main:app --reload --port 8000
"""

import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend import tickets
from src.config import settings
from src.engine import ChatbotEngine

ESCALATE = "ESCALATE_TO_HUMAN"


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
def chat(body: ChatIn):
    result = app.state.engine.process_query(body.message)

    ticket_id = None
    if result["source"] == ESCALATE:
        ticket_id = tickets.create_ticket(body.session_id, body.message, result["response"])

    return ChatOut(response=result["response"], source=result["source"], ticket_id=ticket_id)


@app.get("/api/chat/{session_id}/replies")
def customer_replies(session_id: str, after_id: int = 0):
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
