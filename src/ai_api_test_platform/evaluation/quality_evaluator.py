"""测试用例质量评估（T12）。

使用确定性规则检查用例，不调用 LLM：
1. 接口匹配（endpoint / method）；
2. 请求数据字段、必填、类型、枚举与约束；
3. 场景覆盖；
4. source_refs 是否来自允许来源；
5. evidence_status 是否体现依据状态。

所有结果都使用现有 EvaluationReport / EvaluationCheck / ScenarioCoverage /
EvidenceSummary 模型，不另起数据结构。

注意：missing / invalid_type / boundary 等负向场景可能有意缺少参数、类型错误
或越界，评估会结合 scenario_type 区分，避免把合理负向用例误判为失败。
"""

from __future__ import annotations

import re
from typing import Any

from ..schemas import (
    ApiOperation,
    CheckResult,
    EvaluationCheck,
    EvaluationReport,
    EvidenceStatus,
    EvidenceSummary,
    OverallStatus,
    RetrievedRule,
    ScenarioCoverage,
    ScenarioType,
    TestCase,
)

__all__ = ["QualityEvaluator", "QualityEvaluationError"]

_BOUNDARY_KEYS = {
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
}


class QualityEvaluationError(Exception):
    """评估输入非法或无法生成报告时抛出。"""


def _normalize_scenarios(
    scenario_types: list[ScenarioType] | None,
) -> list[ScenarioType]:
    if scenario_types is None:
        return list(ScenarioType)
    if not isinstance(scenario_types, list):
        raise QualityEvaluationError("expected_scenarios 必须是 ScenarioType 列表")
    if not scenario_types:
        return list(ScenarioType)

    normalized: list[ScenarioType] = []
    for item in scenario_types:
        try:
            normalized.append(
                item if isinstance(item, ScenarioType) else ScenarioType(item)
            )
        except ValueError as exc:
            raise QualityEvaluationError(f"不支持的场景类型: {item!r}") from exc
    return list(dict.fromkeys(normalized))


def _body_schema(operation: ApiOperation) -> dict[str, Any]:
    """取请求体第一个 content 类型的顶层 schema 摘要。"""
    body = operation.request_body or {}
    content = body.get("content") or {}
    if not isinstance(content, dict) or not content:
        return {}
    first_media = next(iter(content.values()))
    return first_media if isinstance(first_media, dict) else {}


def _declared_fields(operation: ApiOperation) -> dict[str, dict[str, Any]]:
    """收集接口声明的字段：参数 + 请求体顶层属性。

    返回：name -> {"schema": ..., "required": bool, "source": ...}
    """
    fields: dict[str, dict[str, Any]] = {}

    for param in operation.parameters:
        schema: dict[str, Any] = {"type": param.data_type}
        if param.enum is not None:
            schema["enum"] = param.enum
        schema.update(param.constraints)
        fields[param.name] = {
            "schema": schema,
            "required": param.required,
            "source": "parameter",
        }

    body_schema = _body_schema(operation)
    properties = body_schema.get("properties")
    required = body_schema.get("required")
    if isinstance(properties, dict):
        required_names = required if isinstance(required, list) else []
        for name, property_schema in properties.items():
            fields[str(name)] = {
                "schema": property_schema if isinstance(property_schema, dict) else {},
                "required": name in required_names,
                "source": "body",
            }
    return fields


def _schema_type(schema: dict[str, Any]) -> str | None:
    type_name = schema.get("type")
    if isinstance(type_name, str) and type_name:
        return type_name
    if "properties" in schema:
        return "object"
    if "items" in schema:
        return "array"
    return None


def _matches_type(value: Any, type_name: str | None) -> bool:
    if not type_name:
        return True
    if type_name == "string":
        return isinstance(value, str)
    if type_name == "integer":
        return (isinstance(value, int) and not isinstance(value, bool)) or (
            isinstance(value, float) and value.is_integer()
        )
    if type_name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if type_name == "boolean":
        return isinstance(value, bool)
    if type_name == "array":
        return isinstance(value, list)
    if type_name == "object":
        return isinstance(value, dict)
    if type_name == "null":
        return value is None
    return True


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_constraints(
    value: Any,
    schema: dict[str, Any],
    path: str,
    issues: list[str],
) -> None:
    if _is_number(value):
        minimum = schema.get("minimum")
        exclusive_min = schema.get("exclusiveMinimum")
        if _is_number(minimum):
            if exclusive_min is True:
                if value <= minimum:
                    issues.append(f"{path}: 必须大于 {minimum}")
            elif value < minimum:
                issues.append(f"{path}: 不能小于 {minimum}")
        if _is_number(exclusive_min):
            if value <= exclusive_min:
                issues.append(f"{path}: 必须大于 {exclusive_min}")

        maximum = schema.get("maximum")
        exclusive_max = schema.get("exclusiveMaximum")
        if _is_number(maximum):
            if exclusive_max is True:
                if value >= maximum:
                    issues.append(f"{path}: 必须小于 {maximum}")
            elif value > maximum:
                issues.append(f"{path}: 不能大于 {maximum}")
        if _is_number(exclusive_max):
            if value >= exclusive_max:
                issues.append(f"{path}: 必须小于 {exclusive_max}")

        multiple_of = schema.get("multipleOf")
        if _is_number(multiple_of) and multiple_of != 0:
            quotient = value / multiple_of
            if abs(quotient - round(quotient)) > 1e-9:
                issues.append(f"{path}: 必须是 {multiple_of} 的倍数")

    if isinstance(value, str):
        min_length = schema.get("minLength")
        max_length = schema.get("maxLength")
        if isinstance(min_length, int) and not isinstance(min_length, bool):
            if len(value) < min_length:
                issues.append(f"{path}: 长度不能小于 {min_length}")
        if isinstance(max_length, int) and not isinstance(max_length, bool):
            if len(value) > max_length:
                issues.append(f"{path}: 长度不能大于 {max_length}")
        pattern = schema.get("pattern")
        if isinstance(pattern, str) and pattern:
            try:
                if re.search(pattern, value) is None:
                    issues.append(f"{path}: 不匹配正则 {pattern!r}")
            except re.error:
                pass

    if isinstance(value, list):
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        if isinstance(min_items, int) and not isinstance(min_items, bool):
            if len(value) < min_items:
                issues.append(f"{path}: 元素数量不能小于 {min_items}")
        if isinstance(max_items, int) and not isinstance(max_items, bool):
            if len(value) > max_items:
                issues.append(f"{path}: 元素数量不能大于 {max_items}")
        if schema.get("uniqueItems") is True:
            try:
                if len(set(value)) != len(value):
                    issues.append(f"{path}: 元素必须唯一")
            except TypeError:
                # 元素不可哈希（如对象/数组）时无法可靠判重，跳过
                pass


def _validate_value(
    value: Any,
    schema: dict[str, Any],
    path: str,
    issues: dict[str, list[str]],
) -> None:
    """递归检查字段类型、枚举、约束以及嵌套对象/数组结构。"""
    type_name = _schema_type(schema)
    if not _matches_type(value, type_name):
        issues["type_mismatches"].append(
            f"{path}: 类型不匹配，期望 {type_name}，实际 {type(value).__name__}"
        )
        return

    enum = schema.get("enum")
    if isinstance(enum, list) and value not in enum:
        issues["enum_violations"].append(f"{path}: 取值 {value!r} 不在枚举 {enum!r} 中")

    _check_constraints(value, schema, path, issues["constraint_violations"])

    if type_name == "object" and isinstance(value, dict):
        properties = schema.get("properties")
        if isinstance(properties, dict):
            required = schema.get("required")
            required_names = required if isinstance(required, list) else []
            for name in required_names:
                if name not in value:
                    issues["missing_required"].append(f"{path}.{name}")
            for name, nested_value in value.items():
                if name not in properties:
                    issues["unknown_fields"].append(f"{path}.{name}")
                    continue
                nested_schema = properties.get(name)
                _validate_value(
                    nested_value,
                    nested_schema if isinstance(nested_schema, dict) else {},
                    f"{path}.{name}",
                    issues,
                )
    elif type_name == "array" and isinstance(value, list):
        items_schema = schema.get("items")
        if isinstance(items_schema, dict):
            for index, item in enumerate(value):
                _validate_value(item, items_schema, f"{path}[{index}]", issues)


def _collect_request_issues(
    operation: ApiOperation,
    case: TestCase,
) -> dict[str, list[str]]:
    issues: dict[str, list[str]] = {
        "unknown_fields": [],
        "missing_required": [],
        "type_mismatches": [],
        "enum_violations": [],
        "constraint_violations": [],
    }
    declared = _declared_fields(operation)
    request_data = case.request_data if isinstance(case.request_data, dict) else {}

    for name, info in declared.items():
        if info["required"] and name not in request_data:
            issues["missing_required"].append(name)

    for name, value in request_data.items():
        info = declared.get(name)
        if info is None:
            issues["unknown_fields"].append(str(name))
            continue
        _validate_value(value, info["schema"], str(name), issues)

    return issues


def _is_applicable(
    scenario: ScenarioType,
    operation: ApiOperation,
    retrieved_rules: list[RetrievedRule],
) -> bool:
    """根据接口信息和检索规则保守判断某场景是否适用。"""
    if scenario == ScenarioType.NORMAL:
        return True
    if scenario == ScenarioType.MISSING:
        body_required = bool((operation.request_body or {}).get("required", False))
        body_schema = _body_schema(operation)
        required = body_schema.get("required")
        has_body_required = isinstance(required, list) and bool(required)
        return (
            body_required
            or has_body_required
            or any(param.required for param in operation.parameters)
        )
    if scenario == ScenarioType.INVALID_TYPE:
        fields = _declared_fields(operation)
        return any(_schema_type(info["schema"]) is not None for info in fields.values())
    if scenario == ScenarioType.BOUNDARY:
        fields = _declared_fields(operation)
        return any(
            any(key in info["schema"] for key in _BOUNDARY_KEYS)
            for info in fields.values()
        )
    if scenario == ScenarioType.BUSINESS_RULE:
        return bool(retrieved_rules)
    return True


class QualityEvaluator:
    """确定性的测试用例质量评估器。"""

    def evaluate(
        self,
        operation: ApiOperation,
        test_cases: list[TestCase],
        retrieved_rules: list[RetrievedRule],
        expected_scenarios: list[ScenarioType] | None = None,
    ) -> EvaluationReport:
        """评估一批测试用例，返回现有 EvaluationReport 结构。"""
        if not isinstance(operation, ApiOperation):
            raise QualityEvaluationError("operation 必须是 ApiOperation")
        if not isinstance(test_cases, list):
            raise QualityEvaluationError("test_cases 必须是 TestCase 列表")
        if not isinstance(retrieved_rules, list):
            raise QualityEvaluationError("retrieved_rules 必须是 RetrievedRule 列表")
        if not test_cases:
            raise QualityEvaluationError("test_cases 不能为空")
        for case in test_cases:
            if not isinstance(case, TestCase):
                raise QualityEvaluationError("test_cases 必须是 TestCase 列表")
        for rule in retrieved_rules:
            if not isinstance(rule, RetrievedRule):
                raise QualityEvaluationError("retrieved_rules 必须是 RetrievedRule 列表")

        expected = _normalize_scenarios(expected_scenarios)
        allowed_refs = {operation.source_ref} | {
            rule.rule.rule_id for rule in retrieved_rules
        }

        checks: list[EvaluationCheck] = []
        for case in test_cases:
            issues = _collect_request_issues(operation, case)

            result, message = self._check_interface(case, operation)
            checks.append(
                self._make_check(
                    "接口匹配", result, message, case.case_id, [operation.source_ref]
                )
            )

            result, message = self._check_request_fields(issues)
            checks.append(
                self._make_check(
                    "请求数据字段", result, message, case.case_id, [operation.source_ref]
                )
            )

            result, message = self._check_required(case, issues)
            checks.append(
                self._make_check(
                    "必填字段", result, message, case.case_id, [operation.source_ref]
                )
            )

            result, message = self._check_types(case, issues)
            checks.append(
                self._make_check(
                    "字段类型", result, message, case.case_id, [operation.source_ref]
                )
            )

            result, message = self._check_constraints(case, issues)
            checks.append(
                self._make_check(
                    "字段约束", result, message, case.case_id, [operation.source_ref]
                )
            )

            result, message = self._check_source_refs(case, allowed_refs)
            checks.append(
                self._make_check(
                    "规则引用", result, message, case.case_id, list(case.source_refs)
                )
            )

            result, message = self._check_evidence(case, allowed_refs)
            checks.append(
                self._make_check(
                    "证据状态", result, message, case.case_id, list(case.source_refs)
                )
            )

        coverage, coverage_check = self._check_scenario_coverage(
            operation, test_cases, retrieved_rules, expected
        )
        checks.append(coverage_check)

        evidence_summary = EvidenceSummary(
            supported=sum(
                1 for case in test_cases if case.evidence_status == EvidenceStatus.SUPPORTED
            ),
            needs_confirmation=sum(
                1
                for case in test_cases
                if case.evidence_status == EvidenceStatus.NEEDS_CONFIRMATION
            ),
            assumption=sum(
                1 for case in test_cases if case.evidence_status == EvidenceStatus.ASSUMPTION
            ),
        )

        warnings = [
            f"{check.case_id or '全局'} / {check.check_name}: {check.message}"
            for check in checks
            if check.result == CheckResult.WARNING
        ]

        if any(check.result == CheckResult.FAIL for check in checks):
            overall = OverallStatus.FAIL
        elif any(check.result == CheckResult.WARNING for check in checks):
            overall = OverallStatus.WARNING
        else:
            overall = OverallStatus.PASS

        return EvaluationReport(
            case_count=len(test_cases),
            checks=checks,
            scenario_coverage=coverage,
            evidence_summary=evidence_summary,
            warnings=warnings,
            overall_status=overall,
        )

    @staticmethod
    def _make_check(
        name: str,
        result: CheckResult,
        message: str,
        case_id: str | None,
        related_refs: list[str],
    ) -> EvaluationCheck:
        return EvaluationCheck(
            check_name=name,
            result=result,
            message=message,
            case_id=case_id,
            related_refs=related_refs,
        )

    @staticmethod
    def _check_interface(
        case: TestCase,
        operation: ApiOperation,
    ) -> tuple[CheckResult, str]:
        if case.endpoint == operation.path and case.method == operation.method:
            return CheckResult.PASS, "endpoint 与 method 均匹配目标接口"
        return CheckResult.FAIL, (
            f"接口不匹配：期望 {operation.method.value} {operation.path}，"
            f"实际 {case.method.value} {case.endpoint}"
        )

    @staticmethod
    def _check_request_fields(
        issues: dict[str, list[str]],
    ) -> tuple[CheckResult, str]:
        unknown = issues["unknown_fields"]
        if unknown:
            return CheckResult.FAIL, "request_data 包含未声明字段: " + ", ".join(unknown)
        return CheckResult.PASS, "request_data 字段均来自接口声明"

    @staticmethod
    def _check_required(
        case: TestCase,
        issues: dict[str, list[str]],
    ) -> tuple[CheckResult, str]:
        missing = issues["missing_required"]
        scenario = case.scenario_type
        if scenario == ScenarioType.NORMAL:
            if missing:
                return CheckResult.FAIL, "normal 场景缺少必填字段: " + ", ".join(missing)
            return CheckResult.PASS, "normal 场景必填字段齐全"
        if scenario == ScenarioType.MISSING:
            if missing:
                return CheckResult.PASS, "missing 场景按预期缺少必填字段: " + ", ".join(missing)
            return CheckResult.WARNING, "missing 场景未缺少任何必填字段"
        if missing:
            return CheckResult.WARNING, (
                f"{scenario.value} 场景缺少必填字段: " + ", ".join(missing)
            )
        return CheckResult.PASS, "必填字段齐全"

    @staticmethod
    def _check_types(
        case: TestCase,
        issues: dict[str, list[str]],
    ) -> tuple[CheckResult, str]:
        mismatches = issues["type_mismatches"]
        scenario = case.scenario_type
        if scenario == ScenarioType.NORMAL:
            if mismatches:
                return CheckResult.FAIL, "normal 场景存在类型不匹配: " + "; ".join(mismatches)
            return CheckResult.PASS, "字段类型符合接口声明"
        if scenario == ScenarioType.INVALID_TYPE:
            if mismatches:
                return CheckResult.PASS, "invalid_type 场景检测到类型错误（按预期）: " + "; ".join(mismatches)
            return CheckResult.WARNING, "invalid_type 场景未检测到类型错误"
        if mismatches:
            return CheckResult.WARNING, (
                f"{scenario.value} 场景存在类型不匹配: " + "; ".join(mismatches)
            )
        return CheckResult.PASS, "字段类型符合接口声明"

    @staticmethod
    def _check_constraints(
        case: TestCase,
        issues: dict[str, list[str]],
    ) -> tuple[CheckResult, str]:
        enum_issues = issues["enum_violations"]
        constraint_issues = issues["constraint_violations"]
        all_issues = enum_issues + constraint_issues
        scenario = case.scenario_type
        if scenario == ScenarioType.NORMAL:
            if all_issues:
                return CheckResult.FAIL, "normal 场景存在枚举或约束问题: " + "; ".join(all_issues)
            return CheckResult.PASS, "字段取值符合枚举和约束"
        if scenario == ScenarioType.BOUNDARY:
            if enum_issues:
                return CheckResult.WARNING, "boundary 场景存在枚举越界: " + "; ".join(enum_issues)
            if constraint_issues:
                return CheckResult.PASS, "boundary 场景出现约束越界（按边界测试处理）: " + "; ".join(constraint_issues)
            return CheckResult.PASS, "boundary 场景未出现越界，或约束均满足"
        if scenario == ScenarioType.INVALID_TYPE:
            if all_issues:
                return CheckResult.WARNING, "invalid_type 场景存在枚举或约束问题: " + "; ".join(all_issues)
            return CheckResult.PASS, "未发现枚举或约束问题"
        if all_issues:
            return CheckResult.WARNING, (
                f"{scenario.value} 场景存在枚举或约束问题: " + "; ".join(all_issues)
            )
        return CheckResult.PASS, "字段取值符合枚举和约束"

    @staticmethod
    def _check_source_refs(
        case: TestCase,
        allowed_refs: set[str],
    ) -> tuple[CheckResult, str]:
        invalid = [ref for ref in case.source_refs if ref not in allowed_refs]
        if invalid:
            return CheckResult.FAIL, "source_refs 包含未提供的来源: " + ", ".join(invalid)
        if case.source_refs:
            return CheckResult.PASS, "source_refs 均来自目标接口或本次检索规则"
        return CheckResult.PASS, "未引用来源"

    @staticmethod
    def _check_evidence(
        case: TestCase,
        allowed_refs: set[str],
    ) -> tuple[CheckResult, str]:
        valid_refs = [ref for ref in case.source_refs if ref in allowed_refs]
        if case.evidence_status == EvidenceStatus.SUPPORTED:
            if valid_refs:
                return CheckResult.PASS, "证据状态为 supported，且有有效来源引用"
            return CheckResult.WARNING, (
                "证据状态为 supported，但没有引用任何有效来源，需要人工核对"
            )
        if case.evidence_status == EvidenceStatus.NEEDS_CONFIRMATION:
            return CheckResult.WARNING, "用例标记为 needs_confirmation，需要人工确认预期结果"
        return CheckResult.WARNING, "用例标记为 assumption，属于模型假设，不能当作已确认事实"

    @staticmethod
    def _check_scenario_coverage(
        operation: ApiOperation,
        test_cases: list[TestCase],
        retrieved_rules: list[RetrievedRule],
        expected: list[ScenarioType],
    ) -> tuple[ScenarioCoverage, EvaluationCheck]:
        actual = {case.scenario_type for case in test_cases}
        not_applicable = [
            scenario
            for scenario in expected
            if scenario not in actual
            and not _is_applicable(scenario, operation, retrieved_rules)
        ]
        covered = [scenario for scenario in expected if scenario in actual]
        missing = [
            scenario
            for scenario in expected
            if scenario not in actual and scenario not in not_applicable
        ]
        unexpected = [
            scenario
            for scenario in ScenarioType
            if scenario in actual and scenario not in expected
        ]

        coverage = ScenarioCoverage(
            covered=covered,
            missing=missing,
            not_applicable=not_applicable,
        )
        parts = [
            "已覆盖: " + (", ".join(s.value for s in covered) or "无"),
            "缺失: " + (", ".join(s.value for s in missing) or "无"),
            "不适用: " + (", ".join(s.value for s in not_applicable) or "无"),
        ]
        if unexpected:
            parts.append("未期望: " + ", ".join(s.value for s in unexpected))
        message = "; ".join(parts)
        result = CheckResult.WARNING if (missing or unexpected) else CheckResult.PASS
        check = EvaluationCheck(
            check_name="场景覆盖",
            result=result,
            message=message,
            case_id=None,
            related_refs=[],
        )
        return coverage, check
