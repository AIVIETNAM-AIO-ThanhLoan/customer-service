-- Thời điểm nhân viên đóng cuộc trò chuyện, để tab "Đã đóng" ở trang nhân viên hiện và sắp xếp theo đó.
-- Cuộc trò chuyện đóng rồi vẫn được giữ nguyên để xem lại hoặc mở lại.
ALTER TABLE tickets ADD COLUMN closed_at TIMESTAMPTZ;

-- Cuộc trò chuyện đã đóng từ trước: lấy lần hoạt động cuối làm thời điểm đóng gần đúng
UPDATE tickets SET closed_at = last_activity_at WHERE status = 'closed';

CREATE INDEX tickets_closed_at_idx ON tickets (closed_at DESC) WHERE status = 'closed';
