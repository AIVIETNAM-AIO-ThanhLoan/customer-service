"""Lớp lưu trữ cho API giả lập. DỮ LIỆU GIẢ LẬP.

Chọn backend theo biến môi trường:
  - Có DATABASE_URL  -> PostgreSQL (bảng orders, tickets; schema ở mock_api/db/init/01_schema.sql)
  - Không có         -> bộ nhớ tạm, mất khi tắt server (dùng cho test nhanh)

Ví dụ DATABASE_URL: postgresql://cskh:cskh_dev@localhost:5435/cskh
"""
import json
import os
import threading
from datetime import date, datetime
from pathlib import Path

SEED_PATH = Path(__file__).resolve().parent / "seed" / "orders.json"
DATE_FIELDS = ("ngay_dat", "ngay_giao_du_kien", "ngay_giao_thuc_te")


def load_seed_orders() -> list[dict]:
    return json.loads(SEED_PATH.read_text(encoding="utf-8"))["orders"]


class MemoryStore:
    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self._orders = {o["ma_don_hang"]: json.loads(json.dumps(o)) for o in load_seed_orders()}
            self._tickets = {}
            self._next_ticket = 1

    def order_exists(self, ma_don_hang: str) -> bool:
        return ma_don_hang in self._orders

    def get_order(self, ma_don_hang: str) -> dict | None:
        order = self._orders.get(ma_don_hang)
        return json.loads(json.dumps(order)) if order else None

    def get_order_by_tracking(self, ma_van_don: str) -> dict | None:
        for order in self._orders.values():
            if order["ma_van_don"] == ma_van_don:
                return json.loads(json.dumps(order))
        return None

    def create_ticket(self, intent: str, uu_tien: str, ma_don_hang: str | None, slots: dict) -> dict:
        with self._lock:
            ticket_id = f"TK{self._next_ticket:06d}"
            self._next_ticket += 1
            ticket = {
                "ticket_id": ticket_id,
                "intent": intent,
                "uu_tien": uu_tien,
                "trang_thai": "moi",
                "ma_don_hang": ma_don_hang,
                "slots": slots,
                "tao_luc": datetime.now().isoformat(timespec="seconds"),
            }
            self._tickets[ticket_id] = ticket
            return ticket

    def get_ticket(self, ticket_id: str) -> dict | None:
        return self._tickets.get(ticket_id)


class PostgresStore:
    def __init__(self, url: str):
        import psycopg  # import ở đây để chạy test bộ nhớ không cần cài psycopg
        from psycopg.rows import dict_row

        self._psycopg = psycopg
        self._dict_row = dict_row
        self._url = url
        # Lần chạy đầu (bảng orders trống) thì nạp đơn mẫu, không cần gọi reset thủ công.
        with self._conn() as conn:
            empty = conn.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"] == 0
        if empty:
            self.reset()

    def _conn(self):
        return self._psycopg.connect(self._url, autocommit=True, row_factory=self._dict_row)

    @staticmethod
    def _order_to_dict(row: dict) -> dict:
        out = dict(row)
        for field in DATE_FIELDS:
            if isinstance(out.get(field), date):
                out[field] = out[field].isoformat()
        return out

    def reset(self):
        with self._conn() as conn:
            conn.execute("TRUNCATE tickets, orders")
            conn.execute("ALTER SEQUENCE ticket_seq RESTART WITH 1")
            for o in load_seed_orders():
                conn.execute(
                    """
                    INSERT INTO orders (ma_don_hang, ma_van_don, trang_thai, ngay_dat, ngay_giao_du_kien,
                        ngay_giao_thuc_te, khach_xac_nhan_da_nhan, so_dien_thoai, tinh_nhan, san_pham,
                        tong_tien, hoan_tien, co_the_huy, co_the_doi_dia_chi)
                    VALUES (%(ma_don_hang)s, %(ma_van_don)s, %(trang_thai)s, %(ngay_dat)s,
                        %(ngay_giao_du_kien)s, %(ngay_giao_thuc_te)s, %(khach_xac_nhan_da_nhan)s,
                        %(so_dien_thoai)s, %(tinh_nhan)s, %(san_pham)s, %(tong_tien)s, %(hoan_tien)s,
                        %(co_the_huy)s, %(co_the_doi_dia_chi)s)
                    """,
                    {**o, "san_pham": self._psycopg.types.json.Jsonb(o["san_pham"]),
                     "hoan_tien": self._psycopg.types.json.Jsonb(o["hoan_tien"])
                     if o["hoan_tien"] is not None else None},
                )

    def order_exists(self, ma_don_hang: str) -> bool:
        with self._conn() as conn:
            row = conn.execute("SELECT 1 FROM orders WHERE ma_don_hang = %s", (ma_don_hang,)).fetchone()
        return row is not None

    def get_order(self, ma_don_hang: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM orders WHERE ma_don_hang = %s", (ma_don_hang,)).fetchone()
        return self._order_to_dict(row) if row else None

    def get_order_by_tracking(self, ma_van_don: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM orders WHERE ma_van_don = %s", (ma_van_don,)).fetchone()
        return self._order_to_dict(row) if row else None

    def create_ticket(self, intent: str, uu_tien: str, ma_don_hang: str | None, slots: dict) -> dict:
        with self._conn() as conn:
            seq = conn.execute("SELECT nextval('ticket_seq') AS n").fetchone()["n"]
            ticket_id = f"TK{seq:06d}"
            row = conn.execute(
                """
                INSERT INTO tickets (ticket_id, intent, uu_tien, trang_thai, ma_don_hang, slots)
                VALUES (%s, %s, %s, 'moi', %s, %s)
                RETURNING ticket_id, intent, uu_tien, trang_thai, ma_don_hang, slots, tao_luc
                """,
                (ticket_id, intent, uu_tien, ma_don_hang, self._psycopg.types.json.Jsonb(slots)),
            ).fetchone()
        out = dict(row)
        out["tao_luc"] = out["tao_luc"].isoformat(timespec="seconds")
        return out

    def get_ticket(self, ticket_id: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT ticket_id, intent, uu_tien, trang_thai, ma_don_hang, slots, tao_luc
                FROM tickets WHERE ticket_id = %s
                """,
                (ticket_id,),
            ).fetchone()
        if not row:
            return None
        out = dict(row)
        out["tao_luc"] = out["tao_luc"].isoformat(timespec="seconds")
        return out


def make_store():
    url = os.environ.get("DATABASE_URL")
    return PostgresStore(url) if url else MemoryStore()
