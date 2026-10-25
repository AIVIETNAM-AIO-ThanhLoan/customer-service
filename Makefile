.PHONY: help up up-mock down restart build logs ps migrate test backup reset-db certs key audit-verify mask-data

help: ## Hiện danh sách lệnh
	@grep -E "^[a-z-]+:.*## " $(MAKEFILE_LIST) | awk -F ":.*## " "{printf \"  %-10s %s\\n\", \$$1, \$$2}"

up: certs ## Build (nếu cần) và chạy toàn bộ stack ở nền (https://localhost:8443)
	docker compose up -d --build

up-mock: certs ## Chạy cả stack cùng mock API đơn hàng (dữ liệu giả lập) để bot tra đơn
	docker compose --profile mock up -d --build

certs: certs/tls.crt ## Tạo chứng chỉ HTTPS tự ký cho máy local (chỉ tạo nếu chưa có)

certs/tls.crt:
	@mkdir -p certs
	openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=localhost" \
		-addext "subjectAltName=DNS:localhost,IP:127.0.0.1" -keyout certs/tls.key -out certs/tls.crt
	@chmod 600 certs/tls.key

key: ## In ra một khóa mới cho DATA_ENCRYPTION_KEY (dán vào .env, KHÔNG đổi khóa khi đã có dữ liệu)
	@./.venv/bin/python -m src.crypto

audit-verify: ## Kiểm tra nhật ký kiểm toán có bị sửa hay xóa không
	docker compose exec -T backend python -m backend.audit

mask-data: ## Che dữ liệu cá nhân trong tin nhắn và nhật ký đã lưu từ trước (chạy sau khi sao lưu)
	docker compose exec -T backend python -m backend.mask_existing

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
