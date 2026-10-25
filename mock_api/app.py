"""API giả lập hệ thống đơn hàng và ticket, dùng để test chức năng của bot.

DỮ LIỆU GIẢ LẬP. Không kết nối tới hệ thống thật của shop nào.

Chạy:
  uvicorn mock_api.app:app --port 8765                              # bộ nhớ tạm
  DATABASE_URL=postgresql://cskh:cskh_dev@localhost:5435/cskh \
    uvicorn mock_api.app:app --port 8765                            # PostgreSQL (xem docker-compose.yml)

Endpoint:
  GET  /v1/orders/{ma_don_hang}          tra cứu đơn theo mã DH
  GET  /v1/orders/tracking/{ma_van_don}  tra cứu đơn theo mã vận đơn
  POST /v1/tickets                       tạo ticket cho một nhóm vấn đề tao_ticket
  GET  /v1/tickets/{ticket_id}           xem ticket
  POST /v1/test/reset                    xoá ticket và đưa đơn về trạng thái ban đầu

Lỗi giả lập: gửi header X-Mock-Fault với giá trị "timeout" (trả 504) hoặc "500" (trả 500).

Chủ đơn: gửi header X-Customer-Phone (số điện thoại của tài khoản) thì chỉ trả đơn đặt bằng số đó, đơn của
người khác trả 404 như không có đơn. Chatbot luôn gửi header này. Không gửi thì trả mọi đơn, để thử bằng /docs;
hệ thống đơn hàng thật phải bắt buộc có header (hoặc cách xác thực chủ đơn tương đương).
"""
import json
import re
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from mock_api.store import make_store

ROOT = Path(__file__).resolve().parent.parent
INTENTS_PATH = ROOT / "data" / "customers_service" / "kb" / "intents.json"

ORDER_CODE = re.compile(r"^DH\d{8}$")
TRACKING_CODE = re.compile(r"^[A-Z]{3,12}\d{4}$")  # tên hàng + 4 chữ số, ví dụ ROBOT3044

app = FastAPI(title="Mock API đơn hàng và ticket (DỮ LIỆU GIẢ LẬP)", version="0.2.0")
STORE = make_store()

INTENTS = {i["ten"]: i for i in json.loads(INTENTS_PATH.read_text(encoding="utf-8"))["intents"]}


@app.middleware("http")
async def inject_faults(request: Request, call_next):
    fault = request.headers.get("X-Mock-Fault")
    if fault == "timeout":
        return JSONResponse({"loi": "giả lập timeout"}, status_code=504)
    if fault == "500":
        return JSONResponse({"loi": "giả lập lỗi máy chủ"}, status_code=500)
    return await call_next(request)


def _normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    return "0" + digits[2:] if digits.startswith("84") and len(digits) == 11 else digits


def _not_owner(order: dict, request: Request) -> bool:
    phone = request.headers.get("X-Customer-Phone")
    return phone is not None and _normalize_phone(phone) != _normalize_phone(order["so_dien_thoai"])


def _public_order(order: dict) -> dict:
    """Trả về các trường bot được phép dùng. Không trả số điện thoại đầy đủ."""
    phone = order["so_dien_thoai"]
    return {**order, "so_dien_thoai": phone[:3] + "xxxxxxx"}


@app.get("/v1/orders/tracking/{ma_van_don}")
def get_order_by_tracking(ma_van_don: str, request: Request):
    ma_van_don = ma_van_don.upper()
    if not TRACKING_CODE.match(ma_van_don):
        return JSONResponse({"loi": "mã vận đơn không đúng định dạng tên hàng + 4 chữ số"}, status_code=400)
    order = STORE.get_order_by_tracking(ma_van_don)
    if order is None or _not_owner(order, request):
        return JSONResponse({"loi": "không tìm thấy vận đơn"}, status_code=404)
    return _public_order(order)


@app.get("/v1/orders/{ma_don_hang}")
def get_order(ma_don_hang: str, request: Request):
    if not ORDER_CODE.match(ma_don_hang):
        return JSONResponse({"loi": "mã đơn không đúng định dạng DH + 8 chữ số"}, status_code=400)
    order = STORE.get_order(ma_don_hang)
    if order is None or _not_owner(order, request):
        return JSONResponse({"loi": "không tìm thấy đơn hàng"}, status_code=404)
    return _public_order(order)


def _has_value(value) -> bool:
    return value is not None and str(value).strip() != ""


@app.post("/v1/tickets", status_code=201)
async def create_ticket(request: Request):
    body = await request.json()
    intent_name = body.get("intent")
    slots = body.get("slots") or {}
    ma_don_hang = body.get("ma_don_hang") or slots.get("ma_don_hang")
    so_dien_thoai = body.get("so_dien_thoai") or slots.get("so_dien_thoai")

    intent = INTENTS.get(intent_name)
    if intent is None:
        return JSONResponse({"loi": f"intent không tồn tại: {intent_name}"}, status_code=422)
    if intent["xu_ly"] != "tao_ticket":
        return JSONResponse(
            {"loi": f"intent {intent_name} không tạo ticket (xu_ly = {intent['xu_ly']})"}, status_code=422
        )

    provided = {**slots}
    if ma_don_hang:
        provided["ma_don_hang"] = ma_don_hang
    if so_dien_thoai:
        provided["so_dien_thoai"] = so_dien_thoai
    missing = [s for s in intent["slot_bat_buoc"] if not _has_value(provided.get(s))]
    if missing:
        return JSONResponse({"loi": "thiếu thông tin bắt buộc", "thieu": missing}, status_code=422)

    if ma_don_hang and not ORDER_CODE.match(ma_don_hang):
        return JSONResponse({"loi": "mã đơn không đúng định dạng DH + 8 chữ số"}, status_code=400)
    if ma_don_hang and not STORE.order_exists(ma_don_hang):
        return JSONResponse({"loi": "không tìm thấy đơn hàng"}, status_code=404)

    return STORE.create_ticket(intent_name, intent["uu_tien"], ma_don_hang, provided)


@app.get("/v1/tickets/{ticket_id}")
def get_ticket(ticket_id: str):
    ticket = STORE.get_ticket(ticket_id)
    if ticket is None:
        return JSONResponse({"loi": "không tìm thấy ticket"}, status_code=404)
    return ticket


@app.post("/v1/test/reset")
def reset():
    STORE.reset()
    return {"trang_thai": "da_reset"}
