"""Engine và API: công cụ router, cờ chuyen_nhan_vien, mã đơn, lý do chuyển nhân viên."""

from tests.conftest import FAQ_BY_ID, png_bytes, ticket_of


def chat(client, message):
    return client.post("/api/chat", json={"message": message}).json()


def test_escalation_reason_comes_from_the_tool_and_staff_sees_it(customer, staff):
    res = chat(customer, "tôi muốn gặp nhân viên")
    assert res["source"] == "ESCALATE_TO_HUMAN"
    assert ticket_of(customer, staff)["escalation_reason"] == "Khách muốn gặp người thật"


def test_hotline_question_is_answered_not_escalated(customer, staff):
    res = chat(customer, "cho mình xin hotline")
    assert res["source"] == "INTERNAL_DB"
    assert res["status"] == "bot"
    assert res["messages"][1]["text"] == FAQ_BY_ID["faq_045"]["tra_loi"]
    assert staff.get("/api/staff/tickets?status=open").json()["tickets"] == []


def test_flagged_faq_answers_and_really_hands_over_to_staff(customer, staff):
    res = chat(customer, "tôi muốn khiếu nại dịch vụ")
    assert res["source"] == "ESCALATE_TO_HUMAN" and res["status"] == "open"
    assert res["messages"][1]["text"] == FAQ_BY_ID["faq_049"]["tra_loi"]  # nguyên văn câu trả lời của FAQ

    ticket = ticket_of(customer, staff)
    assert ticket["status"] == "open" and ticket["staff_unread"] is True
    assert FAQ_BY_ID["faq_049"]["cau_hoi"] in ticket["escalation_reason"]


def test_order_code_goes_to_staff_without_asking_the_llm(customer, staff, monkeypatch):
    from src.llm import LLMClient

    def forbidden(*args, **kwargs):
        raise AssertionError("Mã đơn không được hỏi LLM")

    monkeypatch.setattr(LLMClient, "complete", forbidden)
    res = chat(customer, "đơn dh12345678 của mình giao tới đâu rồi")
    assert res["source"] == "ESCALATE_TO_HUMAN"
    assert "DH12345678" in res["messages"][1]["text"]
    assert "DH12345678" in ticket_of(customer, staff)["escalation_reason"]


def test_order_code_pattern_needs_exactly_eight_digits_and_a_word_boundary():
    from src.engine import ORDER_CODE

    for text in ("DH12345678", "dh12345678", "đơn (DH12345678) giao chưa", "mã DH12345678."):
        assert ORDER_CODE.search(text), text
    # 7 hoặc 9 chữ số, hoặc dính vào chữ hay số khác: không phải mã đơn
    for text in ("DH1234567", "DH123456789", "ABDH12345678", "1DH12345678", "DH 12345678", "12345678"):
        assert not ORDER_CODE.search(text), text


def test_safety_filter_records_its_reason(customer, staff):
    chat(customer, "số của tôi là 0901234567")
    assert "dữ liệu cá nhân" in ticket_of(customer, staff)["escalation_reason"]


def test_image_records_reason(customer, staff):
    customer.post("/api/chat/image", data={"message": ""}, files={"file": ("a.png", png_bytes(), "image/png")})
    assert ticket_of(customer, staff)["escalation_reason"] == "Khách gửi ảnh"


def test_latest_reason_replaces_the_previous_one(customer, staff):
    chat(customer, "số của tôi là 0901234567")
    chat(customer, "tôi muốn gặp nhân viên")
    assert ticket_of(customer, staff)["escalation_reason"] == "Khách muốn gặp người thật"


def test_invalid_router_results_fall_back_to_tfidf(customer):
    # Mỗi kiểu lỗi của LLM đều không làm hỏng cuộc trò chuyện: chuyển sang TF-IDF trên câu hỏi
    question = "Thời gian giao hàng mất bao lâu?"
    for marker in ("#llm-error", "#no-tool", "#bad-faq", "#unknown-tool"):
        res = chat(customer, f"{marker} {question}")
        assert res["source"] == "INTERNAL_DB", marker
        assert res["messages"][1]["text"] == FAQ_BY_ID["faq_003"]["tra_loi"], marker


def test_unrecognised_question_after_router_error_escalates_with_reason(customer, staff):
    res = chat(customer, "#llm-error xyzxyz qwerty")
    assert res["source"] == "ESCALATE_TO_HUMAN"
    assert "không xác định" in ticket_of(customer, staff)["escalation_reason"]
