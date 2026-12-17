"""T10：Prompt Builder 测试。

只验证 Prompt 构造，不调用 LLM、不访问网络。
"""

import pytest

from ai_api_test_platform.generation import PromptBuilder
from ai_api_test_platform.schemas import (
    ApiOperation,
    ApiParameter,
    BusinessRule,
    RetrievedRule,
)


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
            ),
            ApiParameter(
                name="pageSize",
                location="query",
                required=False,
                data_type="integer",
                constraints={"minimum": 1, "maximum": 100},
            ),
        ],
        request_body={
            "required": True,
            "content": {
                "application/json": {
                    "type": "object",
                    "properties": {
                        "username": {
                            "type": "string",
                            "minLength": 3,
                            "maxLength": 20,
                        },
                        "age": {"type": "integer", "minimum": 0, "maximum": 120},
                    },
                }
            },
        },
        responses={
            "201": {"description": "创建成功", "content": {}},
            "400": {"description": "请求参数错误", "content": {}},
        },
        source_ref="paths./api/users.post",
    )


def make_rule(
    rule_id: str = "rule_abc123",
    content: str = "用户名必须唯一",
    rank: int = 1,
    distance: float = 0.25,
) -> RetrievedRule:
    rule = BusinessRule(
        rule_id=rule_id,
        content=content,
        source_file="user_business_rules.md",
        section="用户注册",
        chunk_index=0,
        source_locator="line 6",
        document_hash="hash",
    )
    return RetrievedRule(rule=rule, rank=rank, distance=distance)


def build(operation=None, rules=None, scenarios=None, requirements=None):
    return PromptBuilder().build_messages(
        operation or make_operation(),
        rules if rules is not None else [make_rule()],
        scenarios if scenarios is not None else ["normal"],
        requirements,
    )


# ---------- 消息结构 ----------


def test_build_messages_returns_system_and_user():
    messages = build()

    assert len(messages) == 2
    assert [message["role"] for message in messages] == ["system", "user"]
    assert all(
        isinstance(message["content"], str) and message["content"].strip()
        for message in messages
    )


def test_system_prompt_contains_json_contract_and_constraints():
    system = build()[0]["content"]

    assert '"test_cases"' in system
    for field in [
        "case_id",
        "title",
        "endpoint",
        "method",
        "scenario_type",
        "preconditions",
        "request_data",
        "expected_result",
        "source_refs",
        "evidence_status",
        "rationale",
    ]:
        assert field in system

    for scenario in [
        "normal",
        "missing",
        "invalid_type",
        "boundary",
        "business_rule",
    ]:
        assert scenario in system

    for status in ["supported", "needs_confirmation", "assumption"]:
        assert status in system

    assert "不得编造" in system
    assert "JSON" in system
    assert "只输出" in system


# ---------- 接口信息 ----------


def test_user_prompt_contains_operation_details():
    user = build()[1]["content"]

    assert "createUser" in user
    assert "/api/users" in user
    assert "POST" in user
    assert "创建用户" in user
    assert "创建一个新用户" in user
    assert "status" in user
    assert "active" in user
    assert "pageSize" in user
    assert "minimum" in user
    assert "username" in user
    assert "201" in user
    assert "paths./api/users.post" in user


# ---------- 业务规则 ----------


def test_user_prompt_contains_rule_details():
    rule = make_rule(
        rule_id="rule_abc123",
        content="用户名必须唯一",
        rank=2,
        distance=0.42,
    )

    user = build(rules=[rule])[1]["content"]

    assert "rule_abc123" in user
    assert "用户名必须唯一" in user
    assert "user_business_rules.md" in user
    assert "用户注册" in user
    assert "line 6" in user
    assert '"rank": 2' in user
    assert '"distance": 0.42' in user


def test_empty_retrieved_rules_is_explicitly_handled():
    user = build(rules=[])[1]["content"]

    assert "本次未检索到业务规则" in user
    assert "不得编造业务规则" in user
    assert "paths./api/users.post" in user


def test_allowed_source_refs_only_include_operation_and_rules():
    user = build(rules=[make_rule(rule_id="rule_abc123")])[1]["content"]

    assert '["paths./api/users.post", "rule_abc123"]' in user


# ---------- 场景类型 ----------


def test_requested_scenario_types_are_in_prompt():
    user = build(scenarios=["normal", "boundary"])[1]["content"]

    assert "【期望场景类型】" in user
    assert "normal" in user
    assert "boundary" in user
    assert "invalid_type" not in user


def test_none_or_empty_scenarios_default_to_all_five():
    for scenarios in (None, []):
        user = PromptBuilder().build_messages(
            make_operation(),
            [make_rule()],
            scenarios,
        )[1]["content"]
        for scenario in [
            "normal",
            "missing",
            "invalid_type",
            "boundary",
            "business_rule",
        ]:
            assert scenario in user


def test_invalid_scenario_type_raises():
    with pytest.raises(ValueError):
        build(scenarios=["happy_path"])


# ---------- 自然语言需求 ----------


def test_user_requirements_are_included():
    user = build(requirements="重点覆盖用户名重复注册")[1]["content"]

    assert "【用户补充测试需求】" in user
    assert "重点覆盖用户名重复注册" in user


def test_empty_user_requirements_are_omitted():
    for requirements in (None, "", "   "):
        user = build(requirements=requirements)[1]["content"]
        assert "【用户补充测试需求】" not in user


def test_non_string_user_requirements_raise():
    with pytest.raises(ValueError):
        build(requirements=123)


# ---------- 输入边界 ----------


def test_invalid_operation_raises():
    with pytest.raises(ValueError):
        PromptBuilder().build_messages({"path": "/x"}, [], ["normal"])


def test_non_list_rules_raise():
    with pytest.raises(ValueError):
        PromptBuilder().build_messages(make_operation(), "not-a-list", ["normal"])
