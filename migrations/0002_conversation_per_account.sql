-- Mỗi tài khoản khách có đúng một cuộc trò chuyện (một dòng tickets), giữ toàn bộ lịch sử.
--
-- Trước đây cuộc trò chuyện được xác định bằng session_id do trình duyệt gửi lên, nên một khách
-- biết session_id của khách khác có thể đọc và ghi vào cuộc trò chuyện đó. Từ migration này,
-- server xác định cuộc trò chuyện theo customer_id của tài khoản đang đăng nhập.
--
-- Trạng thái ticket:
--   bot    : chỉ bot trả lời, nhân viên không thấy trong danh sách
--   open   : cần nhân viên hoặc nhân viên đang xử lý
--   closed : nhân viên đã đóng; tin nhắn mới của khách mở lại chính ticket này

-- 1. Câu hỏi và trả lời đầu tiên trước đây nằm ở cột tickets; chuyển vào ticket_messages
--    để toàn bộ hội thoại nằm một chỗ. Thứ tự hiển thị theo (created_at, id).
INSERT INTO ticket_messages (ticket_id, sender, text, created_at)
SELECT id, 'customer', question, created_at
FROM tickets
WHERE question IS NOT NULL AND question <> '';

INSERT INTO ticket_messages (ticket_id, sender, text, created_at)
SELECT id, 'bot', bot_response, created_at + interval '1 millisecond'
FROM tickets
WHERE bot_response IS NOT NULL AND bot_response <> '';

CREATE INDEX IF NOT EXISTS ticket_messages_order_idx ON ticket_messages (ticket_id, created_at, id);

-- 2. Ảnh gắn với tin nhắn đã gửi kèm nó, để lịch sử hiện ảnh đúng chỗ.
--    Ảnh cũ: gắn với tin của khách gần nhất trước thời điểm gửi ảnh, trong cùng ticket.
ALTER TABLE attachments ADD COLUMN message_id BIGINT REFERENCES ticket_messages (id) ON DELETE SET NULL;
UPDATE attachments a
SET message_id = (
    SELECT m.id
    FROM ticket_messages m
    WHERE m.ticket_id = a.ticket_id
      AND m.sender = 'customer'
      AND m.created_at <= a.created_at
    ORDER BY m.created_at DESC, m.id DESC
    LIMIT 1
);
CREATE INDEX attachments_message_idx ON attachments (message_id);

-- 3. Gộp các ticket của cùng một khách thành một: giữ ticket đang mở, nếu không có thì
--    giữ ticket hoạt động gần nhất; chuyển tin nhắn và ảnh của các ticket còn lại sang đó.
CREATE TEMP TABLE ticket_keep ON COMMIT DROP AS
SELECT DISTINCT ON (customer_id) customer_id, id AS keep_id
FROM tickets
WHERE customer_id IS NOT NULL
ORDER BY customer_id, (status = 'open') DESC, last_activity_at DESC, id DESC;

UPDATE tickets k
SET staff_unread = agg.any_unread,
    last_activity_at = agg.last_activity
FROM (
    SELECT t.customer_id, bool_or(t.staff_unread) AS any_unread, max(t.last_activity_at) AS last_activity
    FROM tickets t
    WHERE t.customer_id IS NOT NULL
    GROUP BY t.customer_id
) agg
JOIN ticket_keep tk ON tk.customer_id = agg.customer_id
WHERE k.id = tk.keep_id;

UPDATE ticket_messages m
SET ticket_id = tk.keep_id
FROM tickets t
JOIN ticket_keep tk ON tk.customer_id = t.customer_id
WHERE m.ticket_id = t.id AND t.id <> tk.keep_id;

UPDATE attachments a
SET ticket_id = tk.keep_id
FROM tickets t
JOIN ticket_keep tk ON tk.customer_id = t.customer_id
WHERE a.ticket_id = t.id AND t.id <> tk.keep_id;

DELETE FROM tickets t
USING ticket_keep tk
WHERE t.customer_id = tk.customer_id AND t.id <> tk.keep_id;

-- 4. Ràng buộc mới: mỗi tài khoản một cuộc trò chuyện. Ticket cũ của khách chưa đăng nhập
--    (customer_id NULL) vẫn được giữ để tra cứu.
DROP INDEX IF EXISTS tickets_one_open_per_session;
CREATE UNIQUE INDEX tickets_one_per_customer ON tickets (customer_id);

ALTER TABLE tickets DROP CONSTRAINT IF EXISTS tickets_status_check;
ALTER TABLE tickets ADD CONSTRAINT tickets_status_check CHECK (status IN ('bot', 'open', 'closed'));
ALTER TABLE tickets ALTER COLUMN status SET DEFAULT 'bot';

-- session_id chỉ còn ý nghĩa với ticket cũ; cột câu hỏi và trả lời đã chuyển sang ticket_messages
ALTER TABLE tickets ALTER COLUMN session_id DROP NOT NULL;
ALTER TABLE tickets DROP COLUMN question;
ALTER TABLE tickets DROP COLUMN bot_response;
