"""Router tool calling: kiểm tra schema gửi đi và cách xử lý mọi kiểu kết quả của LLM."""

import json

import pytest

from src.llm import LLMError
from src.router import CLOCK, DEFAULT_REASON, ERROR, ESCALATE, FAQ, OUT_OF_SCOPE, FAQRouter
from tests.conftest import tool_message


class StubLLM:
    """LLM giả trả đúng message đã định, và ghi lại những gì router gửi đi."""

    def __init__(self, message=None, error=None):
        self.message, self.error, self.calls = message, error, []

    def complete(self, system, user, tools=None):
        self.calls.append({"system": system, "user": user, "tools": tools})
        if self.error:
            raise self.error
        return self.message


def route_with(message=None, error=None):
    return FAQRouter(llm_client=StubLLM(message, error)).route("câu hỏi bất kỳ")


def test_sends_faq_list_in_system_prompt_and_only_the_question_as_user_message():
    stub = StubLLM(tool_message("xem_gio"))
    router = FAQRouter(llm_client=stub)
    router.route("bây giờ là mấy giờ")

    [call] = stub.calls
    assert call["user"] == "bây giờ là mấy giờ"
    for faq_id, item in router.by_id.items():
        assert f"{faq_id}: {item['cau_hoi']}" in call["system"]


def test_tools_are_json_schema_with_faq_ids_as_enum():
    router = FAQRouter(llm_client=StubLLM())
    tools = {t["function"]["name"]: t["function"] for t in router.tools}
    assert set(tools) == {"tra_loi_faq", "chuyen_nhan_vien", "xem_gio", "ngoai_pham_vi"}

    faq_schema = tools["tra_loi_faq"]["parameters"]
    assert faq_schema["properties"]["ma"]["enum"] == list(router.by_id)
    assert faq_schema["required"] == ["ma"] and faq_schema["additionalProperties"] is False
    assert tools["chuyen_nhan_vien"]["parameters"]["required"] == ["ly_do"]
    assert tools["xem_gio"]["parameters"]["properties"] == {}


def test_valid_tool_calls():
    assert route_with(tool_message("tra_loi_faq", ma="faq_003")).faq_id == "faq_003"
    assert route_with(tool_message("tra_loi_faq", ma="faq_003")).kind == FAQ
    assert route_with(tool_message("xem_gio")).kind == CLOCK
    assert route_with(tool_message("ngoai_pham_vi")).kind == OUT_OF_SCOPE

    escalate = route_with(tool_message("chuyen_nhan_vien", ly_do="  Khách muốn khiếu nại đơn DH12345678  "))
    assert escalate.kind == ESCALATE and escalate.reason == "Khách muốn khiếu nại đơn DH12345678"


def test_escalation_without_reason_still_escalates_with_default_reason():
    for args in ({}, {"ly_do": ""}, {"ly_do": "   "}, {"ly_do": None}):
        route = route_with(tool_message("chuyen_nhan_vien", **args))
        assert route.kind == ESCALATE and route.reason == DEFAULT_REASON


def test_overlong_reason_is_truncated():
    route = route_with(tool_message("chuyen_nhan_vien", ly_do="x" * 5000))
    assert len(route.reason) == 300


@pytest.mark.parametrize(
    "message",
    [
        {"role": "assistant", "content": "faq_003"},  # trả lời bằng chữ thay vì gọi công cụ
        {"role": "assistant", "content": None, "tool_calls": []},
        {},  # message rỗng
        tool_message("xoa_du_lieu"),  # công cụ không tồn tại
        tool_message("tra_loi_faq", ma="faq_999"),  # mã không có trong FAQ
        tool_message("tra_loi_faq", ma=3),  # sai kiểu
        tool_message("tra_loi_faq"),  # thiếu tham số
        {"tool_calls": [{"function": {"name": "tra_loi_faq", "arguments": "{không phải json"}}]},
        {"tool_calls": [{"function": {"name": "tra_loi_faq", "arguments": "[1, 2]"}}]},
        {"tool_calls": [{"function": {"name": "xem_gio", "arguments": "{}"}}] * 2},  # hai công cụ cùng lúc
        {"tool_calls": [{}]},
    ],
)
def test_invalid_llm_results_are_errors(message):
    assert route_with(message).kind == ERROR


def test_llm_failure_is_an_error():
    assert route_with(error=LLMError("mất mạng")).kind == ERROR
