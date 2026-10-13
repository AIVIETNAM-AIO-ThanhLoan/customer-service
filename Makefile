.PHONY: help up down restart build logs ps migrate reset-db

help: ## Hiện danh sách lệnh
	@grep -E "^[a-z-]+:.*## " $(MAKEFILE_LIST) | awk -F ":.*## " "{printf \"  %-10s %s\\n\", \$$1, \$$2}"

up: ## Build (nếu cần) và chạy toàn bộ stack ở nền
	docker compose up -d --build

down: ## Dừng stack, giữ nguyên dữ liệu
	docker compose down

restart: ## Khởi động lại các service
	docker compose restart

build: ## Build lại image mà không chạy
	docker compose build

logs: ## Xem log; dùng make logs s=backend để xem một service
	docker compose logs -f --tail=100 $(s)

ps: ## Trạng thái các container
	docker compose ps

migrate: ## Chuyển dữ liệu SQLite cũ sang Postgres (chạy một lần)
	./.venv/bin/python scripts/migrate_sqlite_to_pg.py

reset-db: ## XÓA toàn bộ dữ liệu Postgres (volume pgdata)
	@read -p "Xóa toàn bộ dữ liệu? Gõ yes để tiếp tục: " ans && [ "$$ans" = yes ] && docker compose down -v || echo "Đã hủy"
