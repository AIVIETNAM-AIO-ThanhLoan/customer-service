"""
Đăng ký, đăng nhập, đăng xuất cho khách hàng.

Phiên đăng nhập gửi qua cookie HttpOnly, nên JavaScript trên trang không đọc được token.
"""

import re

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from backend import accounts
from src.config import settings

router = APIRouter(prefix="/api/auth", tags=["khách hàng"])

COOKIE_NAME = "cs_session"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[0-9]{9,15}$")


class RegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    full_name: str = Field(min_length=2, max_length=100)
    phone: str | None = Field(default=None, max_length=20)
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=accounts.SESSION_DAYS * 24 * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/",
    )


def optional_customer(cs_session: str | None = Cookie(default=None)) -> dict | None:
    """Khách chưa đăng nhập vẫn chat được; khách đã đăng nhập thì trả về thông tin tài khoản."""
    if not cs_session:
        return None
    return accounts.customer_from_token(cs_session)


def require_customer(customer: dict | None = Depends(optional_customer)) -> dict:
    if customer is None:
        raise HTTPException(status_code=401, detail="Bạn cần đăng nhập")
    return customer


@router.post("/register", status_code=201)
def register(body: RegisterIn, response: Response):
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=422, detail="Email không hợp lệ")
    phone = (body.phone or "").strip().replace(" ", "") or None
    if phone and not PHONE_RE.match(phone):
        raise HTTPException(status_code=422, detail="Số điện thoại không hợp lệ")
    full_name = body.full_name.strip()
    if len(full_name) < 2:
        raise HTTPException(status_code=422, detail="Họ tên quá ngắn")

    try:
        customer_id = accounts.create_customer(email, full_name, phone, body.password)
    except accounts.EmailTaken:
        raise HTTPException(status_code=409, detail="Email này đã có tài khoản")

    _set_session_cookie(response, accounts.create_session(customer_id))
    return {"customer": {"id": customer_id, "email": email, "full_name": full_name, "phone": phone}}


@router.post("/login")
def login(body: LoginIn, response: Response):
    customer = accounts.authenticate(body.email.strip().lower(), body.password)
    if customer is None:
        # Không nói rõ là sai email hay sai mật khẩu
        raise HTTPException(status_code=401, detail="Email hoặc mật khẩu không đúng")
    _set_session_cookie(response, accounts.create_session(customer["id"]))
    return {"customer": customer}


@router.post("/logout")
def logout(response: Response, cs_session: str | None = Cookie(default=None)):
    if cs_session:
        accounts.delete_session(cs_session)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(customer: dict | None = Depends(optional_customer)):
    return {"customer": customer}
