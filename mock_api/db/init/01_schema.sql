-- Schema cho API giả lập đơn hàng và ticket (DỮ LIỆU GIẢ LẬP CHO TEST).
-- File này chỉ chạy khi volume của container được tạo lần đầu.

CREATE TABLE orders (
    ma_don_hang            TEXT PRIMARY KEY CHECK (ma_don_hang ~ '^DH[0-9]{8}$'),
    ma_van_don             TEXT UNIQUE CHECK (ma_van_don IS NULL OR ma_van_don ~ '^[A-Z]{3,12}[0-9]{4}$'),
    trang_thai             TEXT NOT NULL,
    ngay_dat               DATE,
    ngay_giao_du_kien      DATE,
    ngay_giao_thuc_te      DATE,
    khach_xac_nhan_da_nhan BOOLEAN NOT NULL DEFAULT FALSE,
    so_dien_thoai          TEXT NOT NULL,
    tinh_nhan              TEXT,
    san_pham               JSONB NOT NULL DEFAULT '[]'::jsonb,
    tong_tien              INTEGER CHECK (tong_tien IS NULL OR tong_tien >= 0),
    hoan_tien              JSONB,
    co_the_huy             BOOLEAN NOT NULL DEFAULT FALSE,
    co_the_doi_dia_chi     BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE SEQUENCE ticket_seq START 1;

CREATE TABLE tickets (
    ticket_id   TEXT PRIMARY KEY,
    intent      TEXT NOT NULL,
    uu_tien     TEXT NOT NULL CHECK (uu_tien IN ('khan_cap', 'cao', 'trung_binh', 'thap')),
    trang_thai  TEXT NOT NULL DEFAULT 'moi',
    ma_don_hang TEXT REFERENCES orders (ma_don_hang),
    slots       JSONB NOT NULL DEFAULT '{}'::jsonb,
    tao_luc     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX tickets_ma_don_hang_idx ON tickets (ma_don_hang);
