import requests
from src.config import settings


class PromptBuilder:

    def build_guardrail_prompt(self, query: str, context: str, source: str) -> str:
        return f"""[SYSTEM GUARDRAIL]
Bạn là Trợ lý AI Hỗ trợ Khách hàng. BẮT BUỘC chỉ dùng BỐI CẢNH bên dưới để trả lời.
Nếu không có thông tin trong BỐI CẢNH, hãy trả lời đúng cụm từ: "Rất tiếc, tôi không tìm thấy thông tin phù hợp."

NGUỒN BỐI CẢNH: {source}
BỐI CẢNH:
{context}

CÂU HỎI KHÁCH HÀNG: {query}
CÂU TRẢ LỜI:"""


class LLMClient:

    def __init__(self):
        self.api_key = settings.DEEPSEEK_API_KEY
        self.url = "https://api.deepseek.com/chat/completions"

    def generate(self, prompt: str) -> str:
        if not self.api_key:
            return "Lỗi: Thiếu DEEPSEEK_API_KEY trong file .env"

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

        payload = {
            "model": settings.LLM_MODEL,
            "messages": [
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user", "content": prompt},
            ],
            "thinking": {"type": "enabled"},
            "reasoning_effort": "high",
            "stream": False,
        }

        try:
            response = requests.post(
                self.url, headers=headers, json=payload, timeout=30
            )
            data = response.json()

            if "choices" in data and len(data["choices"]) > 0:
                return data["choices"][0]["message"]["content"]
            elif "error" in data:
                return f"Lỗi API DeepSeek: {data['error']['message']}"
            return "Lỗi không xác định từ API."
        except Exception as e:
            return f"Lỗi kết nối LLM: {str(e)}"