"""Milvus client singleton, collection bootstrap and hybrid-search helpers.

Schema for ``settings.CHUNKS_COLLECTION`` (default ``fin_chunks_v1``):
  chunk_id VARCHAR(64) PK | doc_id VARCHAR(64) | product_name VARCHAR(128)
  product_type VARCHAR(32) | risk_level VARCHAR(8)
  dense_vector FLOAT_VECTOR(EMBEDDING_DIM) COSINE (AUTOINDEX)
  sparse_vector SPARSE_FLOAT_VECTOR IP (SPARSE_INVERTED_INDEX)
"""

from __future__ import annotations

import threading

from pymilvus import AnnSearchRequest, DataType, MilvusClient, RRFRanker

from config.settings import settings
from utils.logger import get_logger

logger = get_logger(__name__)

_client: MilvusClient | None = None
_lock = threading.Lock()

SPARSE_INDEX_PARAMS = {
    "inverted_index_algo": "DAAT_MAXSCORE",
    "normalize": True,
    "quantization": "none",
}


def get_milvus_client() -> MilvusClient:
    """Return the process-wide MilvusClient singleton."""
    global _client
    if _client is not None:
        return _client
    with _lock:
        if _client is None:
            if not settings.MILVUS_URL:
                raise RuntimeError("MILVUS_URL 未配置，无法连接 Milvus")
            _client = MilvusClient(
                uri=settings.MILVUS_URL,
                token=settings.MILVUS_TOKEN or "",
            )
    return _client


def escape_milvus_string(value: str) -> str:
    """Escape ``\\``, ``"`` and ``'`` for safe use inside Milvus filter expressions."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("'", "\\'")


def ensure_chunks_collection() -> str:
    """Idempotently create + load the chunks collection; never drops existing data."""
    client = get_milvus_client()
    name = settings.CHUNKS_COLLECTION

    if client.has_collection(name):
        try:
            client.load_collection(name)
        except Exception as exc:  # noqa: BLE001 - collection may already be loaded
            logger.debug("load_collection(%s) 跳过: %s", name, exc)
        return name

    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("chunk_id", DataType.VARCHAR, is_primary=True, max_length=64)
    schema.add_field("doc_id", DataType.VARCHAR, max_length=64)
    schema.add_field("product_name", DataType.VARCHAR, max_length=128)
    schema.add_field("product_type", DataType.VARCHAR, max_length=32)
    schema.add_field("risk_level", DataType.VARCHAR, max_length=8)
    schema.add_field("dense_vector", DataType.FLOAT_VECTOR, dim=settings.EMBEDDING_DIM)
    schema.add_field("sparse_vector", DataType.SPARSE_FLOAT_VECTOR)

    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="dense_vector",
        index_type="AUTOINDEX",
        metric_type=settings.MILVUS_METRIC_TYPE,
    )
    index_params.add_index(
        field_name="sparse_vector",
        index_type="SPARSE_INVERTED_INDEX",
        metric_type="IP",
        params=dict(SPARSE_INDEX_PARAMS),
    )

    try:
        client.create_collection(
            collection_name=name,
            schema=schema,
            index_params=index_params,
        )
        logger.info("已创建 Milvus collection: %s", name)
    except Exception:
        # Another process may have created it concurrently.
        if not client.has_collection(name):
            raise

    try:
        client.load_collection(name)
    except Exception as exc:  # noqa: BLE001
        logger.warning("load_collection(%s) 失败（可能已加载）: %s", name, exc)
    return name


# ------------------------------------------------------------- hybrid helpers
def build_hybrid_requests(
    dense_vector: list[float],
    sparse_vector: dict[int, float],
    expr: str | None = None,
    limit: int | None = None,
) -> list[AnnSearchRequest]:
    """Build the canonical [dense, sparse] AnnSearchRequest pair (RRF input)."""
    top_k = int(limit if limit is not None else settings.RECALL_TOP_K)
    kwargs = {"expr": expr} if expr else {}
    dense_req = AnnSearchRequest(
        data=[dense_vector],
        anns_field="dense_vector",
        param={"metric_type": settings.MILVUS_METRIC_TYPE},
        limit=top_k,
        **kwargs,
    )
    sparse_req = AnnSearchRequest(
        data=[sparse_vector],
        anns_field="sparse_vector",
        param={"metric_type": "IP"},
        limit=top_k,
        **kwargs,
    )
    return [dense_req, sparse_req]


def get_rrf_ranker() -> RRFRanker:
    return RRFRanker(k=settings.RRF_K)


def reset_milvus_client() -> None:
    global _client
    with _lock:
        if _client is not None:
            try:
                _client.close()
            except Exception:  # noqa: BLE001
                pass
        _client = None


__all__ = [
    "get_milvus_client",
    "escape_milvus_string",
    "ensure_chunks_collection",
    "build_hybrid_requests",
    "get_rrf_ranker",
    "reset_milvus_client",
]
