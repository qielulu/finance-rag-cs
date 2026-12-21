"""Node d_chunk (stage ``chunking``): structure-aware Markdown chunking.

* Heading stack -> ``section_path`` (" > " joined); no-heading content -> "正文".
* Sections longer than ``CHUNK_SIZE`` are split recursively (blank-line paragraphs ->
  single newlines -> sentence-ending punctuation -> hard cut) with ``CHUNK_OVERLAP``
  characters of overlap between adjacent text chunks.
* Pipe tables and HTML tables are protected as whole blocks; oversized tables are
  split by row with the header (or ``<table>``/``</table>`` wrapper) repeated.
* Short chunks (< 120 chars) are merged into the previous chunk when the result fits.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from config.settings import settings
from processor.import_processor.errors import EMPTY_CONTENT, ImportPipelineError
from processor.import_processor.state import ImportState, ProgressCb
from utils.logger import get_logger

logger = get_logger(__name__)

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_PIPE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_SENTENCE_RE = re.compile(r"[^。！？；!?;]*[。！？；!?;]+|[^。！？；!?;]+$")
_HTML_TR_RE = re.compile(r"<tr\b[^>]*>.*?</tr>", re.IGNORECASE | re.DOTALL)
_HTML_OPEN_RE = re.compile(r"<table\b[^>]*>", re.IGNORECASE)

SHORT_CHUNK_CHARS = 120
SENTENCE_PUNCT = "。！？；!?;"
OVERLAP_BREAK_CHARS = "。！？；!?;\n，,"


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
def _split_pipe_table(text: str, seg_max: int) -> list[str]:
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
        return [header[:seg_max]]
    pieces: list[str] = []
    cur = header
    room = seg_max - len(header) - 1
    for row in rows:
        if len(cur) + 1 + len(row) <= seg_max:
            cur = cur + "\n" + row
            continue
        if cur != header:
            pieces.append(cur)
        if room > 0 and len(row) > room:
            for i in range(0, len(row), room):
                pieces.append(header + "\n" + row[i : i + room])
            cur = header
        else:
            cur = header + "\n" + row
            if len(cur) > seg_max:
                pieces.append(cur[:seg_max])
                cur = header
    if cur != header:
        pieces.append(cur)
    if not pieces:
        pieces.append(header[:seg_max])
    return [p[:seg_max] if len(p) > seg_max else p for p in pieces]


def _split_html_table(text: str, seg_max: int) -> list[str]:
    m = _HTML_OPEN_RE.search(text)
    open_tag = m.group(0) if m else "<table>"
    inner_start = m.end() if m else 0
    close_idx = text.lower().rfind("</table>")
    inner = text[inner_start:close_idx] if close_idx != -1 and close_idx >= inner_start else text[inner_start:]
    close_tag = "</table>"
    rows = _HTML_TR_RE.findall(inner)
    if not rows:
        wrapper_len = len(open_tag) + len(close_tag)
        room = max(1, seg_max - wrapper_len)
        body = inner.strip() or text
        pieces = [open_tag + body[i : i + room] + close_tag for i in range(0, len(body), room)]
        return [p[:seg_max] for p in pieces]

    pieces = []
    cur_rows: list[str] = []
    base_len = len(open_tag) + len(close_tag)
    cur_len = base_len
    single_max = seg_max - base_len

    def flush() -> None:
        nonlocal cur_rows, cur_len
        if cur_rows:
            piece = open_tag + "".join(cur_rows) + close_tag
            pieces.append(piece[:seg_max] if len(piece) > seg_max else piece)
        cur_rows = []
        cur_len = base_len

    for row in rows:
        if len(row) > single_max and not cur_rows:
            # Pathological single row larger than the limit: keep it whole when it fits in
            # CHUNK_MAX_SIZE; otherwise hard-cap it (never lose other rows).
            pieces.append((open_tag + row + close_tag)[:seg_max])
            continue
        if cur_rows and cur_len + len(row) > seg_max:
            flush()
        if len(row) > single_max:
            pieces.append((open_tag + row + close_tag)[:seg_max])
            continue
        cur_rows.append(row)
        cur_len += len(row)
    flush()
    return pieces or [(open_tag + inner + close_tag)[:seg_max]]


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


def _clamp(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) > limit:
        text = text[:limit].rstrip()
    return text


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
) -> list[dict[str, Any]]:
    size = int(chunk_size if chunk_size is not None else settings.CHUNK_SIZE)
    overlap = int(chunk_overlap if chunk_overlap is not None else settings.CHUNK_OVERLAP)
    max_size = int(chunk_max_size if chunk_max_size is not None else settings.CHUNK_MAX_SIZE)
    size = max(1, min(size, max_size))
    overlap = max(0, min(overlap, size))
    meta = metadata or {}

    raw_chunks: list[dict[str, str]] = []
    for sec in parse_sections(markdown):
        heading = sec["heading_line"]
        body = sec["body"]
        path = sec["section_path"]
        full = f"{heading}\n{body}".strip() if heading else body.strip()
        if len(full) <= size:
            text = _clamp(full, max_size)
            if text:
                raw_chunks.append({"text": text, "section_path": path})
            continue

        prefix_len = len(heading) + 1 if heading else 0
        seg_max = max_size - prefix_len
        target = size - prefix_len
        if target < 100 or seg_max < 100:
            target = seg_max if seg_max >= 100 else max(1, seg_max)
        target = max(1, min(target, seg_max))

        elems = _prepare_elements(body, target, seg_max)
        for body_text, _is_table in _pack_elements(elems, target, overlap):
            text = f"{heading}\n{body_text}" if heading else body_text
            text = _clamp(text, max_size)
            if text:
                raw_chunks.append({"text": text, "section_path": path})

    # Short-chunk merge: merge into previous when combined (with "\n") fits in CHUNK_SIZE.
    merge_limit = min(size, max_size)
    merged: list[dict[str, str]] = []
    for item in raw_chunks:
        text = item["text"].strip()
        if not text:
            continue
        if (
            merged
            and len(text) < SHORT_CHUNK_CHARS
            and len(merged[-1]["text"]) + 1 + len(text) <= merge_limit
        ):
            merged[-1]["text"] = merged[-1]["text"] + "\n" + text
        else:
            merged.append({"text": text, "section_path": item["section_path"]})

    if not merged:
        raise ImportPipelineError(EMPTY_CONTENT, "分块后没有有效内容")

    created_at = now or datetime.now(timezone.utc)
    docs: list[dict[str, Any]] = []
    for idx, item in enumerate(merged):
        text = item["text"].strip()
        if len(text) > max_size:
            text = text[:max_size].rstrip()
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
    chunks = chunk_markdown(state.get("cleaned_md") or "", doc_id, filename, metadata)
    logger.info("分块完成 doc_id=%s: %d chunks", doc_id, len(chunks))
    return {"chunks": chunks}


__all__ = [
    "parse_sections",
    "split_text_recursive",
    "chunk_markdown",
    "chunk_node",
    "SHORT_CHUNK_CHARS",
]
