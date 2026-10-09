from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DEEPSEEK_API_KEY: str = ""
    TAVILY_API_KEY: str = ""
    STAFF_TOKEN: str = ""  # mật khẩu đăng nhập trang nhân viên, bắt buộc đặt trong .env

    CONFIDENCE_THRESHOLD: float = 0.5
    LLM_MODEL: str = "deepseek-flash"

    BASE_DIR: Path = Path(__file__).resolve().parent.parent
    DATA_FAQ_PATH: Path = BASE_DIR / "data" / "customers_service" / "kb" / "faq.json"
    LOGS_DB_PATH: Path = BASE_DIR / "logs" / "chatbot_logs.db"
    TICKETS_DB_PATH: Path = BASE_DIR / "logs" / "tickets.db"
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )


settings = Settings()