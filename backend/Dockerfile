# Build từ thư mục gốc dự án: docker compose build backend
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY src ./src
COPY migrations ./migrations
COPY backend ./backend
# Chỉ cần bộ FAQ lúc chạy; dữ liệu thô và đã xử lý không đưa vào image
COPY data/customers_service/kb ./data/customers_service/kb

RUN useradd --system --no-create-home app
USER app

EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
