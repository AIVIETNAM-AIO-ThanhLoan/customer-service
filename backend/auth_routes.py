"""
Tài khoản khách hàng: đăng ký, đăng nhập, xác minh email và số điện thoại, quên mật khẩu, đồng ý quyền riêng tư.

Phiên đăng nhập gửi qua cookie HttpOnly, nên JavaScript trên trang không đọc được token.
Đăng nhập sai nhiều lần thì khóa tạm theo email và theo IP; mọi sự kiện được ghi vào nhật ký kiểm toán.
"""

import math
import re

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend import accounts, audit, notify, throttle
from backend.passwords import password_problem
from src.config import settings

router = APIRouter(prefix="/api/auth", tags=["khách hàng"])

COOKIE_NAME = "cs_session"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CONSENT_REQUIRED = "Bạn cần đọc và đồng ý với thông báo xử lý dữ liệu cá nhân trước khi chat"
# Gửi email, SMS: tối đa 3 lần mỗi 15 phút. Nhập mã OTP: sai 5 lần thì khóa 15 phút.
SEND_LIMIT, SEND_WINDOW = 3, 15
OTP_TRIES, OTP_TRIES_LOCK_MINUTES = 5, 15


class RegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    full_name: str = Field(min_length=2, max_length=100)
    phone: str = Field(min_length=9, max_length=20)
    password: str = Field(min_length=1, max_length=128)
    accept_privacy: bool = False


class LoginIn(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class EmailIn(BaseModel):
    email: str = Field(min_length=1, max_length=254)


class ResetIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=128)


class PhoneIn(BaseModel):
    phone: str = Field(min_length=9, max_length=20)
    password: str = Field(min_length=1, max_length=128)


class OtpIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class ConsentIn(BaseModel):
    version: str = Field(min_length=1, max_length=40)


# ---------- Hàm dùng chung ----------

def client_ip(request: Request) -> str:
    # uvicorn chạy với --proxy-headers nên đây là IP thật của khách do nginx chuyển tới
    return request.client.host if request.client else "unknown"


def actor_for(request: Request, customer: dict | None = None) -> audit.Actor:
    ua = request.headers.get("user-agent")
    if customer is None:
        return audit.Actor("anonymous", ip=client_ip(request), user_agent=ua)
    return audit.Actor("customer", customer["id"], customer["email"], client_ip(request), ua)


def too_many(seconds: int) -> HTTPException:
    minutes = max(1, math.ceil(seconds / 60))
    return HTTPException(
        status_code=429,
        detail=f"Bạn đã thử quá nhiều lần. Vui lòng thử lại sau {minutes} phút.",
        headers={"Retry-After": str(seconds)},
    )


def _check_locked(*keys: str) -> None:
    wait = max(throttle.retry_after(k) for k in keys)
    if wait:
        raise too_many(wait)


def _limit_sending(key: str) -> None:
    """Chặn gửi email/SMS liên tục (tốn tiền và làm phiền người nhận)."""
    _check_locked(key)
    throttle.hit(key, SEND_LIMIT, SEND_WINDOW)  # lần thứ SEND_LIMIT vẫn gửi, từ lần sau bị khóa đến hết cửa sổ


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


def public(customer: dict) -> dict:
    """Thông tin tài khoản cho giao diện, kèm những việc khách còn phải làm."""
    return {
        "id": customer["id"],
        "email": customer["email"],
        "full_name": customer["full_name"],
        "phone": customer["phone"],
        "email_verified": customer["email_verified_at"] is not None,
        "phone_verified": customer["phone_verified_at"] is not None,
        "consent_required": customer["consent_version"] != settings.PRIVACY_NOTICE_VERSION,
        "verification_required": settings.ORDER_LOOKUP_REQUIRE_VERIFIED,
    }


def can_look_up_orders(customer: dict) -> bool:
    """
    Tài khoản có được tra đơn không. Số điện thoại của tài khoản được dùng để đối chiếu chủ đơn.
    ORDER_LOOKUP_REQUIRE_VERIFIED=true thì cần xác minh cả email và số điện thoại; false thì chỉ cần có số.
    """
    if not settings.ORDER_LOOKUP_REQUIRE_VERIFIED:
        return bool(customer["phone"])
    return customer["email_verified_at"] is not None and customer["phone_verified_at"] is not None


PHONE_TAKEN = "Số điện thoại này đã được dùng cho một tài khoản khác"


def _send_verify_email(customer: dict) -> None:
    token = accounts.issue_email_token(customer["id"], "verify_email")
    notify.send_email(
        customer["email"],
        "Xác minh email tài khoản hỗ trợ khách hàng",
        f"Chào {customer['full_name']},\n\nMở link sau để xác minh email (hiệu lực 24 giờ):\n"
        f"{settings.APP_BASE_URL}/verify-email?token={token}\n\n"
        "Nếu bạn không tạo tài khoản, hãy bỏ qua email này.",
    )


def _send_otp(customer_id: int, phone: str) -> None:
    code = accounts.issue_phone_otp(customer_id, phone)
    notify.send_sms(phone, f"Ma xac minh so dien thoai cua ban la {code}. Ma het han sau 10 phut.")


# ---------- Phụ thuộc cho các endpoint khác ----------

def optional_customer(cs_session: str | None = Cookie(default=None)) -> dict | None:
    if not cs_session:
        return None
    return accounts.customer_from_token(cs_session)


def require_customer(customer: dict | None = Depends(optional_customer)) -> dict:
    if customer is None:
        raise HTTPException(status_code=401, detail="Bạn cần đăng nhập")
    return customer


def require_consent(customer: dict = Depends(require_customer)) -> dict:
    """Chat chỉ khi khách đã đồng ý với phiên bản thông báo quyền riêng tư hiện tại."""
    if customer["consent_version"] != settings.PRIVACY_NOTICE_VERSION:
        raise HTTPException(status_code=403, detail=CONSENT_REQUIRED)
    return customer


# ---------- Endpoint ----------

@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, response: Response):
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=422, detail="Email không hợp lệ")
    phone = accounts.normalize_phone(body.phone)
    if phone is None:
        raise HTTPException(status_code=422, detail="Số điện thoại di động không hợp lệ (ví dụ 0901234567)")
    full_name = body.full_name.strip()
    if len(full_name) < 2:
        raise HTTPException(status_code=422, detail="Họ tên quá ngắn")
    if not body.accept_privacy:
        raise HTTPException(status_code=422, detail=CONSENT_REQUIRED)
    problem = password_problem(body.password, email)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    # Không bắt buộc xác minh thì số chính là bằng chứng chủ đơn: mỗi số chỉ thuộc một tài khoản
    if not settings.ORDER_LOOKUP_REQUIRE_VERIFIED and accounts.phone_in_use(phone):
        raise HTTPException(status_code=409, detail=PHONE_TAKEN)
    ip_key = f"register-ip:{client_ip(request)}"
    _check_locked(ip_key)
    throttle.hit(ip_key, 20, 60)  # một máy tạo tối đa 20 tài khoản mỗi giờ

    try:
        customer = accounts.create_customer(email, full_name, phone, body.password, settings.PRIVACY_NOTICE_VERSION)
    except accounts.EmailTaken:
        raise HTTPException(status_code=409, detail="Email này đã có tài khoản")

    audit.record("customer.register", actor_for(request, customer), "customer", customer["id"],
                 {"consent_version": settings.PRIVACY_NOTICE_VERSION})
    _send_verify_email(customer)
    _send_otp(customer["id"], phone)
    _set_session_cookie(response, accounts.create_session(customer["id"]))
    return {"customer": public(customer)}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response):
    email = body.email.strip().lower()
    email_key, ip_key = f"login:{email}", f"login-ip:{client_ip(request)}"
    _check_locked(email_key, ip_key)

    customer = accounts.authenticate(email, body.password)
    if customer is None:
        locked = throttle.hit(email_key, settings.LOGIN_MAX_FAILURES, settings.LOGIN_LOCK_MINUTES)
        ip_locked = throttle.hit(ip_key, settings.LOGIN_IP_MAX_FAILURES, settings.LOGIN_LOCK_MINUTES)
        audit.record("customer.login_failed", actor_for(request), "email", email,
                     {"locked": locked, "ip_locked": ip_locked})
        if locked or ip_locked:
            raise too_many(settings.LOGIN_LOCK_MINUTES * 60)
        # Không nói rõ là sai email hay sai mật khẩu
        raise HTTPException(status_code=401, detail="Email hoặc mật khẩu không đúng")

    throttle.reset(email_key)
    audit.record("customer.login", actor_for(request, customer), "customer", customer["id"])
    _set_session_cookie(response, accounts.create_session(customer["id"]))
    return {"customer": public(customer)}


@router.post("/logout")
def logout(request: Request, response: Response, cs_session: str | None = Cookie(default=None)):
    if cs_session:
        customer = accounts.customer_from_token(cs_session)
        accounts.delete_session(cs_session)
        if customer:
            audit.record("customer.logout", actor_for(request, customer), "customer", customer["id"])
    response.delete_cookie(COOKIE_NAME, path="/", secure=settings.COOKIE_SECURE, httponly=True, samesite="lax")
    return {"ok": True}


@router.get("/me")
def me(customer: dict | None = Depends(optional_customer)):
    return {
        "customer": public(customer) if customer else None,
        "privacy_notice_version": settings.PRIVACY_NOTICE_VERSION,
    }


@router.post("/consent")
def consent(body: ConsentIn, request: Request, customer: dict = Depends(require_customer)):
    if body.version != settings.PRIVACY_NOTICE_VERSION:
        raise HTTPException(status_code=409, detail="Thông báo quyền riêng tư đã được cập nhật, hãy tải lại trang")
    accounts.record_consent(customer["id"], body.version)
    audit.record("customer.consent", actor_for(request, customer), "customer", customer["id"],
                 {"version": body.version})
    return {"ok": True}


@router.post("/verify-email")
def verify_email(body: TokenIn, request: Request):
    customer_id = accounts.verify_email(body.token)
    if customer_id is None:
        raise HTTPException(status_code=400, detail="Link xác minh không đúng hoặc đã hết hạn")
    audit.record("customer.email_verified", actor_for(request, accounts.get_customer(customer_id)),
                 "customer", customer_id)
    return {"ok": True}


@router.post("/verify-email/resend")
def resend_verify_email(request: Request, customer: dict = Depends(require_customer)):
    if customer["email_verified_at"] is not None:
        return {"ok": True}
    _limit_sending(f"send-email:{customer['id']}")
    _send_verify_email(customer)
    return {"ok": True}


FORGOT_MESSAGE = "Nếu email này có tài khoản, chúng tôi đã gửi link đặt lại mật khẩu. Link có hiệu lực 30 phút."


@router.post("/forgot-password")
def forgot_password(body: EmailIn, request: Request):
    """Luôn trả cùng một câu, để không ai dùng chức năng này dò email nào có tài khoản."""
    email = body.email.strip().lower()
    # Theo IP rộng hơn theo tài khoản: nhiều khách có thể dùng chung một mạng (văn phòng, quán cà phê)
    ip_key = f"forgot-ip:{client_ip(request)}"
    _check_locked(ip_key)
    throttle.hit(ip_key, 10, SEND_WINDOW)
    customer = accounts.find_by_email(email)
    if customer is not None and not throttle.retry_after(f"send-reset:{customer['id']}"):
        throttle.hit(f"send-reset:{customer['id']}", SEND_LIMIT, SEND_WINDOW)
        token = accounts.issue_email_token(customer["id"], "reset_password")
        notify.send_email(
            email,
            "Đặt lại mật khẩu",
            f"Mở link sau để đặt mật khẩu mới (hiệu lực 30 phút, dùng được một lần):\n"
            f"{settings.APP_BASE_URL}/reset-password?token={token}\n\n"
            "Nếu bạn không yêu cầu, hãy bỏ qua email này. Mật khẩu hiện tại vẫn giữ nguyên.",
        )
        audit.record("customer.password_reset_requested", actor_for(request), "customer", customer["id"])
    return {"ok": True, "message": FORGOT_MESSAGE}


@router.post("/reset-password")
def reset_password(body: ResetIn, request: Request, response: Response):
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    customer_id = accounts.reset_password(body.token, body.password)
    if customer_id is None:
        raise HTTPException(status_code=400, detail="Link đặt lại mật khẩu không đúng, đã dùng hoặc đã hết hạn")
    throttle.reset(f"login:{accounts.get_customer(customer_id)['email']}")
    audit.record("customer.password_reset", actor_for(request), "customer", customer_id,
                 {"sessions_revoked": True})
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.post("/phone")
def change_phone(body: PhoneIn, request: Request, customer: dict = Depends(require_customer)):
    """
    Đổi số điện thoại, cần mật khẩu. Bắt buộc xác minh thì số chỉ đổi khi khách nhập đúng mã OTP gửi tới số mới;
    không bắt buộc thì đổi ngay (chưa xác minh) và mã OTP chỉ để xác minh thêm nếu khách muốn.
    """
    phone = accounts.normalize_phone(body.phone)
    if phone is None:
        raise HTTPException(status_code=422, detail="Số điện thoại di động không hợp lệ (ví dụ 0901234567)")
    pw_key = f"password:{customer['id']}"
    _check_locked(pw_key)
    if not accounts.check_password(customer["id"], body.password):
        if throttle.hit(pw_key, settings.LOGIN_MAX_FAILURES, settings.LOGIN_LOCK_MINUTES):
            raise too_many(settings.LOGIN_LOCK_MINUTES * 60)
        raise HTTPException(status_code=401, detail="Mật khẩu không đúng")
    throttle.reset(pw_key)
    if not settings.ORDER_LOOKUP_REQUIRE_VERIFIED:
        if accounts.phone_in_use(phone, exclude_id=customer["id"]):
            raise HTTPException(status_code=409, detail=PHONE_TAKEN)
        accounts.set_phone(customer["id"], phone)
        audit.record("customer.phone_changed", actor_for(request, customer), "customer", customer["id"])
    else:
        audit.record("customer.phone_change_requested", actor_for(request, customer), "customer", customer["id"])
    _limit_sending(f"send-sms:{customer['id']}")
    _send_otp(customer["id"], phone)
    return {"ok": True, "changed": not settings.ORDER_LOOKUP_REQUIRE_VERIFIED}


@router.post("/phone/resend")
def resend_otp(customer: dict = Depends(require_customer)):
    """Gửi lại mã cho số đã khai khi đăng ký (chưa xác minh)."""
    if customer["phone_verified_at"] is not None or not customer["phone"]:
        raise HTTPException(status_code=409, detail="Không có số điện thoại nào đang chờ xác minh")
    _limit_sending(f"send-sms:{customer['id']}")
    _send_otp(customer["id"], customer["phone"])
    return {"ok": True}


@router.post("/phone/verify")
def verify_phone(body: OtpIn, request: Request, customer: dict = Depends(require_customer)):
    key = f"otp:{customer['id']}"
    _check_locked(key)
    try:
        phone = accounts.verify_phone(customer["id"], body.code)
    except accounts.PhoneTaken:
        raise HTTPException(status_code=409, detail="Số điện thoại này đã được xác minh ở một tài khoản khác")
    if phone is None:
        if throttle.hit(key, OTP_TRIES, OTP_TRIES_LOCK_MINUTES):
            raise too_many(OTP_TRIES_LOCK_MINUTES * 60)
        raise HTTPException(status_code=400, detail="Mã xác minh không đúng hoặc đã hết hạn")
    throttle.reset(key)
    audit.record("customer.phone_verified", actor_for(request, customer), "customer", customer["id"])
    return {"ok": True, "phone": phone}

