"""T09：DeepSeek LLM Client 测试。

全部使用 Fake 客户端和模拟的 openai 异常，不发起真实 API 请求。
重点验证：
- 正常返回与参数传递；
- 超时/连接错误/429/5xx 会重试；
- 401/402/空响应不重试；
- 重试次数严格受限；
- 错误信息不泄露 API Key。
"""

from types import SimpleNamespace

import httpx
import openai
import pytest

from ai_api_test_platform.config import AppConfig
from ai_api_test_platform.generation import (
    LLMClient,
    LLMClientError,
    LLMConfigurationError,
    LLMResponseError,
)

REQUEST_URL = "https://api.deepseek.com/chat/completions"
MESSAGES = [{"role": "user", "content": "生成测试用例"}]


def _completion(content):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


class FakeCompletions:
    """按顺序返回预设结果；结果是异常对象时直接抛出。"""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return _completion(outcome)


class FakeClient:
    def __init__(self, outcomes):
        self.completions = FakeCompletions(outcomes)
        self.chat = SimpleNamespace(completions=self.completions)


def make_client(outcomes, max_retries=2, backoff=0.0):
    fake = FakeClient(outcomes)
    sleeps = []
    client = LLMClient(
        config=AppConfig(
            deepseek_api_key="super-secret-key",
            deepseek_model="test-model",
        ),
        client=fake,
        model="test-model",
        max_retries=max_retries,
        retry_backoff_seconds=backoff,
        sleep_fn=sleeps.append,
    )
    return client, fake, sleeps


def _request():
    return httpx.Request("POST", REQUEST_URL)


def _response(status):
    return httpx.Response(status, request=_request())


def timeout_error():
    return openai.APITimeoutError(request=_request())


def connection_error():
    return openai.APIConnectionError(request=_request())


def auth_error():
    return openai.AuthenticationError("401", response=_response(401), body=None)


def balance_error():
    return openai.APIStatusError("402", response=_response(402), body=None)


def rate_error():
    return openai.RateLimitError("429", response=_response(429), body=None)


def server_error():
    return openai.InternalServerError("500", response=_response(500), body=None)


# ---------- 正常路径 ----------


def test_generate_returns_content_and_passes_parameters():
    client, fake, _ = make_client(["hello"])

    result = client.generate(
        MESSAGES,
        response_format={"type": "json_object"},
        max_tokens=256,
    )

    assert result == "hello"
    call = fake.completions.calls[0]
    assert call["model"] == "test-model"
    assert call["messages"] == MESSAGES
    assert call["response_format"] == {"type": "json_object"}
    assert call["max_tokens"] == 256
    assert call["timeout"] == 60.0


def test_optional_parameters_are_omitted_when_none():
    client, fake, _ = make_client(["ok"])

    client.generate(MESSAGES)

    call = fake.completions.calls[0]
    assert "response_format" not in call
    assert "max_tokens" not in call


# ---------- 可重试错误 ----------


@pytest.mark.parametrize(
    "error_factory",
    [timeout_error, connection_error, rate_error, server_error],
)
def test_retryable_errors_are_retried(error_factory):
    client, fake, sleeps = make_client([error_factory(), "ok"])

    assert client.generate(MESSAGES) == "ok"
    assert len(fake.completions.calls) == 2
    assert len(sleeps) == 1


def test_retry_exhausted_raises_after_limited_attempts():
    client, fake, sleeps = make_client(
        [timeout_error(), timeout_error(), timeout_error()],
        max_retries=2,
    )

    with pytest.raises(LLMClientError):
        client.generate(MESSAGES)

    assert len(fake.completions.calls) == 3  # 1 次原始 + 2 次重试
    assert len(sleeps) == 2


def test_retry_backoff_is_exponential():
    client, _, sleeps = make_client(
        [timeout_error(), timeout_error(), "ok"],
        max_retries=2,
        backoff=1.0,
    )

    client.generate(MESSAGES)

    assert sleeps == [1.0, 2.0]


# ---------- 不可重试错误 ----------


def test_401_is_not_retried():
    client, fake, sleeps = make_client([auth_error()])

    with pytest.raises(LLMClientError, match="401"):
        client.generate(MESSAGES)

    assert len(fake.completions.calls) == 1
    assert sleeps == []


def test_402_is_not_retried():
    client, fake, sleeps = make_client([balance_error()])

    with pytest.raises(LLMClientError, match="402"):
        client.generate(MESSAGES)

    assert len(fake.completions.calls) == 1
    assert sleeps == []


def test_empty_response_is_not_retried():
    client, fake, sleeps = make_client([None])

    with pytest.raises(LLMResponseError):
        client.generate(MESSAGES)

    assert len(fake.completions.calls) == 1
    assert sleeps == []


# ---------- 非法输入与配置 ----------


def test_invalid_messages_raise_before_calling_api():
    client, fake, _ = make_client([])

    with pytest.raises(LLMClientError):
        client.generate([])

    assert fake.completions.calls == []


def test_missing_api_key_raises_configuration_error():
    with pytest.raises(LLMConfigurationError):
        LLMClient(config=AppConfig(deepseek_api_key="", deepseek_model="m"))


def test_missing_model_raises_configuration_error():
    with pytest.raises(LLMConfigurationError):
        LLMClient(config=AppConfig(deepseek_api_key="k", deepseek_model=""))


def test_negative_max_retries_raises():
    with pytest.raises(ValueError):
        LLMClient(
            config=AppConfig(deepseek_api_key="k", deepseek_model="m"),
            client=FakeClient([]),
            model="m",
            max_retries=-1,
        )


def test_api_key_is_not_in_error_message():
    client, _, _ = make_client([auth_error()])

    with pytest.raises(LLMClientError) as exc_info:
        client.generate(MESSAGES)

    assert "super-secret-key" not in str(exc_info.value)


def test_real_client_disables_sdk_internal_retries(monkeypatch):
    """真实 OpenAI 客户端必须关闭 SDK 自身重试，避免与 LLMClient 叠加。"""
    captured = {}

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    fake_module = SimpleNamespace(OpenAI=FakeOpenAI)
    monkeypatch.setattr(
        "ai_api_test_platform.generation.llm_client._import_openai",
        lambda: fake_module,
    )

    LLMClient(
        config=AppConfig(
            deepseek_api_key="dummy-key",
            deepseek_model="test-model",
        )
    )

    assert captured["max_retries"] == 0
    assert captured["api_key"] == "dummy-key"
    assert captured["base_url"] == "https://api.deepseek.com"
    assert captured["timeout"] == 60.0


def test_real_openai_client_reports_zero_sdk_retries():
    """直接检查真实 SDK 客户端，确认内部重试已被关闭。"""
    client = LLMClient(
        config=AppConfig(
            deepseek_api_key="dummy-key",
            deepseek_model="test-model",
        )
    )

    assert client._client.max_retries == 0
