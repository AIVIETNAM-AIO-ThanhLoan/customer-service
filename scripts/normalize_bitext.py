"""Chuẩn hoá bộ Bitext (tiếng Anh, 27 intent) về 19 intent của project.

Đầu vào:  data/customers_service/raw/external/customer-support-llm-chatbot-training-dataset/data/*.csv
Đầu ra:   data/customers_service/processed/bitext_normalized.csv
  id          mã dòng
  text_en     câu gốc tiếng Anh đã làm sạch, placeholder đã đổi sang quy ước của project
  text        câu tiếng Việt (lấy từ cache dịch; để trống nếu chưa dịch)
  intent      một trong 19 intent của project
  intent_goc  intent gốc của Bitext
  flags       nhãn ngôn ngữ của Bitext (B, Q, Z, W, ...), xem README của bộ dữ liệu
  nhom        mã nhóm các câu gần giống nhau (cùng intent); dùng để chia train/test
  split       train hoặc test, chia theo nhóm để tránh rò rỉ

Cache dịch: data/customers_service/raw/external/bitext_vi_cache.json, dạng {"câu tiếng Anh": "câu tiếng Việt"}.
Chạy:  python scripts/normalize_bitext.py
"""
import json
import random
import re
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "customers_service" / "raw" / "external" / "customer-support-llm-chatbot-training-dataset" / "data" / "Bitext_Sample_Customer_Support_Training_Dataset_27K_responses-v11.csv"
CACHE = ROOT / "data" / "customers_service" / "raw" / "external" / "bitext_vi_cache.json"
OUT = ROOT / "data" / "customers_service" / "processed" / "bitext_normalized.csv"
SEED = 2026
TEST_RATIO = 0.2
SIMILAR = 0.8  # hai câu trong cùng intent có cosine TF-IDF >= ngưỡng này thì được gom vào một nhóm

# 27 intent của Bitext -> 19 intent của project. Intent không ánh xạ được sẽ bị bỏ.
INTENT_MAP = {
    "cancel_order": "huy_don_hang",
    "check_cancellation_fee": "huy_don_hang",
    "change_order": "thay_doi_don_hang",
    "change_shipping_address": "thay_doi_don_hang",
    "track_order": "tra_cuu_don_hang",
    "delivery_period": "phi_va_thoi_gian_giao",
    "delivery_options": "phi_va_thoi_gian_giao",
    "get_refund": "hoan_tien",
    "track_refund": "hoan_tien",
    "check_refund_policy": "doi_tra_hang",
    "payment_issue": "thanh_toan",
    "check_payment_methods": "thanh_toan",
    "get_invoice": "thanh_toan",
    "check_invoice": "thanh_toan",
    "complaint": "khieu_nai",
    "contact_human_agent": "gap_nhan_vien",
    "contact_customer_service": "thong_tin_cua_hang",
    "create_account": "tai_khoan",
    "edit_account": "tai_khoan",
    "delete_account": "tai_khoan",
    "recover_password": "tai_khoan",
    "registration_problems": "tai_khoan",
}
# Bỏ vì không khớp với e-commerce hoặc không có nhóm tương ứng trong project:
# newsletter_subscription, switch_account, place_order, review, set_up_shipping_address.

# Placeholder trong câu của Bitext -> quy ước của project (xem data/customers_service/README.md của project).
PLACEHOLDER_MAP = {
    "Order Number": "DH",
    "Invoice Number": "HOA_DON",
    "Person Name": "TEN",
    "Account Type": "LOAI_TAI_KHOAN",
    "Account Category": "LOAI_TAI_KHOAN",
    "Refund Amount": "SO_TIEN",
    "Currency Symbol": "TIEN_TE",
    "Delivery City": "TINH",
    "Delivery Country": "NUOC",
}
PLACEHOLDER_RE = re.compile(r"\{\{([^{}]+)\}\}")


def clean_text(s: str) -> str:
    s = unicodedata.normalize("NFC", s)
    return re.sub(r"\s+", " ", s).strip()


def replace_placeholders(s: str, unknown: Counter) -> str:
    def repl(m):
        name = m.group(1).strip()
        if name in PLACEHOLDER_MAP:
            return "{" + PLACEHOLDER_MAP[name] + "}"
        unknown[name] += 1
        return m.group(0)
    return PLACEHOLDER_RE.sub(repl, s)


def similarity_groups(df: pd.DataFrame) -> pd.Series:
    """Gom các câu gần giống nhau (cùng ý, khác vài từ hoặc lỗi chính tả) thành nhóm.

    Chỉ ghép trong cùng một intent. Ghép cạnh khi cosine TF-IDF >= SIMILAR,
    rồi lấy các thành phần liên thông làm nhóm.
    """
    X = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True,
                        token_pattern=r"(?u)\b\w+\b").fit_transform(df.text_en.str.lower())
    nhom = pd.Series("", index=df.index)
    for intent, pos in df.groupby("intent").indices.items():
        sim = (X[pos] @ X[pos].T).tocoo()
        keep = (sim.data >= SIMILAR) & (sim.row != sim.col)
        graph = csr_matrix((np.ones(keep.sum()), (sim.row[keep], sim.col[keep])),
                           shape=(len(pos), len(pos)))
        _, labels = connected_components(graph, directed=False)
        nhom.iloc[pos] = [f"{intent}_{label:05d}" for label in labels]
    return nhom


def assign_splits(df: pd.DataFrame) -> pd.Series:
    """Chia train/test theo nhóm, trong từng intent, để không có mẫu nào vừa ở train vừa ở test."""
    split = pd.Series("train", index=df.index)
    rng = random.Random(SEED)
    for intent, sub in df.groupby("intent"):
        groups = sub.groupby("nhom").size().to_dict()
        keys = sorted(groups)
        rng.shuffle(keys)
        target = TEST_RATIO * len(sub)
        taken = 0
        for key in keys:
            if taken >= target:
                break
            split[sub.index[sub.nhom == key]] = "test"
            taken += groups[key]
    return split


def main() -> None:
    raw = pd.read_csv(SRC, dtype=str, keep_default_na=False)
    print(f"Đọc {len(raw)} dòng từ Bitext")

    df = raw[raw.intent.isin(INTENT_MAP)].copy()
    dropped = raw[~raw.intent.isin(INTENT_MAP)].intent.value_counts()
    print(f"Bỏ {len(raw) - len(df)} dòng thuộc intent không ánh xạ: {dropped.to_dict()}")

    unknown = Counter()
    df["text_en"] = df.instruction.map(clean_text).map(lambda s: replace_placeholders(s, unknown))
    if unknown:
        print(f"Placeholder chưa có quy ước, giữ nguyên: {dict(unknown)}")

    df["intent_goc"] = df.intent
    df["intent"] = df.intent.map(INTENT_MAP)
    before = len(df)
    df = df.drop_duplicates(["text_en", "intent_goc"]).reset_index(drop=True)
    print(f"Bỏ {before - len(df)} dòng trùng (cùng câu, cùng intent)")

    df["nhom"] = similarity_groups(df)
    df["split"] = assign_splits(df)

    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    df["text"] = df.text_en.map(cache.get).fillna("")
    df["id"] = [f"bt{i:05d}" for i in range(len(df))]

    out = df[["id", "text_en", "text", "intent", "intent_goc", "flags", "nhom", "split"]]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT, index=False, encoding="utf-8-sig")

    translated = (out.text != "").sum()
    print(f"Ghi {len(out)} dòng -> {OUT.relative_to(ROOT)}")
    print(f"Đã có bản dịch: {translated}/{len(out)} (cache: {len(cache)} mục)")
    print("Số dòng theo intent và split:")
    print(out.groupby(["intent", "split"]).size().unstack(fill_value=0).to_string())


if __name__ == "__main__":
    main()
