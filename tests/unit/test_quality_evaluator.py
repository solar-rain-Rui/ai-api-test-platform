"""T12：Quality Evaluator 测试。

使用项目现有 EvaluationReport / EvaluationCheck 等模型，验证确定性评估逻辑。
"""

import pytest

from ai_api_test_platform.evaluation import QualityEvaluationError, QualityEvaluator
from ai_api_test_platform.schemas import (
    ApiOperation,
    ApiParameter,
    BusinessRule,
    CheckResult,
    EvaluationCheck,
    EvaluationReport,
    OverallStatus,
    RetrievedRule,
    ScenarioType,
    TestCase,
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
                    "required": ["username"],
                    "properties": {
                        "username": {"type": "string", "minLength": 3, "maxLength": 20},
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


def make_simple_operation() -> ApiOperation:
    return ApiOperation(
        operation_id="ping",
        path="/ping",
        method="GET",
        responses={"200": {"description": "OK", "content": {}}},
        source_ref="paths./ping.get",
    )


def make_nested_operation() -> ApiOperation:
    return ApiOperation(
        operation_id="createUserWithAddress",
        path="/api/users",
        method="POST",
        request_body={
            "required": True,
            "content": {
                "application/json": {
                    "type": "object",
                    "required": ["username"],
                    "properties": {
                        "username": {"type": "string"},
                        "address": {
                            "type": "object",
                            "required": ["city"],
                            "properties": {
                                "city": {"type": "string"},
                                "zip": {"type": "string"},
                            },
                        },
                    },
                }
            },
        },
        responses={"201": {"description": "created", "content": {}}},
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


def make_case(
    case_id: str = "case_1",
    scenario_type: str = "normal",
    request_data=None,
    source_refs=None,
    evidence_status: str = "supported",
    endpoint: str = "/api/users",
    method: str = "POST",
) -> TestCase:
    return TestCase(
        case_id=case_id,
        title=f"用例-{case_id}",
        endpoint=endpoint,
        method=method,
        scenario_type=scenario_type,
        preconditions=[],
        request_data=(
            request_data if request_data is not None else {"username": "tom", "age": 20}
        ),
        expected_result="返回结果",
        source_refs=(
            source_refs if source_refs is not None else ["paths./api/users.post"]
        ),
        evidence_status=evidence_status,
        rationale="测试原因",
    )


def evaluate(operation=None, cases=None, rules=None, expected=None):
    return QualityEvaluator().evaluate(
        operation or make_operation(),
        cases,
        rules if rules is not None else [make_rule()],
        expected if expected is not None else ["normal"],
    )


def find_check(report, case_id, check_name):
    for check in report.checks:
        if check.case_id == case_id and check.check_name == check_name:
            return check
    raise AssertionError(f"未找到检查: case_id={case_id!r}, check_name={check_name!r}")


# ---------- 接口匹配 ----------


def test_interface_match_passes_and_mismatch_fails():
    good = make_case("good")
    bad = make_case("bad", endpoint="/api/other")

    report = evaluate(cases=[good, bad])

    assert find_check(report, "good", "接口匹配").result is CheckResult.PASS
    assert find_check(report, "bad", "接口匹配").result is CheckResult.FAIL
    assert report.overall_status is OverallStatus.FAIL


# ---------- 正常场景 ----------


def test_normal_case_all_checks_pass():
    report = evaluate(cases=[make_case()])

    for check_name in [
        "接口匹配",
        "请求数据字段",
        "必填字段",
        "字段类型",
        "字段约束",
        "规则引用",
        "证据状态",
    ]:
        assert find_check(report, "case_1", check_name).result is CheckResult.PASS

    assert find_check(report, None, "场景覆盖").result is CheckResult.PASS
    assert report.overall_status is OverallStatus.PASS
    assert report.case_count == 1


def test_normal_case_missing_required_field_fails():
    case = make_case("c1", request_data={"age": 20})

    report = evaluate(cases=[case])

    check = find_check(report, "c1", "必填字段")
    assert check.result is CheckResult.FAIL
    assert "username" in check.message
    assert report.overall_status is OverallStatus.FAIL


def test_normal_case_wrong_type_fails():
    case = make_case("c1", request_data={"username": 123})

    report = evaluate(cases=[case])

    assert find_check(report, "c1", "字段类型").result is CheckResult.FAIL


def test_normal_case_unknown_field_fails():
    case = make_case("c1", request_data={"username": "tom", "foo": "bar"})

    report = evaluate(cases=[case])

    check = find_check(report, "c1", "请求数据字段")
    assert check.result is CheckResult.FAIL
    assert "foo" in check.message


def test_normal_case_constraint_violation_fails():
    case = make_case("c1", request_data={"username": "tom", "age": 121})

    report = evaluate(cases=[case])

    assert find_check(report, "c1", "字段约束").result is CheckResult.FAIL


def test_normal_case_enum_violation_fails():
    case = make_case("c1", request_data={"username": "tom", "status": "unknown"})

    report = evaluate(cases=[case])

    assert find_check(report, "c1", "字段约束").result is CheckResult.FAIL


# ---------- 负向场景不应被误判 ----------


def test_missing_scenario_is_not_falsely_failed():
    case = make_case("c1", scenario_type="missing", request_data={"age": 20})

    report = evaluate(cases=[case], expected=["missing"])

    assert find_check(report, "c1", "必填字段").result is CheckResult.PASS
    assert report.overall_status is OverallStatus.PASS


def test_missing_scenario_without_missing_field_warns():
    case = make_case(
        "c1",
        scenario_type="missing",
        request_data={"username": "tom", "age": 20},
    )

    report = evaluate(cases=[case], expected=["missing"])

    assert find_check(report, "c1", "必填字段").result is CheckResult.WARNING
    assert report.overall_status is OverallStatus.WARNING


def test_invalid_type_scenario_is_not_falsely_failed():
    case = make_case(
        "c1",
        scenario_type="invalid_type",
        request_data={"username": 123},
    )

    report = evaluate(cases=[case], expected=["invalid_type"])

    assert find_check(report, "c1", "字段类型").result is CheckResult.PASS
    assert report.overall_status is OverallStatus.PASS


def test_invalid_type_scenario_without_type_error_warns():
    case = make_case(
        "c1",
        scenario_type="invalid_type",
        request_data={"username": "tom"},
    )

    report = evaluate(cases=[case], expected=["invalid_type"])

    assert find_check(report, "c1", "字段类型").result is CheckResult.WARNING
    assert report.overall_status is OverallStatus.WARNING


def test_boundary_constraint_violation_is_allowed():
    case = make_case(
        "c1",
        scenario_type="boundary",
        request_data={"username": "tom", "age": 121},
    )

    report = evaluate(cases=[case], expected=["boundary"])

    assert find_check(report, "c1", "字段约束").result is CheckResult.PASS
    assert report.overall_status is OverallStatus.PASS


# ---------- 场景覆盖 ----------


def test_scenario_coverage_reports_missing_scenarios():
    case = make_case("c1", scenario_type="normal")

    report = evaluate(
        cases=[case],
        expected=["normal", "missing", "boundary", "business_rule"],
    )

    coverage = report.scenario_coverage
    assert coverage.covered == [ScenarioType.NORMAL]
    assert set(coverage.missing) == {
        ScenarioType.MISSING,
        ScenarioType.BOUNDARY,
        ScenarioType.BUSINESS_RULE,
    }
    assert coverage.not_applicable == []
    assert find_check(report, None, "场景覆盖").result is CheckResult.WARNING


def test_scenario_coverage_marks_not_applicable():
    operation = make_simple_operation()
    case = make_case(
        "c1",
        endpoint="/ping",
        method="GET",
        request_data={},
        source_refs=["paths./ping.get"],
    )

    report = evaluate(
        operation=operation,
        cases=[case],
        rules=[],
        expected=["normal", "boundary", "business_rule"],
    )

    coverage = report.scenario_coverage
    assert coverage.covered == [ScenarioType.NORMAL]
    assert coverage.missing == []
    assert set(coverage.not_applicable) == {
        ScenarioType.BOUNDARY,
        ScenarioType.BUSINESS_RULE,
    }
    assert find_check(report, None, "场景覆盖").result is CheckResult.PASS


# ---------- 规则引用与证据状态 ----------


def test_rule_refs_valid_and_invalid():
    valid_case = make_case(
        "valid", source_refs=["paths./api/users.post", "rule_abc123"]
    )
    invalid_case = make_case("invalid", source_refs=["rule_fake"])

    report = evaluate(cases=[valid_case, invalid_case])

    assert find_check(report, "valid", "规则引用").result is CheckResult.PASS
    bad = find_check(report, "invalid", "规则引用")
    assert bad.result is CheckResult.FAIL
    assert "rule_fake" in bad.message


def test_supported_without_valid_source_warns():
    case = make_case("c1", source_refs=[], evidence_status="supported")

    report = evaluate(cases=[case])

    assert find_check(report, "c1", "规则引用").result is CheckResult.PASS
    assert find_check(report, "c1", "证据状态").result is CheckResult.WARNING
    assert report.overall_status is OverallStatus.WARNING


def test_evidence_summary_and_warnings():
    cases = [
        make_case("supported", evidence_status="supported"),
        make_case("confirm", evidence_status="needs_confirmation"),
        make_case("assume", evidence_status="assumption"),
    ]

    report = evaluate(cases=cases)

    assert report.evidence_summary.supported == 1
    assert report.evidence_summary.needs_confirmation == 1
    assert report.evidence_summary.assumption == 1
    assert find_check(report, "supported", "证据状态").result is CheckResult.PASS
    assert find_check(report, "confirm", "证据状态").result is CheckResult.WARNING
    assert find_check(report, "assume", "证据状态").result is CheckResult.WARNING
    assert report.overall_status is OverallStatus.WARNING
    assert any("confirm" in warning for warning in report.warnings)
    assert any("assume" in warning for warning in report.warnings)


# ---------- 嵌套结构 ----------


def test_nested_object_missing_required_field():
    operation = make_nested_operation()
    case = make_case(
        "c1",
        request_data={"username": "tom", "address": {"zip": "12345"}},
        source_refs=["paths./api/users.post"],
    )

    report = evaluate(operation=operation, cases=[case], expected=["normal"])

    check = find_check(report, "c1", "必填字段")
    assert check.result is CheckResult.FAIL
    assert "address.city" in check.message


def test_nested_object_unknown_field():
    operation = make_nested_operation()
    case = make_case(
        "c1",
        request_data={
            "username": "tom",
            "address": {"city": "x", "extra": 1},
        },
        source_refs=["paths./api/users.post"],
    )

    report = evaluate(operation=operation, cases=[case], expected=["normal"])

    check = find_check(report, "c1", "请求数据字段")
    assert check.result is CheckResult.FAIL
    assert "address.extra" in check.message


# ---------- 输入校验与 Schema ----------


def test_empty_test_cases_raises():
    with pytest.raises(QualityEvaluationError):
        QualityEvaluator().evaluate(
            make_operation(), [], [make_rule()], ["normal"]
        )


def test_invalid_expected_scenario_raises():
    with pytest.raises(QualityEvaluationError):
        QualityEvaluator().evaluate(
            make_operation(), [make_case()], [make_rule()], ["happy_path"]
        )


def test_report_uses_existing_schema():
    report = evaluate(cases=[make_case()])

    assert isinstance(report, EvaluationReport)
    assert all(isinstance(check, EvaluationCheck) for check in report.checks)
    data = report.model_dump(mode="json")
    assert data["case_count"] == 1
    assert data["overall_status"] == "pass"
    assert "scenario_coverage" in data
    assert "evidence_summary" in data
