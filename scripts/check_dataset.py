"""Kiểm tra chất lượng bộ dữ liệu và chạy thử một mô hình cơ sở.

Chạy:  python scripts/check_dataset.py
Kết quả in ra màn hình; lỗi nghiêm trọng làm script dừng với mã thoát khác 0.
"""
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, f1_score
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.pipeline import FeatureUnion, make_pipeline

DATA = Path(__file__).resolve().parent.parent / "data" / "customers_service"
KB = DATA / "kb"
PROCESSED = DATA / "processed"
errors = []


def norm(s):
    """Không dấu, chữ thường: dạng dùng để so khớp từ điển."""
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").replace("đ", "d")
    return re.sub(r"\s+", " ", s).strip()


def section(title):
    print("\n" + "=" * 70 + "\n" + title + "\n" + "=" * 70)


df = pd.read_csv(PROCESSED / "utterances.csv", dtype=str, keep_default_na=False)
df["buc_xuc"] = df["buc_xuc"].astype(int)
intents_def = json.loads((KB / "intents.json").read_text(encoding="utf-8"))
lex = json.loads((KB / "lexicon.json").read_text(encoding="utf-8"))
faq = json.loads((KB / "faq.json").read_text(encoding="utf-8"))["faq"]
intent_names = [i["ten"] for i in intents_def["intents"]]

# ---------------------------------------------------------------- 1. tổng quan
section("1. Số lượng")
tab = df.pivot_table(index="intent", columns="split", values="id", aggfunc="count").fillna(0).astype(int)
tab["cau_goc"] = df.groupby("intent")["nhom"].nunique()
tab["buc_xuc_%"] = (df.groupby("intent")["buc_xuc"].mean() * 100).round(0).astype(int)
print(tab.to_string())
print(f"\nTổng: {len(df)} dòng, {df['nhom'].nunique()} câu gốc, {df['intent'].nunique()} nhóm")
print("Biến thể:", dict(df["bien_the"].value_counts()))
if set(df["intent"]) != set(intent_names):
    errors.append("Nhãn trong utterances.csv không khớp intents.json")
if tab["cau_goc"].min() < 30:
    errors.append("Có nhóm dưới 30 câu gốc")

# ------------------------------------------------- 2. trùng lặp và rò rỉ train/test
section("2. Trùng lặp và rò rỉ train/test")
mixed = df.groupby("nhom")["split"].nunique()
print("Câu gốc nằm ở cả train và test:", int((mixed > 1).sum()))
if (mixed > 1).any():
    errors.append("Có câu gốc bị chia sang cả train và test")


def masked(text):
    t = norm(text)
    t = re.sub(r"dh\d{8}", "<dh>", t)
    t = re.sub(r"\b0\d{9}\b", "<sdt>", t)
    return re.sub(r"[^a-z0-9<> ]", "", t)


df["_key"] = df["text"].map(masked)
dup = df.groupby("_key").agg(n_intent=("intent", "nunique"), n_split=("split", "nunique"), n=("id", "count"))
print("Câu trùng nhau mang 2 nhãn khác nhau:", int((dup.n_intent > 1).sum()))
print("Câu trùng nhau nằm ở cả train và test:", int((dup.n_split > 1).sum()))
for k in dup[dup.n_intent > 1].index:
    print("   ", k, "->", sorted(set(df[df._key == k].intent)))
if (dup.n_intent > 1).any() or (dup.n_split > 1).any():
    errors.append("Có câu trùng lặp gây mâu thuẫn nhãn hoặc rò rỉ")

# --------------------------------------------------------- 3. trích xuất thông tin
section("3. Trích xuất thông tin (slot) bằng regex và từ điển")
slots_def = intents_def["slots"]
df["_slots"] = df["slots"].map(json.loads)
for name in ["ma_don_hang", "ma_van_don", "so_dien_thoai", "email", "ma_giam_gia"]:
    rx = re.compile(slots_def[name]["regex"])
    hit = miss = false_pos = 0
    examples = []
    for text, gold in zip(df["text"], df["_slots"]):
        found = [m.group(0) for m in rx.finditer(text)]
        if name in gold:
            if any(f.upper() == gold[name].upper() for f in found):
                hit += 1
            else:
                miss += 1
                examples.append(text)
            found = [f for f in found if f.upper() != gold[name].upper()]
        if found:
            false_pos += 1
            examples.append(f"{text}  -> bắt nhầm {found}")
    total = hit + miss
    print(f"{name:15s} bắt đúng {hit}/{total}   bắt nhầm ở {false_pos} câu")
    for e in examples[:5]:
        print("      ", e)
    if miss or false_pos:
        errors.append(f"Regex {name} bắt sót hoặc bắt nhầm")

# sản phẩm và khu vực: so khớp từ điển trên văn bản không dấu, ưu tiên tên dài nhất
prod_index = {}
for p in lex["san_pham"]:
    for alias in [p["ten"]] + p["ten_khac"]:
        prod_index[norm(alias)] = p["ten"]
prod_rx = re.compile(r"(?<!\w)(" + "|".join(re.escape(k) for k in sorted(prod_index, key=len, reverse=True)) + r")(?!\w)")
place_index = {norm(k): k for k in lex["khu_vuc"]}
place_rx = re.compile(r"(?<!\w)(" + "|".join(re.escape(k) for k in sorted(place_index, key=len, reverse=True)) + r")(?!\w)")

for name, rx, index in [("ten_san_pham", prod_rx, prod_index), ("khu_vuc", place_rx, place_index)]:
    hit = total = 0
    wrong = []
    for text, gold in zip(df["text"], df["_slots"]):
        if name not in gold:
            continue
        total += 1
        found = [index[m.group(1)] for m in rx.finditer(norm(text))]
        if gold[name] in found:
            hit += 1
        else:
            wrong.append((text, gold[name], found))
    print(f"{name:15s} bắt đúng {hit}/{total}")
    for w in wrong[:5]:
        print("      ", w)
    if hit < total:
        errors.append(f"Từ điển {name} bắt sót")

# ---------------------------------------------------------------- 4. mô hình cơ sở
section("4. Mô hình cơ sở: TF-IDF + Logistic Regression (chưa tách từ, chưa chuẩn hóa viết tắt)")
train, test = df[df.split == "train"], df[df.split == "test"]


def make_model():
    feats = FeatureUnion([
        ("word", TfidfVectorizer(preprocessor=norm, ngram_range=(1, 2), sublinear_tf=True)),
        ("char", TfidfVectorizer(preprocessor=norm, analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)),
    ])
    return make_pipeline(feats, LogisticRegression(C=10, max_iter=2000))


model = make_model().fit(train["text"], train["intent"])
pred = model.predict(test["text"])
print(classification_report(test["intent"], pred, digits=3, zero_division=0))
macro = f1_score(test["intent"], pred, average="macro")
print("F1 macro theo kiểu biến thể:")
for kind, part in test.assign(pred=pred).groupby("bien_the"):
    print(f"   {kind:20s} {f1_score(part['intent'], part['pred'], average='macro', zero_division=0):.3f}  ({len(part)} câu)")
conf = Counter((a, b) for a, b in zip(test["intent"], pred) if a != b)
print("\nCác cặp hay nhầm nhất (đúng -> đoán):")
for (a, b), n in conf.most_common(8):
    print(f"   {n:3d}  {a} -> {b}")

proba = model.predict_proba(test["text"]).max(axis=1)
print("\nNgưỡng tin cậy -> tỉ lệ câu bot dám trả lời / độ chính xác trên các câu đó:")
for th in (0.3, 0.4, 0.5, 0.6, 0.7):
    keep = proba >= th
    acc = (pred[keep] == test["intent"].values[keep]).mean() if keep.any() else float("nan")
    print(f"   {th:.1f}: trả lời {keep.mean() * 100:5.1f}%   đúng {acc * 100:5.1f}%")

angry = make_model().fit(train["text"], train["buc_xuc"])
print(f"\nPhát hiện khách bực (buc_xuc): F1 = {f1_score(test['buc_xuc'], angry.predict(test['text'])):.3f}")
if macro < 0.75:
    errors.append(f"F1 macro của mô hình cơ sở thấp bất thường: {macro:.3f}")

# --------------------------------------------------------------- 5. kho câu hỏi
section("5. Kho câu hỏi thường gặp: tìm câu trả lời bằng TF-IDF + cosine")
ids = [f["id"] for f in faq]
if len(set(ids)) != len(ids):
    errors.append("faq.json có id trùng")
bad = [f["id"] for f in faq if f["intent"] not in intent_names]
if bad:
    errors.append(f"FAQ dùng nhãn không tồn tại: {bad}")
index_q, index_id, index_intent = [], [], []
for f in faq:
    for q in [f["cau_hoi"]] + f["cau_hoi_tuong_tu"]:
        index_q.append(q)
        index_id.append(f["id"])
        index_intent.append(f["intent"])
index_intent = pd.Series(index_intent).values
vec = TfidfVectorizer(preprocessor=norm, analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True).fit(index_q)
M = vec.transform(index_q)
tests = [(q, f["id"], f["intent"]) for f in faq for q in f["cau_hoi_kiem_tra"]]
sims = cosine_similarity(vec.transform([q for q, _, _ in tests]), M)
pred_intent = model.predict([q for q, _, _ in tests])


def rank(row, allowed=None):
    ranked = []
    for j in row.argsort()[::-1]:
        if allowed is not None and index_intent[j] != allowed:
            continue
        if index_id[j] not in ranked:
            ranked.append(index_id[j])
        if len(ranked) == 3:
            break
    return ranked


print(f"{len(faq)} mục, {len(index_q)} câu hỏi lập chỉ mục, {len(tests)} câu kiểm tra")
for label, allowed in [("Tìm trên toàn kho", [None] * len(tests)),
                       ("Lọc theo nhóm do mô hình đoán, rồi mới tìm", list(pred_intent)),
                       ("Lọc theo nhóm đúng (mức trần)", [t[2] for t in tests])]:
    top1 = top3 = 0
    for (q, gold, _), row, al in zip(tests, sims, allowed):
        r = rank(row, al)
        top1 += bool(r) and r[0] == gold
        top3 += gold in r
    print(f"   {label:45s} đúng vị trí 1: {top1}/{len(tests)}   trong 3 vị trí đầu: {top3}/{len(tests)}")
print(f"   Mô hình đoán đúng nhóm của {sum(p == t[2] for p, t in zip(pred_intent, tests))}/{len(tests)} câu kiểm tra")
print("Nhóm chưa có mục FAQ:", sorted(set(intent_names) - {f['intent'] for f in faq}))

section("KẾT LUẬN")
if errors:
    for e in errors:
        print("LỖI:", e)
    sys.exit(1)
print("Không có lỗi.")
