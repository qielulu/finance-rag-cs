"""Node d_chunk (stage ``chunking``): structure-aware Markdown chunking.

* Heading stack -> ``section_path`` (" > " joined); no-heading content -> "正文".
* Sections longer than ``CHUNK_SIZE`` are split recursively (blank-line paragraphs ->
  single newlines -> sentence-ending punctuation -> hard cut) with ``CHUNK_OVERLAP``
  characters of overlap between adjacent text chunks.
* Pipe tables and HTML tables are protected as whole blocks; oversized tables are
  split by row with the header (or ``<table>``/``</table>`` wrapper) repeated.
* Oversized single rows/cells are split losslessly:
    - pipe rows stay valid pipe rows; continuation rows are marked ``（续）<行首单元格>``
      and every table chunk repeats the table header (+ separator) line;
    - HTML rows stay wrapped in ``<table>…</table>``; continuation ``<tr>`` rows carry
      ``data-continued="true"`` and oversized cells are split into complete ``<td>``
      fragments without cutting tags.
  Content is never silently truncated. If a piece physically cannot fit in
  ``CHUNK_MAX_SIZE`` (e.g. an oversized table header or a fragment within oversized
  tags), the full content is kept and a structured ``CHUNK_OVERSIZE*`` warning is
  recorded in ``state["warnings"]`` and logged.
* Short chunks (< 120 chars) are merged into the previous chunk only when they share
  the same ``section_path`` and the result fits in ``CHUNK_SIZE`` (cross-section
  merging is not allowed: it would cause section metadata drift).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from config.settings import settings
from processor.import_processor.errors import EMPTY_CONTENT, ImportPipelineError
from processor.import_processor.state import ImportState, ProgressCb, ensure_warnings
from utils.logger import get_logger

logger = get_logger(__name__)

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_PIPE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_SENTENCE_RE = re.compile(r"[^。！？；!?;]*[。！？；!?;]+|[^。！？；!?;]+$")
_HTML_TR_RE = re.compile(r"<tr\b[^>]*>.*?</tr>", re.IGNORECASE | re.DOTALL)
_HTML_OPEN_RE = re.compile(r"<table\b[^>]*>", re.IGNORECASE)
_HTML_TR_OPEN_RE = re.compile(r"^<tr\b[^>]*>", re.IGNORECASE)
_HTML_CELL_RE = re.compile(r"<t[dh]\b[^>]*>.*?</t[dh]>", re.IGNORECASE | re.DOTALL)
_HTML_CELL_PARTS_RE = re.compile(r"^<(t[dh])\b([^>]*)>(.*)</\1\s*>$", re.IGNORECASE | re.DOTALL)

SHORT_CHUNK_CHARS = 120
SENTENCE_PUNCT = "。！？；!?;"
OVERLAP_BREAK_CHARS = "。！？；!?;\n，,"
PIPE_CONT_MARK = "（续）"
HTML_CONT_ATTR = ' data-continued="true"'
OVERSIZE_TABLE_REASON = "表格（表头/单行/单元格）在 CHUNK_MAX_SIZE 内无法继续安全拆分，已保留全部内容不截断"
OVERSIZE_TEXT_REASON = "文本块超过 CHUNK_MAX_SIZE，已保留全部内容不截断"


# --------------------------------------------------------------------- sections
def parse_sections(markdown: str) -> list[dict[str, str]]:
    """Split Markdown into ``{heading_line, section_path, body}`` sections (fence-aware)."""
    sections: list[dict[str, str]] = []
    stack: list[tuple[int, str]] = []
    cur_heading = ""
    cur_path = "正文"
    cur_body: list[str] = []
    fence: str | None = None

    def flush() -> None:
        body = "\n".join(cur_body).strip("\n").strip()
        if body:
            sections.append({"heading_line": cur_heading, "section_path": cur_path, "body": body})

    for raw_line in (markdown or "").split("\n"):
        fm = _FENCE_RE.match(raw_line)
        if fm:
            fence = None if fence else fm.group(1)
            cur_body.append(raw_line.rstrip())
            continue
        if fence is None:
            hm = _HEADING_RE.match(raw_line.strip())
            if hm:
                flush()
                level = len(hm.group(1))
                text = hm.group(2).strip()
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, text))
                cur_heading = raw_line.strip()
                cur_path = " > ".join(t for _, t in stack) if stack else "正文"
                cur_body = []
                continue
        cur_body.append(raw_line.rstrip())
    flush()
    return sections


# --------------------------------------------------------------------- tokenizer
def _tokenize_blocks(body: str) -> list[tuple[str, str]]:
    """Split a section body into ordered ``("text"|"table", text)`` blocks."""
    lines = body.split("\n")
    blocks: list[tuple[str, str]] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("|"):
            j = i
            while j < n and lines[j].strip().startswith("|"):
                j += 1
            blocks.append(("table", "\n".join(lines[i:j])))
            i = j
            continue
        if "<table" in line.lower():
            j = i
            while j < n and "</table>" not in lines[j].lower():
                j += 1
            j = min(j, n - 1)
            blocks.append(("table", "\n".join(lines[i : j + 1])))
            i = j + 1
            continue
        j = i
        while j < n and not lines[j].strip().startswith("|") and "<table" not in lines[j].lower():
            j += 1
        text = "\n".join(lines[i:j]).strip("\n")
        if text.strip():
            blocks.append(("text", text))
        i = j
    return blocks


# --------------------------------------------------------------------- text splitting
def _hard_cut(text: str, max_len: int) -> list[str]:
    max_len = max(1, max_len)
    return [text[i : i + max_len] for i in range(0, len(text), max_len)]


def _split_by_sentences(text: str, max_len: int) -> list[str]:
    if len(text) <= max_len:
        return [text] if text.strip() else []
    sentences = [s for s in _SENTENCE_RE.findall(text) if s]
    if len(sentences) > 1:
        out: list[str] = []
        for s in sentences:
            if len(s) <= max_len:
                if s.strip():
                    out.append(s)
            else:
                out.extend(_hard_cut(s, max_len))
        return out
    return _hard_cut(text, max_len)


def _split_by_lines(text: str, max_len: int) -> list[str]:
    if len(text) <= max_len:
        return [text] if text.strip() else []
    lines = text.split("\n")
    if len(lines) > 1:
        out: list[str] = []
        for ln in lines:
            out.extend(_split_by_sentences(ln, max_len))
        return out
    return _split_by_sentences(text, max_len)


def split_text_recursive(text: str, max_len: int) -> list[str]:
    """Split text into units <= ``max_len``: paragraphs -> lines -> sentences -> hard cut."""
    text = (text or "").strip("\n")
    if not text.strip():
        return []
    if len(text) <= max_len:
        return [text]
    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(paragraphs) > 1:
        out: list[str] = []
        for p in paragraphs:
            out.extend(_split_by_lines(p.strip("\n"), max_len))
        return out
    return _split_by_lines(text, max_len)


# --------------------------------------------------------------------- tables
# ---- pipe tables -----------------------------------------------------------
def _split_pipe_cells(row: str) -> list[str]:
    """Split a pipe-table row into trimmed cell strings (handles ``\\|`` escapes)."""
    s = (row or "").strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells = re.split(r"(?<!\\)\|", s)
    return [c.strip() for c in cells]


def _render_pipe_row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _pipe_continuation_prefix(rid: str) -> list[str]:
    """Continuation marker + repeated row-start identifier (first cell when short enough)."""
    rid = (rid or "").strip()
    if rid and len(rid) <= 24:
        return [f"{PIPE_CONT_MARK}{rid}"]
    return [PIPE_CONT_MARK]


def _split_pipe_row_into_pieces(cells: list[str], budget: int) -> list[str]:
    """Split one oversized pipe row into valid pipe rows without losing content.

    * Multi-cell rows are split on cell boundaries; continuation rows start with
      ``（续）<首列>`` (the row-start identifier) followed by the remaining cells.
    * A single oversized cell is split into character segments; each segment is a
      complete ``| … |`` cell in its own continuation row.
    * Concatenating the content cells of the pieces (dropping the repeated
      ``（续）…`` prefix cells) restores the original row's cells in order.
    """
    budget = max(1, budget)
    rid = cells[0].strip() if cells else ""
    queue = list(cells)
    pieces: list[str] = []
    first_piece = True
    while queue:
        prefix = [] if first_piece else _pipe_continuation_prefix(rid)
        placed: list[str] = list(prefix)
        has_content = False
        piece_done = False
        while queue and not piece_done:
            cell = queue[0]
            if len(_render_pipe_row(placed + [cell])) <= budget:
                placed.append(cell)
                has_content = True
                queue.pop(0)
                continue
            if has_content:
                break  # close this piece; the cell starts the next continuation piece
            # Only the continuation prefix is placed so far: split the cell.
            room = budget - len(_render_pipe_row(placed + [""]))
            if room < 1:
                room = 1  # physically impossible to fit; keep content, warning raised later
            frag, rest = cell[:room], cell[room:]
            placed.append(frag)
            has_content = True
            piece_done = True
            if rest:
                queue[0] = rest
            else:
                queue.pop(0)
        if has_content:
            pieces.append(_render_pipe_row(placed))
            first_piece = False
        else:  # pragma: no cover - defensive (room >= 1 always places a fragment)
            pieces.append(_render_pipe_row(prefix + [""]))
            first_piece = False
            queue.pop(0)
    return pieces or [_render_pipe_row([""])]


def _split_pipe_table(text: str, seg_max: int) -> list[str]:
    """Split an oversized pipe table into pieces that each repeat the header (+ separator)."""
    lines = [ln for ln in text.split("\n") if ln.strip()]
    if not lines:
        return []
    if len(lines) >= 2 and _PIPE_SEP_RE.match(lines[1]):
        header = lines[0] + "\n" + lines[1]
        rows = lines[2:]
    else:
        header = lines[0]
        rows = lines[1:]
    if not rows:
        return [header]  # keep the full header even if it alone exceeds seg_max (warning later)

    budget = seg_max - len(header) - 1  # max length of one row alongside the header
    logical_rows: list[str] = []
    for row in rows:
        if len(header) + 1 + len(row) <= seg_max or budget <= 0:
            logical_rows.append(row)
        else:
            logical_rows.extend(_split_pipe_row_into_pieces(_split_pipe_cells(row), budget))

    pieces: list[str] = []
    cur: list[str] = []
    cur_len = len(header)
    for row in logical_rows:
        add = 1 + len(row)
        if cur and cur_len + add > seg_max:
            pieces.append(header + "\n" + "\n".join(cur))
            cur = []
            cur_len = len(header)
        cur.append(row)
        cur_len += add
    if cur:
        pieces.append(header + "\n" + "\n".join(cur))
    if not pieces:
        pieces.append(header)
    return pieces


# ---- HTML tables -----------------------------------------------------------
def _mark_tr_continued(open_tag: str) -> str:
    """Return a ``<tr>`` open tag carrying the continuation marker attribute."""
    if "data-continued" in open_tag.lower():
        return open_tag
    if open_tag.endswith("/>"):
        return open_tag[:-2] + HTML_CONT_ATTR + "/>"
    return open_tag[:-1] + HTML_CONT_ATTR + ">"


def _safe_html_cut(content: str, start: int, end: int, n: int) -> int:
    """Return the furthest cut <= end (and > start when possible) outside tags/entities.

    Prefers positions where inline elements opened after ``start`` are also closed
    (nesting depth 0), so every fragment keeps its inline markup balanced.
    """
    i = start
    depth = 0
    safe: int | None = None
    while i < end:
        ch = content[i]
        if ch == "<":
            j = content.find(">", i, end)
            if j == -1:
                # A tag crosses the cut position: never leave an element opened after
                # ``start`` unclosed — prefer the last balanced cut.
                if safe is not None and safe > start:
                    return safe
                return i if i > start else end
            if i + 1 < n and content[i + 1] == "/":
                depth = max(0, depth - 1)
            elif i + 1 < n and content[i + 1] not in "!?" and not content[i:j].endswith("/"):
                depth += 1
            i = j + 1
            if depth == 0:
                safe = i
            continue
        if ch == "&":
            semi = content.find(";", i, min(n, i + 12))
            if semi == -1 or semi >= end:
                if safe is not None and safe > start:
                    return safe
                return i if i > start else end
            i = semi + 1
            if depth == 0:
                safe = i
            continue
        i += 1
        if depth == 0:
            safe = i
    if safe is not None and safe > start:
        return safe
    return end


def _split_html_content(content: str, room: int) -> list[str]:
    """Cut HTML cell text into chunks of <= room chars without cutting inside tags/entities."""
    room = max(1, room)
    if len(content) <= room:
        return [content]
    out: list[str] = []
    start = 0
    n = len(content)
    while start < n:
        end = min(n, start + room)
        if end < n:
            end = _safe_html_cut(content, start, end, n)
        if end <= start:  # pragma: no cover - defensive
            end = min(n, start + room)
        out.append(content[start:end])
        start = end
    return out


def _split_html_cell(cell: str, max_len: int) -> list[str]:
    """Split one ``<td>/<th>`` into complete cells each <= max_len (content lossless)."""
    m = _HTML_CELL_PARTS_RE.match((cell or "").strip())
    if not m:
        return [cell]
    open_tag = f"<{m.group(1)}{m.group(2)}>"
    close_tag = f"</{m.group(1)}>"
    content = m.group(3)
    room = max_len - len(open_tag) - len(close_tag)
    if room >= len(content):
        return [cell]
    if room < 1:
        room = 1  # tags alone exceed max_len: keep 1-char fragments (oversize warning later)
    return [open_tag + frag + close_tag for frag in _split_html_content(content, room)]


def _split_html_tr(row: str, single_max: int) -> list[str]:
    """Split one oversized ``<tr>…</tr>`` into complete ``<tr>`` rows (no content loss).

    Continuation rows are marked with ``data-continued="true"``. Rows without
    ``<td>/<th>`` cells (or with non-cell text mixed in) are returned unchanged.
    """
    s = (row or "").strip()
    m = _HTML_TR_OPEN_RE.match(s)
    if not m or not s.lower().endswith("</tr>"):
        return [row]
    open_tag = s[: m.end()]
    close_tag = s[-5:]
    inner = s[m.end() : len(s) - 5]
    cells = _HTML_CELL_RE.findall(inner)
    if not cells:
        return [row]
    # Refuse to split if <tr> contains text outside td/th cells (would lose content).
    if re.sub(r"\s+", "", inner) != re.sub(r"\s+", "", "".join(cells)):
        return [row]

    cont_open = _mark_tr_continued(open_tag)
    room = single_max - max(len(open_tag), len(cont_open)) - len(close_tag)
    room = max(1, room)

    pieces: list[str] = []
    queue = list(cells)
    cur_open = open_tag
    cur_cells: list[str] = []
    cur_len = len(open_tag) + len(close_tag)

    def close_piece() -> None:
        nonlocal cur_open, cur_cells, cur_len
        if cur_cells:
            pieces.append(cur_open + "".join(cur_cells) + close_tag)
        cur_open = cont_open
        cur_cells = []
        cur_len = len(cont_open) + len(close_tag)

    while queue:
        cell = queue[0]
        if cur_len + len(cell) <= single_max:
            cur_cells.append(cell)
            cur_len += len(cell)
            queue.pop(0)
            continue
        if cur_cells:
            close_piece()  # try the cell on a fresh continuation row
            continue
        # No cell placed in this row yet and the cell alone exceeds single_max: split it.
        frags = _split_html_cell(cell, room)
        if len(frags) <= 1:
            # Cannot split (no td/th structure): keep the whole cell (oversize warning later).
            pieces.append(cur_open + cell + close_tag)
            queue.pop(0)
            cur_open = cont_open
            cur_len = len(cont_open) + len(close_tag)
            continue
        pieces.append(cur_open + frags[0] + close_tag)
        queue = frags[1:] + queue[1:]
        cur_open = cont_open
        cur_cells = []
        cur_len = len(cont_open) + len(close_tag)
    close_piece()
    return pieces or [row]


def _split_html_table(text: str, seg_max: int) -> list[str]:
    """Split an oversized HTML table into ``<table>…</table>`` pieces, preserving all rows."""
    m = _HTML_OPEN_RE.search(text)
    open_tag = m.group(0) if m else "<table>"
    inner_start = m.end() if m else 0
    close_idx = text.lower().rfind("</table>")
    has_close = close_idx != -1 and close_idx >= inner_start
    inner = text[inner_start:close_idx] if has_close else text[inner_start:]
    close_tag = "</table>"
    rows = _HTML_TR_RE.findall(inner)
    if not rows:
        # Arbitrary markup without <tr> rows cannot be split safely; keep it whole (lossless).
        stripped = text.strip()
        return [stripped] if stripped else []
    # Only wrapper tags/whitespace may remain outside <tr> rows; otherwise keep whole.
    residual = _HTML_TR_RE.sub("", inner)
    if re.sub(r"<[^>]+>", "", residual).strip():
        stripped = text.strip()
        return [stripped] if stripped else []

    base_len = len(open_tag) + len(close_tag) + 2  # open + newline + newline + close
    single_max = seg_max - base_len
    logical_rows: list[str] = []
    for row in rows:
        if len(row) <= single_max:
            logical_rows.append(row)
        else:
            logical_rows.extend(_split_html_tr(row, single_max))

    pieces: list[str] = []
    cur: list[str] = []
    cur_len = base_len
    for row in logical_rows:
        add = 1 + len(row)
        if cur and cur_len + add > seg_max:
            pieces.append(open_tag + "\n" + "\n".join(cur) + "\n" + close_tag)
            cur = []
            cur_len = base_len
        cur.append(row)
        cur_len += add
    if cur:
        pieces.append(open_tag + "\n" + "\n".join(cur) + "\n" + close_tag)
    return pieces or [open_tag + "\n" + inner.strip() + "\n" + close_tag]


def _prepare_elements(body: str, target: int, seg_max: int) -> list[tuple[str, str]]:
    elems: list[tuple[str, str]] = []
    for kind, text in _tokenize_blocks(body):
        if kind == "text":
            for unit in split_text_recursive(text, target):
                if unit.strip():
                    elems.append(("text", unit))
        else:
            if len(text) <= seg_max:
                elems.append(("table", text))
            else:
                splitter = _split_html_table if "<table" in text.lower() else _split_pipe_table
                for piece in splitter(text, seg_max):
                    if piece.strip():
                        elems.append(("table", piece))
    return elems


# --------------------------------------------------------------------- packing
def _overlap_tail(prev_text: str, overlap: int, max_overlap: int) -> str:
    n = min(overlap, max_overlap, len(prev_text))
    if n <= 0:
        return ""
    window = prev_text[-n:]
    for i, ch in enumerate(window):
        if i > n // 2:
            break
        if ch in OVERLAP_BREAK_CHARS:
            cand = window[i + 1 :].lstrip("\n")
            if len(cand) >= max(1, n // 4) and cand.strip():
                return cand
            break
    return window if window.strip() else ""


def _pack_elements(elems: list[tuple[str, str]], target: int, overlap: int) -> list[tuple[str, bool]]:
    """Pack elements into chunk bodies ``(text, is_table)`` each <= ``target`` (tables may exceed)."""
    bodies: list[tuple[str, bool]] = []
    cur_parts: list[str] = []
    cur_len = 0
    cur_has_table = False
    prev_text: str | None = None

    def flush() -> None:
        nonlocal cur_parts, cur_len, cur_has_table, prev_text
        if not cur_parts:
            return
        text = "\n".join(cur_parts).strip()
        had_table = cur_has_table
        cur_parts = []
        cur_len = 0
        cur_has_table = False
        if not text:
            return
        bodies.append((text, had_table))
        prev_text = None if had_table else text

    for kind, text in elems:
        if kind == "table":
            if cur_parts and cur_len + 1 + len(text) <= target:
                cur_parts.append(text)
                cur_len += 1 + len(text)
                cur_has_table = True
                continue
            if cur_parts:
                flush()
            stripped = text.strip()
            if stripped:
                bodies.append((stripped, True))
                prev_text = None
            continue

        if cur_parts and cur_len + 1 + len(text) > target:
            flush()
            ov = _overlap_tail(prev_text or "", overlap, max(0, target - len(text) - 1))
            if ov:
                cur_parts = [ov]
                cur_len = len(ov)
        sep = 1 if cur_parts else 0
        cur_parts.append(text)
        cur_len += sep + len(text)
    flush()
    return bodies


def _record_oversize_warning(
    warnings: list[str],
    idx: int,
    section_path: str,
    text: str,
    max_size: int,
    is_table: bool,
) -> None:
    """Record a structured warning + log line when a chunk cannot fit in CHUNK_MAX_SIZE."""
    code = "CHUNK_OVERSIZE_TABLE" if is_table else "CHUNK_OVERSIZE"
    payload = {
        "code": code,
        "chunk_index": idx,
        "section_path": section_path,
        "char_count": len(text),
        "chunk_max_size": max_size,
        "excess_chars": len(text) - max_size,
        "reason": OVERSIZE_TABLE_REASON if is_table else OVERSIZE_TEXT_REASON,
    }
    warning = f"{code} " + json.dumps(payload, ensure_ascii=False)
    warnings.append(warning)
    logger.warning("分块超限（已保留全部内容）: %s", warning)


# --------------------------------------------------------------------- main chunker
def chunk_markdown(
    markdown: str,
    doc_id: str,
    filename: str,
    metadata: dict[str, Any] | None = None,
    *,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
    chunk_max_size: int | None = None,
    now: datetime | None = None,
    warnings: list[str] | None = None,
) -> list[dict[str, Any]]:
    size = int(chunk_size if chunk_size is not None else settings.CHUNK_SIZE)
    overlap = int(chunk_overlap if chunk_overlap is not None else settings.CHUNK_OVERLAP)
    max_size = int(chunk_max_size if chunk_max_size is not None else settings.CHUNK_MAX_SIZE)
    size = max(1, min(size, max_size))
    overlap = max(0, min(overlap, size))
    meta = metadata or {}
    warn_list = warnings if warnings is not None else []

    raw_chunks: list[dict[str, Any]] = []
    for sec in parse_sections(markdown):
        heading = sec["heading_line"]
        body = sec["body"]
        path = sec["section_path"]
        full = f"{heading}\n{body}".strip() if heading else body.strip()
        if len(full) <= size:
            text = full.strip()  # size <= max_size, so no truncation can occur here
            if text:
                raw_chunks.append({"text": text, "section_path": path, "is_table": False})
            continue

        prefix_len = len(heading) + 1 if heading else 0
        seg_max = max(1, max_size - prefix_len)
        target = size - prefix_len
        if target < 100 or seg_max < 100:
            target = seg_max if seg_max >= 100 else max(1, seg_max)
        target = max(1, min(target, seg_max))

        elems = _prepare_elements(body, target, seg_max)
        for body_text, is_table in _pack_elements(elems, target, overlap):
            text = f"{heading}\n{body_text}" if heading else body_text
            text = text.strip()  # never truncate: oversize table pieces are kept whole + warned
            if text:
                raw_chunks.append({"text": text, "section_path": path, "is_table": bool(is_table)})

    # Short-chunk merge: only within the SAME section_path (and only when the combined
    # text with "\n" still fits in CHUNK_SIZE); cross-section short chunks stay separate
    # so section metadata never drifts.
    merge_limit = min(size, max_size)
    merged: list[dict[str, Any]] = []
    for item in raw_chunks:
        text = item["text"].strip()
        if not text:
            continue
        if (
            merged
            and merged[-1]["section_path"] == item["section_path"]
            and len(text) < SHORT_CHUNK_CHARS
            and len(merged[-1]["text"]) + 1 + len(text) <= merge_limit
        ):
            merged[-1]["text"] = merged[-1]["text"] + "\n" + text
            merged[-1]["is_table"] = bool(merged[-1]["is_table"] or item["is_table"])
        else:
            merged.append({"text": text, "section_path": item["section_path"], "is_table": item["is_table"]})

    if not merged:
        raise ImportPipelineError(EMPTY_CONTENT, "分块后没有有效内容")

    created_at = now or datetime.now(timezone.utc)
    docs: list[dict[str, Any]] = []
    for idx, item in enumerate(merged):
        text = item["text"].strip()
        if len(text) > max_size:
            _record_oversize_warning(warn_list, idx, item["section_path"], text, max_size, bool(item["is_table"]))
        cid = f"{doc_id}:{idx:04d}"
        docs.append(
            {
                "_id": cid,
                "doc_id": doc_id,
                "chunk_index": idx,
                "text": text,
                "char_count": len(text),
                "section_path": item["section_path"],
                "product_name": meta.get("product_name", ""),
                "product_type": meta.get("product_type", "其他"),
                "risk_level": meta.get("risk_level", "未知"),
                "source_type": meta.get("source_type", "other"),
                "effective_date": meta.get("effective_date", "") or "",
                "filename": filename,
                "title": meta.get("title", ""),
                "created_at": created_at,
            }
        )
    return docs


def chunk_node(state: ImportState, progress_cb: ProgressCb | None = None) -> dict[str, Any]:
    if progress_cb is not None:
        try:
            progress_cb("chunking", 50, "正在按章节结构分块")
        except Exception:  # noqa: BLE001
            logger.debug("progress_cb 异常（已忽略）", exc_info=True)

    doc_id = str(state.get("doc_id") or "")
    filename = str(state.get("filename") or "")
    metadata = state.get("metadata") or {}
    warnings = ensure_warnings(state)
    chunks = chunk_markdown(
        state.get("cleaned_md") or "", doc_id, filename, metadata, warnings=warnings
    )
    logger.info("分块完成 doc_id=%s: %d chunks", doc_id, len(chunks))
    return {"chunks": chunks, "warnings": warnings}


__all__ = [
    "parse_sections",
    "split_text_recursive",
    "chunk_markdown",
    "chunk_node",
    "SHORT_CHUNK_CHARS",
    "PIPE_CONT_MARK",
    "HTML_CONT_ATTR",
]
