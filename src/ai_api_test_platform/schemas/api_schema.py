"""OpenAPI 接口相关的数据模型。

把 OpenAPI 文档中的一个 HTTP 操作标准化成统一结构，
后续 OpenAPI 解析（T03）、Prompt 组装（T10）、质量评估（T12）都复用这套模型。
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class HttpMethod(str, Enum):
    """HTTP 方法。

    继承 str 是为了让模型既能接收字符串，又能按固定枚举校验；
    导出 JSON 时也会得到普通字符串（如 "GET"），方便展示和持久化。
    """

    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"
    HEAD = "HEAD"
    OPTIONS = "OPTIONS"
    TRACE = "TRACE"


class ParameterLocation(str, Enum):
    """参数所在位置。接口参数的位置只能使用这 5 种合法值

    path/query/header/cookie 对应 OpenAPI 的 in 字段；
    body 表示从 requestBody 中提取出来的参数。
    """

    PATH = "path"
    QUERY = "query"
    HEADER = "header"
    COOKIE = "cookie"
    BODY = "body"


def require_leading_slash(value: str) -> str:
    """接口路径必须以 / 开头，提前拦截明显写错的数据。"""
    if not value.startswith("/"):
        raise ValueError("接口路径必须以 / 开头")
    return value


class ApiParameter(BaseModel):
    """一个接口参数（path/query/header/cookie/body）。

    用途：
    - T03 从 OpenAPI 的 parameters / requestBody 中提取；
    - T10 把它写进 Prompt，让模型知道有哪些参数、哪些必填、有哪些约束。
    """

    name: str = Field(min_length=1, description="参数名")
    location: ParameterLocation = Field(description="参数位置")
    required: bool = Field(default=False, description="是否必填")
    data_type: str | None = Field(
        default=None, description="参数类型，如 string/integer/number/boolean/array/object"
    )
    enum: list[Any] | None = Field(default=None, description="枚举值列表")
    constraints: dict[str, Any] = Field(
        default_factory=dict,
        description="minLength/maximum/pattern 等已解析约束",
    )
    description: str | None = Field(default=None, description="参数说明")


class ApiOperation(BaseModel):
    """OpenAPI 文档中的一个 HTTP 操作（一个 path + method 组合）。

    这是“接口定义”在系统内的统一表示：
    - T03 把 OpenAPI 解析成它；
    - T07 根据它构造检索 Query；
    - T10 把它放进 Prompt；
    - T12 用它校验生成用例的接口/参数是否真实存在。

    注意：method 使用大写枚举，解析器（T03）需要先把 OpenAPI 里
    常见的小写方法名（get/post）转成大写再构造本模型。
    """

    operation_id: str = Field(
        min_length=1,
        description="操作唯一标识；OpenAPI 缺失时由 T03 用 method+path 生成",
    )
    path: str = Field(min_length=1, description="接口路径，如 /api/users")
    method: HttpMethod = Field(description="HTTP 方法")
    summary: str | None = Field(default=None, description="接口摘要")
    description: str | None = Field(default=None, description="接口详细描述")
    parameters: list[ApiParameter] = Field(
        default_factory=list,
        description="参数列表，缺失时为空列表",
    )
    request_body: dict[str, Any] | None = Field(
        default=None,
        description="请求体 Schema 的摘要（不是完整 JSON Schema）",
    )
    responses: dict[str, Any] = Field(
        default_factory=dict,
        description="响应码到响应 Schema 摘要的映射",
    )
    source_ref: str = Field(
        min_length=1,
        description="OpenAPI 来源定位，如 paths./api/users.post",
    )

    @field_validator("path")
    @classmethod
    def _check_path(cls, value: str) -> str:
        return require_leading_slash(value)
