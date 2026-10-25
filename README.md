# Trợ lý chăm sóc khách hàng (RAG)


Chatbot chăm sóc khách hàng cho shop đồ điện tử và phụ kiện online. Bot trả lời dựa trên kho FAQ, chuyển cho nhân viên khi cần, và có hai giao diện: trang khách hàng và trang nhân viên.

## Tính năng

- **Hiểu câu hỏi bằng LLM (tool calling)**: LLM gọi một trong bốn công cụ để chọn mục FAQ phù hợp nhất, không phụ thuộc vào câu mẫu. Ví dụ "phí ship bao nhiêu", "ship hết bao nhiêu tiền" và "tiền vận chuyển" đều được hiểu là cùng một ý.
- **Trả lời từ FAQ**: câu trả lời lấy nguyên văn từ kho FAQ, không để LLM viết lại.
- **Giờ hiện tại**: trả giờ theo múi giờ Việt Nam từ đồng hồ hệ thống.
- **Ngoài phạm vi**: từ chối lịch sự.
- **Tra đơn hàng**: khách gửi mã đơn (`DH` + 8 chữ số) hoặc mã vận đơn (ví dụ `ROBOT3044`), bot tra qua hệ thống đơn hàng và trả lời trạng thái, ngày giao dự kiến, hoàn tiền bằng câu mẫu cố định theo từng trạng thái (không để LLM viết lời, không nói số điện thoại hay tổng tiền). Khách đòi gặp người hoặc khiếu nại thì vẫn chuyển nhân viên, không tra đơn. Hệ thống đơn hàng lỗi thì chuyển nhân viên tra giúp, khách không thấy lỗi kỹ thuật.
- **Chuyển nhân viên**: khi khách yêu cầu gặp người thật, khi câu hỏi chứa dữ liệu cá nhân (SĐT, email, CCCD, số thẻ) hoặc nội dung vi phạm chính sách, hoặc khi hỏi một mục FAQ có cờ `chuyen_nhan_vien` (ví dụ khiếu nại). Nhân viên thấy lý do chuyển ở đầu cuộc trò chuyện.
- **Tài khoản khách hàng**: khách phải đăng ký, đăng nhập mới chat được. Mỗi tài khoản có một cuộc trò chuyện duy nhất, lịch sử được giữ khi tải lại trang hoặc đổi thiết bị.
- **Gửi ảnh**: khách gửi ảnh JPEG, PNG, GIF, WebP (tối đa 5 MB); ảnh được chuyển cho nhân viên.
- **Trang nhân viên** (`/staff`): bảng quản lý có tìm kiếm (tên, email, nội dung tin nhắn), các tab Cần hỗ trợ / Chưa đọc / Tất cả / Chỉ bot / Đã đóng kèm số đếm, dải màu và nhãn theo trạng thái, cột "Liên hệ lần cuối", phân trang. Bấm một dòng để mở panel hội thoại: đọc toàn bộ lịch sử và ảnh, trả lời (Enter để gửi), đóng hoặc mở lại. Ticket đã đóng được giữ ở tab "Đã đóng". Khi nhân viên đã trả lời, bot im lặng cho đến khi đóng, trừ việc tra đơn: tin có mã đơn hoặc mã vận đơn (không đòi gặp người, không khiếu nại, không có dữ liệu cá nhân) vẫn do bot tra và trả lời để giảm việc cho nhân viên, không làm ticket hiện "chưa đọc", và chỉ trả lời khi tìm thấy đơn; khách nhắn lại sau khi đóng thì cuộc trò chuyện được mở lại.
- **Ghi log**: mọi câu hỏi được ghi vào Postgres (bảng `query_logs`) cùng nguồn trả lời, công cụ router đã chọn (`route`), mục FAQ (`faq_id`), và lý do LLM lỗi nếu phải dùng đường dự phòng (`router_error`).

## Kiến trúc

```
Trình duyệt khách ──┐                ┌── src/engine.py
                    ├─► backend/ (FastAPI) ─┤   ├─ safety.py   (rủi ro, dữ liệu cá nhân)
Trình duyệt nhân ───┘   /api/...          │   ├─ clock.py    (giờ hiện tại)
viên (/staff)                             │   ├─ router.py   (LLM chọn mục FAQ)
                                          │   ├─ retrievers.py (TF-IDF dự phòng)
                                          │   ├─ llm.py      (gọi DeepSeek)
                                          │   └─ logger.py   (ghi log Postgres)
                                          └── Postgres (Docker): customers, tickets, ticket_messages, attachments, query_logs
```

Luồng xử lý một câu hỏi:

1. Bộ lọc an toàn → chuyển nhân viên, không gọi LLM: số điện thoại (kể cả có dấu cách hoặc chấm), email, số thẻ (đi kèm chữ "thẻ", hoặc 15 đến 16 chữ số đúng thuật toán Luhn), giấy tờ hoặc tài khoản ngân hàng khi đi kèm từ như "cccd", "stk"; nội dung vi phạm chính sách; chửi bậy. Giá tiền, mã đơn, số lượng, IMEI, serial và mã vận đơn không bị chặn. Các từ dễ trùng với từ thường ("ma túy", "mã độc") chỉ so khớp có dấu; chỉ khi khách gõ cả câu không dấu mới so khớp dạng không dấu.
2. Tin có mã đơn (`DH` + 8 chữ số) hoặc mã vận đơn: tra đơn qua `ORDER_API_URL` và trả lời bằng câu mẫu theo trạng thái đơn. Đơn không tồn tại thì nhờ khách kiểm tra lại mã. Hệ thống đơn hàng lỗi thì chuyển nhân viên (với mã đơn) hoặc để bot trả lời như thường (với mã vận đơn, vì chữ cộng bốn chữ số như `USB2024` có thể không phải mã vận đơn). Nếu router (bước 3) cho thấy khách đòi gặp người hoặc khiếu nại thì không tra đơn mà chuyển nhân viên.
3. LLM router nhận vài tin gần nhất của cuộc trò chuyện (dạng văn bản trong message của người dùng, đã che dữ liệu cá nhân) để hiểu câu hỏi nối tiếp, rồi gọi đúng một công cụ (khai báo bằng JSON Schema):
   - `tra_loi_faq(ma)`: `ma` là enum các id FAQ, nên LLM không thể trả mã không tồn tại → trả nguyên văn câu trả lời của FAQ. Mục có cờ `chuyen_nhan_vien` còn chuyển cuộc trò chuyện cho nhân viên;
   - `chuyen_nhan_vien(ly_do)`: khách muốn gặp người thật → chuyển nhân viên, `ly_do` được ghi lại;
   - `xem_gio()`: trả giờ từ đồng hồ hệ thống;
   - `ngoai_pham_vi()`: từ chối lịch sự.
4. Router chỉ một bước, không vòng lặp, kết quả không đưa lại cho LLM viết lời nên bot không bịa. Nếu LLM lỗi, gọi công cụ lạ, trả mã FAQ không có, hoặc trả lời bằng chữ thay vì gọi công cụ → coi là lỗi, dùng TF-IDF; không khớp thì chuyển nhân viên. Khi LLM lỗi, yêu cầu gặp người thật ("gặp nhân viên", "nói chuyện với người thật") vẫn được nhận ra bằng từ khóa và chuyển nhân viên.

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
DATA_ENCRYPTION_KEY=...        # make key
STAFF_REVEAL_TOKEN=...         # mật khẩu riêng để xem bản gốc tin nhắn, chỉ giao cho quản lý
```

| Biến | Bắt buộc | Mô tả |
|---|---|---|
| `DEEPSEEK_API_KEY` | Có | Khóa gọi LLM. Thiếu khóa thì router và câu trả lời LLM không hoạt động. |
| `STAFF_TOKEN` | Có | Mật khẩu đăng nhập trang nhân viên. Thiếu thì trang nhân viên trả lỗi 503. |
| `LLM_MODEL` | Không | Mặc định `deepseek-flash`. |
| `LLM_THINKING` | Không | Mặc định `false`: tắt chế độ suy luận của router cho nhanh (khoảng 0,8 giây mỗi câu). Đặt `true` nếu thấy chọn sai nhiều. |
| `LLM_TIMEOUT_SECONDS` | Không | Mặc định `10`. Thời gian chờ mỗi lần gọi LLM; lỗi tạm thời được thử lại một lần nên khách chờ tối đa khoảng gấp đôi. |
| `ORDER_API_URL` | Không | Địa chỉ hệ thống đơn hàng để bot tra đơn (`GET /v1/orders/{mã}`). Để trống thì bot không tra đơn, chỉ chuyển nhân viên. Trong Docker mặc định là mock API `http://mock-api:8000`; đặt `ORDER_API_URL=` (trống) trong `.env` để tắt. |
| `ORDER_API_TIMEOUT_SECONDS` | Không | Mặc định `3`. Thời gian chờ hệ thống đơn hàng; quá hạn thì chuyển nhân viên. |
| `LLM_STRICT_TOOLS` | Không | Mặc định `false`. Bật strict mode của DeepSeek (đường dẫn `/beta`); khi thử cho kết quả kém hơn nên để tắt. |
| `CONFIDENCE_THRESHOLD` | Không | Ngưỡng TF-IDF dự phòng, mặc định `0.5`. |
| `POSTGRES_*`, `DATABASE_URL` | Không | Kết nối Postgres. Mặc định khớp với `docker-compose.yml` (cổng `5434`). Xem `.env.example`. |
| `DATA_ENCRYPTION_KEY` | Nên có | Khóa AES-256 (base64 của 32 byte, tạo bằng `make key`) để mã hóa bản gốc tin nhắn có dữ liệu cá nhân. Thiếu thì chỉ lưu bản đã che. **Mất khóa là mất bản gốc; đổi khóa thì bản gốc cũ không đọc được.** Cất khóa ở nơi khác với bản sao lưu database. |
| `STAFF_REVEAL_TOKEN` | Không | Mật khẩu riêng để xem bản gốc tin nhắn ở trang nhân viên. Trống thì không ai xem được. |
| `COOKIE_SECURE` | Không | Mặc định `true`: cookie đăng nhập chỉ gửi qua HTTPS. Đặt `false` khi chạy giao diện dev bằng Vite (`http://localhost:5173`). |
| `APP_BASE_URL` | Không | Địa chỉ trang web dùng trong link email. Mặc định `https://localhost:8443`. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Khi chạy thật | Gửi email xác minh và đặt lại mật khẩu. Không cấu hình thì link được ghi vào log backend (`make logs s=backend`). |
| `SMS_API_URL`, `SMS_API_TOKEN` | Khi chạy thật | Gửi mã OTP xác minh số điện thoại (POST JSON `{to, text}`; sửa `backend/notify.py` cho khớp nhà cung cấp). Không cấu hình thì mã được ghi vào log backend. |
| `ORDER_LOOKUP_REQUIRE_VERIFIED` | Không | Mặc định `false`: chỉ cần số điện thoại của tài khoản trùng số đặt hàng. Đặt `true` để bắt buộc xác minh email và số điện thoại trước khi tra đơn. |
| `PASSWORD_BREACH_CHECK` | Không | Mặc định `true`: kiểm tra mật khẩu với Have I Been Pwned (chỉ gửi 5 ký tự đầu của mã băm SHA-1). Không gọi được thì bỏ qua, không chặn đăng ký. |
| `PRIVACY_NOTICE_VERSION` | Không | Phiên bản thông báo xử lý dữ liệu. Đổi giá trị thì mọi khách phải đồng ý lại trước khi chat. |
| `LLM_BASE_URL` | Không | Mặc định `https://api.deepseek.com`. Đổi sang máy chủ LLM tự triển khai (API tương thích OpenAI) để dữ liệu không ra khỏi hạ tầng của shop. |
| `CHAT_MAX_PER_MINUTE`, `LOGIN_MAX_FAILURES`, `LOGIN_IP_MAX_FAILURES`, `LOGIN_LOCK_MINUTES` | Không | Giới hạn tần suất: 20 tin mỗi phút mỗi khách; sai mật khẩu 5 lần theo email hoặc 20 lần theo IP thì khóa 15 phút. |

### 4. Postgres bằng Docker

```bash
cp .env.example .env          # rồi điền giá trị thật
docker compose up -d db       # chờ đến khi container ở trạng thái healthy
```

Schema được quản lý bằng migration trong thư mục `migrations/` (file `.sql` đánh số). Backend tự áp dụng migration mới khi khởi động; có thể chạy tay bằng `make migrate`. Các file đã chạy được ghi trong bảng `schema_migrations`.

Thay đổi schema: thêm file mới (ví dụ `0003_ten_thay_doi.sql`), không sửa file đã chạy. Nên chạy `make backup` trước khi áp dụng migration lên dữ liệu thật.

Dữ liệu Postgres nằm trong volume Docker `pgdata`; `make reset-db` sẽ xóa volume này (có xác nhận).

### 5. Chạy toàn bộ bằng Docker

Stack gồm ba service: `db` (Postgres), `backend` (FastAPI) và `frontend` (giao diện qua nginx, nginx chuyển `/api` sang backend). Thêm hai service tùy chọn thuộc profile `mock`: `mock-db` (Postgres 16 chứa đơn mẫu) và `mock-api` (API giả lập đơn hàng và ticket), để bot tra đơn khi test.

```bash
make up        # tạo chứng chỉ HTTPS tự ký (lần đầu), build và chạy nền
make up-mock   # như trên, kèm mock API đơn hàng (dữ liệu giả lập) để bot tra đơn
make ps        # trạng thái các container
make logs s=backend
make down      # dừng, giữ dữ liệu
make help      # danh sách lệnh
```

| Địa chỉ | Dịch vụ |
|---|---|
| https://localhost:8443 | Trang khách hàng (chứng chỉ tự ký: trình duyệt cảnh báo lần đầu, chọn tiếp tục) |
| https://localhost:8443/staff | Trang nhân viên |
| http://127.0.0.1:8080 | Chỉ chuyển hướng sang HTTPS |
| http://127.0.0.1:5434 | Postgres (kết nối từ máy local) |
| http://127.0.0.1:8765/docs | Mock API đơn hàng (chỉ khi chạy `make up-mock`; đơn mẫu `DH10000001` đến `DH10000015`) |

Cổng đổi được bằng `HTTPS_PORT` và `FRONTEND_PORT` trong `.env`. Backend không mở cổng ra ngoài; mọi request đi qua nginx. Chạy thật thì thay `certs/tls.crt` và `certs/tls.key` bằng chứng chỉ thật (ví dụ Let's Encrypt) và đặt `APP_BASE_URL` đúng tên miền.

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

Vite chạy bằng http, nên khi chạy kiểu này đặt `COOKIE_SECURE=false` trong `.env` (không thì Safari không gửi cookie đăng nhập). Link xác minh email và mã OTP được in ra terminal 1.

Sau đó mở:

- Khách hàng: http://localhost:5173/
- Nhân viên: http://localhost:5173/staff (đăng nhập bằng `STAFF_TOKEN`)

Giao diện nhân viên tự làm mới danh sách mỗi 5 giây. Trang khách hỏi tin mới mỗi 4 giây. Cuộc trò chuyện gắn với tài khoản khách, nên khách thấy lịch sử và trả lời của nhân viên trên bất kỳ thiết bị nào đã đăng nhập.

### Build frontend

```bash
cd frontend && npm run build
```

## Kiểm tra và đánh giá

| Lệnh | Mục đích | Cần mạng/API |
|---|---|---|
| `make test` | Chạy toàn bộ test tự động (API, tài khoản, cuộc trò chuyện, ảnh, migration) trên một database tạm | Không, nhưng cần Postgres đang chạy |
| `./.venv/bin/python scripts/eval_retrieval.py` | Đánh giá TF-IDF dự phòng trên câu kiểm tra của FAQ | Không |
| `./.venv/bin/python scripts/eval_router.py` | Đánh giá router (tool calling) trên câu FAQ, câu gặp nhân viên, hỏi giờ và ngoài phạm vi; in độ chính xác từng nhóm và thời gian mỗi lần gọi | Có (DeepSeek) |
| `./.venv/bin/python scripts/test_deepseek_key.py` | Kiểm tra khóa DeepSeek | Có (DeepSeek) |

Chạy `eval_router.py` sau mỗi lần sửa prompt hoặc thêm mục FAQ. Lưu ý: bộ câu kiểm tra đã được dùng để tinh chỉnh prompt, nên nên bổ sung câu mới để kiểm tra độ khái quát.

## Cấu trúc thư mục

```
.
├── backend/                  API FastAPI
│   ├── main.py               các endpoint /api/chat và /api/staff/...
│   ├── tickets.py            cuộc trò chuyện của khách (mỗi tài khoản một dòng tickets)
│   ├── accounts.py           tài khoản khách, băm mật khẩu, phiên đăng nhập
│   ├── auth_routes.py        endpoint /api/auth/...
│   └── attachments.py        kiểm tra ảnh tải lên
├── frontend/                 giao diện React + Vite
│   └── src/
│       ├── Customer.jsx      trang khách hàng
│       ├── Auth.jsx          đăng nhập, tạo tài khoản
│       ├── Staff.jsx         trang nhân viên
│       └── api.js            gọi API
├── src/                      logic chatbot
│   ├── config.py             cấu hình đọc từ .env
│   ├── engine.py             luồng xử lý chính
│   ├── router.py             router tool calling: LLM chọn một công cụ
│   ├── retrievers.py         TF-IDF dự phòng
│   ├── orders.py             client tra đơn qua hệ thống đơn hàng
│   ├── order_answers.py      câu trả lời cố định theo trạng thái đơn
│   ├── safety.py             phát hiện rủi ro
│   ├── clock.py              giờ hiện tại
│   ├── llm.py                gọi DeepSeek
│   ├── logger.py             ghi log
│   ├── db.py                 kết nối Postgres
│   └── migrate.py            chạy migration
├── migrations/               schema database, mỗi file chạy một lần
├── tests/                    test tự động (pytest)
├── scripts/                  đánh giá, dựng và kiểm tra bộ dữ liệu
├── mock_api/                 API giả lập đơn hàng và ticket để test (xem mock_api/README.md)
├── docs/                     tài liệu quy trình sản phẩm
├── data/customers_service/
│   ├── README.md             mô tả bộ dữ liệu, 19 nhóm vấn đề, cách dựng lại
│   └── kb/faq.json           kho FAQ mà bot dùng để trả lời
├── backups/                  bản sao lưu từ `make backup` (không commit)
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
- `chuyen_nhan_vien` (tùy chọn, `true`): khi bot trả lời mục này, cuộc trò chuyện cũng được chuyển cho nhân viên (dùng cho mục mà câu trả lời nói "đã chuyển cho nhân viên", như khiếu nại)

Yêu cầu gặp người thật **không** nằm trong FAQ mà do công cụ `chuyen_nhan_vien` của router xử lý; mục hotline (`faq_045`) chỉ trả lời về số điện thoại và giờ tổng đài.

Các số liệu trong FAQ (phí ship, thời gian giao, hotline, giờ làm việc) là giá trị giả để chạy thử. **Cần thay bằng chính sách thật trước khi triển khai.**

Thư mục `data/customers_service/` còn các file nguồn và file phục vụ phân tích (`raw/`, `processed/`, `public/`, `reports/`, `kb/lexicon.json`, `kb/intents.json`). Bot không đọc các file này khi chạy. Cách dựng lại và kiểm tra bộ dữ liệu (`scripts/build_dataset.py`, `scripts/check_dataset.py`) nằm trong [data/customers_service/README.md](data/customers_service/README.md).

## API

| Method | Đường dẫn | Mô tả |
|---|---|---|
| POST | `/api/auth/register` | Tạo tài khoản. Body: `{email, full_name, phone, password, accept_privacy}`. Gửi link xác minh email và mã OTP tới số điện thoại. |
| POST | `/api/auth/login` | Đăng nhập. Body: `{email, password}`. Sai nhiều lần trả 429. |
| POST | `/api/auth/logout` | Đăng xuất. |
| GET | `/api/auth/me` | Tài khoản đang đăng nhập (`null` nếu chưa), kèm `email_verified`, `phone_verified`, `consent_required`. |
| POST | `/api/auth/consent` | Đồng ý thông báo xử lý dữ liệu. Body: `{version}`. |
| POST | `/api/auth/verify-email` | Xác minh email. Body: `{token}` (từ link trong email). `/verify-email/resend` gửi lại. |
| POST | `/api/auth/forgot-password` | Gửi link đặt lại mật khẩu (luôn trả cùng một câu). Body: `{email}`. |
| POST | `/api/auth/reset-password` | Đặt mật khẩu mới và đăng xuất mọi thiết bị. Body: `{token, password}`. |
| POST | `/api/auth/phone` | Đổi số điện thoại. Body: `{phone, password}`; gửi mã tới số mới. `/phone/resend` gửi lại mã cho số khai khi đăng ký. |
| POST | `/api/auth/phone/verify` | Nhập mã OTP. Body: `{code}`. |
| POST | `/api/chat` | Khách gửi câu hỏi. Body: `{message}`. Trả về các tin vừa ghi. |
| POST | `/api/chat/image` | Khách gửi ảnh (multipart: `file`, `message` tùy chọn). |
| GET | `/api/chat/messages?after_id=0` | Lịch sử trò chuyện; `after_id` để chỉ lấy tin mới. |
| GET | `/api/chat/attachments/{id}` | Ảnh trong cuộc trò chuyện của chính khách đó. |
| GET | `/api/staff/login` | Kiểm tra mật khẩu nhân viên. |
| GET | `/api/staff/tickets` | Danh sách, tham số tùy chọn: `status` (`bot`, `open`, `closed`), `unread=true`, `q` (tìm kiếm), `limit`, `offset`. Trả kèm `total` và `counts` cho các tab. |
| GET | `/api/staff/tickets/{id}` | Chi tiết và toàn bộ tin nhắn. |
| GET | `/api/staff/attachments/{id}` | Ảnh khách gửi. |
| POST | `/api/staff/messages/{id}/reveal` | Bản gốc của tin đã che dữ liệu cá nhân. Cần thêm header `X-Reveal-Token`. Có ghi nhật ký kiểm toán. |
| POST | `/api/staff/tickets/{id}/read` | Đánh dấu đã đọc. |
| POST | `/api/staff/tickets/{id}/reply` | Nhân viên trả lời. Body: `{text}`. |
| POST | `/api/staff/tickets/{id}/close` | Đóng (không xóa, chuyển sang tab "Đã đóng"). |
| POST | `/api/staff/tickets/{id}/reopen` | Mở lại cuộc trò chuyện đã đóng. |
| DELETE | `/api/staff/tickets/{id}` | Xóa vĩnh viễn cuộc trò chuyện đã đóng, kèm tin nhắn, ảnh và nhật ký câu hỏi của khách (`query_logs`). Ticket chưa đóng trả 409. |

Các endpoint `/api/chat/...` cần đăng nhập (cookie `cs_session`, do `/api/auth/login` đặt) và đã đồng ý thông báo xử lý dữ liệu (403 nếu chưa). Các endpoint `/api/staff/...` cần header `X-Staff-Token`. Tài liệu tự động của FastAPI có tại http://localhost:8000/docs.

## Bảo mật

**Dữ liệu cá nhân**
- Tin của khách và nhật ký câu hỏi (`query_logs`) được che bằng `mask_personal_data` trước khi lưu: số điện thoại, email, số thẻ, số tài khoản, số giấy tờ thành nhãn như `[số điện thoại]`. Nhân viên, ô tìm kiếm và LLM chỉ thấy bản đã che.
- Bản gốc được mã hóa AES-256-GCM vào `ticket_messages.text_encrypted` (khóa `DATA_ENCRYPTION_KEY`, không nằm trong database). Số thẻ trong bản gốc chỉ còn 4 số cuối: **không bao giờ lưu số thẻ đầy đủ.** Nhật ký câu hỏi không giữ bản gốc.
- Xem bản gốc: nút "Xem bản gốc" ở trang nhân viên, cần thêm mật khẩu `STAFF_REVEAL_TOKEN`. Mỗi lần xem, kể cả bị từ chối, được ghi vào nhật ký kiểm toán.
- Dữ liệu lưu từ trước bản vá: `make backup` rồi `make mask-data` (an toàn khi chạy lại). Các bản sao lưu cũ trong `backups/` vẫn chứa nguyên văn; hãy xóa hoặc cất riêng có mã hóa.

**Tra đơn**
- Số điện thoại của tài khoản được gửi tới hệ thống đơn hàng qua header `X-Customer-Phone`; hệ thống chỉ trả đơn đặt bằng số đó, đơn của người khác trả 404 như không có đơn.
- `ORDER_LOOKUP_REQUIRE_VERIFIED=false` (mặc định tạm thời, khi chưa có nhà cung cấp email/SMS): chỉ cần số của tài khoản trùng số đặt hàng; xác minh email và số là tùy chọn; mỗi số chỉ dùng cho một tài khoản. **Rủi ro:** ai đăng ký trước bằng số của người khác sẽ xem được đơn của họ. Đặt `true` khi gửi được email và SMS thật: khi đó bot chỉ tra đơn cho tài khoản đã xác minh email và số (mã OTP), số chỉ đổi khi nhập đúng mã gửi tới số mới.
- Mock API kiểm tra header này khi có. Hệ thống đơn hàng thật phải **bắt buộc** đối chiếu chủ đơn.

**Đăng nhập và mật khẩu**
- Mật khẩu băm bằng Argon2id (OWASP: 19 MiB, 2 vòng). Mật khẩu `scrypt` cũ vẫn đăng nhập được và được băm lại ngay.
- Mật khẩu ít nhất 10 ký tự, không nằm trong danh sách phổ biến, không chứa phần trước @ của email (chứa tên thì được), không có trong kho rò rỉ Have I Been Pwned.
- Xác minh email bằng link dùng một lần (24 giờ). Quên mật khẩu: link dùng một lần (30 phút), không tiết lộ email nào có tài khoản; đặt lại xong thì mọi phiên bị thu hồi. Token và mã OTP chỉ lưu mã băm.
- Khóa tạm 15 phút khi sai mật khẩu 5 lần theo email hoặc 20 lần theo IP, sai mật khẩu nhân viên 10 lần theo IP, sai mã OTP 5 lần. Gửi email/SMS tối đa 3 lần mỗi 15 phút. Chat tối đa 20 tin mỗi phút. nginx giới hạn thêm theo IP (`limit_req`), trả 429.
- Khóa theo email nghĩa là người khác có thể cố tình gõ sai để khóa tài khoản của bạn 15 phút; đây là đánh đổi thông thường để chống dò mật khẩu.

**HTTPS và header**
- nginx phục vụ HTTPS (TLS 1.2/1.3), cổng http chỉ chuyển hướng. Cookie phiên có `Secure`, `HttpOnly`, `SameSite=Lax`.
- Header: `Strict-Transport-Security`, `Content-Security-Policy` (chỉ tài nguyên của chính trang), `X-Frame-Options: DENY`, `X-Content-Type-Options`, `Referrer-Policy: no-referrer`, `Permissions-Policy`; API trả `Cache-Control: no-store`; `server_tokens off`.

**Đồng ý và chuyển dữ liệu ra nước ngoài**
- Khách phải đọc và đồng ý thông báo xử lý dữ liệu khi đăng ký và mỗi khi `PRIVACY_NOTICE_VERSION` đổi; thời điểm và phiên bản được lưu và ghi nhật ký. Nội dung thông báo ở `frontend/src/Privacy.jsx` là bản nháp kỹ thuật.
- Việc của tổ chức, không làm được bằng mã: ký thỏa thuận xử lý dữ liệu với nhà cung cấp LLM; rà soát với pháp lý theo Luật Bảo vệ dữ liệu cá nhân và Nghị định 13/2023/NĐ-CP (đánh giá tác động xử lý dữ liệu, hồ sơ chuyển dữ liệu ra nước ngoài, cơ chế rút lại đồng ý và xóa dữ liệu). Nếu không đáp ứng được, dùng LLM tự triển khai qua `LLM_BASE_URL`.

**Nhật ký kiểm toán**
- Bảng `audit_log` ghi ai (khách, nhân viên, IP, trình duyệt), làm gì (xem, tìm, trả lời, đóng, mở lại, xóa, xem bản gốc, đăng nhập, đổi mật khẩu, đổi số điện thoại, đồng ý), với đối tượng nào, lúc nào. Không chứa nội dung tin nhắn.
- Không sửa được: trigger chặn `UPDATE`, `DELETE`, `TRUNCATE`; mỗi dòng giữ mã băm của dòng trước. `make audit-verify` chỉ ra dòng đầu tiên bị sửa hoặc xóa.
- Chủ bảng (role chạy migration) vẫn tắt được trigger. Chạy thật nên cho backend dùng một role riêng chỉ có `INSERT`, `SELECT` trên `audit_log`, và định kỳ chép nhật ký sang nơi khác.
- Nhân viên dùng chung một mật khẩu, nên nhật ký chỉ biết "nhân viên" và IP, không biết là ai. Cần tài khoản riêng cho từng nhân viên để biết chính xác người làm.

**Khác**
- Cuộc trò chuyện được xác định theo tài khoản đang đăng nhập ở phía server; khách không đọc hay ghi được vào cuộc trò chuyện của khách khác.
- Xóa vĩnh viễn cuộc trò chuyện xóa cả dòng `query_logs` của khách đó; nhật ký kiểm toán vẫn giữ dấu vết việc xóa. Dòng log từ trước migration 0005 không ghép được với khách thì không bị xóa.
- Không commit `.env` và `certs/`; cả hai đã có trong `.gitignore`.

## Theo dõi lỗi router

Mỗi câu hỏi ghi vào `query_logs` công cụ đã chọn (`route`) và `router_error` (có giá trị khi LLM lỗi và câu trả lời đến từ đường dự phòng). Chạy trong psql hoặc pgAdmin:

```sql
-- Tỷ lệ lỗi theo giờ, 24 giờ gần nhất
SELECT date_trunc('hour', created_at) AS gio,
       count(*) AS tong,
       count(*) FILTER (WHERE router_error IS NOT NULL) AS loi
FROM query_logs
WHERE created_at > now() - interval '24 hours'
GROUP BY 1 ORDER BY 1;

-- Các loại lỗi hay gặp
SELECT left(router_error, 80) AS loi, count(*) FROM query_logs
WHERE router_error IS NOT NULL GROUP BY 1 ORDER BY 2 DESC;

-- Câu hỏi được TF-IDF trả lời thay vì LLM
SELECT created_at, query, faq_id, confidence FROM query_logs WHERE route = 'tfidf' ORDER BY id DESC LIMIT 20;
```

Dòng log từ trước migration 0005 có `route` trống.

Lỗi khi tra đơn hàng (hệ thống đơn hàng chậm hoặc ngừng) nằm riêng ở cột `lookup_error`, không lẫn với lỗi LLM:

```sql
-- Câu hỏi về đơn mà bot không tra được và đã chuyển nhân viên
SELECT created_at, query, lookup_error FROM query_logs WHERE lookup_error IS NOT NULL ORDER BY id DESC LIMIT 20;

-- Số lần tra đơn thành công và thất bại theo ngày
SELECT created_at::date AS ngay,
       count(*) FILTER (WHERE route = 'order_lookup' AND lookup_error IS NULL) AS thanh_cong,
       count(*) FILTER (WHERE lookup_error IS NOT NULL) AS that_bai
FROM query_logs GROUP BY 1 ORDER BY 1 DESC;
```

## Xử lý lỗi thường gặp

| Triệu chứng | Nguyên nhân và cách xử lý |
|---|---|
| Trang khách báo "Không gửi được" | API chưa chạy. Khởi động uvicorn trước. |
| Trang nhân viên báo 503 | Chưa đặt `STAFF_TOKEN` trong `.env`, hoặc chưa khởi động lại uvicorn sau khi sửa `.env`. |
| Trang nhân viên báo 401 | Sai mật khẩu. |
| Bot trả lời chậm hoặc câu trả lời có vẻ "dự phòng" (khớp từ khóa thay vì hiểu ý) | LLM đang lỗi nên bot dùng TF-IDF. Khách không thấy thông báo lỗi. Xem log backend (`make logs s=backend`), tìm dòng `Router không dùng được kết quả của LLM`, và kiểm tra `DEEPSEEK_API_KEY` bằng `scripts/test_deepseek_key.py`. Thống kê theo mục "Theo dõi lỗi router" bên dưới. |
| Khách không thấy trả lời của nhân viên | Chờ thêm vài giây (trang hỏi tin mới mỗi 4 giây), hoặc kiểm tra khách đang đăng nhập đúng tài khoản. |
| `make test` báo không kết nối được Postgres | Chạy `make up` hoặc `docker compose up -d db` trước. |
| `ModuleNotFoundError` | Chưa cài `requirements.txt` vào `.venv`, hoặc chạy lệnh bằng Python hệ thống thay vì `./.venv/bin/...`. |

## Giấy phép

Chưa xác định. Bổ sung trước khi công khai mã nguồn.
