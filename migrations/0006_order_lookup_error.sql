-- Lỗi khi bot tra đơn hàng qua hệ thống đơn hàng (hết thời gian chờ, 5xx, chưa cấu hình...).
-- Tách khỏi router_error (lỗi của LLM) để thống kê riêng từng hệ thống. Có giá trị nghĩa là khách đã hỏi
-- về đơn nhưng bot không tra được và đã chuyển cho nhân viên.
-- route = 'order_lookup' là câu trả lời đến từ hệ thống đơn hàng.
ALTER TABLE query_logs ADD COLUMN lookup_error TEXT;
CREATE INDEX query_logs_lookup_error_idx ON query_logs (created_at) WHERE lookup_error IS NOT NULL;
