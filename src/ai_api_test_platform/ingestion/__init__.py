"""输入解析模块。

当前包含：
- OpenAPI 解析（T03）
- 业务文档加载与规则切分（T04）
"""

from .document_loader import (
    SUPPORTED_SUFFIXES,
    DocumentLoadError,
    LoadedDocument,
    clean_text,
    load_document,
)
from .openapi_parser import (
    OpenAPIParseError,
    extract_operations,
    load_openapi_file,
    parse_openapi_document,
    parse_openapi_file,
    validate_openapi_document,
)
from .rule_chunker import DEFAULT_MAX_CHARS, DEFAULT_OVERLAP_CHARS, chunk_document

__all__ = [
    # OpenAPI
    "OpenAPIParseError",
    "load_openapi_file",
    "validate_openapi_document",
    "extract_operations",
    "parse_openapi_document",
    "parse_openapi_file",
    # 业务文档
    "DocumentLoadError",
    "LoadedDocument",
    "SUPPORTED_SUFFIXES",
    "clean_text",
    "load_document",
    # 规则切分
    "DEFAULT_MAX_CHARS",
    "DEFAULT_OVERLAP_CHARS",
    "chunk_document",
]
