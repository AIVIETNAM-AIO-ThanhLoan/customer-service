"""Dựng bộ dữ liệu câu mẫu từ các file trong data/customers_service/raw/cau_goc/.

Mỗi file data/customers_service/raw/cau_goc/<intent>.txt chứa các câu gốc, mỗi dòng một câu.
  - Dòng bắt đầu bằng "! " : khách đang bực (buc_xuc = 1).
  - {DH} {SDT} {EMAIL} {MA} {MVD} {SP} {TINH} : chỗ trống, được điền giá trị ngẫu nhiên.
    {MVD} là mã vận đơn: tên hàng (ten_hang_ma_van_don trong lexicon) + 4 chữ số.
  - {SP=a|b|c} : chỉ chọn trong các sản phẩm a, b, c (khi câu hỏi chỉ hợp với vài loại).
  - {SP@dien_tu} : chọn trong nhóm sản phẩm định nghĩa ở PRODUCT_GROUPS.

Từ mỗi câu gốc, script sinh thêm tối đa 2 biến thể (không dấu, viết tắt...),
vì khách thật hay nhắn kiểu "ko nhan dc hang". Tất cả biến thể của một câu gốc
mang chung một mã 'nhom' và luôn nằm cùng một phía train/test, để điểm trên
tập test không bị thổi phồng.

Chạy:  python scripts/build_dataset.py
"""
import csv
import json
import random
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "customers_service" / "raw" / "cau_goc"
KB = ROOT / "data" / "customers_service" / "kb"
PROCESSED = ROOT / "data" / "customers_service" / "processed"
SEED = 2026
TEST_RATIO = 0.2

PLACEHOLDER = re.compile(r"(\{(?:DH|SDT|EMAIL|MA|MVD|TINH|SP(?:[=@][^}]*)?)\})")
SLOT_NAME = {"DH": "ma_don_hang", "SDT": "so_dien_thoai", "EMAIL": "email",
             "MA": "ma_giam_gia", "MVD": "ma_van_don", "SP": "ten_san_pham", "TINH": "khu_vuc"}

PRODUCT_GROUPS = {
    "dien_tu": ["tai nghe bluetooth", "tai nghe chụp tai", "loa bluetooth", "đồng hồ thông minh",
                "vòng đeo tay thông minh", "camera wifi", "bộ phát wifi", "máy lọc không khí",
                "sạc dự phòng 10000mAh", "sạc dự phòng 20000mAh", "chuột không dây", "chuột gaming",
                "bàn phím cơ", "bàn phím không dây", "webcam", "micro thu âm", "quạt mini cầm tay",
                "ổ cứng di động 1TB", "đèn bàn LED"],
}

# Từ chuẩn -> các cách viết tắt hay gặp khi khách nhắn tin.
TEENCODE = [
    ("số điện thoại", ["sđt"]), ("điện thoại", ["đt"]), ("đơn hàng", ["đh"]),
    ("nhân viên", ["nv"]), ("khuyến mãi", ["km"]), ("tài khoản", ["tk"]),
    ("chuyển khoản", ["ck"]), ("sản phẩm", ["sp"]), ("bảo hành", ["bh"]),
    ("thanh toán", ["tt"]), ("mật khẩu", ["pass"]), ("hôm nay", ["hnay"]),
    ("hôm qua", ["hqua"]), ("trả lời", ["trl", "rep"]), ("cảm ơn", ["tks", "cám ơn"]),
    ("kiểm tra", ["check"]), ("giao hàng", ["ship"]),
    ("không", ["ko", "k", "kh", "hok"]), ("được", ["dc", "đc"]), ("mình", ["mk", "mik"]),
    ("shop", ["sh"]), ("với", ["vs"]), ("rồi", ["r"]), ("gì", ["j"]), ("vậy", ["z", "v"]),
    ("nhưng", ["nhg"]), ("người", ["ng"]), ("cũng", ["cx"]), ("luôn", ["lun"]),
    ("biết", ["bít", "bik"]), ("muốn", ["mún"]), ("quá", ["wa"]), ("giờ", ["h"]),
    ("em", ["e"]), ("anh", ["a"]), ("chị", ["c"]), ("tôi", ["t"]), ("bạn", ["b"]),
]
TEENCODE_RE = [(re.compile(r"(?<!\w)" + re.escape(k) + r"(?!\w)", re.IGNORECASE), v)
               for k, v in TEENCODE]


def nfc(s):
    return unicodedata.normalize("NFC", s)


def strip_accents(s):
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return nfc(s.replace("đ", "d").replace("Đ", "D"))


def teencode(s, rng):
    changed = False
    for pat, reps in TEENCODE_RE:
        def sub(m):
            nonlocal changed
            if rng.random() < 0.6:
                changed = True
                return rng.choice(reps)
            return m.group(0)
        s = pat.sub(sub, s)
    return s, changed


def lower_nopunct(s):
    return re.sub(r"\s+", " ", re.sub(r"[?!.,]", " ", s.lower())).strip()


def norm_key(s):
    """Khóa so trùng: không dấu, chữ thường, bỏ dấu câu."""
    return re.sub(r"[^a-z0-9{} ]", "", lower_nopunct(strip_accents(s)))


def load_lexicon():
    lex = json.loads((KB / "lexicon.json").read_text(encoding="utf-8"))
    return lex["san_pham"], lex["ma_giam_gia_mau"], lex["khu_vuc"], lex["ten_hang_ma_van_don"]


def make_values(rng, products, codes, places, tracking_names, template):
    m = re.search(r"\{SP(?:([=@])([^}]*))?\}", template)
    pool = products
    if m and m.group(1):
        names = PRODUCT_GROUPS[m.group(2)] if m.group(1) == "@" else m.group(2).split("|")
        by_name = {p["ten"]: p for p in products}
        pool = [by_name[n] for n in names]      # KeyError nếu gõ sai tên sản phẩm
    sp = rng.choice(pool)
    values = {
        "DH": "DH" + "".join(rng.choice("0123456789") for _ in range(8)),
        "SDT": "0" + rng.choice("35789") + "".join(rng.choice("0123456789") for _ in range(8)),
        "EMAIL": rng.choice(["khach", "minhanh", "thuha", "tuan.nguyen", "lan_pham", "user"])
                 + str(rng.randint(1, 999)) + "@example.com",
        "MA": rng.choice(codes),
        "SP": (sp["ten"], rng.choice([sp["ten"]] * 3 + sp["ten_khac"] * 2)),
        "TINH": rng.choice(places),
    }
    # Chỉ tiêu tốn số ngẫu nhiên khi câu có {MVD}, để không làm đổi các câu khác.
    if "{MVD}" in template:
        values["MVD"] = rng.choice(tracking_names) + "".join(rng.choice("0123456789") for _ in range(4))
    return values


def render(template, values, transform, value_transform):
    """Biến đổi phần chữ của câu bằng `transform`.

    Tên sản phẩm và tỉnh thành chỉ qua `value_transform` (bỏ dấu / chữ thường), không bị
    viết tắt, để không sinh ra tên vô nghĩa kiểu "lọc hok khí".
    Mã đơn, số điện thoại, email, mã giảm giá được giữ nguyên.
    """
    out = []
    for part in PLACEHOLDER.split(template):
        if PLACEHOLDER.fullmatch(part):
            key = re.match(r"\{([A-Z]+)", part).group(1)
            out.append("\u0000" + key + "\u0000")      # điền sau khi biến đổi
        else:
            out.append(part)
    text = transform("".join(out))
    fill = {"DH": values["DH"], "SDT": values["SDT"], "EMAIL": values["EMAIL"], "MA": values["MA"],
            "MVD": values.get("MVD", ""),
            "SP": value_transform(values["SP"][1]), "TINH": value_transform(values["TINH"])}
    for key, val in fill.items():
        text = re.sub("\u0000" + key + "\u0000", lambda m, v=val: v, text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


def main():
    products, codes, places, tracking_names = load_lexicon()
    intents = [i["ten"] for i in json.loads((KB / "intents.json").read_text(encoding="utf-8"))["intents"]]
    rows, seen_keys, skipped = [], {}, []

    for intent in intents:
        path = RAW / f"{intent}.txt"
        lines = [nfc(l.strip()) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
        rng_split = random.Random(f"{SEED}-split-{intent}")
        order = list(range(len(lines)))
        rng_split.shuffle(order)
        test_ids = set(order[: round(len(lines) * TEST_RATIO)])

        for idx, line in enumerate(lines):
            angry = int(line.startswith("!"))
            template = line.lstrip("! ").strip()
            group = f"{intent}_{idx + 1:03d}"
            key = norm_key(re.sub(r"\{SP[=@][^}]*\}", "{SP}", template))
            if key in seen_keys:
                skipped.append((group, seen_keys[key], template))
                continue
            seen_keys[key] = group

            rng = random.Random(f"{SEED}-{group}")
            values = make_values(rng, products, codes, places, tracking_names, template)
            slots = {SLOT_NAME[k]: (values[k][0] if k == "SP" else values[k])
                     for k in SLOT_NAME if re.search(r"\{" + k + r"[=@}]", template)}

            def cap(s):
                return s[:1].upper() + s[1:]

            def ident(x):
                return x

            def no_accent(x):
                return strip_accents(x).lower()

            variants = [("goc", cap(render(template, values, ident, ident)))]
            kinds = ["khong_dau", "viet_tat", "khong_dau_viet_tat", "chu_thuong"]
            rng.shuffle(kinds)
            for kind in kinds:
                if len(variants) == 3:
                    break
                if kind == "khong_dau":
                    text = render(template, values, no_accent, no_accent)
                elif kind == "chu_thuong":
                    text = render(template, values, lower_nopunct, str.lower)
                else:
                    ok = [False]
                    strip = kind == "khong_dau_viet_tat"

                    def tf(s, strip=strip):
                        t, ok[0] = teencode(s.lower(), rng)
                        return strip_accents(t) if strip else t
                    text = render(template, values, tf, no_accent if strip else str.lower)
                    if not ok[0]:
                        continue
                if not text or text.lower() in {v[1].lower() for v in variants}:
                    continue
                variants.append((kind, text))

            split = "test" if idx in test_ids else "train"
            for kind, text in variants:
                rows.append({"text": text, "intent": intent, "bien_the": kind, "buc_xuc": angry,
                             "slots": json.dumps(slots, ensure_ascii=False), "nhom": group, "split": split})

    for i, r in enumerate(rows, 1):
        r["id"] = f"u{i:05d}"
    cols = ["id", "text", "intent", "bien_the", "buc_xuc", "slots", "nhom", "split"]
    for name, subset in [("utterances.csv", rows),
                         ("train.csv", [r for r in rows if r["split"] == "train"]),
                         ("test.csv", [r for r in rows if r["split"] == "test"])]:
        with open(PROCESSED / name, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(subset)

    print(f"{len(rows)} dòng từ {len(set(r['nhom'] for r in rows))} câu gốc, {len(intents)} nhóm vấn đề")
    for g, other, t in skipped:
        print(f"  BỎ câu trùng: {g} trùng {other}: {t}")


if __name__ == "__main__":
    main()
