from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DEEPSEEK_API_KEY: str = ""
    STAFF_TOKEN: str = ""  # mật khẩu đăng nhập trang nhân viên, bắt buộc đặt trong .env

    CONFIDENCE_THRESHOLD: float = 0.5
    LLM_MODEL: str = "deepseek-flash"
    # Router chỉ chọn một công cụ nên tắt chế độ suy luận cho nhanh và rẻ; bật nếu thấy chọn sai nhiều
    LLM_THINKING: bool = False
    # Mỗi câu chỉ mất khoảng 1 giây; lỗi tạm thời được thử lại một lần, nên khách chờ tối đa khoảng 2 x timeout
    LLM_TIMEOUT_SECONDS: float = 10.0
    # Strict mode của DeepSeek (đường dẫn /beta): ép tham số khớp JSON Schema, kể cả enum mã FAQ
    LLM_STRICT_TOOLS: bool = False

    # Hệ thống đơn hàng để bot tra đơn (GET /v1/orders/{mã}). Để trống thì bot không tra đơn mà chuyển nhân viên.
    ORDER_API_URL: str = ""
    ORDER_API_TIMEOUT_SECONDS: float = 3.0  # khách đang chờ nên không đợi lâu; lỗi thì chuyển nhân viên

    # Postgres chạy bằng docker compose; mặc định khớp với docker-compose.yml
    POSTGRES_USER: str = "chatbot"
    POSTGRES_PASSWORD: str = "chatbot"
    POSTGRES_DB: str = "customer_service"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5434
    DATABASE_URL: str = ""  # nếu đặt, dùng thay cho các biến POSTGRES_* ở trên

    # Đặt true khi chạy sau HTTPS để cookie đăng nhập chỉ gửi qua kết nối mã hóa
    COOKIE_SECURE: bool = False

    BASE_DIR: Path = Path(__file__).resolve().parent.parent
    DATA_FAQ_PATH: Path = BASE_DIR / "data" / "customers_service" / "kb" / "faq.json"
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    @property
    def database_url(self) -> str:
        if self.DATABASE_URL:
            return self.DATABASE_URL
        return (
            f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


settings = Settings()