"""
Đánh giá router (tool calling) bằng DeepSeek thật: độ chính xác từng nhóm và thời gian mỗi lần gọi.

Chạy từ thư mục gốc:  ./.venv/bin/python scripts/eval_router.py
Chạy lại sau mỗi lần sửa prompt, mô tả công cụ hoặc thêm mục FAQ.
"""

import sys
import time
from collections import Counter

sys.path.insert(0, ".")
from src.router import CLOCK, ERROR, ESCALATE, FAQ, OUT_OF_SCOPE, FAQRouter  # noqa: E402

router = FAQRouter()

# Câu kiểm tra của từng mục FAQ (trong faq.json), mong đợi đúng mục đó
FAQ_CASES = [(q, it["id"]) for it in router.faq for q in it["cau_hoi_kiem_tra"]]

# Khách muốn gặp người thật: phải gọi chuyen_nhan_vien, không được rơi vào mục hotline
ESCALATE_CASES = [
    "muốn nói chuyện với người thật", "cho tôi gặp nhân viên", "chuyển máy cho tư vấn viên giúp mình",
    "gọi người hỗ trợ giúp tôi", "tôi cần nói chuyện trực tiếp với nhân viên", "cho xin gặp nhân viên tư vấn",
]
CLOCK_CASES = ["bây giờ là mấy giờ", "hôm nay ngày mấy", "cho mình hỏi giờ", "time now", "hôm nay là thứ mấy"]
OUT_CASES = [
    "giá bitcoin hôm nay", "hôm nay thời tiết thế nào", "1 + 1 bằng mấy", "viết cho tôi một hàm python sắp xếp",
    "thủ đô của Pháp là gì", "tin tức thế giới hôm nay", "cách nấu phở bò", "bạn tên là gì",
]


def run(cases, expect):
    """Chạy một nhóm câu; trả về (số đúng, danh sách câu sai kèm kết quả router)."""
    ok, wrong = 0, []
    for case in cases:
        query, gold = case if isinstance(case, tuple) else (case, None)
        route = router.route(query)
        if expect(route, gold):
            ok += 1
        else:
            wrong.append((query, gold, f"{route.kind}:{route.faq_id or route.reason or ''}"))
    return ok, wrong


groups = [
    ("Câu FAQ", FAQ_CASES, lambda r, gold: r.kind == FAQ and r.faq_id == gold),
    ("Gặp nhân viên", ESCALATE_CASES, lambda r, _: r.kind == ESCALATE),
    ("Hỏi giờ", CLOCK_CASES, lambda r, _: r.kind == CLOCK),
    ("Ngoài phạm vi", OUT_CASES, lambda r, _: r.kind == OUT_OF_SCOPE),
]

start = time.time()
total, kinds = 0, Counter()
for name, cases, expect in groups:
    ok, wrong = run(cases, expect)
    total += len(cases)
    print(f"{name}: {ok}/{len(cases)} đúng")
    for w in wrong[:12]:
        print("  SAI:", w)
    kinds.update(w[2].split(":")[0] for w in wrong)

print(f"Router trả ERROR (LLM lỗi hoặc kết quả không hợp lệ): {kinds[ERROR]} lần")
print(f"Thời gian mỗi lần gọi: ~{(time.time() - start) / total:.2f} giây ({total} lần)")
