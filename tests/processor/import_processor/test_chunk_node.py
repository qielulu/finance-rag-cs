"""Offline tests for nodes.d_chunk."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from processor.import_processor.errors import EMPTY_CONTENT, ImportPipelineError
from processor.import_processor.nodes import d_chunk
from processor.import_processor.nodes.d_chunk import chunk_markdown, parse_sections

META = {
    "title": "测试文档",
    "product_name": "测试产品",
    "product_type": "固收类",
    "risk_level": "R2",
    "effective_date": "2026-06-26",
    "source_type": "fund_summary",
}


def body_of(chunk_text: str, heading_line: str) -> str:
    prefix = heading_line + "\n"
    assert chunk_text.startswith(prefix)
    return chunk_text[len(prefix) :]


def test_heading_stack_section_paths_and_empty_heading_sections_dropped():
    md = (
        "# 招募说明书\n\n总述内容。\n\n"
        "## 产品费率\n\n"
        "### 申购费\n\n申购费率 1.5%。\n\n"
        "### 赎回费\n\n赎回费率 0.5%。\n\n"
        "## 风险揭示\n\n风险内容。\n\n"
        "### 无正文标题\n\n#### 更深标题\n\n深层正文。"
    )
    sections = parse_sections(md)
    paths = [s["section_path"] for s in sections]
    assert paths == [
        "招募说明书",
        "招募说明书 > 产品费率 > 申购费",
        "招募说明书 > 产品费率 > 赎回费",
        "招募说明书 > 风险揭示",
        "招募说明书 > 风险揭示 > 无正文标题 > 更深标题",
    ]
    assert sections[1]["heading_line"] == "### 申购费"
    assert sections[1]["body"] == "申购费率 1.5%。"
    assert sections[-1]["body"] == "深层正文。"


def test_no_heading_content_uses_zhengwen_path():
    md = "这是一段没有任何标题的正文内容，它应该被归入正文这个章节路径下面。"
    chunks = chunk_markdown(md, "doc-1", "a.md", {})
    assert len(chunks) == 1
    assert chunks[0]["section_path"] == "正文"
    assert chunks[0]["text"] == md


def test_headings_inside_code_fence_are_ignored():
    md = "# 真标题\n\n```\n# 假标题\n## 也是假的\n```\n\n正文。"
    sections = parse_sections(md)
    assert [s["section_path"] for s in sections] == ["真标题"]
    assert "# 假标题" in sections[0]["body"]


def test_section_paths_in_chunks_and_short_merge_keeps_previous_section_path():
    long_body = "本基金为债券型基金，其预期风险与预期收益高于货币市场基金，低于混合型基金和股票型基金。" * 4
    md = (
        "# 招募说明书\n\n总述内容。\n\n"
        "## 产品费率\n\n"
        "### 申购费\n\n" + long_body + "\n\n"
        "### 赎回费\n\n赎回费 0.5%。"
    )
    chunks = chunk_markdown(md, "doc-1", "a.md", META)
    paths = [c["section_path"] for c in chunks]
    assert paths[0] == "招募说明书"
    assert paths[1] == "招募说明书 > 产品费率 > 申购费"
    # the short 赎回费 section is merged into the previous chunk
    assert "赎回费 0.5%。" in chunks[1]["text"]
    assert chunks[1]["section_path"] == "招募说明书 > 产品费率 > 申购费"
    assert chunks[1]["char_count"] == len(chunks[1]["text"])


def test_long_section_split_with_overlap_and_limits():
    sentences = "".join(f"第{i}条：费率与风险提示说明，包含数字 {i}。" for i in range(120))
    md = "# 标题\n\n## 章节\n\n" + sentences
    chunks = chunk_markdown(md, "doc-1", "a.md", {}, chunk_size=200, chunk_overlap=40, chunk_max_size=300)
    assert len(chunks) >= 4
    bodies = []
    for c in chunks:
        assert c["char_count"] == len(c["text"])
        assert c["text"].startswith("## 章节\n")
        assert len(c["text"]) <= 200  # heading + body <= CHUNK_SIZE
        assert c["section_path"] == "标题 > 章节"
        bodies.append(body_of(c["text"], "## 章节"))
    # all content preserved in order (allowing overlap duplicates)
    assert "第0条" in bodies[0]
    assert "第119条" in bodies[-1]
    for prev, nxt in zip(bodies, bodies[1:]):
        # next chunk starts with an overlap taken from the tail of the previous chunk
        assert nxt[:10] in prev
        assert len(nxt) <= 200 - len("## 章节\n")


def test_hard_cut_when_no_punctuation():
    text = "字" * 900
    md = "# T\n\n## H\n\n" + text
    chunks = chunk_markdown(md, "d", "a.md", {}, chunk_size=300, chunk_overlap=0, chunk_max_size=400)
    assert all(len(c["text"]) <= 400 for c in chunks)
    joined = "".join(body_of(c["text"], "## H") for c in chunks)
    assert joined.count("字") == 900


def test_oversized_pipe_table_split_by_rows_with_repeated_header():
    rows = [f"| 费用项目{i} | {i}.50% | 说明文字说明文字说明文字说明文字说明文字{i} |" for i in range(40)]
    table = "\n".join(["| 费用类型 | 费率 | 备注 |", "| --- | --- | --- |", *rows])
    md = "# 文档\n\n## 费率表\n\n" + table
    chunks = chunk_markdown(md, "doc-1", "a.md", META)
    assert len(chunks) >= 2
    seen_rows: list[str] = []
    for c in chunks:
        assert len(c["text"]) <= 1200
        assert c["section_path"] == "文档 > 费率表"
        body = body_of(c["text"], "## 费率表")
        lines = body.split("\n")
        assert lines[0] == "| 费用类型 | 费率 | 备注 |"
        assert lines[1] == "| --- | --- | --- |"
        seen_rows.extend(lines[2:])
    assert seen_rows == rows  # no row lost, no duplicates, order preserved


def test_small_pipe_table_not_split():
    table = "| 项目 | 数值 |\n| --- | --- |\n| 管理费 | 0.30% |\n| 托管费 | 0.07% |"
    md = "# 文档\n\n## 费率\n\n" + table
    chunks = chunk_markdown(md, "doc-1", "a.md", META)
    assert len(chunks) == 1
    assert "| 管理费 | 0.30% |" in chunks[0]["text"]
    assert "| 托管费 | 0.07% |" in chunks[0]["text"]


def test_oversized_html_table_split_by_tr_with_wrapper():
    rows = [
        f"<tr><td>行{i}</td><td>内容内容内容内容内容内容内容内容内容内容内容内容{i}</td></tr>"
        for i in range(30)
    ]
    html = "<table>\n" + "\n".join(rows) + "\n</table>"
    md = "# 文档\n\n## 资产配置\n\n" + html
    chunks = chunk_markdown(md, "doc-1", "a.md", META)
    assert len(chunks) >= 2
    all_rows: list[str] = []
    for c in chunks:
        assert len(c["text"]) <= 1200
        body = body_of(c["text"], "## 资产配置")
        assert body.startswith("<table")
        assert body.endswith("</table>")
        assert body.count("<tr>") == body.count("</tr>")
        all_rows.extend(line for line in body.split("\n") if line.startswith("<tr>"))
    assert all_rows == rows


def test_image_reference_line_is_preserved():
    filler = "本基金的投资组合比例与风险收益特征说明。" * 12
    md = f"# 文档\n\n## 图表\n\n{filler}\n\n![资产配置图](images/abc.png)\n\n{filler}"
    chunks = chunk_markdown(md, "doc-1", "a.md", {}, chunk_size=300, chunk_overlap=40, chunk_max_size=400)
    assert any("![资产配置图](images/abc.png)" in c["text"] for c in chunks)
    assert all(len(c["text"]) <= 400 for c in chunks)


def test_short_chunk_merged_into_previous_and_first_not_merged_backwards():
    md = "# 文档标题\n\n## 一\n\n短内容甲。\n\n## 二\n\n短内容乙。"
    chunks = chunk_markdown(md, "doc-1", "a.md", {})
    assert len(chunks) == 1
    assert "短内容甲。" in chunks[0]["text"] and "短内容乙。" in chunks[0]["text"]
    assert chunks[0]["section_path"] == "文档标题 > 一"


def test_short_chunks_not_merged_when_exceeding_chunk_size():
    md = "# 文档\n\n## 一\n\n短内容甲。\n\n## 二\n\n短内容乙。"
    chunks = chunk_markdown(md, "doc-1", "a.md", {}, chunk_size=10, chunk_overlap=0, chunk_max_size=10)
    assert len(chunks) == 2
    assert chunks[0]["section_path"] == "文档 > 一"
    assert chunks[1]["section_path"] == "文档 > 二"


def test_chunk_fields_ids_and_metadata():
    rows = "\n".join(f"| 项目{i} | {i}.5% | 说明文字说明文字说明文字说明文字说明文字说明文字{i} |" for i in range(30))
    md = "# 文档\n\n## 表格\n\n| 名称 | 数值 | 备注 |\n| --- | --- | --- |\n" + rows
    now = datetime(2026, 12, 21, 8, 0, 0, tzinfo=timezone.utc)
    chunks = chunk_markdown(md, "abc123", "原名.pdf", META, now=now)
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))
    for i, c in enumerate(chunks):
        assert c["_id"] == f"abc123:{i:04d}"
        assert c["doc_id"] == "abc123"
        assert c["char_count"] == len(c["text"])
        assert c["product_name"] == "测试产品"
        assert c["product_type"] == "固收类"
        assert c["risk_level"] == "R2"
        assert c["source_type"] == "fund_summary"
        assert c["effective_date"] == "2026-06-26"
        assert c["filename"] == "原名.pdf"
        assert c["title"] == "测试文档"
        assert c["created_at"] == now
        assert set(c.keys()) == {
            "_id",
            "doc_id",
            "chunk_index",
            "text",
            "char_count",
            "section_path",
            "product_name",
            "product_type",
            "risk_level",
            "source_type",
            "effective_date",
            "filename",
            "title",
            "created_at",
        }


def test_empty_markdown_or_headings_only_raises_empty_content():
    with pytest.raises(ImportPipelineError) as ei:
        chunk_markdown("", "d", "a.md", {})
    assert ei.value.code == EMPTY_CONTENT
    with pytest.raises(ImportPipelineError) as ei2:
        chunk_markdown("# 只有标题\n\n## 子标题\n", "d", "a.md", {})
    assert ei2.value.code == EMPTY_CONTENT


def test_chunk_node_uses_settings_and_emits_progress(monkeypatch):
    monkeypatch.setattr(d_chunk.settings, "CHUNK_SIZE", 120)
    monkeypatch.setattr(d_chunk.settings, "CHUNK_OVERLAP", 20)
    monkeypatch.setattr(d_chunk.settings, "CHUNK_MAX_SIZE", 200)
    md = "# T\n\n## S\n\n" + "这是一个用于测试分块节点参数读取的句子，长度足够。" * 10
    events = []
    state = {"doc_id": "d1", "filename": "f.md", "cleaned_md": md, "metadata": META, "warnings": []}
    out = d_chunk.chunk_node(state, lambda s, p, m: events.append((s, p, m)))
    assert events == [("chunking", 50, "正在按章节结构分块")]
    assert len(out["chunks"]) >= 2
    assert all(len(c["text"]) <= 200 for c in out["chunks"])
    assert out["chunks"][0]["_id"] == "d1:0000"
