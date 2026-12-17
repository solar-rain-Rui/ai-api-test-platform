"""DeepSeek LLM Client。

用 OpenAI 兼容 SDK 调用 DeepSeek，负责：
- 从 config 读取 API Key / Base URL / Model / 超时 / 重试次数；
- 发送 messages 并返回文本；
- 只对超时、临时网络错误、429、5xx 做有限重试；
- 401/402 不重试，直接给出明确错误；
- 不记录 API Key。

Prompt 组装、业务数据处理、JSON 解析不在这里。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from ..config import AppConfig, get_config

__all__ = [
    "LLMClient",
    "LLMClientError",
    "LLMConfigurationError",
    "LLMResponseError",
]

logger = logging.getLogger(__name__)


class LLMClientError(Exception):
    """LLM 调用失败时的统一异常。"""


class LLMConfigurationError(LLMClientError):
    """API Key、模型名或 openai SDK 缺失时抛出。"""


class LLMResponseError(LLMClientError):
    """模型响应为空或结构不符合预期时抛出。"""


def _import_openai():
    try:
        import openai
    except ImportError as exc:
        raise LLMConfigurationError(
            "未安装 openai，请先执行 pip install -e '.[llm]'"
        ) from exc
    return openai


def _status_code(exc: BaseException) -> int | None:
    code = getattr(exc, "status_code", None)
    return code if isinstance(code, int) else None


def _is_retryable(exc: BaseException) -> bool:
    """只把临时性错误当作可重试：超时、连接错误、429、5xx。"""
    openai = _import_openai()
    if isinstance(exc, openai.APIConnectionError):  # APITimeoutError 是它的子类
        return True
    if isinstance(exc, openai.RateLimitError):
        return True
    if isinstance(exc, openai.InternalServerError):
        return True
    status = _status_code(exc)
    return status == 429 or (status is not None and 500 <= status < 600)


def _translate_error(exc: BaseException) -> LLMClientError:
    """把 SDK 异常转成用户能看懂的提示，不拼接可能敏感的原始响应正文。"""
    status = _status_code(exc)
    if status == 401:
        return LLMClientError(
            "DeepSeek 认证失败（401）：请检查 DEEPSEEK_API_KEY 是否有效"
        )
    if status == 402:
        return LLMClientError("DeepSeek 余额不足（402）：请检查账户余额")
    if status == 429:
        return LLMClientError("DeepSeek 请求过于频繁（429）：已达到重试上限")
    if status is not None and 500 <= status < 600:
        return LLMClientError(f"DeepSeek 服务端错误（{status}）：已达到重试上限")
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return LLMClientError("DeepSeek 网络请求超时或连接失败：已达到重试上限")
    return LLMClientError(f"DeepSeek 调用失败：{type(exc).__name__}")


class LLMClient:
    """可注入、可测试的 DeepSeek 客户端。"""

    def __init__(
        self,
        config: AppConfig | None = None,
        client: Any | None = None,
        model: str | None = None,
        max_retries: int | None = None,
        retry_backoff_seconds: float = 1.0,
        sleep_fn=None,
    ) -> None:
        self._config = config or get_config()
        self._model = model or self._config.deepseek_model
        self._timeout = self._config.llm_timeout_seconds
        self._max_retries = (
            self._config.llm_max_retries if max_retries is None else max_retries
        )
        if self._max_retries < 0:
            raise ValueError("max_retries 不能小于 0")
        if retry_backoff_seconds < 0:
            raise ValueError("retry_backoff_seconds 不能小于 0")
        self._retry_backoff_seconds = retry_backoff_seconds
        self._sleep_fn = sleep_fn or time.sleep

        if client is not None:
            # 测试注入 Fake/Mock，不需要 API Key
            self._client = client
            return

        if not self._config.deepseek_api_key:
            raise LLMConfigurationError(
                "缺少 DEEPSEEK_API_KEY，请先在 .env 中配置（不要把真实 Key 写进代码）"
            )
        if not self._model:
            raise LLMConfigurationError("缺少 DEEPSEEK_MODEL，请先在 .env 中配置")

        openai = _import_openai()
        self._client = openai.OpenAI(
            api_key=self._config.deepseek_api_key,
            base_url=self._config.deepseek_base_url,
            timeout=self._timeout,
            # 关闭 SDK 内部重试，避免与 LLMClient 的重试叠加，
            # 否则实际请求次数会变成 3 × 3 = 9 次，失去“最多 3 次”的控制。
            max_retries=0,
        )

    def generate(
        self,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """发送对话消息并返回模型文本。

        重试规则：
        - 重试：超时、临时网络错误、429、5xx；
        - 不重试：401、402、其他 4xx、空响应。

        response_format 用于 DeepSeek 的 JSON Output，例如 {"type": "json_object"}。
        """
        self._validate_messages(messages)

        request_kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "timeout": self._timeout,
        }
        if response_format is not None:
            request_kwargs["response_format"] = response_format
        if max_tokens is not None:
            request_kwargs["max_tokens"] = max_tokens

        last_error: BaseException | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.chat.completions.create(**request_kwargs)
            except Exception as exc:  # noqa: BLE001 - 先分类，再决定是否重试
                last_error = exc
                if attempt >= self._max_retries or not _is_retryable(exc):
                    raise _translate_error(exc) from exc
                logger.warning(
                    "DeepSeek 调用失败，准备第 %s 次重试（错误类型: %s）",
                    attempt + 1,
                    type(exc).__name__,
                )
                self._sleep_fn(self._retry_backoff_seconds * (2**attempt))
                continue

            content = self._extract_content(response)
            if not content or not content.strip():
                raise LLMResponseError("模型返回空响应")
            return content

        raise LLMClientError("DeepSeek 调用失败：重试次数已用尽") from last_error

    @staticmethod
    def _validate_messages(messages: list[dict[str, Any]]) -> None:
        if not isinstance(messages, list) or not messages:
            raise LLMClientError("messages 必须是非空列表")
        for message in messages:
            if (
                not isinstance(message, dict)
                or "role" not in message
                or "content" not in message
            ):
                raise LLMClientError("messages 中每条必须包含 role 和 content")

    @staticmethod
    def _extract_content(response: Any) -> str | None:
        try:
            return response.choices[0].message.content
        except (AttributeError, IndexError, TypeError) as exc:
            raise LLMResponseError("模型响应结构不符合预期") from exc
