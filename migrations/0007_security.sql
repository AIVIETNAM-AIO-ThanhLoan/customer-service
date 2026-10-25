-- Các bản vá bảo mật: che dữ liệu khi lưu, xác minh email, đặt lại mật khẩu, đồng ý quyền riêng tư,
-- khóa tạm khi đăng nhập sai nhiều lần, và nhật ký kiểm toán không sửa được.

-- Tài khoản: xác minh email và số điện thoại, đồng ý thông báo quyền riêng tư.
-- Bot chỉ tra đơn có số điện thoại trùng số đã xác minh (OTP) của tài khoản, nên một số đã xác minh
-- chỉ thuộc một tài khoản. Số chưa xác minh không bị ràng buộc, để không ai giữ chỗ số của người khác.
ALTER TABLE customers ADD COLUMN email_verified_at TIMESTAMPTZ;
ALTER TABLE customers ADD COLUMN phone_verified_at TIMESTAMPTZ;
ALTER TABLE customers ADD COLUMN consent_version TEXT;
ALTER TABLE customers ADD COLUMN consent_at TIMESTAMPTZ;
CREATE UNIQUE INDEX customers_verified_phone_key ON customers (phone) WHERE phone_verified_at IS NOT NULL;

-- Cột text chỉ còn bản đã che dữ liệu cá nhân. Bản gốc (đã bỏ số thẻ, chỉ giữ 4 số cuối) được mã hóa
-- AES-256-GCM ở đây, chỉ người có mật khẩu xem bản gốc mới giải mã được.
ALTER TABLE ticket_messages ADD COLUMN text_encrypted BYTEA;

-- Đếm lần thất bại để khóa tạm (đăng nhập sai, dò mật khẩu nhân viên, gửi email quá nhiều)
CREATE TABLE auth_throttle (
    key           TEXT PRIMARY KEY,
    failures      INTEGER NOT NULL DEFAULT 0,
    window_start  TIMESTAMPTZ NOT NULL DEFAULT now(),
    locked_until  TIMESTAMPTZ
);

-- Token dùng một lần cho xác minh email, đặt lại mật khẩu và mã OTP xác minh số điện thoại; chỉ lưu mã băm.
-- payload: số điện thoại đang chờ xác minh (với verify_phone).
CREATE TABLE account_tokens (
    token_hash   TEXT PRIMARY KEY,
    customer_id  BIGINT NOT NULL REFERENCES customers (id) ON DELETE CASCADE,
    purpose      TEXT NOT NULL CHECK (purpose IN ('verify_email', 'reset_password', 'verify_phone')),
    payload      TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at   TIMESTAMPTZ NOT NULL,
    used_at      TIMESTAMPTZ
);
CREATE INDEX account_tokens_customer_idx ON account_tokens (customer_id, purpose);

-- Nhật ký kiểm toán: ai làm gì với dữ liệu nào, lúc nào. Không chứa nội dung tin nhắn.
-- Mỗi dòng giữ mã băm của dòng trước (chuỗi băm): sửa hay xóa một dòng ở giữa sẽ bị phát hiện.
CREATE TABLE audit_log (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at   TIMESTAMPTZ NOT NULL,
    actor_type   TEXT NOT NULL CHECK (actor_type IN ('customer', 'staff', 'system', 'anonymous')),
    actor_id     BIGINT,
    actor_label  TEXT,
    ip           TEXT,
    user_agent   TEXT,
    action       TEXT NOT NULL,
    target_type  TEXT,
    target_id    TEXT,
    details      JSONB NOT NULL DEFAULT '{}'::jsonb,
    prev_hash    TEXT NOT NULL,
    hash         TEXT NOT NULL UNIQUE
);
CREATE INDEX audit_log_target_idx ON audit_log (target_type, target_id);
CREATE INDEX audit_log_actor_idx ON audit_log (actor_type, actor_id);

-- Chặn sửa và xóa ở mức database, kể cả khi ứng dụng có lỗi
CREATE FUNCTION audit_log_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log chỉ được thêm dòng, không được sửa hay xóa';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER audit_log_no_update_delete BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_append_only();
-- Chủ bảng (role chạy migration) vẫn tắt được trigger. Khi chạy thật, backend nên dùng một role riêng
-- chỉ có quyền INSERT và SELECT trên bảng này (xem README, mục Bảo mật).
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM PUBLIC;
