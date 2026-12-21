"""Node b_clean (stage ``cleaning``): light Markdown normalization.

MinerU already handled layout / header-footer removal. This node only normalizes
whitespace and line endings. It never removes image references, table rows, numbers,
rates, dates or clause numbers, and never rewrites content.
"""

from __future__ import annotations

import re
from typing import Any

from processor.import_processor.errors import EMPTY_CONTENT, ImportPipelineError
from processor.import_processor.state import ImportState, ProgressCb
from utils.logger import get_logger

logger = get_logger(__name__)

_ZERO_WIDTH_RE = re.compile(r"[\ufeff\u200b\u200c\u2060]")
_MANY_BLANK_LINES_RE = re.compile(r"\n{3,}")
_NON_WS_RE = re.compile(r"\s+")

MIN_CONTENT_CHARS = 20


def clean_markdown(raw_md: str) -> str:
    text = raw_md or ""
    text = _ZERO_WIDTH_RE.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    out_lines: list[str] = []
    fence_marker: str | None = None
    for line in text.split("\n"):
        stripped = line.lstrip()
        if fence_marker is None:
            if stripped.startswith("```") or stripped.startswith("~~~"):
                fence_marker = stripped[:3]
                out_lines.append(line.rstrip())
                continue
            # Outside code fences: tabs become 4 spaces.
            line = line.replace("\t", "    ")
            out_lines.append(line.rstrip())
        else:
            out_lines.append(line.rstrip())
            if stripped.startswith(fence_marker):
                fence_marker = None

    cleaned = "\n".join(out_lines)
    cleaned = _MANY_BLANK_LINES_RE.sub("\n\n", cleaned)
    cleaned = cleaned.strip()

    if len(_NON_WS_RE.sub("", cleaned)) < MIN_CONTENT_CHARS:
        raise ImportPipelineError(EMPTY_CONTENT, f"清洗后内容过短（有效字符少于 {MIN_CONTENT_CHARS}）")
    return cleaned


def clean_node(state: ImportState, progress_cb: ProgressCb | None = None) -> dict[str, Any]:
    if progress_cb is not None:
        try:
            progress_cb("cleaning", 30, "正在清洗与规范化 Markdown")
        except Exception:  # noqa: BLE001
            logger.debug("progress_cb 异常（已忽略）", exc_info=True)
    cleaned = clean_markdown(state.get("raw_md") or "")
    return {"cleaned_md": cleaned}


__all__ = ["clean_node", "clean_markdown", "MIN_CONTENT_CHARS"]
