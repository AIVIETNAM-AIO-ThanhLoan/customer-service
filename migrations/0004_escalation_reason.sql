-- Lý do chuyển cho nhân viên, để nhân viên nắm tình huống ngay khi mở cuộc trò chuyện.
-- Lấy từ tham số ly_do của công cụ chuyen_nhan_vien, hoặc do mã tự ghi (dữ liệu cá nhân, mã đơn, ảnh...).
-- Lần chuyển gần nhất ghi đè lần trước.
ALTER TABLE tickets ADD COLUMN escalation_reason TEXT;
