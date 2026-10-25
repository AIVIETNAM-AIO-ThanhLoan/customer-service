"""Test cho API giả lập. Chạy: pytest mock_api/tests (từ thư mục gốc của project)."""
import pytest
from fastapi.testclient import TestClient

from mock_api.app import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh_store():
    client.post("/v1/test/reset")
    yield


# ---------- tra cứu đơn ----------

def test_tra_cuu_don_dang_van_chuyen():
    r = client.get("/v1/orders/DH10000001")
    assert r.status_code == 200
    assert r.json()["trang_thai"] == "dang_van_chuyen"


def test_so_dien_thoai_bi_che():
    r = client.get("/v1/orders/DH10000001")
    assert r.json()["so_dien_thoai"] == "090xxxxxxx"


def test_don_khong_ton_tai_tra_404():
    r = client.get("/v1/orders/DH99999999")
    assert r.status_code == 404


@pytest.mark.parametrize("ma", ["DH1234567", "dh12345678", "XX12345678", "DH 12345678"])
def test_ma_don_sai_dinh_dang_tra_400(ma):
    assert client.get(f"/v1/orders/{ma}").status_code == 400


def test_tra_cuu_theo_ma_van_don():
    r = client.get("/v1/orders/tracking/BUPBE2038")
    assert r.status_code == 200
    assert r.json()["ma_don_hang"] == "DH10000002"


def test_ma_van_don_khong_phan_biet_hoa_thuong():
    r = client.get("/v1/orders/tracking/bupbe2038")
    assert r.status_code == 200
    assert r.json()["ma_don_hang"] == "DH10000002"


def test_ma_van_don_khong_ton_tai():
    assert client.get("/v1/orders/tracking/ROBOT9999").status_code == 404


@pytest.mark.parametrize("ma", ["ROBOT30", "ROBOT30441", "1234", "DH12345678"])
def test_ma_van_don_sai_dinh_dang(ma):
    assert client.get(f"/v1/orders/tracking/{ma}").status_code == 400


# ---------- tạo ticket theo nhóm intent ----------

def test_giao_hang_cham_tao_ticket_uu_tien_cao():
    r = client.post("/v1/tickets", json={
        "intent": "giao_hang_cham",
        "slots": {"ma_don_hang": "DH10000002"},
    })
    assert r.status_code == 201
    body = r.json()
    assert body["uu_tien"] == "cao"
    assert body["ticket_id"] == "TK000001"


def test_thieu_slot_bat_buoc_tra_422_kem_danh_sach_thieu():
    # hang_loi_sai_thieu cần ma_don_hang, mo_ta_van_de, hinh_anh
    r = client.post("/v1/tickets", json={
        "intent": "hang_loi_sai_thieu",
        "slots": {"ma_don_hang": "DH10000003"},
    })
    assert r.status_code == 422
    assert set(r.json()["thieu"]) == {"mo_ta_van_de", "hinh_anh"}


def test_du_slot_hang_loi_tao_duoc_ticket():
    r = client.post("/v1/tickets", json={
        "intent": "hang_loi_sai_thieu",
        "slots": {
            "ma_don_hang": "DH10000003",
            "mo_ta_van_de": "thiếu cáp sạc",
            "hinh_anh": "anh_1.jpg",
        },
    })
    assert r.status_code == 201


def test_tai_khoan_chi_can_so_dien_thoai():
    r = client.post("/v1/tickets", json={
        "intent": "tai_khoan",
        "so_dien_thoai": "0901000001",
    })
    assert r.status_code == 201
    assert r.json()["uu_tien"] == "trung_binh"


def test_intent_bot_tra_loi_khong_tao_ticket():
    r = client.post("/v1/tickets", json={"intent": "tra_cuu_don_hang", "slots": {}})
    assert r.status_code == 422


def test_khieu_nai_khong_tao_ticket_ma_chuyen_nhan_vien():
    r = client.post("/v1/tickets", json={
        "intent": "khieu_nai",
        "slots": {"mo_ta_van_de": "shipper thái độ kém"},
    })
    assert r.status_code == 422


def test_intent_khong_ton_tai():
    r = client.post("/v1/tickets", json={"intent": "khong_co_intent", "slots": {}})
    assert r.status_code == 422


def test_ma_don_trong_ticket_khong_ton_tai():
    r = client.post("/v1/tickets", json={
        "intent": "giao_hang_cham",
        "slots": {"ma_don_hang": "DH99999999"},
    })
    assert r.status_code == 404


def test_xem_ticket_vua_tao():
    tao = client.post("/v1/tickets", json={
        "intent": "giao_hang_cham",
        "slots": {"ma_don_hang": "DH10000002"},
    }).json()
    r = client.get(f"/v1/tickets/{tao['ticket_id']}")
    assert r.status_code == 200
    assert r.json()["ma_don_hang"] == "DH10000002"


def test_ticket_khong_ton_tai():
    assert client.get("/v1/tickets/TK999999").status_code == 404


# ---------- lỗi giả lập ----------

def test_loi_timeout_gia_lap():
    r = client.get("/v1/orders/DH10000001", headers={"X-Mock-Fault": "timeout"})
    assert r.status_code == 504


def test_loi_500_gia_lap():
    r = client.post("/v1/tickets", json={"intent": "giao_hang_cham"},
                    headers={"X-Mock-Fault": "500"})
    assert r.status_code == 500


# ---------- reset ----------

def test_reset_xoa_ticket():
    client.post("/v1/tickets", json={"intent": "giao_hang_cham", "slots": {"ma_don_hang": "DH10000002"}})
    client.post("/v1/test/reset")
    assert client.get("/v1/tickets/TK000001").status_code == 404


# ---------- chỉ trả đơn của chủ đơn ----------

def test_chi_tra_don_cua_chu_don():
    mine = {"X-Customer-Phone": "0901000001"}
    assert client.get("/v1/orders/DH10000001", headers=mine).status_code == 200
    assert client.get("/v1/orders/tracking/ROBOT3044", headers={"X-Customer-Phone": "+84901000001"}).status_code == 200
    # Đơn của người khác trông như không có đơn
    assert client.get("/v1/orders/DH10000002", headers=mine).status_code == 404
    assert client.get("/v1/orders/tracking/BUPBE2038", headers=mine).status_code == 404
