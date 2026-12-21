"""Local BGE-M3 embeddings (in-process, lazy, thread-safe).

Wraps ``pymilvus.model.hybrid.BGEM3EmbeddingFunction`` (FlagEmbedding under the
hood) with model path/device/fp16 from settings. Logs only load timing and
device - never prompts or secrets.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Any

from config.settings import settings
from utils.logger import get_logger

logger = get_logger(__name__)

_ef: Any | None = None
_lock = threading.Lock()

_EMPTY_SPARSE_FALLBACK = {0: 1e-6}


def get_bge_m3_ef() -> Any:
    """Lazily load and cache the BGE-M3 embedding function (thread-safe)."""
    global _ef
    if _ef is not None:
        return _ef
    with _lock:
        if _ef is None:
            if not settings.BGE_M3_PATH:
                raise RuntimeError("BGE_M3_PATH 未配置，无法加载本地 BGE-M3 模型")
            from pymilvus.model.hybrid import BGEM3EmbeddingFunction  # 延迟导入，避免拖慢无关脚本

            t0 = time.perf_counter()
            try:
                ef = BGEM3EmbeddingFunction(
                    model_name=settings.BGE_M3_PATH,
                    device=settings.BGE_DEVICE,
                    use_fp16=bool(settings.BGE_FP16),
                    batch_size=int(settings.BGE_BATCH_SIZE),
                )
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(
                    "加载本地 BGE-M3 失败：请检查 BGE_M3_PATH 是否存在、torch 是否为 CUDA 版"
                    f"（BGE_DEVICE={settings.BGE_DEVICE}, BGE_FP16={settings.BGE_FP16}）以及显存是否充足。"
                    f"原始错误: {exc}"
                ) from exc
            _ef = ef
            logger.info(
                "BGE-M3 加载完成: %.2fs, device=%s, fp16=%s",
                time.perf_counter() - t0,
                settings.BGE_DEVICE,
                settings.BGE_FP16,
            )
    return _ef


def _csr_to_dicts(sparse_csr: Any, row_count: int) -> list[dict[int, float]]:
    indices = sparse_csr.indices
    data = sparse_csr.data
    indptr = sparse_csr.indptr
    result: list[dict[int, float]] = []
    for i in range(row_count):
        start, end = int(indptr[i]), int(indptr[i + 1])
        d = {int(k): float(v) for k, v in zip(indices[start:end], data[start:end])}
        result.append(d if d else dict(_EMPTY_SPARSE_FALLBACK))
    return result


def _to_float_list(vec: Any) -> list[float]:
    if hasattr(vec, "tolist"):
        vec = vec.tolist()
    return [float(x) for x in vec]


def _validate_dense(vec: list[float], row: int) -> None:
    if len(vec) != settings.EMBEDDING_DIM:
        raise RuntimeError(
            f"dense 向量维度不符: 期望 {settings.EMBEDDING_DIM}，实际 {len(vec)} (row={row})"
        )
    if not all(math.isfinite(x) for x in vec):
        raise RuntimeError(f"dense 向量包含非有限数值 (row={row})")


def _encode(texts: list[str], method: str) -> dict[str, Any]:
    if not texts:
        return {"dense": [], "sparse": []}
    ef = get_bge_m3_ef()
    try:
        raw = getattr(ef, method)(texts)
        dense_raw = raw["dense"]
        dense = [_to_float_list(d) for d in dense_raw]
        sparse = _csr_to_dicts(raw["sparse"], len(texts))
    except RuntimeError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"BGE-M3 编码失败: {exc}") from exc
    for i, vec in enumerate(dense):
        _validate_dense(vec, i)
    if len(sparse) != len(dense):
        raise RuntimeError(f"sparse 数量({len(sparse)})与 dense 数量({len(dense)})不一致")
    return {"dense": dense, "sparse": sparse}


def embed_documents(texts: list[str]) -> dict:
    """Encode documents; returns ``{"dense": list[list[float]], "sparse": list[dict[int, float]]}``."""
    return _encode(list(texts), "encode_documents")


def embed_query(text: str) -> tuple[list[float], dict[int, float]]:
    """Encode a single query; returns ``(dense_vector, sparse_vector)``."""
    out = _encode([text], "encode_queries")
    return out["dense"][0], out["sparse"][0]


def is_model_loaded() -> bool:
    return _ef is not None


def reset_embedding_model() -> None:
    """Drop the cached model (mainly for tests)."""
    global _ef
    with _lock:
        _ef = None


__all__ = [
    "get_bge_m3_ef",
    "embed_documents",
    "embed_query",
    "is_model_loaded",
    "reset_embedding_model",
]
