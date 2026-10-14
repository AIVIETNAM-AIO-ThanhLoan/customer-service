-- Nhật ký câu hỏi (query_logs) ghi thêm cách bot đã xử lý và gắn với tài khoản khách.
--
--   route         : bước đã quyết định kết quả: safety, order_code, tra_loi_faq, chuyen_nhan_vien, xem_gio,
--                   ngoai_pham_vi, hoặc tfidf (dự phòng khi LLM lỗi)
--   faq_id        : mục FAQ đã trả lời (nếu có)
--   router_error  : lý do không dùng được kết quả của LLM (mạng, công cụ lạ, mã FAQ không có...);
--                   có giá trị nghĩa là câu này đã được trả lời bằng đường dự phòng
--   customer_id   : khách đã hỏi; để xóa nhật ký khi xóa vĩnh viễn cuộc trò chuyện của khách
ALTER TABLE query_logs ADD COLUMN route TEXT;
ALTER TABLE query_logs ADD COLUMN faq_id TEXT;
ALTER TABLE query_logs ADD COLUMN router_error TEXT;
ALTER TABLE query_logs ADD COLUMN customer_id BIGINT REFERENCES customers (id) ON DELETE SET NULL;

CREATE INDEX query_logs_customer_idx ON query_logs (customer_id) WHERE customer_id IS NOT NULL;
CREATE INDEX query_logs_router_error_idx ON query_logs (created_at) WHERE router_error IS NOT NULL;

-- Dòng log cũ: gắn với khách nếu tìm được đúng một tin nhắn của đúng một khách có cùng nội dung
-- và cách nhau dưới 5 giây. Dòng không ghép được (khách vãng lai, cuộc trò chuyện đã xóa) giữ nguyên, không có chủ.
UPDATE query_logs q
SET customer_id = matched.customer_id
FROM (
    SELECT l.id AS log_id, min(t.customer_id) AS customer_id, count(DISTINCT t.customer_id) AS owners
    FROM query_logs l
    JOIN ticket_messages m
      ON m.sender = 'customer'
     AND m.text = l.query
     AND abs(extract(epoch FROM (m.created_at - l.created_at))) < 5
    JOIN tickets t ON t.id = m.ticket_id AND t.customer_id IS NOT NULL
    GROUP BY l.id
) matched
WHERE q.id = matched.log_id AND matched.owners = 1;
