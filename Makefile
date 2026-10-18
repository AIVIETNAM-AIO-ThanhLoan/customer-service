.PHONY: help up up-mock down restart build logs ps migrate test backup reset-db

help: ## Hiện danh sách lệnh
	@grep -E "^[a-z-]+:.*## " $(MAKEFILE_LIST) | awk -F ":.*## " "{printf \"  %-10s %s\\n\", \$$1, \$$2}"

up: ## Build (nếu cần) và chạy toàn bộ stack ở nền
	docker compose up -d --build

up-mock: ## Chạy cả stack cùng mock API đơn hàng (dữ liệu giả lập) để bot tra đơn
	docker compose --profile mock up -d --build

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

migrate: ## Áp dụng migration mới (backend cũng tự chạy khi khởi động)
	./.venv/bin/python -m src.migrate

test: ## Chạy test trên database tạm (cần Postgres đang chạy)
	./.venv/bin/pytest

backup: ## Sao lưu database vào thư mục backups/
	@mkdir -p backups
	docker compose exec -T db sh -c 'pg_dump -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -Fc' > backups/customer_service_$$(date +%Y%m%d_%H%M%S).dump
	@ls -1t backups | head -1

reset-db: ## XÓA toàn bộ dữ liệu Postgres (volume pgdata)
	@read -p "Xóa toàn bộ dữ liệu? Gõ yes để tiếp tục: " ans && [ "$$ans" = yes ] && docker compose down -v || echo "Đã hủy"
