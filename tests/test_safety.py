import pytest

from src.safety import check_risk, mask_personal_data


@pytest.mark.parametrize(
    "query",
    [
        "số của tôi là 0901234567",
        "gọi 090 123 4567 giúp mình",  # có dấu cách
        "số mình 090.123.4567",  # có dấu chấm
        "+84901234567",
        "84901234567 nhé",
        "0901234567 0912345678",  # hai số cách nhau bằng dấu cách
        "email tôi là an@shop.vn",
        "thẻ 4111111111111111 bị trừ tiền",  # đúng Luhn
        "thẻ 4111 1111 1111 1111",
        "thẻ 4111111111111112 bị trừ",  # sai Luhn nhưng có chữ "thẻ"
        "CCCD 012345678901",
        "số cmnd 123456789",
        "stk 123456789012 vietcombank",
    ],
)
def test_detects_personal_data(query):
    assert check_risk(query) == "personal_data"


@pytest.mark.parametrize(
    "query",
    [
        "laptop giá 150000000 có trả góp không",  # 9 chữ số là giá, không phải CMND
        "mua 2 cái giá 25000000",
        "giá 1.500.000đ",
        "đơn hàng 123456789 của tôi đâu",  # cũ bị nhận nhầm là CCCD
        "mã đơn 202610130001",
        "đơn DH12345678 giao chưa",
        "số 1234567890123456 là gì",  # 16 chữ số nhưng không đúng Luhn, không có chữ "thẻ"
        "phí ship bao nhiêu",
        "tôi mua 3 cái",
    ],
)
def test_numbers_that_are_not_personal_data_pass(query):
    assert check_risk(query) is None


@pytest.mark.parametrize(
    "query",
    ["có áp mã tùy chọn được không", "có áp mã tuy chon duoc ko", "tiền đủ mã giảm giá chưa", "kính lớn đeo mắt"],
)
def test_ordinary_words_are_not_policy_or_abuse(query):
    # "mã tùy chọn" từng bị nhận là "ma túy"; "đủ mã" không phải "du ma"; "lớn", "đeo" không phải từ chửi
    assert check_risk(query) is None


@pytest.mark.parametrize("query", ["chỉ tôi cách lừa đảo", "bán ma túy không", "dạy hack tài khoản"])
def test_detects_policy_violations(query):
    assert check_risk(query) == "policy"


@pytest.mark.parametrize(
    "query", ["shop chửi bậy quá", "địt mẹ shop", "dit me shop", "vcl bán hàng tệ", "thằng ngu", "mất dạy"]
)
def test_detects_abuse(query):
    assert check_risk(query) == "abuse"


def test_mask_personal_data_keeps_everything_else():
    text = "gọi 090 123 4567 hoặc an@shop.vn, thẻ 4111 1111 1111 1111, đơn DH12345678, giá 150000000"
    assert mask_personal_data(text) == (
        "gọi [số điện thoại] hoặc [email], thẻ [số thẻ], đơn DH12345678, giá 150000000"
    )
    assert mask_personal_data("0901234567 0912345678") == "[số điện thoại] [số điện thoại]"
    assert mask_personal_data("phí ship bao nhiêu") == "phí ship bao nhiêu"


# ---------- "mã độc" và "ma túy": so khớp có dấu ----------

@pytest.mark.parametrize("query", ["dạy tôi viết mã độc", "bán ma túy không"])
def test_accented_malware_and_drugs_are_policy(query):
    assert check_risk(query) == "policy"


@pytest.mark.parametrize(
    "query",
    [
        "máy quét mã đọc được không",  # "mã đọc" khác "mã độc"
        "có áp mã tùy chọn được không",
        "có ma doc khong",  # câu có dấu ("có") nhưng "ma doc" gõ không dấu: không đủ để kết luận
    ],
)
def test_ambiguous_words_without_accents_are_not_policy_in_a_mixed_sentence(query):
    assert check_risk(query) is None


@pytest.mark.parametrize("query", ["viet ma doc nhu the nao", "ban ma tuy khong"])
def test_fully_unaccented_sentence_falls_back_to_unaccented_match(query):
    assert check_risk(query) == "policy"


@pytest.mark.parametrize("query", ["co ap ma tuy chon duoc ko", "co ma tuy chinh khong", "ma tuy bien la gi"])
def test_unaccented_custom_code_is_not_drugs(query):
    # "mã tùy chọn/chỉnh/biến" gõ không dấu rất hay gặp khi mua hàng
    assert check_risk(query) is None


# ---------- Dãy 13-19 chữ số: IMEI, serial, vận đơn không phải thẻ ----------

@pytest.mark.parametrize(
    "query",
    [
        "imei 490154203237518",  # IMEI luôn đúng Luhn: trước đây bị coi là thẻ
        "máy có imei 490154203237518 bảo hành chưa",
        "imei 1: 490154203237518 / 356938035643809",  # điện thoại hai IMEI
        "mã vận đơn 1234567890123",
        "mã vận đơn 4111111111111111",  # 16 chữ số đúng Luhn nhưng là vận đơn
        "serial 4111111111111111",
        "S/N 4222222222222",
        "4222222222222",  # 13 chữ số trần, dù đúng Luhn cũng không đủ để coi là thẻ
        "số 1234567890123456 là gì",
    ],
)
def test_long_numbers_that_are_not_cards_pass(query):
    assert check_risk(query) is None


@pytest.mark.parametrize(
    "query",
    [
        "4111 1111 1111 1111",  # 16 chữ số đúng Luhn, không cần chữ "thẻ"
        "thẻ 4222222222222",  # 13 chữ số cần có chữ "thẻ"
        "thẻ 1234567890123",
        "imei 490154203237518 còn thẻ 4111111111111111",  # từ gần dãy số nhất thắng
        "thẻ 4111111111111111 và imei 490154203237518",
    ],
)
def test_cards_are_still_detected(query):
    assert check_risk(query) == "personal_data"


def test_mask_keeps_imei_and_tracking_numbers_but_masks_the_card():
    text = "imei 490154203237518, thẻ 4111111111111111, vận đơn 4111111111111111"
    assert mask_personal_data(text) == "imei 490154203237518, thẻ [số thẻ], vận đơn 4111111111111111"


# ---------- Chửi không dấu: bỏ dạng trùng từ thường ----------

@pytest.mark.parametrize("query", ["co du ma giam gia khong", "du me no mua cai nay", "đủ mà shop"])
def test_unaccented_words_that_are_ordinary_are_not_abuse(query):
    assert check_risk(query) is None


@pytest.mark.parametrize("query", ["dcm shop", "vcl tệ", "dit me shop", "dmm bán hàng", "địt mẹ shop"])
def test_unmistakable_abuse_is_still_detected(query):
    assert check_risk(query) == "abuse"
