"""
Đánh giá bộ tìm kiếm FAQ trên tập 'cau_hoi_kiem_tra' (không được dùng để lập chỉ mục).
In độ chính xác top-1 và phân bố điểm để chọn CONFIDENCE_THRESHOLD.

Chạy từ thư mục gốc dự án:
    .venv/bin/python scripts/eval_retrieval.py
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import settings  # noqa: E402
from src.retrievers import InternalRetriever  # noqa: E402


def main():
    with open(settings.DATA_FAQ_PATH, "r", encoding="utf-8") as f:
        faq = json.load(f)["faq"]

    retriever = InternalRetriever()
    retriever.threshold = 0.0  # lấy điểm của mọi truy vấn, không lọc

    correct_scores, wrong_scores = [], []
    total = 0
    for item in faq:
        for query in item["cau_hoi_kiem_tra"]:
            total += 1
            res = retriever.search(query)
            # Đối chiếu theo câu trả lời: mỗi mục FAQ có tra_loi riêng
            if res["context"] == item["tra_loi"]:
                correct_scores.append(res["confidence"])
            else:
                wrong_scores.append(res["confidence"])

    correct = len(correct_scores)
    print(f"Top-1 đúng: {correct}/{total} ({correct / total:.1%})")
    if correct_scores:
        print(f"Điểm câu đúng : min={min(correct_scores):.3f} "
              f"p5={np.percentile(correct_scores, 5):.3f} "
              f"median={np.median(correct_scores):.3f}")
    if wrong_scores:
        print(f"Điểm câu sai  : max={max(wrong_scores):.3f} "
              f"p95={np.percentile(wrong_scores, 95):.3f} "
              f"median={np.median(wrong_scores):.3f}")

    print("\nNgưỡng    Trả lời được   Đúng trong số đã trả lời")
    for th in np.arange(0.3, 0.91, 0.05):
        answered = [s for s in correct_scores + wrong_scores if s >= th]
        right = sum(1 for s in correct_scores if s >= th)
        if answered:
            print(f"{th:.2f}      {len(answered):>4}/{total}       {right / len(answered):.1%}")


if __name__ == "__main__":
    main()
