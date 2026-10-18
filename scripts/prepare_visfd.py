"""Chuyển bộ UIT-ViSFD (bình luận thật của khách mua điện thoại) thành file cảm xúc gọn.

Nguồn: https://github.com/LuongPhan/UIT-ViSFD  (tải UIT-ViSFD.zip rồi giải nén)
Chạy:  python scripts/prepare_visfd.py <thư mục chứa Train.csv, Dev.csv, Test.csv>

Kết quả: data/customers_service/public/visfd_cam_xuc.csv
  text      bình luận gốc
  so_sao    số sao khách chấm (1-5)
  cam_xuc   tieu_cuc (1-2 sao) / trung_tinh (3 sao) / tich_cuc (4-5 sao)
  dich_vu   cảm xúc riêng về dịch vụ - phụ kiện (nhãn SER&ACC do nhóm tác giả gán), trống nếu không nhắc
  split     train / dev / test theo cách chia gốc
"""
import csv
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "customers_service" / "public" / "visfd_cam_xuc.csv"
POLARITY = {"Positive": "tich_cuc", "Negative": "tieu_cuc", "Neutral": "trung_tinh"}


def main(src):
    rows = []
    for name, split in [("Train", "train"), ("Dev", "dev"), ("Test", "test")]:
        with open(Path(src) / f"{name}.csv", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                text = re.sub(r"\s+", " ", r["comment"]).strip()
                if not text:
                    continue
                star = int(r["n_star"])
                m = re.search(r"SER&ACC#(\w+)", r["label"])
                rows.append({
                    "text": text,
                    "so_sao": star,
                    "cam_xuc": "tieu_cuc" if star <= 2 else "trung_tinh" if star == 3 else "tich_cuc",
                    "dich_vu": POLARITY[m.group(1)] if m else "",
                    "split": split,
                })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["text", "so_sao", "cam_xuc", "dich_vu", "split"])
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} dòng -> {OUT}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
