# Build từ thư mục frontend: docker compose build frontend
FROM node:22-alpine AS build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

# Giai đoạn 2: chỉ giữ file tĩnh, nginx phục vụ giao diện và chuyển /api sang backend
FROM nginx:1.27-alpine

# Mẫu cấu hình được điền biến môi trường khi container khởi động (xem nginx/default.conf.template)
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY nginx/security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80 443
