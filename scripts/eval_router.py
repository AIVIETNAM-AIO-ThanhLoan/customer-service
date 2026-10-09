import sys, time, collections
sys.path.insert(0, ".")
from src.router import FAQRouter, NONE, ERROR
r = FAQRouter()
tests = [(q, it["id"]) for it in r.faq for q in it["cau_hoi_kiem_tra"]]
OUT = ['giá bitcoin hôm nay','hôm nay thời tiết thế nào','1 + 1 bằng mấy','viết cho tôi một hàm python sắp xếp',
       'thủ đô của Pháp là gì','tin tức thế giới hôm nay','cách nấu phở bò','bạn tên là gì']
t = time.time(); ok = 0; errs = []; wrong = []
for q, gold in tests:
    p = r.route(q)
    if p == gold: ok += 1
    elif p == ERROR: errs.append(q)
    else: wrong.append((q, gold, p))
print(f"In-FAQ: {ok}/{len(tests)} đúng, lỗi định dạng {len(errs)}, sai mục {len(wrong)}")
for w in wrong[:12]: print("  SAI:", w)
out_ok = sum(r.route(q) == NONE for q in OUT)
print(f"Ngoài phạm vi: {out_ok}/{len(OUT)} trả về NONE")
print("time per call ~", round((time.time()-t)/(len(tests)+len(OUT)),2), "s")
