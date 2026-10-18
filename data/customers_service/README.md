# customers-service

## Bộ dữ liệu cho Customer Care AI Agent (thương mại điện tử, tiếng Việt)

Dữ liệu cho bước 5 của dự án (module AI): phân loại vấn đề, trích xuất thông tin, tìm câu trả lời và phát hiện khách đang bực. Bối cảnh giả định là một shop online bán đồ điện tử và phụ kiện.

## Có gì trong thư mục

| Đường dẫn | Nội dung | Dùng cho |
|---|---|---|
| `data/customers_service/kb/intents.json` | 19 nhóm vấn đề, kèm cách xử lý, độ ưu tiên, thông tin bắt buộc phải hỏi, regex và câu hỏi gợi ý cho từng loại thông tin | Phân loại, hỏi thêm thông tin, quyết định tạo ticket hay chuyển nhân viên |
| `data/customers_service/processed/utterances.csv` | 4.965 câu khách nhắn, sinh từ 1.780 câu gốc | Huấn luyện bộ phân loại |
| `data/customers_service/processed/train.csv`, `data/customers_service/processed/test.csv` | Cùng dữ liệu, đã chia sẵn 80/20 (3.970 / 995 dòng) | Huấn luyện và đánh giá |
| `data/customers_service/kb/faq.json` | 49 mục hỏi đáp; mỗi mục có 6 cách hỏi để lập chỉ mục và 2 câu để riêng cho kiểm tra | Bot tự trả lời |
| `data/customers_service/kb/lexicon.json` | 40 sản phẩm kèm tên gọi khác, 85 từ viết tắt, 40 tỉnh thành, từ khóa bức xúc và khẩn cấp | Tiền xử lý, trích xuất thông tin, xếp ưu tiên ticket |
| `data/customers_service/public/visfd_cam_xuc.csv` | 11.122 bình luận thật của khách mua điện thoại (UIT-ViSFD), đã gán cảm xúc theo số sao | Tham khảo cách khách viết thật; xem phần Hạn chế |
| `data/customers_service/raw/cau_goc/*.txt` | Câu gốc viết tay, mỗi nhóm một file | Nguồn để sửa và bổ sung dữ liệu |
| `scripts/build_dataset.py` | Dựng lại các file CSV từ `data/customers_service/raw/cau_goc/` | Chạy lại sau khi sửa câu gốc |
| `scripts/check_dataset.py` | Kiểm tra trùng lặp, rò rỉ, regex, và chạy mô hình cơ sở | Chạy sau mỗi lần dựng |
| `scripts/prepare_visfd.py` | Tạo lại file ViSFD từ bản tải gốc | Chỉ cần khi muốn tải lại |

## Các cột của `utterances.csv`

| Cột | Ý nghĩa |
|---|---|
| `id` | Mã dòng |
| `text` | Tin nhắn của khách |
| `intent` | Nhóm vấn đề (một trong 19 tên ở `intents.json`) |
| `bien_the` | `goc` (câu viết tay), `khong_dau`, `viet_tat`, `khong_dau_viet_tat`, `chu_thuong` |
| `buc_xuc` | 1 nếu khách đang bực, 0 nếu bình thường (gán tay trên câu gốc) |
| `slots` | JSON các thông tin có trong câu, ví dụ `{"ma_don_hang": "DH12345678"}` |
| `nhom` | Mã câu gốc; các biến thể của cùng một câu có chung mã này |
| `split` | `train` hoặc `test` |

Khi tự chia dữ liệu (ví dụ cross-validation), hãy chia theo cột `nhom`, dùng `StratifiedGroupKFold` của scikit-learn. Nếu chia ngẫu nhiên theo dòng, câu "ko nhan dc hang" có thể vào train còn "không nhận được hàng" vào test, và điểm số sẽ cao giả.

## 19 nhóm vấn đề

| Nhóm | Bot làm gì | Ví dụ |
|---|---|---|
| `chao_hoi`, `cam_on_tam_biet` | Trả lời | "Shop ơi", "Ok cảm ơn shop" |
| `tra_cuu_don_hang` | Trả lời (cần mã đơn) | "Đơn DH12345678 đang ở đâu" |
| `giao_hang_cham` | Tạo ticket | "Quá ngày dự kiến mà chưa tới" |
| `thay_doi_don_hang` | Tạo ticket | "Đổi địa chỉ nhận hàng giúp mình" |
| `huy_don_hang` | Tạo ticket | "Hủy đơn giúp em" |
| `doi_tra_hang` | Tạo ticket | "Không ưng, trả lại được không" |
| `hoan_tien` | Tạo ticket | "Bao giờ tiền hoàn về" |
| `thanh_toan` | Tạo ticket | "Bị trừ tiền 2 lần" |
| `hang_loi_sai_thieu` | Tạo ticket (cần ảnh) | "Giao sai màu", "Thiếu cáp sạc" |
| `tai_khoan` | Tạo ticket | "Không nhận được OTP" |
| `bao_hanh` | Tạo ticket | "Bảo hành bao lâu" |
| `khuyen_mai` | Trả lời | "Mã SALE50K không dùng được" |
| `thong_tin_san_pham` | Trả lời | "Tai nghe này còn màu đen không" |
| `phi_va_thoi_gian_giao` | Trả lời | "Ship về Đà Nẵng bao nhiêu" |
| `thong_tin_cua_hang` | Trả lời | "Shop mở cửa mấy giờ" |
| `khieu_nai` | Chuyển nhân viên ngay | "Nhân viên thái độ quá tệ" |
| `gap_nhan_vien` | Chuyển nhân viên | "Cho mình gặp người thật" |
| `ngoai_pham_vi` | Từ chối lịch sự | "Shop có tuyển nhân viên không" |

## Quy tắc gán nhãn cho các cặp dễ nhầm

- **Tra cứu đơn / giao chậm:** hỏi trung tính đơn đang ở đâu là `tra_cuu_don_hang`; đã quá hạn, chờ lâu, hoặc hệ thống báo đã giao mà chưa nhận là `giao_hang_cham`.
- **Phí và thời gian giao / tra cứu đơn:** hỏi chính sách trước khi mua là `phi_va_thoi_gian_giao`; hỏi về một đơn đã đặt là `tra_cuu_don_hang`.
- **Thay đổi đơn / đổi trả:** đơn chưa giao mà muốn sửa là `thay_doi_don_hang`; đã nhận hàng rồi muốn đổi hoặc trả là `doi_tra_hang`.
- **Đổi trả / hàng lỗi:** hàng bình thường nhưng khách đổi ý hoặc chọn nhầm là `doi_tra_hang`; hàng hỏng, sai, thiếu là `hang_loi_sai_thieu`.
- **Hàng lỗi / bảo hành:** lỗi ngay khi nhận hoặc vài ngày đầu là `hang_loi_sai_thieu`; dùng một thời gian rồi mới lỗi, hoặc hỏi thủ tục bảo hành, là `bao_hanh`.
- **Hoàn tiền / thanh toán:** hỏi về tiền shop trả lại là `hoan_tien`; lỗi khi trả tiền, hình thức thanh toán, hóa đơn là `thanh_toan`.
- **Khiếu nại:** chỉ gán `khieu_nai` khi khách phàn nàn về con người hoặc cách làm việc (thái độ, không ai trả lời, dọa kiện). Khách bực vì giao chậm vẫn là `giao_hang_cham` với `buc_xuc = 1`.

## Cách dùng

```bash
pip install pandas scikit-learn
python scripts/build_dataset.py    # dựng lại CSV từ data/customers_service/raw/cau_goc/
python scripts/check_dataset.py    # kiểm tra + mô hình cơ sở
```

Thêm dữ liệu: mở `data/customers_service/raw/cau_goc/<nhóm>.txt`, thêm mỗi câu một dòng, rồi chạy lại hai lệnh trên. Quy ước trong file câu gốc:

- `! ` ở đầu dòng: khách đang bực.
- `{DH}` mã đơn, `{SDT}` số điện thoại, `{EMAIL}`, `{MA}` mã giảm giá, `{MVD}` mã vận đơn (tên hàng + 4 chữ số), `{SP}` sản phẩm, `{TINH}` tỉnh thành: script tự điền giá trị ngẫu nhiên.
- `{SP=loa bluetooth|tai nghe bluetooth}`: chỉ chọn trong các sản phẩm liệt kê. `{SP@dien_tu}`: chọn trong nhóm thiết bị có nguồn điện.

## Kết quả kiểm tra

Kết quả của `scripts/check_dataset.py` trên bản hiện tại:

- Không có câu gốc nào nằm ở cả train và test; không có câu trùng mang hai nhãn.
- Regex mã đơn, số điện thoại, email, mã giảm giá: bắt đúng toàn bộ 650 giá trị, không bắt nhầm. Từ điển sản phẩm và tỉnh thành: bắt đúng 359/359.
- Mô hình cơ sở (TF-IDF + Logistic Regression, chưa tách từ, chưa chuẩn hóa viết tắt): F1 macro 0,85 trên tập test. Nhóm yếu nhất là `doi_tra_hang` (0,71) và `thong_tin_san_pham` (0,74).
- Đặt ngưỡng tin cậy 0,6: bot tự xử lý 72% tin nhắn với độ chính xác 95%; phần còn lại nên hỏi lại hoặc chuyển nhân viên.
- Tìm câu trả lời trong kho hỏi đáp: đúng ngay vị trí đầu 89/98 câu kiểm tra, nằm trong 3 vị trí đầu 94/98.
- Phát hiện khách bực bằng mô hình: F1 0,64. Mức này chưa đủ để dùng một mình; nên kết hợp với danh sách `tu_buc_xuc` và `tu_khan_cap` trong `data/customers_service/kb/lexicon.json`.

## Hạn chế cần biết

1. **Câu mẫu do AI soạn, không phải tin nhắn thật.** Toàn bộ 1.780 câu gốc và các câu kiểm tra của kho hỏi đáp do cùng một tác giả viết, nên các con số ở trên cao hơn mức sẽ gặp với khách thật. Khi hệ thống chạy, hãy lưu tin nhắn thật cùng nhãn nhân viên đã sửa để huấn luyện lại.
2. **Chính sách trong `faq.json` là giả định.** Phí ship, số ngày, hotline 1900 0000, giờ mở cửa đều là ví dụ để chạy thử.
3. **Mã đơn, số điện thoại, email là ngẫu nhiên.** Chúng chỉ đúng định dạng, không ứng với đơn hay người nào.
4. **Biến thể không dấu và viết tắt được sinh bằng quy tắc.** Chúng giống cách khách gõ nhưng đơn điệu hơn thực tế. 79 trên 85 từ viết tắt trong từ điển có xuất hiện trong bình luận thật của ViSFD.
5. **ViSFD không thay được nhãn `buc_xuc`.** Mô hình cảm xúc huấn luyện trên ViSFD đạt F1 0,86 trên chính bộ đó, nhưng áp sang tin nhắn chat chỉ đạt F1 0,23, vì bình luận sản phẩm khác hẳn tin nhắn hỗ trợ. Bộ này có ích để xem khách viết thật ra sao và mở rộng từ điển viết tắt.
6. **Regex mã giảm giá dễ bắt nhầm chữ in hoa.** Chỉ áp dụng khi nhóm vấn đề là `khuyen_mai`, và đối chiếu với danh sách mã trong database.

## Bộ dữ liệu công khai liên quan

| Bộ dữ liệu | Nội dung | Điều kiện dùng | Trạng thái |
|---|---|---|---|
| [UIT-ViSFD](https://github.com/LuongPhan/UIT-ViSFD) | 11.122 bình luận về điện thoại trên sàn thương mại điện tử, gán 10 khía cạnh và 3 mức cảm xúc | Miễn phí cho nghiên cứu; dùng thương mại phải liên hệ tác giả; cần trích dẫn bài báo SA2SL (KSEM 2021) | Đã kèm trong `data/customers_service/public/` |
| [ViOCD](https://huggingface.co/datasets/tarudesu/ViOCD) | 5.485 đánh giá trên sàn thương mại điện tử, gán nhãn có phải lời phàn nàn hay không | Chỉ dùng cho nghiên cứu | Chưa tải: môi trường làm việc này không truy cập được Hugging Face |
| [CSConDa](https://arxiv.org/abs/2507.22542) | Hơn 9.000 cặp hỏi đáp chăm sóc khách hàng thật của một công ty phần mềm Việt Nam | Bài báo không nêu giấy phép | Chưa tải; lĩnh vực là phần mềm, không phải bán lẻ |
| [Bitext Customer Support](https://github.com/bitext/customer-support-llm-chatbot-training-dataset) | 26.872 câu tiếng Anh, 27 nhóm vấn đề | CDLA-Sharing-1.0 | Chưa dùng; phải dịch sang tiếng Việt mới dùng được |

ViOCD là bộ đáng tải nhất khi làm phần phát hiện phàn nàn: `load_dataset("tarudesu/ViOCD")` với thư viện `datasets`.

## Bộ Bitext đã chuẩn hoá

`scripts/normalize_bitext.py` đọc bộ Bitext trong `data/customers_service/raw/external/` và ghi `data/customers_service/processed/bitext_normalized.csv`:

- Ánh xạ 27 intent của Bitext về 19 intent của project. Bỏ 5 intent không khớp (`switch_account`, `newsletter_subscription`, `place_order`, `review`, `set_up_shipping_address`).
- Đổi placeholder sang quy ước của project (`{{Order Number}}` → `{DH}`, ...), làm sạch khoảng trắng, bỏ câu trùng.
- Gom các câu gần giống nhau thành nhóm (TF-IDF, ngưỡng 0,8 trong cùng intent) và chia train/test theo nhóm.
- Cột `text` là bản tiếng Việt, lấy từ `data/customers_service/raw/external/bitext_vi_cache.json` (`{"câu tiếng Anh": "câu tiếng Việt"}`). Nếu chưa có cache, cột này để trống.

Chạy: `python scripts/normalize_bitext.py`
