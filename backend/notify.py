"""
Gửi email (link xác minh, đặt lại mật khẩu) và SMS (mã OTP xác minh số điện thoại).

Chưa cấu hình SMTP_HOST / SMS_API_URL thì nội dung được ghi vào log backend (`make logs s=backend`) để
thử khi phát triển. Khi chạy thật phải cấu hình, vì log không phải nơi giữ link hay mã bí mật.
"""

import logging
import smtplib
from email.message import EmailMessage

import requests

from src.config import settings

log = logging.getLogger("uvicorn.error")


def send_email(to: str, subject: str, body: str) -> None:
    if not settings.SMTP_HOST:
        log.warning("[DEV] Chưa cấu hình SMTP. Email gửi %s | %s\n%s", to, subject, body)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.SMTP_FROM, to, subject
    msg.set_content(body)
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
        smtp.starttls()
        if settings.SMTP_USER:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        smtp.send_message(msg)


def send_sms(phone: str, text: str) -> None:
    if not settings.SMS_API_URL:
        log.warning("[DEV] Chưa cấu hình SMS_API_URL. SMS gửi %s: %s", phone, text)
        return
    # Nhà cung cấp SMS nhận JSON {to, text}; đổi cho khớp API của nhà cung cấp thật
    requests.post(
        settings.SMS_API_URL,
        json={"to": phone, "text": text},
        headers={"Authorization": f"Bearer {settings.SMS_API_TOKEN}"},
        timeout=10,
    ).raise_for_status()
