"""Node e_embed (stage ``embedding``): local BGE-M3 via ``utils.embedding_utils``.

The shared layer owns the model; this node only batches chunk texts by
``settings.BGE_BATCH_SIZE``, validates the returned dense/sparse vectors and maps
any failure to ``EMBEDDING_FAILED``. It never touches stored chunks/vectors, so
old data stays intact if embedding fails.
"""

from __future__ import annotations

import math
from typing import Any

from config.settings import settings
from processor.import_processor.errors import EMBEDDING_FAILED, ImportPipelineError
from processor.import_processor.state import ImportState, ProgressCb, ensure_warnings
from utils import embedding_utils
from utils.logger import get_logger

logger = get_logger(__name__)

_EMPTY_SPARSE_FALLBACK = {0: 1e-6}


def _emit_progress(progress_cb: ProgressCb | None, done: int, total: int) -> None:
    if progress_cb is None or total <= 0:
        return
    progress = 55 + int(30 * done / total)
    try:
        progress_cb("embedding", progress, f"正在生成向量（{done}/{total} 批）")
    except Exception:  # noqa: BLE001
        logger.debug("progress_cb 异常（已忽略）", exc_info=True)


def _actionable_message(exc: BaseException) -> str:
    detail = str(exc).replace("\n", " ").strip()[:240]
    return (
        f"本地 BGE-M3 编码失败：{type(exc).__name__}: {detail}；"
        "可尝试调小 BGE_BATCH_SIZE 或把 BGE_DEVICE 设为 cpu"
    )


def _validate_batch_output(
    out: Any, expected: int, warnings: list[str]
) -> tuple[list[list[float]], list[dict[int, float]]]:
    if not isinstance(out, dict):
        raise ValueError(f"embed_documents 返回类型异常: {type(out).__name__}")
    dense_raw = out.get("dense")
    sparse_raw = out.get("sparse")
    if not isinstance(dense_raw, list) or len(dense_raw) != expected:
        raise ValueError(
            f"dense 数量不符: 期望 {expected}，实际 {len(dense_raw) if isinstance(dense_raw, list) else 'N/A'}"
        )
    if not isinstance(sparse_raw, list) or len(sparse_raw) != expected:
        raise ValueError(
            f"sparse 数量不符: 期望 {expected}，实际 {len(sparse_raw) if isinstance(sparse_raw, list) else 'N/A'}"
        )

    dim = int(settings.EMBEDDING_DIM)
    dense: list[list[float]] = []
    for i, vec in enumerate(dense_raw):
        if hasattr(vec, "tolist"):
            vec = vec.tolist()
        try:
            floats = [float(x) for x in vec]
        except (TypeError, ValueError):
            raise ValueError(f"第 {i} 条 dense 向量无法转换为 float 列表") from None
        if len(floats) != dim:
            raise ValueError(f"第 {i} 条 dense 向量维度不符: 期望 {dim}，实际 {len(floats)}")
        if not all(math.isfinite(x) for x in floats):
            raise ValueError(f"第 {i} 条 dense 向量包含非有限数值")
        dense.append(floats)

    sparse: list[dict[int, float]] = []
    empty_fixed = 0
    for i, item in enumerate(sparse_raw):
        if item is None:
            item = {}
        if not isinstance(item, dict):
            raise ValueError(f"第 {i} 条 sparse 向量不是 dict: {type(item).__name__}")
        try:
            sd = {int(k): float(v) for k, v in item.items()}
        except (TypeError, ValueError):
            raise ValueError(f"第 {i} 条 sparse 向量键值类型异常") from None
        if not sd:
            sd = dict(_EMPTY_SPARSE_FALLBACK)
            empty_fixed += 1
        sparse.append(sd)
    if empty_fixed:
        warnings.append(f"{empty_fixed} 个 sparse 向量为空，已补 {{0: 1e-6}}")
    return dense, sparse


def embed_node(state: ImportState, progress_cb: ProgressCb | None = None) -> dict[str, Any]:
    chunks = list(state.get("chunks") or [])
    warnings = ensure_warnings(state)
    if not chunks:
        return {"dense_vectors": [], "sparse_vectors": []}

    texts = [str(c.get("text") or "") for c in chunks]
    batch_size = max(1, int(settings.BGE_BATCH_SIZE or 16))
    batches = [texts[i : i + batch_size] for i in range(0, len(texts), batch_size)]
    total = len(batches)

    dense_all: list[list[float]] = []
    sparse_all: list[dict[int, float]] = []

    _emit_progress(progress_cb, 0, total)
    for done, batch in enumerate(batches, start=1):
        try:
            out = embedding_utils.embed_documents(batch)
        except ImportPipelineError:
            raise
        except Exception as exc:  # noqa: BLE001 - any model/encode failure maps to EMBEDDING_FAILED
            logger.warning("BGE-M3 编码失败（batch %d/%d）: %s: %s", done, total, type(exc).__name__, str(exc)[:200])
            raise ImportPipelineError(EMBEDDING_FAILED, _actionable_message(exc)) from None
        try:
            dense, sparse = _validate_batch_output(out, len(batch), warnings)
        except ValueError as exc:
            raise ImportPipelineError(EMBEDDING_FAILED, f"embed_documents 返回校验失败：{exc}") from None
        dense_all.extend(dense)
        sparse_all.extend(sparse)
        _emit_progress(progress_cb, done, total)

    logger.info("向量化完成: %d 条，%d 批，batch_size=%d", len(dense_all), total, batch_size)
    return {"dense_vectors": dense_all, "sparse_vectors": sparse_all, "warnings": warnings}


__all__ = ["embed_node"]
