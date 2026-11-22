"""T02：Pydantic 数据模型的校验、默认值与稳定性测试。

只测试模型本身的契约，不涉及 OpenAPI 解析、RAG、LLM 等后续模块。
"""

import pytest
from pydantic import ValidationError

from ai_api_test_platform.schemas import (
    ApiOperation,
    ApiParameter,
    BusinessRule,
    CheckResult,
    EvaluationCheck,
    EvaluationReport,
    EvidenceStatus,
    EvidenceSummary,
    HttpMethod,
    OverallStatus,
    ParameterLocation,
    RetrievedRule,
    ScenarioCoverage,
    ScenarioType,
    TestCase,
    make_rule_id,
)


def build_api_operation(**overrides) -> ApiOperation:
    """构造一个合法 ApiOperation，便于各测试按需覆盖字段。"""
    data = {
        "operation_id": "createUser",
        "path": "/api/users",
        "method": "POST",
        "summary": "创建用户",
        "source_ref": "paths./api/users.post",
    }
    data.update(overrides)
    return ApiOperation(**data)


def build_rule(**overrides) -> BusinessRule:
    """构造一个合法 BusinessRule，rule_id 用真实生成规则算出来。"""
    content = overrides.pop("content", "用户名必须唯一")
    section = overrides.pop("section", "注册")
    chunk_index = overrides.pop("chunk_index", 0)
    data = {
        "rule_id": make_rule_id("user_business_rules.md", section, chunk_index, content),
        "content": content,
        "source_file": "user_business_rules.md",
        "section": section,
        "chunk_index": chunk_index,
        "document_hash": "abc123",
    }
    data.update(overrides)
    return BusinessRule(**data)


def build_testcase(**overrides) -> TestCase:
    """构造一个合法 TestCase，便于各测试按需覆盖字段。"""
    data = {
        "case_id": "case_1",
        "title": "创建用户-正常",
        "endpoint": "/api/users",
        "method": "POST",
        "scenario_type": "normal",
        "expected_result": "返回 201",
        "rationale": "覆盖正常创建流程",
    }
    data.update(overrides)
    return TestCase(**data)


# ---------- ApiOperation / ApiParameter ----------


def test_api_operation_valid_with_nested_parameter():
    op = build_api_operation(
        parameters=[
            {
                "name": "userId",
                "location": "path",
                "required": True,
                "data_type": "integer",
                "constraints": {"minimum": 1},
            }
        ]
    )

    assert op.method is HttpMethod.POST
    assert op.parameters[0].name == "userId"
    assert op.parameters[0].location is ParameterLocation.PATH
    assert op.parameters[0].constraints == {"minimum": 1}


def test_api_operation_defaults():
    op = build_api_operation()

    assert op.parameters == []
    assert op.responses == {}
    assert op.description is None
    assert op.request_body is None


def test_api_operation_requires_path():
    with pytest.raises(ValidationError):
        ApiOperation(
            operation_id="x",
            method="GET",
            source_ref="paths./.get",
        )


def test_api_operation_rejects_path_without_leading_slash():
    with pytest.raises(ValidationError):
        build_api_operation(path="api/users")


def test_api_operation_rejects_invalid_method():
    with pytest.raises(ValidationError):
        build_api_operation(method="FETCH")


def test_http_method_is_case_sensitive():
    # 解析器需要先把小写方法名转成大写；这里确认模型层会拒绝小写
    with pytest.raises(ValidationError):
        build_api_operation(method="post")


def test_api_parameter_rejects_invalid_location():
    with pytest.raises(ValidationError):
        ApiParameter(name="id", location="form")


def test_api_parameter_accepts_enum_values():
    param = ApiParameter(name="status", location="query", enum=["active", "disabled"])

    assert param.enum == ["active", "disabled"]


# ---------- BusinessRule / rule_id ----------


def test_business_rule_valid_and_optional_fields_default_to_none():
    rule = BusinessRule(
        rule_id="rule_x",
        content="用户名必须唯一",
        source_file="rules.md",
        chunk_index=0,
        document_hash="hash",
    )

    assert rule.section is None
    assert rule.source_locator is None


def test_business_rule_requires_content():
    with pytest.raises(ValidationError):
        BusinessRule(
            rule_id="rule_x",
            source_file="rules.md",
            chunk_index=0,
            document_hash="hash",
        )


def test_rule_id_is_deterministic():
    first = make_rule_id("rules.md", "注册", 0, "用户名必须唯一")
    second = make_rule_id("rules.md", "注册", 0, "用户名必须唯一")

    assert first == second
    assert first.startswith("rule_")
    assert len(first) == len("rule_") + 16


def test_rule_id_changes_when_content_changes():
    first = make_rule_id("rules.md", "注册", 0, "用户名必须唯一")
    second = make_rule_id("rules.md", "注册", 0, "用户名不能重复")

    assert first != second


def test_rule_id_changes_when_section_changes():
    first = make_rule_id("rules.md", "注册", 0, "x")
    second = make_rule_id("rules.md", "登录", 0, "x")

    assert first != second


# ---------- RetrievedRule ----------


def test_retrieved_rule_valid():
    rule = build_rule()
    result = RetrievedRule(rule=rule, rank=1, distance=0.23)

    assert result.rule.rule_id == rule.rule_id
    assert result.rank == 1
    assert result.distance == 0.23


def test_retrieved_rule_rejects_rank_zero():
    with pytest.raises(ValidationError):
        RetrievedRule(rule=build_rule(), rank=0, distance=0.1)


def test_retrieved_rule_requires_distance():
    with pytest.raises(ValidationError):
        RetrievedRule(rule=build_rule(), rank=1)


# ---------- TestCase ----------


def test_testcase_valid_with_defaults():
    case = build_testcase()

    assert case.endpoint == "/api/users"
    assert case.method is HttpMethod.POST
    assert case.scenario_type is ScenarioType.NORMAL
    assert case.preconditions == []
    assert case.request_data == {}
    assert case.source_refs == []
    assert case.evidence_status is EvidenceStatus.NEEDS_CONFIRMATION


def test_testcase_accepts_explicit_evidence_status():
    case = build_testcase(evidence_status="supported")

    assert case.evidence_status is EvidenceStatus.SUPPORTED


def test_testcase_rejects_invalid_scenario_type():
    with pytest.raises(ValidationError):
        build_testcase(scenario_type="happy_path")


def test_testcase_rejects_invalid_evidence_status():
    with pytest.raises(ValidationError):
        build_testcase(evidence_status="maybe")


def test_testcase_rejects_endpoint_without_leading_slash():
    with pytest.raises(ValidationError):
        build_testcase(endpoint="api/users")


# ---------- EvaluationReport ----------


def test_evaluation_report_valid():
    report = EvaluationReport(
        case_count=2,
        checks=[
            EvaluationCheck(
                check_name="接口匹配",
                result=CheckResult.PASS,
                message="endpoint 存在",
                case_id="case_1",
                related_refs=["paths./api/users.post"],
            )
        ],
        scenario_coverage=ScenarioCoverage(covered=["normal"], missing=["boundary"]),
        evidence_summary=EvidenceSummary(supported=1, needs_confirmation=1),
        overall_status=OverallStatus.WARNING,
    )

    assert report.case_count == 2
    assert report.checks[0].result is CheckResult.PASS
    assert report.scenario_coverage.covered == [ScenarioType.NORMAL]
    assert report.evidence_summary.supported == 1


def test_evaluation_report_defaults():
    report = EvaluationReport(case_count=0, overall_status="pass")

    assert report.checks == []
    assert report.warnings == []
    assert report.scenario_coverage.covered == []
    assert report.evidence_summary.assumption == 0
    assert report.overall_status is OverallStatus.PASS


def test_evaluation_report_rejects_invalid_check_result():
    with pytest.raises(ValidationError):
        EvaluationCheck(check_name="x", result="maybe")


def test_evaluation_report_rejects_negative_case_count():
    with pytest.raises(ValidationError):
        EvaluationReport(case_count=-1, overall_status="pass")


def test_evidence_summary_rejects_negative_count():
    with pytest.raises(ValidationError):
        EvidenceSummary(supported=-1)


def test_enums_are_string_compatible():
    assert isinstance(ScenarioType.NORMAL, str)
    assert ScenarioType.NORMAL.value == "normal"
    assert EvidenceStatus.SUPPORTED.value == "supported"
    assert CheckResult.NOT_APPLICABLE.value == "not_applicable"


def test_model_dump_json_uses_string_values():
    # 后续导出 JSON（T14）依赖这一点：枚举要序列化成普通字符串，而不是对象
    dumped = build_testcase().model_dump(mode="json")

    assert dumped["method"] == "POST"
    assert dumped["scenario_type"] == "normal"
    assert dumped["evidence_status"] == "needs_confirmation"
