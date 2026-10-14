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
