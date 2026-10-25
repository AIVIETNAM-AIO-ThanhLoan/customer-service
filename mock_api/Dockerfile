# Build từ thư mục gốc dự án: docker compose --profile mock build mock-api
# DỮ LIỆU GIẢ LẬP, chỉ dùng để test.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Chỉ thư viện chạy API; pytest và httpx của mock_api/requirements.txt chỉ cần khi test
RUN pip install fastapi uvicorn "psycopg[binary]"

COPY mock_api ./mock_api
# app.py đọc quy tắc tạo ticket từ intents.json
COPY data/customers_service/kb/intents.json ./data/customers_service/kb/intents.json

RUN useradd --system --no-create-home app
USER app

EXPOSE 8000

CMD ["uvicorn", "mock_api.app:app", "--host", "0.0.0.0", "--port", "8000"]
