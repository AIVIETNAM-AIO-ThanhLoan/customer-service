# Mock API đơn hàng và ticket

**Dữ liệu giả lập, chỉ dùng để test.** Không kết nối tới hệ thống của shop nào. Số điện thoại, đơn hàng và mã vận đơn đều là giá trị mẫu.

API này thay cho hệ thống đơn hàng và hệ thống ticket thật để test luồng của bot: tra cứu đơn, tạo ticket, và xử lý lỗi.

## Cài đặt và chạy

```bash
pip install -r mock_api/requirements.txt
uvicorn mock_api.app:app --port 8765     # từ thư mục gốc của project
pytest mock_api/tests                    # chạy test tự động
```

### Chạy với PostgreSQL (Docker)

```bash
docker compose --profile mock up -d mock-db   # PostgreSQL 16 ở cổng 5435, tự tạo bảng từ mock_api/db/init/01_schema.sql
DATABASE_URL=postgresql://cskh:cskh_dev@localhost:5435/cskh \
  uvicorn mock_api.app:app --port 8765
DATABASE_URL=postgresql://cskh:cskh_dev@localhost:5435/cskh pytest mock_api/tests
docker compose --profile mock stop mock-db    # dừng, giữ dữ liệu
docker compose --profile mock rm -sf mock-db && docker volume rm customer-service_mock_pgdata   # xoá dữ liệu mock
```

Service `mock-db` nằm trong `docker-compose.yml` ở thư mục gốc, thuộc profile `mock` nên `make up` không chạy nó. Đừng dùng `docker compose down -v` để xoá dữ liệu mock: lệnh đó xoá luôn database của chatbot.

Khi có `DATABASE_URL`, API đọc và ghi bảng `orders` và `tickets`. Không có biến này, API dùng bộ nhớ tạm.
Lần đầu chạy, API tự nạp 15 đơn mẫu từ `seed/orders.json` vào bảng `orders`. Các lần sau không nạp lại. `POST /v1/test/reset` xoá ticket và nạp lại đơn mẫu.
Cổng 5435 được chọn vì các cổng 5432 đến 5434 đã có PostgreSQL khác trên máy.

## Endpoint

| Phương thức | Đường dẫn | Dùng cho |
|---|---|---|
| GET | `/v1/orders/{ma_don_hang}` | Tra cứu đơn theo mã DH + 8 chữ số (`tra_cuu_don_hang`) |
| GET | `/v1/orders/tracking/{ma_van_don}` | Tra cứu đơn theo mã vận đơn |
| POST | `/v1/tickets` | Tạo ticket cho nhóm có `xu_ly = tao_ticket` |
| GET | `/v1/tickets/{ticket_id}` | Xem ticket đã tạo |
| POST | `/v1/test/reset` | Xoá ticket, đưa đơn về trạng thái ban đầu |

**Quy tắc tạo ticket** lấy trực tiếp từ `data/customers_service/kb/intents.json`:
- Intent không tồn tại, hoặc có `xu_ly` khác `tao_ticket` (ví dụ `khieu_nai`) thì trả 422.
- Thiếu slot trong `slot_bat_buoc` thì trả 422 kèm danh sách `thieu`.
- Mức ưu tiên lấy từ `uu_tien` của intent.

Ví dụ:

```bash
curl -X POST localhost:8765/v1/tickets -H 'Content-Type: application/json' \
  -d '{"intent":"giao_hang_cham","slots":{"ma_don_hang":"DH10000002"}}'
```

## Lỗi giả lập

Gửi header `X-Mock-Fault` để buộc API trả lỗi:
- `timeout`: trả 504
- `500`: trả 500

Dùng để kiểm tra bot có xử lý lỗi hệ thống một cách an toàn không.

## Dữ liệu seed (`seed/orders.json`)

| Mã đơn | Kịch bản |
|---|---|
| DH10000001 | Đang vận chuyển, còn đúng hạn |
| DH10000002 | Đang vận chuyển, đã quá ngày dự kiến (giao trễ) |
| DH10000003 | Báo đã giao nhưng khách chưa xác nhận đã nhận |
| DH10000004 | Đã hủy |
| DH10000005 | Đã giao, đang chờ hoàn tiền 250.000đ |
| DH10000006 | Đã giao và khách đã nhận, dùng cho đổi trả |
| DH10000007 | Chờ xác nhận, còn được hủy và đổi địa chỉ |

## Giới hạn

- **Mã vận đơn có dạng tên hàng + 4 chữ số** (ví dụ `ROBOT3044`, `BUPBE2038`), theo yêu cầu. Slot `ma_van_don` đã có trong `intents.json`. Tra cứu chấp nhận cả chữ hoa lẫn chữ thường.
- Slot `ma_don_hang` và `ma_van_don` là một trong hai khi tra cứu (`slot_mot_trong`). Bot cần triển khai quy tắc này khi xử lý tin nhắn.
- Không có `DATABASE_URL`: dữ liệu nằm trong bộ nhớ, khởi động lại thì về trạng thái ban đầu.
- Có `DATABASE_URL`: dữ liệu được giữ trong PostgreSQL, qua các lần khởi động lại. Đây là cấu hình gần với production hơn, nhưng vẫn chỉ là dữ liệu giả.
- API không có xác thực. Chỉ chạy trên máy phát triển.
