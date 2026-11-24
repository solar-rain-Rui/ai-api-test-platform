"""T04：业务规则文本切分测试。

覆盖规则感知切分、Chunk 元数据、长文本拆分、重叠机制和边界情况。
"""

from pathlib import Path

import pytest

from ai_api_test_platform.ingestion import (
    LoadedDocument,
    chunk_document,
    load_document,
)
from ai_api_test_platform.schemas import make_rule_id

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_MD = PROJECT_ROOT / "data" / "examples" / "business_rules" / "user_business_rules.md"
SAMPLE_TXT = PROJECT_ROOT / "tests" / "fixtures" / "sample_rules.txt"


def make_document(
    text: str,
    source_file: str = "rules.md",
    document_hash: str = "hash",
) -> LoadedDocument:
    """构造一个测试用文档，避免依赖文件系统。"""
    return LoadedDocument(
        source_file=source_file,
        text=text,
        document_hash=document_hash,
    )


# ---------- 规则感知切分 ----------


def test_markdown_headings_become_sections():
    document = load_document(SAMPLE_MD)
    rules = chunk_document(document)

    assert len(rules) == 9
    rule = next(r for r in rules if "用户名长度" in r.content)
    assert rule.section == "用户注册"


def test_list_items_become_separate_rules():
    rules = chunk_document(make_document("- 规则一\n- 规则二\n- 规则三"))

    assert [rule.content for rule in rules] == ["规则一", "规则二", "规则三"]


def test_numbered_items_become_separate_rules():
    rules = chunk_document(make_document("1. 规则一\n2. 规则二"))

    assert [rule.content for rule in rules] == ["规则一", "规则二"]


def test_multiline_list_item_is_merged():
    rules = chunk_document(
        make_document("- 用户名必须唯一，\n  且不能与已有用户重复。")
    )

    assert len(rules) == 1
    assert "用户名必须唯一" in rules[0].content
    assert "不能与已有用户重复" in rules[0].content


def test_blank_line_separates_paragraphs():
    rules = chunk_document(make_document("规则一\n\n规则二"))

    assert [rule.content for rule in rules] == ["规则一", "规则二"]


def test_paragraph_with_soft_wrap_becomes_one_chunk():
    rules = chunk_document(make_document("第一句。\n第二句。"))

    assert len(rules) == 1
    assert "第一句。" in rules[0].content
    assert "第二句。" in rules[0].content


def test_list_marker_is_not_kept_in_content():
    rules = chunk_document(make_document("- 用户名必须唯一"))

    assert rules[0].content == "用户名必须唯一"


# ---------- 长文本与重叠 ----------


def test_long_text_is_split():
    text = "。".join(["这是一条比较长的规则内容"] * 40) + "。"
    rules = chunk_document(make_document(text), max_chars=100, overlap_chars=20)

    assert len(rules) > 1
    assert all(len(rule.content) <= 100 for rule in rules)


def test_long_text_without_punctuation_is_hard_split():
    rules = chunk_document(make_document("啊" * 300), max_chars=100, overlap_chars=10)

    assert len(rules) == 4
    assert all(len(rule.content) <= 100 for rule in rules)


def test_overlap_between_adjacent_chunks():
    text = "。".join([f"这是第{i}条规则用于测试切分" for i in range(60)]) + "。"
    rules = chunk_document(make_document(text), max_chars=100, overlap_chars=20)

    assert len(rules) >= 2
    assert rules[0].content[-20:] == rules[1].content[:20]


def test_long_block_locator_has_part_marker():
    rules = chunk_document(make_document("啊" * 300), max_chars=100, overlap_chars=10)

    assert any("(part 1/" in rule.source_locator for rule in rules)


# ---------- 元数据 ----------


def test_chunk_index_is_sequential():
    rules = chunk_document(load_document(SAMPLE_MD))

    assert [rule.chunk_index for rule in rules] == list(range(len(rules)))


def test_rule_id_matches_make_rule_id():
    rules = chunk_document(load_document(SAMPLE_MD))

    for rule in rules:
        expected = make_rule_id(
            rule.source_file, rule.section, rule.chunk_index, rule.content
        )
        assert rule.rule_id == expected


def test_source_file_and_hash_are_propagated():
    document = load_document(SAMPLE_MD)
    rules = chunk_document(document)

    assert all(rule.source_file == document.source_file for rule in rules)
    assert all(rule.document_hash == document.document_hash for rule in rules)


def test_source_locator_contains_line_numbers():
    rules = chunk_document(load_document(SAMPLE_MD))

    assert all(rule.source_locator.startswith("line") for rule in rules)


def test_txt_document_has_no_section():
    rules = chunk_document(load_document(SAMPLE_TXT))

    assert rules
    assert all(rule.section is None for rule in rules)


# ---------- 边界情况 ----------


def test_heading_only_document_returns_no_rules():
    assert chunk_document(make_document("# 只有标题")) == []


def test_empty_text_returns_no_rules():
    assert chunk_document(make_document("")) == []


def test_invalid_max_chars_raises():
    with pytest.raises(ValueError):
        chunk_document(make_document("规则"), max_chars=0)


def test_invalid_overlap_raises():
    with pytest.raises(ValueError):
        chunk_document(make_document("规则"), max_chars=100, overlap_chars=100)
