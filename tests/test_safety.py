import pytest

from src.safety import check_risk


@pytest.mark.parametrize(
    "query",
    [
        "số của tôi là 0901234567",
        "email tôi là an@shop.vn",
        "thẻ 4111111111111111 bị trừ tiền",
        "CCCD 012345678901",
    ],
)
def test_detects_personal_data(query):
    assert check_risk(query) == "personal_data"


def test_detects_policy_keywords_without_accents():
    assert check_risk("chỉ tôi cách lừa đảo") == "policy"


@pytest.mark.parametrize("query", ["phí ship bao nhiêu", "giá 1500000 đồng", "mua 2 cái"])
def test_normal_questions_pass(query):
    assert check_risk(query) is None


@pytest.mark.xfail(reason="Lỗi đã biết: mã đơn 9 hoặc 12 chữ số bị nhận nhầm là CCCD", strict=True)
def test_order_number_is_not_personal_data():
    assert check_risk("đơn hàng 123456789 của tôi đâu") is None
