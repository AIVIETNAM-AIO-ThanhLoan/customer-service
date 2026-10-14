import pytest
import requests

import src.llm as llm_module
from src.config import settings
from src.llm import LLMClient, LLMError
from tests.conftest import REAL_COMPLETE


class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("không phải JSON")
        return self._body


OK = {"choices": [{"message": {"role": "assistant", "content": "xin chào"}}]}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "DEEPSEEK_API_KEY", "khoa-gia")
    monkeypatch.setattr(llm_module.time, "sleep", lambda _: None)
    monkeypatch.setattr(LLMClient, "complete", REAL_COMPLETE)  # test khác dùng bản giả; ở đây cần bản thật
    return LLMClient()


def fake_post(monkeypatch, outcomes):
    """Mỗi lần gọi requests.post lấy một kết quả: ngoại lệ thì ném, còn lại thì trả về."""
    calls = []

    def post(url, **kwargs):
        calls.append(kwargs)
        outcome = outcomes[len(calls) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(llm_module.requests, "post", post)
    return calls


def test_timeout_is_short_and_retried_once(client, monkeypatch):
    calls = fake_post(monkeypatch, [requests.Timeout("quá lâu")] * 2)
    with pytest.raises(LLMError):
        client.complete("hệ thống", "câu hỏi")

    # Hai lần thử, mỗi lần chờ tối đa LLM_TIMEOUT_SECONDS: khách chờ tối đa khoảng 20 giây, không phải 60
    assert len(calls) == 2
    assert {c["timeout"] for c in calls} == {settings.LLM_TIMEOUT_SECONDS}
    assert settings.LLM_TIMEOUT_SECONDS <= 10


def test_transient_error_succeeds_on_retry(client, monkeypatch):
    calls = fake_post(monkeypatch, [FakeResponse(503), FakeResponse(200, OK)])
    assert client.complete("hệ thống", "câu hỏi")["content"] == "xin chào"
    assert len(calls) == 2


def test_client_errors_are_not_retried(client, monkeypatch):
    calls = fake_post(monkeypatch, [FakeResponse(401, {"error": {"message": "sai khóa"}})])
    with pytest.raises(LLMError, match="sai khóa"):
        client.complete("hệ thống", "câu hỏi")
    assert len(calls) == 1


def test_bad_responses_raise_llm_error(client, monkeypatch):
    fake_post(monkeypatch, [FakeResponse(200, None)])
    with pytest.raises(LLMError):
        client.complete("hệ thống", "câu hỏi")
    fake_post(monkeypatch, [FakeResponse(200, {"choices": []})])
    with pytest.raises(LLMError):
        client.complete("hệ thống", "câu hỏi")


def test_missing_api_key_raises_without_calling_the_network(monkeypatch):
    monkeypatch.setattr(settings, "DEEPSEEK_API_KEY", "")
    monkeypatch.setattr(LLMClient, "complete", REAL_COMPLETE)
    calls = fake_post(monkeypatch, [])
    with pytest.raises(LLMError, match="DEEPSEEK_API_KEY"):
        LLMClient().complete("hệ thống", "câu hỏi")
    assert calls == []
