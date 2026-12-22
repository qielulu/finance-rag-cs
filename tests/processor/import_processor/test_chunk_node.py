"""Offline tests for nodes.d_chunk."""

from __future__ import annotations

import json
import re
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


def test_section_paths_in_chunks_and_cross_section_short_chunk_not_merged():
    long_body = "本基金为债券型基金，其预期风险与预期收益高于货币市场基金，低于混合型基金和股票型基金。" * 4
    md = (
        "# 招募说明书\n\n总述内容。\n\n"
        "## 产品费率\n\n"
        "### 申购费\n\n" + long_body + "\n\n"
        "### 赎回费\n\n赎回费 0.5%。"
    )
    chunks = chunk_markdown(md, "doc-1", "a.md", META)
    paths = [c["section_path"] for c in chunks]
    # O5: short 赎回费 section stays its own chunk; it must NOT be merged into the
    # previous (different section_path) chunk, which would cause section metadata drift.
    assert paths == [
        "招募说明书",
        "招募说明书 > 产品费率 > 申购费",
        "招募说明书 > 产品费率 > 赎回费",
    ]
    assert "赎回费 0.5%。" not in chunks[1]["text"]
    assert "### 赎回费" not in chunks[1]["text"]
    assert chunks[2]["text"] == "### 赎回费\n赎回费 0.5%。"
    assert chunks[2]["char_count"] == len(chunks[2]["text"])
    # the first short chunk is never merged backwards
    assert chunks[0]["text"] == "# 招募说明书\n总述内容。"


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


def test_cross_section_short_chunks_not_merged_and_keep_own_section_paths():
    md = "# 文档标题\n\n## 一\n\n短内容甲。\n\n## 二\n\n短内容乙。"
    chunks = chunk_markdown(md, "doc-1", "a.md", {})
    # O5: different section_path -> no merge (previously merged into one chunk with a stale path)
    assert len(chunks) == 2
    assert chunks[0]["text"] == "## 一\n短内容甲。"
    assert chunks[0]["section_path"] == "文档标题 > 一"
    assert chunks[1]["text"] == "## 二\n短内容乙。"
    assert chunks[1]["section_path"] == "文档标题 > 二"
    assert [c["chunk_index"] for c in chunks] == [0, 1]
    assert all(c["char_count"] == len(c["text"]) for c in chunks)


def test_same_section_short_chunk_still_merges_into_previous():
    # A long paragraph + a table + a short trailing text in the SAME section:
    # the table becomes its own chunk and the short trailing chunk (< 120 chars)
    # shares the same section_path, so it is merged into the previous chunk.
    p1 = "费率说明段落" * 46  # 276 chars
    table = "| 项目 | 数值 |\n| --- | --- |\n| 管理费 | 0.30% |"
    md = f"# 文档\n\n## 费用\n\n{p1}\n\n{table}\n\n短结尾。"
    chunks = chunk_markdown(md, "doc-1", "a.md", {}, chunk_size=300, chunk_overlap=0, chunk_max_size=400)
    assert len(chunks) == 2
    assert chunks[0]["section_path"] == "文档 > 费用"
    assert chunks[1]["section_path"] == "文档 > 费用"
    assert chunks[0]["text"] == "## 费用\n" + p1
    assert "| 管理费 | 0.30% |" in chunks[1]["text"]
    assert chunks[1]["text"].endswith("短结尾。")
    assert len(chunks[0]["text"]) <= 300
    assert len(chunks[1]["text"]) <= 300
    assert chunks[1]["char_count"] == len(chunks[1]["text"])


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


# --------------------------------------------------------------------- O5: lossless oversized tables
def _pipe_rows_from_chunks(chunks, heading_line: str, header_line: str):
    """Parse pipe-table chunks; returns reconstructed logical rows (continuation rows merged)."""
    rows: list[dict] = []
    for c in chunks:
        lines = c["text"].split("\n")
        assert lines[0] == heading_line
        assert lines[1] == header_line
        assert len(lines) >= 3 and d_chunk._PIPE_SEP_RE.match(lines[2])
        for ln in lines[3:]:
            # every emitted line must be a syntactically valid pipe row
            assert ln.startswith("|") and ln.endswith("|"), ln[:60]
            cells = d_chunk._split_pipe_cells(ln)
            if cells and cells[0].startswith(d_chunk.PIPE_CONT_MARK):
                assert rows, "continuation row cannot appear before any data row"
                rows[-1]["cont_rows"] += 1
                rows[-1]["cells"].extend(cells[1:])
            else:
                rows.append({"cells": list(cells), "cont_rows": 0})
    return rows


def _html_rows_from_chunks(chunks, heading_line: str):
    """Parse HTML-table chunks; returns rows ``{"cells": [...], "continued": bool}`` (merged)."""
    rows: list[dict] = []
    for c in chunks:
        lines = c["text"].split("\n")
        assert lines[0] == heading_line
        body = "\n".join(lines[1:])
        assert body.startswith("<table") and body.endswith("</table>")
        assert len(re.findall(r"<tr\b", body)) == body.count("</tr>")
        assert len(re.findall(r"<td\b", body)) == body.count("</td>")
        assert body.count("<table") == 1 and body.count("</table>") == 1
        for tr in re.findall(r"<tr\b[^>]*>.*?</tr>", body, re.S):
            tds = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S)
            continued = 'data-continued="true"' in tr
            if continued:
                assert rows, "continuation <tr> cannot appear before any data row"
                rows[-1]["cells"].extend(tds)
                rows[-1]["cont_rows"] += 1
            else:
                rows.append({"cells": list(tds), "cont_rows": 0})
    return rows


def test_oversized_pipe_table_single_overlong_rows_lossless_and_valid():
    heading = "## 费率表"
    header_line = "| 项目 | 第一列 | 第二列 |"
    long_cell = "超长内容起点" + "".join(f"段{j:03d}" for j in range(120)) + "超长内容终点"
    many_cells = [f"单元{j:03d}" for j in range(100)]
    rows = [
        "| 普通A | 1.00% | 说明 |",
        f"| 超长行 | {long_cell} | 尾部标识 |",
        "| 多列行 | " + " | ".join(many_cells) + " |",
        "| 末行 | 0.50% | 末行结尾 |",
    ]
    table = "\n".join([header_line, "| --- | --- | --- |", *rows])
    md = f"# 文档\n\n{heading}\n\n{table}"
    warns: list[str] = []
    chunks = chunk_markdown(
        md, "doc-1", "a.md", META, chunk_size=300, chunk_overlap=0, chunk_max_size=400, warnings=warns
    )
    assert warns == []  # everything fits within CHUNK_MAX_SIZE; nothing truncated or oversize
    assert len(chunks) >= 3
    assert all(c["section_path"] == "文档 > 费率表" for c in chunks)
    assert all(c["char_count"] == len(c["text"]) <= 400 for c in chunks)
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))

    parsed = _pipe_rows_from_chunks(chunks, heading, header_line)
    assert len(parsed) == 4
    # normal row intact
    assert parsed[0]["cells"] == ["普通A", "1.00%", "说明"] and parsed[0]["cont_rows"] == 0
    # single oversized cell: split into continuation rows that repeat （续）<首列>
    long_row = parsed[1]
    assert long_row["cont_rows"] >= 1
    assert long_row["cells"][0] == "超长行"
    assert long_row["cells"][-1] == "尾部标识"
    assert "".join(long_row["cells"][1:-1]) == long_cell  # lossless reconstruction
    # multi-cell row split on cell boundaries: all cells preserved in order
    multi_row = parsed[2]
    assert multi_row["cont_rows"] >= 1
    assert multi_row["cells"] == ["多列行", *many_cells]
    assert parsed[3]["cells"] == ["末行", "0.50%", "末行结尾"]
    # all continuation rows carry the row-start identifier marker
    cont_lines = [
        ln
        for c in chunks
        for ln in c["text"].split("\n")[3:]
        if (d_chunk._split_pipe_cells(ln) or [""])[0].startswith("（续）超长行")
        or (d_chunk._split_pipe_cells(ln) or [""])[0].startswith("（续）多列行")
    ]
    assert cont_lines
    assert all(ln.startswith("| （续）") and ln.endswith("|") for ln in cont_lines)


def test_oversized_html_table_single_overlong_rows_lossless_and_valid():
    heading = "## 资产配置"
    long_inner = "超长HTML起点" + "".join(f"<b>条{j:03d}</b>" for j in range(40)) + "超长HTML终点"
    many_cells = [f"<td>单元{j:03d}</td>" for j in range(50)]
    table = "\n".join(
        [
            "<table>",
            "<tr><td>行0</td><td>内容0</td></tr>",
            "<tr><td>行1</td><td>内容1</td></tr>",
            f"<tr><td>超长行</td><td>{long_inner}</td><td>尾部格</td></tr>",
            "<tr><td>多列行</td>" + "".join(many_cells) + "</tr>",
            "<tr><td>末行</td><td>末行结尾HTML_LAST</td></tr>",
            "</table>",
        ]
    )
    md = f"# 文档\n\n{heading}\n\n{table}"
    warns: list[str] = []
    chunks = chunk_markdown(
        md, "doc-1", "a.md", META, chunk_size=300, chunk_overlap=0, chunk_max_size=400, warnings=warns
    )
    assert warns == []
    assert len(chunks) >= 4
    assert all(c["section_path"] == "文档 > 资产配置" for c in chunks)
    assert all(c["char_count"] == len(c["text"]) <= 400 for c in chunks)

    parsed = _html_rows_from_chunks(chunks, heading)
    assert len(parsed) == 5
    assert parsed[0]["cells"] == ["行0", "内容0"]
    assert parsed[1]["cells"] == ["行1", "内容1"]
    long_row = parsed[2]
    assert long_row["cont_rows"] >= 1
    assert long_row["cells"][0] == "超长行"
    assert long_row["cells"][-1] == "尾部格"
    reconstructed = "".join(long_row["cells"][1:-1])
    assert reconstructed == long_inner  # lossless, nested tags intact
    for frag in long_row["cells"][1:-1]:
        # fragments never cut inside a tag: every <b> is closed in the same fragment
        assert frag.count("<b>") == frag.count("</b>")
    multi_row = parsed[3]
    assert multi_row["cont_rows"] >= 1
    assert multi_row["cells"] == ["多列行", *[f"单元{j:03d}" for j in range(50)]]
    assert parsed[4]["cells"] == ["末行", "末行结尾HTML_LAST"]
    # chunk must contain an HTML continuation marker
    assert any('data-continued="true"' in c["text"] for c in chunks)


def test_oversized_pipe_header_kept_whole_with_structured_warning_not_truncated():
    # Header itself is larger than CHUNK_MAX_SIZE: physically impossible to repeat the full
    # header within the limit, so content is kept whole and a structured warning is recorded.
    col_a = "列一" * 60
    col_b = "列二" * 60
    header_line = f"| {col_a} | {col_b} |"
    rows = ["| 值1 | 值2 |", "| 值3 | 值4 |"]
    md = "# T\n\n## S\n\n" + "\n".join([header_line, "| --- | --- |", *rows])
    warns: list[str] = []
    chunks = chunk_markdown(
        md, "d", "f.md", {}, chunk_size=200, chunk_overlap=0, chunk_max_size=250, warnings=warns
    )
    assert len(chunks) == 2
    for c in chunks:
        assert len(c["text"]) > 250  # oversize kept, not truncated
        assert c["char_count"] == len(c["text"])
        assert c["section_path"] == "T > S"
        assert c["text"].startswith("## S\n| " + col_a[:4])
        assert c["text"].endswith("|")  # row not cut mid-cell
        # full header (+ separator) is repeated in every chunk
        assert col_a in c["text"] and col_b in c["text"]
        assert "| --- | --- |" in c["text"]
    joined = "\n".join(c["text"] for c in chunks)
    for cell in ("值1", "值2", "值3", "值4"):
        assert cell in joined
    assert len(warns) == len(chunks)
    for idx, (c, w) in enumerate(zip(chunks, warns)):
        assert w.startswith("CHUNK_OVERSIZE_TABLE ")
        payload = json.loads(w[len("CHUNK_OVERSIZE_TABLE ") :])
        assert payload["code"] == "CHUNK_OVERSIZE_TABLE"
        assert payload["chunk_index"] == idx
        assert payload["section_path"] == "T > S"
        assert payload["char_count"] == c["char_count"]
        assert payload["chunk_max_size"] == 250
        assert payload["excess_chars"] == c["char_count"] - 250
        assert "不截断" in payload["reason"]
    # chunk ids / indices / char_count stay consistent
    assert [c["chunk_index"] for c in chunks] == [0, 1]
    assert [c["_id"] for c in chunks] == ["d:0000", "d:0001"]


def test_oversized_html_row_with_huge_cell_tags_kept_whole_with_warning():
    # <td style="…"> is itself bigger than the limit: fragments cannot fit CHUNK_MAX_SIZE.
    style = ' style="' + "padding:0;border:1px solid #ccc;" * 8 + '"'
    row = f"<tr><td{style}>内容甲乙丙丁</td></tr>"
    md = "# H\n\n## S\n\n<table>\n" + row + "\n</table>"
    warns: list[str] = []
    chunks = chunk_markdown(
        md, "d", "f.md", {}, chunk_size=80, chunk_overlap=0, chunk_max_size=100, warnings=warns
    )
    assert len(chunks) >= 2
    assert any(len(c["text"]) > 100 for c in chunks)  # kept whole, not clamped to max_size
    joined = "\n".join(c["text"] for c in chunks)
    for ch in "内容甲乙丙丁":
        assert ch in joined
    for c in chunks:
        body = c["text"].split("\n", 1)[1]
        assert body.startswith("<table>") and body.endswith("</table>")
        assert c["text"].count("<tr") == c["text"].count("</tr>")
        assert c["text"].count("<td") == c["text"].count("</td>")
        assert style in c["text"]  # cell tag never cut
        assert c["char_count"] == len(c["text"])
    assert warns and all(w.startswith("CHUNK_OVERSIZE_TABLE ") for w in warns)
    payload = json.loads(warns[0][len("CHUNK_OVERSIZE_TABLE ") :])
    assert payload["char_count"] > 100
    assert payload["excess_chars"] == payload["char_count"] - 100


def test_oversized_pipe_table_chunk_not_clamped_and_warning_flows_through_chunk_node(monkeypatch):
    col = "超长列名" * 40
    header_line = f"| {col} | B |"
    table = "\n".join([header_line, "| --- | --- |", "| 值A | 值B |"])
    md = f"# T\n\n## S\n\n{table}"
    monkeypatch.setattr(d_chunk.settings, "CHUNK_SIZE", 120)
    monkeypatch.setattr(d_chunk.settings, "CHUNK_OVERLAP", 0)
    monkeypatch.setattr(d_chunk.settings, "CHUNK_MAX_SIZE", 150)
    state = {
        "doc_id": "d9",
        "filename": "f.md",
        "cleaned_md": md,
        "metadata": META,
        "warnings": [],
    }
    events: list = []
    out = d_chunk.chunk_node(state, lambda s, p, m: events.append((s, p, m)))
    chunks = out["chunks"]
    assert events == [("chunking", 50, "正在按章节结构分块")]
    assert out["warnings"] is state["warnings"]  # same list object (state carries the warnings)
    assert len(chunks) == 1
    c = chunks[0]
    assert c["char_count"] == len(c["text"]) > 150  # not truncated by a final clamp
    assert col in c["text"] and "值A" in c["text"] and "值B" in c["text"]
    assert c["text"].endswith("| 值A | 值B |")
    assert c["_id"] == "d9:0000" and c["chunk_index"] == 0
    assert len(state["warnings"]) == 1
    w = state["warnings"][0]
    assert w.startswith("CHUNK_OVERSIZE_TABLE ")
    payload = json.loads(w[len("CHUNK_OVERSIZE_TABLE ") :])
    assert {
        "code",
        "chunk_index",
        "section_path",
        "char_count",
        "chunk_max_size",
        "excess_chars",
        "reason",
    } <= set(payload.keys())
    assert payload["chunk_index"] == 0
    assert payload["char_count"] == c["char_count"]
    assert payload["chunk_max_size"] == 150
