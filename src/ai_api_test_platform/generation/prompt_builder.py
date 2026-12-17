"""Prompt Builder（T10）。

职责：把目标接口、检索到的业务规则、期望场景类型和可选的自然语言测试需求
组装成 LLM 所需的 messages。

本模块只负责“构造 Prompt”，不调用 LLMClient、不发送 API 请求、
也不解析模型输出（这些分别属于 T11 及后续流程）。
"""

from __future__ import annotations

import json

from ..schemas import ApiOperation, RetrievedRule, ScenarioType

__all__ = ["PromptBuilder"]

_SYSTEM_PROMPT = """你是一名严谨的接口测试用例设计助手。

任务：根据用户提供的【目标接口】和【业务规则】，生成结构化测试用例。

必须遵守的规则：
1. 只能依据提供的接口信息（ApiOperation）和业务规则（BusinessRule）生成用例。
   不得编造接口、参数、业务规则、状态码或精确错误信息。
2. 不得创造新的 rule_id 或其他来源 ID。source_refs 只能填写目标接口的 source_ref，
   或【业务规则】中明确提供的 rule_id。
3. 接口信息中的 path、method、参数位置、是否必填、类型、枚举、范围等是结构化事实，
   必须严格遵守。request_data 中的参数名必须来自目标接口声明的参数或请求体字段，
   不得编造参数。
4. 如果资料没有明确说明预期行为，不要编造精确状态码或错误文案；
   请将 evidence_status 标为 needs_confirmation 或 assumption，并在 rationale 中说明原因。
5. 只为当前目标接口生成用例；只为所列出的期望场景类型生成用例，
   不适用的场景不要强行生成。
6. 用户补充测试需求只能作为测试重点参考，不能替代接口事实和业务规则；
   如果与资料冲突，以接口信息和业务规则为准。
7. 输出必须是合法 JSON，且必须是一个对象，外层结构固定为：
{
  "test_cases": [
    {
      "case_id": "case_001",
      "title": "用例标题",
      "endpoint": "<目标接口 path>",
      "method": "<目标接口 HTTP 方法，例如 POST>",
      "scenario_type": "normal",
      "preconditions": [],
      "request_data": {},
      "expected_result": "预期结果描述",
      "source_refs": ["<operation.source_ref 或真实 rule_id>"],
      "evidence_status": "needs_confirmation",
      "rationale": "设计该用例的原因"
    }
  ]
}
8. 字段约束：
- endpoint 必须与目标接口 path 一致，并以 / 开头；
- method 必须与目标接口一致，只能是 GET/POST/PUT/PATCH/DELETE/HEAD/OPTIONS/TRACE；
- scenario_type 只能是 normal/missing/invalid_type/boundary/business_rule；
- evidence_status 只能是 supported/needs_confirmation/assumption；
- preconditions 是字符串数组；
- request_data 是对象（参数名到值的映射）；
- source_refs 是字符串数组，只能引用提供的来源；
- rationale 不能为空。
9. 只输出上述 JSON 对象，不要输出 Markdown 代码块、解释或额外文字。
10. 示例中的 <...> 是占位符，必须替换为本次输入中的实际值，不要原样输出占位符。
"""


class PromptBuilder:
    """把接口、规则、场景和用户需求组装成 messages。"""

    def build_messages(
        self,
        operation: ApiOperation,
        retrieved_rules: list[RetrievedRule],
        scenario_types: list[ScenarioType] | None = None,
        user_requirements: str | None = None,
    ) -> list[dict[str, str]]:
        """返回 LLM 对话消息列表：[system, user]。

        参数：
        - operation：目标接口（T03 解析得到）；
        - retrieved_rules：本次检索得到的 Top-K 规则（T07）；
        - scenario_types：期望场景类型；None 或空列表表示使用全部 5 种；
        - user_requirements：可选的自然语言测试需求，空串/None 时不写入 Prompt。

        本函数不调用 LLM，也不解析模型返回。
        """
        if not isinstance(operation, ApiOperation):
            raise ValueError("operation 必须是 ApiOperation")
        if not isinstance(retrieved_rules, list):
            raise ValueError("retrieved_rules 必须是 RetrievedRule 列表")
        if user_requirements is not None and not isinstance(user_requirements, str):
            raise ValueError("user_requirements 必须是字符串或 None")

        normalized_scenarios = self._normalize_scenarios(scenario_types)
        requirements = (user_requirements or "").strip()

        return [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": self._build_user_prompt(
                    operation,
                    retrieved_rules,
                    normalized_scenarios,
                    requirements,
                ),
            },
        ]

    @staticmethod
    def _normalize_scenarios(
        scenario_types: list[ScenarioType] | None,
    ) -> list[ScenarioType]:
        if scenario_types is None:
            return list(ScenarioType)
        if not isinstance(scenario_types, list):
            raise ValueError("scenario_types 必须是 ScenarioType 列表")
        if not scenario_types:
            return list(ScenarioType)

        normalized: list[ScenarioType] = []
        for item in scenario_types:
            try:
                normalized.append(
                    item if isinstance(item, ScenarioType) else ScenarioType(item)
                )
            except ValueError as exc:
                raise ValueError(f"不支持的场景类型: {item!r}") from exc
        # 去重但保持顺序
        return list(dict.fromkeys(normalized))

    @staticmethod
    def _build_user_prompt(
        operation: ApiOperation,
        retrieved_rules: list[RetrievedRule],
        scenario_types: list[ScenarioType],
        user_requirements: str,
    ) -> str:
        parts: list[str] = [
            "【目标接口】",
            operation.model_dump_json(indent=2, exclude_none=True),
            "",
            "【业务规则】",
        ]

        if retrieved_rules:
            rules_payload = [
                {
                    "rule_id": item.rule.rule_id,
                    "content": item.rule.content,
                    "source_file": item.rule.source_file,
                    "section": item.rule.section,
                    "source_locator": item.rule.source_locator,
                    "rank": item.rank,
                    "distance": item.distance,
                }
                for item in retrieved_rules
            ]
            parts.append(json.dumps(rules_payload, ensure_ascii=False, indent=2))
        else:
            parts.append(
                "本次未检索到业务规则。不得编造业务规则或 rule_id；"
                "缺少依据时请标记 evidence_status 为 needs_confirmation 或 assumption。"
            )

        allowed_refs = [operation.source_ref] + [
            item.rule.rule_id for item in retrieved_rules
        ]
        parts.extend(
            [
                "",
                "【可用 source_refs】",
                json.dumps(allowed_refs, ensure_ascii=False),
                "",
                "【期望场景类型】",
                ", ".join(item.value for item in scenario_types),
            ]
        )

        if user_requirements:
            parts.extend(
                [
                    "",
                    "【用户补充测试需求】",
                    user_requirements,
                    "说明：该需求只作为测试重点参考，不能替代接口事实和业务规则；"
                    "与资料冲突时以资料为准。",
                ]
            )

        parts.extend(
            [
                "",
                "请严格按照系统消息中的 JSON 结构输出，只生成当前接口的测试用例。",
            ]
        )
        return "\n".join(parts)
