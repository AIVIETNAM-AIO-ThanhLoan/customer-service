"""
Client tra đơn hàng qua hệ thống đơn hàng (mock API khi test, hệ thống thật khi chạy thật).

Hợp đồng: GET {ORDER_API_URL}/v1/orders/{ma_don_hang}  và  /v1/orders/tracking/{ma_van_don}
  kèm header X-Customer-Phone: số điện thoại đã xác minh của tài khoản (dạng 0xxxxxxxxx).
  Hệ thống đơn hàng chỉ trả đơn đặt bằng số đó; đơn của người khác trả 404 như không có đơn.
  200 -> JSON của đơn; 404 hoặc 400 -> không có đơn này; lỗi khác hoặc không kết nối được -> OrderLookupError.
Mã tra đã được kiểm tra đúng định dạng bằng regex trước khi gọi, nên không thể chèn ký tự lạ vào đường dẫn.
"""

import re

import requests

from src.config import settings

# Mã đơn: DH + 8 chữ số. Mã vận đơn: tên hàng + 4 chữ số, ví dụ ROBOT3044 (theo slot trong intents.json).
ORDER_CODE = re.compile(r"(?<![A-Za-z0-9])DH\d{8}(?!\d)", re.IGNORECASE)
TRACKING_CODE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{3,12}\d{4}(?!\d)", re.IGNORECASE)


class OrderLookupError(Exception):
    """Không tra được đơn vì lỗi của hệ thống (khác với không có đơn)."""


class OrderClient:

    def get_by_code(self, ma_don_hang: str, phone: str) -> dict | None:
        return self._get(f"/v1/orders/{ma_don_hang.upper()}", phone)

    def get_by_tracking(self, ma_van_don: str, phone: str) -> dict | None:
        return self._get(f"/v1/orders/tracking/{ma_van_don.upper()}", phone)

    def _get(self, path: str, phone: str) -> dict | None:
        """Trả về đơn, hoặc None nếu không có. Mọi lỗi khác ném OrderLookupError."""
        base = settings.ORDER_API_URL.rstrip("/")
        if not base:
            raise OrderLookupError("chưa cấu hình ORDER_API_URL")
        if not phone:
            raise OrderLookupError("thiếu số điện thoại chủ đơn")  # không bao giờ tra đơn mà không đối chiếu chủ đơn
        try:
            response = requests.get(
                base + path, headers={"X-Customer-Phone": phone}, timeout=settings.ORDER_API_TIMEOUT_SECONDS
            )
        except requests.RequestException as err:
            raise OrderLookupError(f"không kết nối được hệ thống đơn hàng: {err}") from None
        if response.status_code in (400, 404):
            return None
        if response.status_code != 200:
            raise OrderLookupError(f"hệ thống đơn hàng trả HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise OrderLookupError("hệ thống đơn hàng trả dữ liệu không phải JSON") from None
