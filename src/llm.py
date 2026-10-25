import time

import requests

from src.config import settings

_RETRY_STATUS = {429, 500, 502, 503, 504}


class LLMError(Exception):
    """Không gọi được LLM (thiếu khóa, lỗi mạng, hết thời gian chờ, hoặc API trả lỗi)."""


class LLMClient:

    def __init__(self):
        self.api_key = settings.DEEPSEEK_API_KEY
        # LLM_BASE_URL đổi được sang máy chủ tự triển khai; strict mode của DeepSeek chỉ có ở đường dẫn /beta
        base = settings.LLM_BASE_URL.rstrip("/")
        if settings.LLM_STRICT_TOOLS:
            base += "/beta"
        self.url = f"{base}/chat/completions"

    def complete(self, system: str, user: str, tools: list[dict] | None = None) -> dict:
        """
        Gọi LLM một lần và trả về message của assistant (dict có `content` và có thể có `tool_calls`).

        Chỉ làm việc ở mức giao tiếp: không đoán ý nghĩa kết quả. Nơi gọi tự kiểm tra tool_calls.
        Lỗi tạm thời (hết thời gian chờ, 429, 5xx) được thử lại một lần; lỗi còn lại ném LLMError.
        Thời gian chờ tối đa khoảng 2 x LLM_TIMEOUT_SECONDS.
        """
        if not self.api_key:
            raise LLMError("Thiếu DEEPSEEK_API_KEY trong file .env")

        payload = {
            "model": settings.LLM_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "thinking": {"type": "enabled" if settings.LLM_THINKING else "disabled"},
            "stream": False,
        }
        if tools:
            payload["tools"] = tools

        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        last_error = "không rõ"
        for attempt in range(2):
            try:
                response = requests.post(
                    self.url, headers=headers, json=payload, timeout=settings.LLM_TIMEOUT_SECONDS
                )
            except requests.RequestException as err:
                last_error = f"lỗi kết nối: {err}"
            else:
                if response.status_code in _RETRY_STATUS:
                    last_error = f"HTTP {response.status_code}"
                else:
                    return self._message(response)
            if attempt == 0:
                time.sleep(0.5)
        raise LLMError(f"Gọi DeepSeek thất bại ({last_error})")

    @staticmethod
    def _message(response: requests.Response) -> dict:
        try:
            data = response.json()
        except ValueError:
            raise LLMError(f"DeepSeek trả về dữ liệu không phải JSON (HTTP {response.status_code})") from None
        if "error" in data:
            raise LLMError(f"Lỗi API DeepSeek: {data['error'].get('message', data['error'])}")
        choices = data.get("choices")
        if not choices:
            raise LLMError("DeepSeek không trả về lựa chọn nào")
        return choices[0].get("message") or {}
