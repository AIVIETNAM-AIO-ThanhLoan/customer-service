from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DEEPSEEK_API_KEY: str = ""
    STAFF_TOKEN: str = ""  # mật khẩu đăng nhập trang nhân viên, bắt buộc đặt trong .env

    CONFIDENCE_THRESHOLD: float = 0.5
    LLM_MODEL: str = "deepseek-flash"
    # Đổi sang máy chủ LLM tự triển khai (API tương thích OpenAI) để dữ liệu không rời hạ tầng
    LLM_BASE_URL: str = "https://api.deepseek.com"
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

    # Cookie đăng nhập chỉ gửi qua HTTPS. Chỉ đặt false khi chạy giao diện dev (Vite) bằng http
    COOKIE_SECURE: bool = True

    # Khóa mã hóa bản gốc tin nhắn có dữ liệu cá nhân (32 byte, base64; tạo bằng `make key`).
    # Thiếu khóa thì chỉ lưu bản đã che, không lưu được bản gốc.
    DATA_ENCRYPTION_KEY: str = ""
    # Mật khẩu riêng của người được xem bản gốc tin nhắn (ví dụ quản lý). Trống thì không ai xem được.
    STAFF_REVEAL_TOKEN: str = ""

    # Địa chỉ công khai của trang web, dùng trong link xác minh email và đặt lại mật khẩu
    APP_BASE_URL: str = "https://localhost:8443"
    # Gửi email qua SMTP. Không cấu hình thì link được ghi vào log backend (chỉ dùng khi phát triển)
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "no-reply@shop.local"
    # Gửi mã OTP xác minh số điện thoại qua nhà cung cấp SMS. Không cấu hình thì mã được ghi vào log backend
    SMS_API_URL: str = ""
    SMS_API_TOKEN: str = ""

    # true: bot chỉ tra đơn khi tài khoản đã xác minh email và số điện thoại (mã OTP).
    # false (tạm thời, khi chưa có nhà cung cấp email/SMS): chỉ cần số điện thoại của tài khoản trùng số đặt hàng.
    # Khi false, ai khai số của người khác lúc đăng ký sẽ xem được đơn của họ; mỗi số chỉ được dùng cho một tài khoản
    # để giảm rủi ro này. Bật lại true ngay khi gửi được email và SMS thật.
    ORDER_LOOKUP_REQUIRE_VERIFIED: bool = False

    # Kiểm tra mật khẩu với kho mật khẩu đã rò rỉ (Have I Been Pwned, chỉ gửi 5 ký tự đầu của mã băm SHA-1)
    PASSWORD_BREACH_CHECK: bool = True
    # Phiên bản thông báo quyền riêng tư; đổi giá trị này thì mọi khách phải đồng ý lại
    PRIVACY_NOTICE_VERSION: str = "2026-10-25"

    # Giới hạn tần suất ở ứng dụng (nginx giới hạn thêm theo IP)
    CHAT_MAX_PER_MINUTE: int = 20
    LOGIN_MAX_FAILURES: int = 5  # sai liên tiếp theo email thì khóa tạm
    LOGIN_IP_MAX_FAILURES: int = 20  # sai theo IP (nhiều email từ một máy) thì khóa tạm
    LOGIN_LOCK_MINUTES: int = 15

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