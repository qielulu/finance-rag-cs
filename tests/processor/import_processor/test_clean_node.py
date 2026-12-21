"""Offline tests for nodes.b_clean."""

from __future__ import annotations

import pytest

from processor.import_processor.errors import EMPTY_CONTENT, ImportPipelineError
from processor.import_processor.nodes import b_clean


def test_clean_normalizes_bom_crlf_zwsp_trailing_ws_and_blank_lines():
    raw = "\ufeff# 标题  \r\n\r\n\r\n\r\n正文第一行\u200b   \r\n第二行\t含制表符\r\n\r\n\r\n\r\n第三行补充足够的正文内容以便通过长度校验   \r"
    out = b_clean.clean_markdown(raw)
    assert "\ufeff" not in out and "\u200b" not in out
    assert "\r" not in out
    assert "\n\n\n" not in out
    assert "标题" in out and not any(line.endswith(" ") for line in out.split("\n"))
    assert "第二行    含制表符" in out
    assert out.startswith("# 标题")


def test_clean_preserves_numbers_tables_images_dates_clauses():
    raw = """
# 产品资料概要

费率表：

| 费用类型 | 费率 |
| --- | --- |
| 管理费 | 0.30% |
| 托管费 | 0.07% |

![图1](images/a.png)

生效日期：2026-06-26；条款 3.2.1；申购费 1.5%；1000 元起购。
"""
    out = b_clean.clean_markdown(raw)
    for needle in (
        "| 管理费 | 0.30% |",
        "| 托管费 | 0.07% |",
        "![图1](images/a.png)",
        "2026-06-26",
        "3.2.1",
        "1.5%",
        "1000 元",
        "0.30%",
        "0.07%",
    ):
        assert needle in out


def test_clean_keeps_tabs_inside_code_fence():
    raw = "# 标题\n\n正文" + "内容" * 12 + "\n\n```\ncol1\tcol2\n```\n"
    out = b_clean.clean_markdown(raw)
    assert "col1\tcol2" in out


def test_clean_too_short_raises_empty_content():
    with pytest.raises(ImportPipelineError) as ei:
        b_clean.clean_markdown("  \n\n 短内容 \n\n")
    assert ei.value.code == EMPTY_CONTENT


def test_clean_empty_string_raises_empty_content():
    with pytest.raises(ImportPipelineError) as ei:
        b_clean.clean_markdown("")
    assert ei.value.code == EMPTY_CONTENT


def test_clean_node_emits_progress():
    events = []
    out = b_clean.clean_node({"raw_md": "# 标题\n\n" + "这是一段足够长的正文内容，用于测试清洗节点。" * 2}, lambda s, p, m: events.append((s, p, m)))
    assert events == [("cleaning", 30, "正在清洗与规范化 Markdown")]
    assert out["cleaned_md"].startswith("# 标题")
