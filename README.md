# Trợ lý chăm sóc khách hàng (RAG)


Chatbot chăm sóc khách hàng cho shop đồ điện tử và phụ kiện online. Bot trả lời dựa trên kho FAQ, chuyển cho nhân viên khi cần, và có hai giao diện: trang khách hàng và trang nhân viên.

## Tính năng

- **Hiểu câu hỏi bằng LLM**: LLM chọn mục FAQ phù hợp nhất, không phụ thuộc vào câu mẫu. Ví dụ "phí ship bao nhiêu", "ship hết bao nhiêu tiền" và "tiền vận chuyển" đều được hiểu là cùng một ý.
- **Trả lời từ FAQ**: câu trả lời lấy nguyên văn từ kho FAQ, không để LLM viết lại.
- **Giờ hiện tại**: trả giờ theo múi giờ Việt Nam từ đồng hồ hệ thống.
- **Ngoài phạm vi**: từ chối lịch sự.
- **Chuyển nhân viên**: khi khách yêu cầu gặp người thật, hoặc khi câu hỏi chứa dữ liệu cá nhân (SĐT, email, CCCD, số thẻ) hoặc nội dung vi phạm chính sách. Hệ thống tạo ticket để nhân viên trả lời.
- **Trang nhân viên**: xem danh sách ticket, đọc hội thoại, trả lời và đóng ticket. Khách hàng nhận được trả lời trên trang của mình.
- **Ghi log**: mọi câu hỏi và nguồn trả lời được ghi vào Postgres (bảng `query_logs`).

## Kiến trúc

```
Trình duyệt khách ──┐                ┌── src/engine.py
                    ├─► backend/ (FastAPI) ─┤   ├─ safety.py   (rủi ro, dữ liệu cá nhân)
Trình duyệt nhân ───┘   /api/...          │   ├─ clock.py    (giờ hiện tại)
viên (/staff)                             │   ├─ router.py   (LLM chọn mục FAQ)
                                          │   ├─ retrievers.py (TF-IDF dự phòng)
                                          │   ├─ llm.py      (gọi DeepSeek)
                                          │   └─ logger.py   (ghi log Postgres)
                                          └── Postgres (Docker): tickets, ticket_messages, query_logs
```

Luồng xử lý một câu hỏi:

1. Kiểm tra rủi ro (dữ liệu cá nhân, vi phạm chính sách) → chuyển nhân viên.
2. LLM router chọn:
   - một mục FAQ → trả lời từ FAQ;
   - giờ hiện tại → trả giờ;
   - gặp nhân viên → chuyển nhân viên;
   - ngoài phạm vi → từ chối lịch sự.
3. Nếu router lỗi → dùng TF-IDF; không khớp thì chuyển nhân viên.

## Yêu cầu

- Python 3.14 (phiên bản đã kiểm tra; các bản thấp hơn chưa thử)
- Node.js 18 trở lên và npm
- Khóa API DeepSeek

## Cài đặt

### 1. Backend

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

### 2. Frontend

```bash
cd frontend
npm install
cd ..
```

### 3. Cấu hình `.env`

Tạo file `.env` ở thư mục gốc (không commit file này):

```env
DEEPSEEK_API_KEY=sk-...
STAFF_TOKEN=mat-khau-nhan-vien-cua-ban
```

| Biến | Bắt buộc | Mô tả |
|---|---|---|
| `DEEPSEEK_API_KEY` | Có | Khóa gọi LLM. Thiếu khóa thì router và câu trả lời LLM không hoạt động. |
| `STAFF_TOKEN` | Có | Mật khẩu đăng nhập trang nhân viên. Thiếu thì trang nhân viên trả lỗi 503. |
| `LLM_MODEL` | Không | Mặc định `deepseek-flash`. |
| `CONFIDENCE_THRESHOLD` | Không | Ngưỡng TF-IDF dự phòng, mặc định `0.5`. |
| `POSTGRES_*`, `DATABASE_URL` | Không | Kết nối Postgres. Mặc định khớp với `docker-compose.yml` (cổng `5434`). Xem `.env.example`. |

### 4. Postgres bằng Docker

```bash
cp .env.example .env          # rồi điền giá trị thật
docker compose up -d db       # chờ đến khi container ở trạng thái healthy
```

Lần đầu chạy, bảng được tạo tự động khi backend khởi động. Nếu có dữ liệu SQLite cũ trong `logs/`, chuyển một lần:

```bash
./.venv/bin/python scripts/migrate_sqlite_to_pg.py
```

Script dừng nếu bảng đã có dữ liệu, nên chạy lại an toàn. File SQLite gốc không bị xóa.
Dữ liệu Postgres nằm trong volume Docker `pgdata`; `make reset-db` sẽ xóa volume này (có xác nhận).

### 5. Chạy toàn bộ bằng Docker

Stack gồm ba service: `db` (Postgres), `backend` (FastAPI) và `frontend` (giao diện qua nginx, nginx chuyển `/api` sang backend).

```bash
make up        # build và chạy nền
make ps        # trạng thái các container
make logs s=backend
make down      # dừng, giữ dữ liệu
make help      # danh sách lệnh
```

| Địa chỉ | Dịch vụ |
|---|---|
| http://127.0.0.1:8080 | Trang khách hàng |
| http://127.0.0.1:8080/staff | Trang nhân viên |
| http://127.0.0.1:5434 | Postgres (kết nối từ máy local) |

Cổng frontend đổi được bằng `FRONTEND_PORT` trong `.env`. Backend không mở cổng ra ngoài; mọi request đi qua nginx.

## Chạy hệ thống

Cần chạy API trước, sau đó mới chạy giao diện. Mở hai terminal ở thư mục gốc.

**Terminal 1: API**

```bash
./.venv/bin/uvicorn backend.main:app --reload --port 8000
```

Đợi đến khi thấy `Application startup complete`.

**Terminal 2: giao diện**

```bash
cd frontend && npm run dev
```

Sau đó mở:

- Khách hàng: http://localhost:5173/
- Nhân viên: http://localhost:5173/staff (đăng nhập bằng `STAFF_TOKEN`)

Giao diện nhân viên tự làm mới danh sách ticket mỗi 5 giây. Trang khách hỏi trả lời mới mỗi 4 giây. Hai trang phải được mở trên cùng một trình duyệt để khách nhận được trả lời, vì mã phiên lưu trong `localStorage`.

### Build frontend

```bash
cd frontend && npm run build
```

## Kiểm tra và đánh giá

| Lệnh | Mục đích | Cần mạng/API |
|---|---|---|
| `./.venv/bin/python scripts/eval_retrieval.py` | Đánh giá TF-IDF dự phòng trên câu kiểm tra của FAQ | Không |
| `./.venv/bin/python scripts/eval_router.py` | Đánh giá LLM router trên câu kiểm tra và câu ngoài phạm vi | Có (DeepSeek) |
| `./.venv/bin/python scripts/test_deepseek_key.py` | Kiểm tra khóa DeepSeek | Có (DeepSeek) |

Chạy `eval_router.py` sau mỗi lần sửa prompt hoặc thêm mục FAQ. Lưu ý: bộ câu kiểm tra đã được dùng để tinh chỉnh prompt, nên nên bổ sung câu mới để kiểm tra độ khái quát.

## Cấu trúc thư mục

```
.
├── backend/                  API FastAPI
│   ├── main.py               các endpoint /api/chat và /api/staff/...
│   └── tickets.py            lưu và truy vấn ticket (Postgres)
├── frontend/                 giao diện React + Vite
│   └── src/
│       ├── Customer.jsx      trang khách hàng
│       ├── Staff.jsx         trang nhân viên
│       └── api.js            gọi API
├── src/                      logic chatbot
│   ├── config.py             cấu hình đọc từ .env
│   ├── engine.py             luồng xử lý chính
│   ├── router.py             LLM chọn mục FAQ
│   ├── retrievers.py         TF-IDF dự phòng
│   ├── safety.py             phát hiện rủi ro
│   ├── clock.py              giờ hiện tại
│   ├── llm.py                gọi DeepSeek và prompt
│   └── logger.py             ghi log
├── scripts/                  đánh giá và kiểm tra thủ công
├── data/customers_service/
│   └── kb/faq.json           kho FAQ mà bot dùng để trả lời
├── logs/                     SQLite cũ, chỉ dùng để chuyển dữ liệu (không còn được code đọc)
├── requirements.txt
└── .env                      khóa API và mật khẩu (không commit)
```

## Dữ liệu

Bot chỉ đọc `data/customers_service/kb/faq.json`. File này có 49 mục, mỗi mục gồm:

- `id`, `intent`
- `cau_hoi`: câu hỏi chính
- `cau_hoi_tuong_tu`: các cách hỏi khác, dùng để lập chỉ mục
- `cau_hoi_kiem_tra`: câu kiểm tra, không dùng khi chạy
- `tra_loi`: câu trả lời gửi cho khách

Các số liệu trong FAQ (phí ship, thời gian giao, hotline, giờ làm việc) là giá trị giả để chạy thử. **Cần thay bằng chính sách thật trước khi triển khai.**

Thư mục `data/customers_service/` còn các file nguồn và file phục vụ phân tích (`raw/`, `processed/`, `public/`, `reports/`, `kb/lexicon.json`, `kb/intents.json`). Bot không đọc các file này khi chạy.

## API

| Method | Đường dẫn | Mô tả |
|---|---|---|
| POST | `/api/chat` | Khách gửi câu hỏi. Body: `{session_id, message}`. |
| GET | `/api/chat/{session_id}/replies?after_id=0` | Khách nhận trả lời của nhân viên. |
| GET | `/api/staff/login` | Kiểm tra mật khẩu nhân viên. |
| GET | `/api/staff/tickets?status=open` | Danh sách ticket. |
| GET | `/api/staff/tickets/{id}` | Chi tiết ticket và các tin nhắn. |
| POST | `/api/staff/tickets/{id}/reply` | Nhân viên trả lời. Body: `{text}`. |
| POST | `/api/staff/tickets/{id}/close` | Đóng ticket. |

Các endpoint `/api/staff/...` cần header `X-Staff-Token`. Tài liệu tự động của FastAPI có tại http://localhost:8000/docs.

## Bảo mật

- Mật khẩu nhân viên là một mật khẩu dùng chung, không có tài khoản riêng. Chỉ phù hợp chạy nội bộ.
- Không có HTTPS và không giới hạn số request. Cần thêm trước khi đưa ra internet.
- Log và ticket lưu nguyên văn câu hỏi, kể cả số điện thoại hoặc email nếu khách gõ vào. Cần cân nhắc trước khi dùng thật.
- Không commit `.env`. File này đã có trong `.gitignore`.

## Xử lý lỗi thường gặp

| Triệu chứng | Nguyên nhân và cách xử lý |
|---|---|
| Trang khách báo "Không gửi được" | API chưa chạy. Khởi động uvicorn trước. |
| Trang nhân viên báo 503 | Chưa đặt `STAFF_TOKEN` trong `.env`, hoặc chưa khởi động lại uvicorn sau khi sửa `.env`. |
| Trang nhân viên báo 401 | Sai mật khẩu. |
| Bot trả lời "Lỗi API DeepSeek" hoặc "Lỗi kết nối LLM" | Kiểm tra `DEEPSEEK_API_KEY`, chạy `scripts/test_deepseek_key.py`. |
| Khách không thấy trả lời của nhân viên | Mở sai trình duyệt hoặc cửa sổ ẩn (khác mã phiên), hoặc chờ thêm vài giây. |
| `ModuleNotFoundError` | Chưa cài `requirements.txt` vào `.venv`, hoặc chạy lệnh bằng Python hệ thống thay vì `./.venv/bin/...`. |

## Giấy phép

Chưa xác định. Bổ sung trước khi công khai mã nguồn.
