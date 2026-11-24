"""T04：业务文档加载与文本清理测试。"""

from pathlib import Path

import pytest

from ai_api_test_platform.ingestion import (
    DocumentLoadError,
    clean_text,
    load_document,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_MD = PROJECT_ROOT / "data" / "examples" / "business_rules" / "user_business_rules.md"
SAMPLE_TXT = PROJECT_ROOT / "tests" / "fixtures" / "sample_rules.txt"
EMPTY_TXT = PROJECT_ROOT / "tests" / "fixtures" / "empty.txt"
UNSUPPORTED_FILE = PROJECT_ROOT / "tests" / "fixtures" / "minimal_api.json"


def test_load_markdown_document():
    document = load_document(SAMPLE_MD)

    assert document.source_file == "user_business_rules.md"
    assert "用户名长度" in document.text
    assert len(document.document_hash) == 64
    assert "\r" not in document.text


def test_load_txt_document():
    document = load_document(SAMPLE_TXT)

    assert document.source_file == "sample_rules.txt"
    assert "账号锁定" in document.text


def test_load_missing_file_raises():
    with pytest.raises(DocumentLoadError, match="不存在"):
        load_document(PROJECT_ROOT / "data" / "no_such_rules.md")


def test_load_unsupported_suffix_raises():
    with pytest.raises(DocumentLoadError, match="不支持的文件类型"):
        load_document(UNSUPPORTED_FILE)


def test_load_empty_file_raises():
    with pytest.raises(DocumentLoadError, match="为空"):
        load_document(EMPTY_TXT)


def test_clean_text_normalizes_line_endings_and_blank_lines():
    assert clean_text("a\r\n\r\n\r\nb  \n") == "a\n\nb"


def test_clean_text_removes_bom():
    assert clean_text("\ufeff# 标题") == "# 标题"


def test_clean_text_all_whitespace_returns_empty():
    assert clean_text("   \n\n\t\n") == ""


def test_clean_text_keeps_markdown_markers():
    # # 和 - 不能删，后面的切分要靠它们识别章节和列表项
    assert clean_text("# 标题\n- 规则") == "# 标题\n- 规则"


def test_document_hash_is_stable():
    first = load_document(SAMPLE_MD)
    second = load_document(SAMPLE_MD)

    assert first.document_hash == second.document_hash
