"""OpenAPI 3.x 文档解析。

职责：把 JSON/YAML 格式的 OpenAPI 文档解析成 T02 定义的
ApiOperation / ApiParameter 列表，供后续检索、生成和评估使用。

注意：OpenAPI 的结构化事实（path/method/参数/请求体/响应）
由这里的解析器直接读取，不进入 RAG 检索（见 PROJECT_PLAN §6.1）。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from openapi_spec_validator import validate as validate_openapi_spec
from pydantic import ValidationError

from ..schemas import ApiOperation, ApiParameter, HttpMethod, ParameterLocation

__all__ = [
    "OpenAPIParseError",
    "load_openapi_file",
    "validate_openapi_document",
    "extract_operations",
    "parse_openapi_document",
    "parse_openapi_file",
]


class OpenAPIParseError(Exception):
    """OpenAPI 文档读取、校验或解析失败时抛出的统一异常。"""


# Path Item 里除了 HTTP 方法，还有 summary/description/servers/parameters 等字段，
# 遍历时只取真正的方法名。
_HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")

# 从 schema 中挑出对测试设计有意义的约束，放进 ApiParameter.constraints。
# 不把 default/description 等元信息混进来，避免这个字段变成“大杂烩”。
_CONSTRAINT_KEYS = (
    "minLength",
    "maxLength",
    "pattern",
    "format",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minItems",
    "maxItems",
    "uniqueItems",
)

# OpenAPI 的 in -> 项目内部的参数位置枚举。
_LOCATION_MAP = {
    "path": ParameterLocation.PATH,
    "query": ParameterLocation.QUERY,
    "header": ParameterLocation.HEADER,
    "cookie": ParameterLocation.COOKIE,
}


def load_openapi_file(path: str | Path) -> dict[str, Any]:
    """读取 OpenAPI 文件为 Python 字典。

    支持 .json（用 json 解析）和 .yaml/.yml（用 PyYAML 解析）。
    读取或语法解析失败时抛出 OpenAPIParseError，并带上文件名，方便定位。
    """
    file_path = Path(path).expanduser()
    if not file_path.is_file():
        raise OpenAPIParseError(f"OpenAPI 文件不存在: {file_path}")

    try:
        text = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise OpenAPIParseError(f"读取 OpenAPI 文件失败: {file_path}: {exc}") from exc

    try:
        if file_path.suffix.lower() == ".json":
            document = json.loads(text)
        else:
            document = yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise OpenAPIParseError(
            f"无法解析 OpenAPI 文件 {file_path.name}: {exc}"
        ) from exc

    if not isinstance(document, dict):
        raise OpenAPIParseError(f"OpenAPI 文件 {file_path.name} 的顶层必须是一个对象")
    return document


def validate_openapi_document(document: Mapping[str, Any]) -> None:
    """用 openapi-spec-validator 校验文档结构。

    校验和业务解析分开：校验通过只说明“格式合法”，
    不代表参数、请求体等字段已经被我们正确标准化。
    """
    if not isinstance(document, dict):
        raise OpenAPIParseError("OpenAPI 文档顶层必须是一个对象")

    version = document.get("openapi")
    if not isinstance(version, str) or not version.startswith("3."):
        raise OpenAPIParseError(
            "仅支持 OpenAPI 3.x 文档（openapi 字段应以 3. 开头）"
        )

    try:
        validate_openapi_spec(document)
    except Exception as exc:  # noqa: BLE001 - 校验器异常类型较多，统一转成项目异常
        raise OpenAPIParseError(f"OpenAPI 文档校验失败: {exc}") from exc


def _resolve_local_ref(document: Mapping[str, Any], ref: str) -> Any:
    """解析文档内部 $ref（只支持 #/... 形式）。

    外部文件或 URL 引用需要额外的读取/网络逻辑，第一版明确不支持，
    而不是悄悄忽略——否则参数会凭空缺失，后续评估会产生误判。
    """
    if not ref.startswith("#/"):
        raise OpenAPIParseError(
            f"暂不支持外部或非本地 $ref: {ref}（第一版只支持文档内部引用）"
        )

    node: Any = document
    # 按 JSON Pointer 逐段向下查找；~1/~0 是 JSON Pointer 的转义规则。
    for raw_part in ref[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, Mapping) or part not in node:
            raise OpenAPIParseError(f"无法解析 $ref: {ref}")
        node = node[part]
    return node


def _dereference(
    document: Mapping[str, Any],
    node: Any,
    seen: frozenset[str] = frozenset(),
) -> Any:
    """如果 node 是 {"$ref": ...}，就解析它；否则原样返回。

    只解析“当前这一层”的引用，不递归展开所有嵌套 schema：
    这样既够用（我们只需要参数/请求体/响应的顶层摘要），
    也能避免自引用 schema 造成的无限递归。
    """
    if not (isinstance(node, Mapping) and "$ref" in node):
        return node

    ref = node["$ref"]
    if not isinstance(ref, str):
        raise OpenAPIParseError(f"$ref 必须是字符串，实际是: {ref!r}")
    if ref in seen:
        raise OpenAPIParseError(f"检测到循环 $ref: {ref}")

    target = _resolve_local_ref(document, ref)
    return _dereference(document, target, seen | {ref})


def _as_mapping(value: Any, what: str) -> Mapping[str, Any]:
    """确认 value 是对象（字典），否则给出可读错误。"""
    if not isinstance(value, Mapping):
        raise OpenAPIParseError(f"{what} 必须是对象")
    return value


def _type_name(schema: Mapping[str, Any]) -> str | None:
    """从 schema 取类型名；部分文档省略 type，就用 properties/items 推断。"""
    data_type = schema.get("type")
    if isinstance(data_type, str) and data_type:
        return data_type
    if "properties" in schema:
        return "object"
    if "items" in schema:
        return "array"
    return None


def _extract_constraints(schema: Mapping[str, Any]) -> dict[str, Any]:
    """只保留 _CONSTRAINT_KEYS 中实际出现的约束。"""
    return {key: schema[key] for key in _CONSTRAINT_KEYS if key in schema}


def _map_location(raw_location: Any) -> ParameterLocation:
    """把 OpenAPI 的 in 值映射成 ParameterLocation。"""
    if not isinstance(raw_location, str) or raw_location not in _LOCATION_MAP:
        raise OpenAPIParseError(
            f"不支持的参数位置 in={raw_location!r}"
            "（仅支持 path/query/header/cookie）"
        )
    return _LOCATION_MAP[raw_location]


def _build_parameter(
    document: Mapping[str, Any],
    raw_parameter: Any,
    source_ref: str,
) -> ApiParameter:
    """把一个 OpenAPI parameter 对象转换成 ApiParameter。"""
    parameter = _as_mapping(
        _dereference(document, raw_parameter), f"{source_ref} 的参数"
    )

    name = parameter.get("name")
    if not isinstance(name, str) or not name:
        raise OpenAPIParseError(f"{source_ref} 中存在缺少 name 的参数")

    location = _map_location(parameter.get("in"))

    # parameter.schema 本身也可能是 $ref（例如指向 components/schemas 里的对象）。
    schema = _dereference(document, parameter.get("schema") or {})
    if not isinstance(schema, Mapping):
        raise OpenAPIParseError(f"{source_ref} 中参数 {name} 的 schema 必须是对象")

    # OpenAPI 规定 path 参数一定必填；其他位置没写 required 时按非必填处理。
    required = bool(parameter.get("required", location is ParameterLocation.PATH))

    try:
        return ApiParameter(
            name=name,
            location=location,
            required=required,
            data_type=_type_name(schema),
            enum=schema.get("enum"),
            constraints=_extract_constraints(schema),
            description=parameter.get("description") or schema.get("description"),
        )
    except ValidationError as exc:
        raise OpenAPIParseError(
            f"{source_ref} 中参数 {name} 校验失败: {exc}"
        ) from exc


def _collect_parameters(
    document: Mapping[str, Any],
    path_item: Mapping[str, Any],
    operation: Mapping[str, Any],
    source_ref: str,
) -> list[ApiParameter]:
    """合并 Path 级和 Operation 级参数。

    OpenAPI 允许在 Path Item 上声明公共参数（例如所有方法共享的 userId），
    Operation 上可以覆盖同名同位置的参数；这里用 (name, location) 作为键实现覆盖。
    """
    merged: dict[tuple[str, ParameterLocation], ApiParameter] = {}

    for raw in path_item.get("parameters") or []:
        parameter = _build_parameter(document, raw, source_ref)
        merged[(parameter.name, parameter.location)] = parameter

    for raw in operation.get("parameters") or []:
        parameter = _build_parameter(document, raw, source_ref)
        merged[(parameter.name, parameter.location)] = parameter

    return list(merged.values())


def _summarize_content(document: Mapping[str, Any], content: Any) -> dict[str, Any]:
    """把 requestBody/response 的 content 压成 {content_type: schema} 摘要。"""
    if not isinstance(content, Mapping):
        return {}

    summary: dict[str, Any] = {}
    for content_type, raw_media in content.items():
        media = _dereference(document, raw_media)
        if not isinstance(media, Mapping):
            continue
        schema = _dereference(document, media.get("schema") or {})
        summary[str(content_type)] = schema if isinstance(schema, Mapping) else {}
    return summary


def _summarize_request_body(
    document: Mapping[str, Any],
    raw_request_body: Any,
) -> dict[str, Any] | None:
    """生成请求体摘要：{required, content}。没有请求体时返回 None。"""
    if raw_request_body is None:
        return None

    body = _as_mapping(_dereference(document, raw_request_body), "requestBody")
    return {
        "required": bool(body.get("required", False)),
        "content": _summarize_content(document, body.get("content")),
    }


def _summarize_responses(
    document: Mapping[str, Any],
    raw_responses: Any,
) -> dict[str, Any]:
    """生成响应摘要：{状态码: {description, content}}。"""
    if raw_responses is None:
        return {}
    if not isinstance(raw_responses, Mapping):
        raise OpenAPIParseError("responses 必须是对象")

    summary: dict[str, Any] = {}
    for status, raw_response in raw_responses.items():
        response = _as_mapping(
            _dereference(document, raw_response), f"响应 {status}"
        )
        # YAML 中未加引号的 200 会被解析成整数，这里统一转成字符串键。
        summary[str(status)] = {
            "description": response.get("description"),
            "content": _summarize_content(document, response.get("content")),
        }
    return summary


def _build_operation(
    document: Mapping[str, Any],
    path: str,
    path_item: Mapping[str, Any],
    method: str,
    raw_operation: Any,
) -> ApiOperation:
    """把单个 path + method 组装成 ApiOperation。"""
    operation = _as_mapping(
        _dereference(document, raw_operation), f"paths.{path}.{method}"
    )
    method_upper = method.upper()
    source_ref = f"paths.{path}.{method}"

    # operationId 可能缺失；缺失时用“方法 + 路径”生成一个稳定、可读的标识。
    operation_id = operation.get("operationId") or f"{method_upper} {path}"

    try:
        return ApiOperation(
            operation_id=operation_id,
            path=path,
            method=HttpMethod(method_upper),
            summary=operation.get("summary"),
            description=operation.get("description"),
            parameters=_collect_parameters(
                document, path_item, operation, source_ref
            ),
            request_body=_summarize_request_body(
                document, operation.get("requestBody")
            ),
            responses=_summarize_responses(document, operation.get("responses")),
            source_ref=source_ref,
        )
    except ValidationError as exc:
        raise OpenAPIParseError(
            f"{source_ref} 解析结果校验失败: {exc}"
        ) from exc


def extract_operations(document: Mapping[str, Any]) -> list[ApiOperation]:
    """从“已通过校验”的文档中提取 ApiOperation 列表。

    单独暴露这个函数，是为了让“校验”和“解析”可以分别测试/调用；
    外部一般应优先使用 parse_openapi_document（它会先校验）。
    """
    paths = document.get("paths") or {}
    if not isinstance(paths, Mapping):
        raise OpenAPIParseError("OpenAPI 文档的 paths 必须是对象")

    operations: list[ApiOperation] = []
    for path, raw_path_item in paths.items():
        if not isinstance(path, str) or not path.startswith("/"):
            raise OpenAPIParseError(f"非法的接口路径: {path!r}（必须以 / 开头）")

        path_item = _as_mapping(
            _dereference(document, raw_path_item), f"paths.{path}"
        )

        for method in _HTTP_METHODS:
            if method in path_item:
                operations.append(
                    _build_operation(
                        document, path, path_item, method, path_item[method]
                    )
                )
    return operations


def parse_openapi_document(document: Mapping[str, Any]) -> list[ApiOperation]:
    """校验并解析 OpenAPI 文档，返回 ApiOperation 列表。"""
    validate_openapi_document(document)
    return extract_operations(document)


def parse_openapi_file(path: str | Path) -> list[ApiOperation]:
    """从文件读取、校验并解析 OpenAPI 文档。"""
    return parse_openapi_document(load_openapi_file(path))
