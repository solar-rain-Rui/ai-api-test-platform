"""测试用例生成器（T11）。

流程：
1. 调用 T10 PromptBuilder.build_messages() 构造 messages；
2. 调用 T09 LLMClient.generate() 获取模型响应文本；
3. 用 parse_test_cases() 解析 JSON，并用 TestCase 校验；
4. JSON/字段校验失败时，最多进行 1 次内容修复重试；
   重试仍失败则抛出明确异常。

注意：T09 负责网络错误重试，本模块只负责“内容修复重试”，两者分开控制。
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from ..schemas import ApiOperation, RetrievedRule, ScenarioType, TestCase
from .llm_client import LLMClient, LLMClientError, LLMResponseError
from .prompt_builder import PromptBuilder

__all__ = [
    "TestCaseGenerator",
    "TestCaseGeneratorError",
    "TestCaseGenerationError",
    "TestCaseParseError",
    "parse_test_cases",
]

_FENCED_JSON_RE = re.compile(
    r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$",
    re.DOTALL | re.IGNORECASE,
)


class TestCaseGeneratorError(Exception):
    """测试用例生成失败时的统一异常。"""

    # 类名以 Test 开头，pytest 会误把它当成测试类收集
    __test__ = False


class TestCaseGenerationError(TestCaseGeneratorError):
    """调用 LLM 失败（网络、认证、余额等）时抛出。"""

    __test__ = False


class TestCaseParseError(TestCaseGeneratorError):
    """模型返回不是合法 JSON、缺少字段、字段校验失败或数组为空时抛出。"""

    __test__ = False


def _strip_code_fence(text: str) -> str:
    """只接受“整段文本就是一个 Markdown 代码块”的情况。

    不使用“截取 {...} 子串”的方式：如果模型在 JSON 前后夹杂说明文字，
    说明它没有遵守输出格式，应当作为解析失败，而不是被悄悄掩盖。
    """
    match = _FENCED_JSON_RE.match(text)
    if match:
        return match.group(1).strip()
    return text.strip()


def parse_test_cases(raw_text: str) -> list[TestCase]:
    """解析模型返回文本为 list[TestCase]。

    支持：
    - 纯 JSON 对象：{"test_cases": [...]}
    - 整段 Markdown 代码块：```json ... ``` 或 ``` ... ```
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise TestCaseParseError("模型返回为空，无法解析测试用例")

    payload_text = _strip_code_fence(raw_text)
    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError as exc:
        raise TestCaseParseError(f"模型返回不是合法 JSON: {exc}") from exc

    if not isinstance(payload, dict):
        raise TestCaseParseError(
            "模型返回的 JSON 顶层必须是对象，且包含 test_cases 字段"
        )
    if "test_cases" not in payload:
        raise TestCaseParseError("模型返回的 JSON 缺少 test_cases 字段")

    raw_cases = payload["test_cases"]
    if not isinstance(raw_cases, list):
        raise TestCaseParseError("test_cases 必须是数组")
    if not raw_cases:
        raise TestCaseParseError("test_cases 为空数组，未生成任何测试用例")

    cases: list[TestCase] = []
    for index, raw_case in enumerate(raw_cases):
        try:
            cases.append(TestCase.model_validate(raw_case))
        except ValidationError as exc:
            raise TestCaseParseError(
                f"第 {index} 条测试用例字段校验失败: {exc}"
            ) from exc
    return cases


class TestCaseGenerator:
    """组合 PromptBuilder + LLMClient，生成并校验 TestCase 列表。"""

    # 类名以 Test 开头，pytest 会误把它当成测试类收集
    __test__ = False

    def __init__(
        self,
        llm_client: LLMClient,
        prompt_builder: PromptBuilder | None = None,
        *,
        max_repair_retries: int = 1,
        max_tokens: int = 2048,
    ) -> None:
        if not 0 <= max_repair_retries <= 1:
            raise ValueError("max_repair_retries 只能是 0 或 1（最多修复重试一次）")
        if max_tokens <= 0:
            raise ValueError("max_tokens 必须大于 0")
        self._llm_client = llm_client
        self._prompt_builder = prompt_builder or PromptBuilder()
        self._max_repair_retries = max_repair_retries
        self._max_tokens = max_tokens

    def generate(
        self,
        operation: ApiOperation,
        retrieved_rules: list[RetrievedRule],
        scenario_types: list[ScenarioType] | None = None,
        user_requirements: str | None = None,
    ) -> list[TestCase]:
        """生成测试用例；内容校验失败时最多修复重试一次。"""
        messages = self._prompt_builder.build_messages(
            operation,
            retrieved_rules,
            scenario_types,
            user_requirements,
        )

        raw_text, content_error = self._call_llm(messages)
        if raw_text is not None:
            try:
                return parse_test_cases(raw_text)
            except TestCaseParseError as exc:
                content_error = exc

        if self._max_repair_retries == 0:
            raise TestCaseParseError(
                f"模型输出解析失败: {content_error}"
            ) from content_error

        repair_messages = self._build_repair_messages(
            messages, raw_text, content_error
        )
        repaired_text, repair_llm_error = self._call_llm(repair_messages)
        if repaired_text is None:
            raise TestCaseParseError(
                f"模型修复重试仍返回空响应: {repair_llm_error}"
            ) from content_error

        try:
            return parse_test_cases(repaired_text)
        except TestCaseParseError as repair_exc:
            raise TestCaseParseError(
                "模型输出解析失败，修复重试后仍失败："
                f"首次错误={content_error}；修复错误={repair_exc}"
            ) from repair_exc

    def _call_llm(
        self,
        messages: list[dict[str, Any]],
    ) -> tuple[str | None, Exception | None]:
        """调用 T09；把内容级异常交给修复流程，网络/认证错误直接抛出。"""
        try:
            raw_text = self._llm_client.generate(
                messages,
                response_format={"type": "json_object"},
                max_tokens=self._max_tokens,
            )
            return raw_text, None
        except LLMResponseError as exc:
            # 空响应/响应结构异常属于内容问题，可进入一次修复重试
            return None, exc
        except LLMClientError as exc:
            raise TestCaseGenerationError(f"调用 LLM 失败: {exc}") from exc

    @staticmethod
    def _build_repair_messages(
        messages: list[dict[str, Any]],
        raw_text: str | None,
        error: Exception | None,
    ) -> list[dict[str, Any]]:
        repair_messages = list(messages)
        if raw_text:
            repair_messages.append({"role": "assistant", "content": raw_text})
        repair_instruction = (
            "你上一次的输出无法通过校验：" + str(error) + "\n"
            "请重新输出一个合法 JSON 对象，格式必须为 {\"test_cases\": [...]}，"
            "不要输出 Markdown 代码块或任何解释文字。"
            "每个用例必须严格包含 TestCase 字段：case_id, title, endpoint, method, "
            "scenario_type, preconditions, request_data, expected_result, source_refs, "
            "evidence_status, rationale。source_refs 只能引用提供的来源，"
            "不得编造参数、业务规则 ID、状态码或精确错误信息。"
        )
        repair_messages.append({"role": "user", "content": repair_instruction})
        return repair_messages
