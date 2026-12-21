"""Development-only mock workflow (no MinerU / BGE / Milvus / chunks / MD writes)."""

from __future__ import annotations

import time
from typing import Callable

from web.import_server.schemas import file_stem
from web.import_server.services.workflow_adapter import ImportResultView

# Tests may patch this to 0 to keep the suite fast.
STAGE_DELAY = 0.2

_STEPS: tuple[tuple[str, int, str], ...] = (
    ("converting", 10, "MinerU 解析中（模拟）"),
    ("cleaning", 30, "正在清洗与规范化 Markdown"),
    ("metadata", 40, "正在抽取文档元数据"),
    ("chunking", 50, "正在按章节结构分块"),
    ("embedding", 55, "正在生成向量（1/3 批，模拟）"),
    ("embedding", 70, "正在生成向量（2/3 批，模拟）"),
    ("embedding", 85, "正在生成向量（3/3 批，模拟）"),
    ("indexing", 90, "正在写入分块存储（模拟）"),
    ("indexing", 98, "正在写入向量库（模拟）"),
)


def _mock_metadata(filename: str) -> dict:
    stem = file_stem(filename) or "未命名文档"
    product_type = "其他"
    risk_level = "未知"
    source_type = "other"
    if any(k in stem for k in ("固收", "理财", "稳利")):
        product_type = "固收类"
        risk_level = "R2"
        source_type = "wealth_manual"
    elif "混合" in stem:
        product_type = "混合类"
        risk_level = "R3"
        source_type = "fund_prospectus"
    elif "指数" in stem or "基金" in stem:
        product_type = "权益类"
        risk_level = "R4"
        source_type = "fund_prospectus"
    if "报告" in stem:
        source_type = "periodic_report"
    elif "概要" in stem:
        source_type = "fund_summary"
    elif "招募" in stem or "说明书" in stem:
        source_type = "fund_prospectus"
    elif "风险揭示" in stem:
        source_type = "risk_disclosure"
    elif "合同" in stem:
        source_type = "fund_contract"
    return {
        "title": stem,
        "product_name": stem,
        "product_type": product_type,
        "risk_level": risk_level,
        "effective_date": "",
        "source_type": source_type,
    }


def run_import(
    doc_id: str,
    original_object_key: str,
    file_type: str,
    filename: str,
    task_id: str,
    progress_cb: Callable[[str, int, str], None] | None = None,
) -> ImportResultView:
    started = time.monotonic()
    for stage, progress, message in _STEPS:
        time.sleep(STAGE_DELAY)
        if progress_cb is not None:
            progress_cb(stage, progress, message)
    duration_ms = int((time.monotonic() - started) * 1000)
    return ImportResultView(
        doc_id=doc_id,
        status="completed",
        chunk_count=3,
        md_object_key=None,
        metadata=_mock_metadata(filename),
        warnings=[],
        error_code=None,
        error_message=None,
        duration_ms=duration_ms,
        trace_id=None,
    )


def delete_document(doc_id: str) -> None:
    return None


__all__ = ["STAGE_DELAY", "delete_document", "run_import"]
