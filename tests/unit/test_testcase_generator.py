"""T11：TestCase Generator 测试。

使用 Fake OpenAI 客户端 + 真实 LLMClient，验证 T10 → T09 → T11 链路；
不调用真实 DeepSeek API。
"""

from types import SimpleNamespace

import httpx
import openai
import pytest

from ai_api_test_platform.generation import (
    LLMClient,
    PromptBuilder,
    TestCaseGenerationError,
    TestCaseGenerator,
    TestCaseParseError,
    parse_test_cases,
)
from ai_api_test_platform.schemas import (
    ApiOperation,
    ApiParameter,
    BusinessRule,
    RetrievedRule,
    TestCase,
)

VALID_JSON = """{
  "test_cases": [
    {
      "case_id": "case_1",
      "title": "创建用户-正常",
      "endpoint": "/api/users",
      "method": "POST",
      "scenario_type": "normal",
      "preconditions": [],
      "request_data": {"username": "tom"},
      "expected_result": "返回 201",
      "source_refs": ["paths./api/users.post"],
      "evidence_status": "supported",
      "rationale": "覆盖正常创建流程"
    }
  ]
}"""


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
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=outcome))]
        )


class FakeOpenAI:
    def __init__(self, outcomes):
        self.completions = FakeCompletions(outcomes)
        self.chat = SimpleNamespace(completions=self.completions)


def make_generator(outcomes, max_repair_retries=1, max_tokens=1024):
    fake = FakeOpenAI(outcomes)
    llm_client = LLMClient(
        client=fake,
        model="test-model",
        max_retries=0,
        retry_backoff_seconds=0.0,
        sleep_fn=lambda _: None,
    )
    generator = TestCaseGenerator(
        llm_client=llm_client,
        prompt_builder=PromptBuilder(),
        max_repair_retries=max_repair_retries,
        max_tokens=max_tokens,
    )
    return generator, fake


def make_operation() -> ApiOperation:
    return ApiOperation(
        operation_id="createUser",
        path="/api/users",
        method="POST",
        summary="创建用户",
        description="创建一个新用户",
        parameters=[
            ApiParameter(
                name="status",
                location="query",
                required=False,
                data_type="string",
                enum=["active", "disabled"],
                description="用户状态",
            )
        ],
        request_body={
            "required": True,
            "content": {
                "application/json": {
                    "type": "object",
                    "required": ["username"],
                    "properties": {
                        "username": {"type": "string", "minLength": 3, "maxLength": 20},
                        "age": {"type": "integer", "minimum": 0, "maximum": 120},
                    },
                }
            },
        },
        responses={"201": {"description": "创建成功", "content": {}}},
        source_ref="paths./api/users.post",
    )


def make_rule(rule_id: str = "rule_abc123") -> RetrievedRule:
    return RetrievedRule(
        rule=BusinessRule(
            rule_id=rule_id,
            content="用户名必须唯一",
            source_file="user_business_rules.md",
            section="用户注册",
            chunk_index=0,
            source_locator="line 6",
            document_hash="hash",
        ),
        rank=1,
        distance=0.25,
    )


# ---------- 正常链路 ----------


def test_generate_chains_prompt_builder_and_llm_client():
    generator, fake = make_generator([VALID_JSON])

    cases = generator.generate(
        make_operation(),
        [make_rule()],
        ["normal"],
        user_requirements="重点覆盖用户名重复注册",
    )

    assert len(cases) == 1
    assert isinstance(cases[0], TestCase)
    assert cases[0].case_id == "case_1"
    assert cases[0].method.value == "POST"

    assert len(fake.completions.calls) == 1
    call = fake.completions.calls[0]
    assert call["model"] == "test-model"
    assert call["response_format"] == {"type": "json_object"}
    assert call["max_tokens"] == 1024

    messages = call["messages"]
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    assert "createUser" in messages[1]["content"]
    assert "rule_abc123" in messages[1]["content"]
    assert "重点覆盖用户名重复注册" in messages[1]["content"]


@pytest.mark.parametrize("prefix", ["json", ""])
def test_parse_markdown_code_block(prefix):
    fenced = f"```{prefix}\n{VALID_JSON}\n```"

    cases = parse_test_cases(fenced)

    assert len(cases) == 1
    assert cases[0].case_id == "case_1"


# ---------- 解析与校验异常 ----------


def test_pydantic_field_validation_rejects_bad_scenario():
    bad = VALID_JSON.replace(
        '"scenario_type": "normal"', '"scenario_type": "happy_path"'
    )

    with pytest.raises(TestCaseParseError, match="字段校验失败"):
        parse_test_cases(bad)


def test_missing_test_cases_raises():
    with pytest.raises(TestCaseParseError, match="缺少 test_cases"):
        parse_test_cases('{"cases": []}')


def test_empty_test_cases_raises():
    with pytest.raises(TestCaseParseError, match="为空数组"):
        parse_test_cases('{"test_cases": []}')


def test_non_object_toplevel_raises():
    with pytest.raises(TestCaseParseError, match="顶层必须是对象"):
        parse_test_cases("[]")


def test_prose_around_fence_is_not_silently_extracted():
    text = "说明如下：\n```json\n" + VALID_JSON + "\n```"

    with pytest.raises(TestCaseParseError):
        parse_test_cases(text)


def test_empty_text_raises():
    with pytest.raises(TestCaseParseError):
        parse_test_cases("   ")


# ---------- 内容修复重试 ----------


def test_invalid_json_triggers_one_repair_retry():
    generator, fake = make_generator(["这不是 JSON", VALID_JSON])

    cases = generator.generate(make_operation(), [make_rule()], ["normal"])

    assert len(cases) == 1
    assert len(fake.completions.calls) == 2

    repair_messages = fake.completions.calls[1]["messages"]
    assert repair_messages[-2]["role"] == "assistant"
    assert repair_messages[-2]["content"] == "这不是 JSON"
    assert repair_messages[-1]["role"] == "user"
    assert "无法通过校验" in repair_messages[-1]["content"]
    assert "test_cases" in repair_messages[-1]["content"]


def test_repair_still_invalid_raises_clear_error():
    generator, fake = make_generator(["bad", "still bad"])

    with pytest.raises(TestCaseParseError, match="修复重试后仍失败"):
        generator.generate(make_operation(), [make_rule()], ["normal"])

    assert len(fake.completions.calls) == 2


def test_repair_disabled_does_not_call_llm_again():
    generator, fake = make_generator(["bad"], max_repair_retries=0)

    with pytest.raises(TestCaseParseError):
        generator.generate(make_operation(), [make_rule()], ["normal"])

    assert len(fake.completions.calls) == 1


def test_empty_response_triggers_repair_once():
    generator, fake = make_generator([None, VALID_JSON])

    cases = generator.generate(make_operation(), [make_rule()], ["normal"])

    assert len(cases) == 1
    assert len(fake.completions.calls) == 2
    repair_messages = fake.completions.calls[1]["messages"]
    assert repair_messages[-1]["role"] == "user"
    assert "模型返回空响应" in repair_messages[-1]["content"]


def test_network_error_is_not_treated_as_content_repair():
    timeout = openai.APITimeoutError(
        request=httpx.Request("POST", "https://api.deepseek.com/chat/completions")
    )
    generator, fake = make_generator([timeout, VALID_JSON])

    with pytest.raises(TestCaseGenerationError):
        generator.generate(make_operation(), [make_rule()], ["normal"])

    assert len(fake.completions.calls) == 1


# ---------- 构造参数 ----------


def test_invalid_max_repair_retries_raises():
    fake = FakeOpenAI([])
    llm_client = LLMClient(client=fake, model="test-model", max_retries=0)

    with pytest.raises(ValueError):
        TestCaseGenerator(llm_client=llm_client, max_repair_retries=2)


def test_max_tokens_must_be_positive():
    fake = FakeOpenAI([])
    llm_client = LLMClient(client=fake, model="test-model", max_retries=0)

    with pytest.raises(ValueError):
        TestCaseGenerator(llm_client=llm_client, max_tokens=0)
