"""T03：OpenAPI 文档解析测试。

覆盖：
- YAML / JSON 文件读取；
- 正常解析、接口路径/方法/来源定位；
- query/path 参数、约束、枚举；
- Path 级参数继承与 Operation 级覆盖；
- requestBody / response 的内部 $ref 解析；
- 缺 operationId 时的生成规则；
- 文件不存在、格式非法、外部 $ref、参数缺字段等异常。
"""

from pathlib import Path

import pytest

from ai_api_test_platform.ingestion import (
    OpenAPIParseError,
    extract_operations,
    load_openapi_file,
    parse_openapi_document,
    parse_openapi_file,
)
from ai_api_test_platform.schemas import HttpMethod, ParameterLocation

# tests/unit/test_openapi_parser.py -> parents[2] 是项目根目录
PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_YAML = PROJECT_ROOT / "data" / "examples" / "openapi" / "user_api.yaml"
SAMPLE_JSON = PROJECT_ROOT / "tests" / "fixtures" / "minimal_api.json"


def find_operation(operations, operation_id):
    """按 operationId 找到目标接口，找不到就明确失败。"""
    for operation in operations:
        if operation.operation_id == operation_id:
            return operation
    raise AssertionError(f"没有找到 operationId={operation_id!r} 的接口")


def minimal_document(paths):
    """构造一个结构完整、方便测试的 OpenAPI 文档骨架。"""
    return {
        "openapi": "3.0.3",
        "info": {"title": "Test API", "version": "1.0.0"},
        "paths": paths,
    }


# ---------- 文件读取 ----------


def test_load_yaml_file_returns_dict():
    document = load_openapi_file(SAMPLE_YAML)

    assert document["openapi"].startswith("3.")
    assert "/api/users" in document["paths"]


def test_load_missing_file_raises():
    with pytest.raises(OpenAPIParseError, match="不存在"):
        load_openapi_file(PROJECT_ROOT / "data" / "examples" / "no_such.yaml")


# ---------- YAML 正常解析 ----------


def test_parse_yaml_file_returns_all_operations():
    operations = parse_openapi_file(SAMPLE_YAML)

    assert len(operations) == 5
    refs = {operation.source_ref for operation in operations}
    assert refs == {
        "paths./api/users.get",
        "paths./api/users.post",
        "paths./api/users/{userId}.get",
        "paths./api/users/{userId}.put",
        "paths./api/users/{userId}.delete",
    }


def test_operation_basic_fields():
    operation = find_operation(parse_openapi_file(SAMPLE_YAML), "createUser")

    assert operation.path == "/api/users"
    assert operation.method is HttpMethod.POST
    assert operation.summary == "创建用户"
    assert operation.source_ref == "paths./api/users.post"


def test_query_parameters_extracted():
    operation = find_operation(parse_openapi_file(SAMPLE_YAML), "listUsers")
    params = {param.name: param for param in operation.parameters}

    assert params["keyword"].location is ParameterLocation.QUERY
    assert params["keyword"].required is False
    assert params["keyword"].data_type == "string"
    assert params["keyword"].constraints["maxLength"] == 50

    assert params["pageSize"].data_type == "integer"
    assert params["pageSize"].constraints["minimum"] == 1
    assert params["pageSize"].constraints["maximum"] == 100

    assert params["status"].enum == ["active", "disabled"]


def test_path_parameter_inherited_from_path_item():
    # userId 只在 Path Item 上声明了一次，get/put/delete 都应继承它
    operations = parse_openapi_file(SAMPLE_YAML)
    for operation_id in ("getUser", "updateUser", "deleteUser"):
        operation = find_operation(operations, operation_id)
        user_id = {param.name: param for param in operation.parameters}["userId"]

        assert user_id.location is ParameterLocation.PATH
        assert user_id.required is True
        assert user_id.data_type == "integer"
        assert user_id.constraints["minimum"] == 1


def test_request_body_ref_resolved():
    operation = find_operation(parse_openapi_file(SAMPLE_YAML), "createUser")

    assert operation.request_body is not None
    assert operation.request_body["required"] is True

    schema = operation.request_body["content"]["application/json"]
    assert schema["type"] == "object"
    assert "username" in schema["properties"]
    assert schema["properties"]["username"]["maxLength"] == 20


def test_response_summary_ref_resolved():
    operation = find_operation(parse_openapi_file(SAMPLE_YAML), "createUser")

    assert operation.responses["201"]["description"] == "创建成功"
    schema = operation.responses["201"]["content"]["application/json"]
    assert schema["type"] == "object"
    assert "username" in schema["properties"]

    assert operation.responses["400"]["description"] == "请求参数错误"


# ---------- JSON 文件 ----------


def test_parse_json_file():
    operations = parse_openapi_file(SAMPLE_JSON)

    assert len(operations) == 1
    assert operations[0].path == "/ping"
    assert operations[0].method is HttpMethod.GET
    assert operations[0].operation_id == "ping"


# ---------- 缺 operationId 的生成规则 ----------


def test_missing_operation_id_is_generated():
    document = minimal_document(
        {"/ping": {"get": {"responses": {"200": {"description": "OK"}}}}}
    )

    operations = parse_openapi_document(document)

    assert operations[0].operation_id == "GET /ping"


# ---------- Path 级参数被 Operation 覆盖 ----------


def test_operation_parameter_overrides_path_parameter():
    document = minimal_document(
        {
            "/x": {
                "parameters": [
                    {
                        "name": "q",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string"},
                    }
                ],
                "get": {
                    "parameters": [
                        {
                            "name": "q",
                            "in": "query",
                            "required": True,
                            "schema": {"type": "integer"},
                        }
                    ],
                    "responses": {"200": {"description": "OK"}},
                },
            }
        }
    )

    operations = extract_operations(document)

    assert len(operations[0].parameters) == 1
    assert operations[0].parameters[0].required is True
    assert operations[0].parameters[0].data_type == "integer"


# ---------- 异常场景 ----------


def test_invalid_document_raises():
    # 缺少 info 字段，openapi-spec-validator 应判定为非法文档
    with pytest.raises(OpenAPIParseError, match="校验失败"):
        parse_openapi_document({"openapi": "3.0.3", "paths": {}})


def test_non_openapi3_version_raises():
    with pytest.raises(OpenAPIParseError, match="仅支持 OpenAPI 3.x"):
        parse_openapi_document({"openapi": "2.0", "paths": {}})


def test_external_ref_raises():
    # extract_operations 跳过整体校验，直接验证 $ref 解析逻辑
    document = minimal_document(
        {
            "/x": {
                "get": {
                    "parameters": [
                        {"$ref": "other.yaml#/components/parameters/X"}
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            }
        }
    )

    with pytest.raises(OpenAPIParseError, match="暂不支持外部"):
        extract_operations(document)


def test_parameter_without_name_raises():
    document = minimal_document(
        {
            "/x": {
                "get": {
                    "parameters": [{"in": "query"}],
                    "responses": {"200": {"description": "OK"}},
                }
            }
        }
    )

    with pytest.raises(OpenAPIParseError, match="缺少 name"):
        extract_operations(document)


def test_unsupported_parameter_location_raises():
    document = minimal_document(
        {
            "/x": {
                "get": {
                    "parameters": [{"name": "x", "in": "formData"}],
                    "responses": {"200": {"description": "OK"}},
                }
            }
        }
    )

    with pytest.raises(OpenAPIParseError, match="不支持的参数位置"):
        extract_operations(document)
