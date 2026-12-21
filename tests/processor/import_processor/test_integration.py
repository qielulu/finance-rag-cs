"""Integration tests for the import pipeline (real MinerU / BGE-M3 / VM Mongo-MinIO-Milvus).

Run with:
    uv run pytest tests/processor/import_processor -m integration -s

Requires the real repository-root ``.env`` (MinerU token, DashScope key, local BGE-M3 GPU,
VM ``192.168.10.50`` MongoDB/MinIO/Milvus). Tests skip cleanly when the MinerU token is
still a placeholder; every test cleans up its own doc_id via ``delete_document``.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path

import pytest

from config.settings import REPO_ROOT, is_placeholder, settings
from processor.import_processor import mineru_client
from processor.import_processor.errors import MINERU_UNSUPPORTED_FORMAT
from processor.import_processor.service import delete_document, ensure_collection, run_import
from utils import milvus_utils, minio_utils, mongo_utils

pytestmark = pytest.mark.integration

SEED_DIR = REPO_ROOT / "data" / "seed"
MD_FILE = "天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.md"
TXT_FILE = "天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.txt"
DOC_FILE = "天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.doc"
PDF_FILE = "华夏上证科创板50成份交易型开放式指数证券投资基金-基金产品资料概要更新-20260529.pdf"

MINERU_READY = not is_placeholder(settings.MINERU_API_TOKEN)
needs_mineru = pytest.mark.skipif(
    not MINERU_READY,
    reason="MINERU_API_TOKEN 仍为占位符：无法执行真实 MinerU 解析（已在报告中记录为阻塞）",
)


# --------------------------------------------------------------------- helpers
def _upload(filename: str, doc_id: str, ext: str) -> str:
    raw = (SEED_DIR / filename).read_bytes()
    minio_utils.ensure_bucket()
    key = minio_utils.original_key(doc_id, ext)
    minio_utils.put_bytes(settings.MINIO_BUCKET_NAME, key, raw, content_type="application/octet-stream")
    return key


def _upload_bytes(data: bytes, doc_id: str, ext: str) -> str:
    key = minio_utils.original_key(doc_id, ext)
    minio_utils.put_bytes(settings.MINIO_BUCKET_NAME, key, data, content_type="application/octet-stream")
    return key


class ProgressRecorder:
    def __init__(self):
        self.events: list[tuple[float, str, int, str]] = []
        self.t0 = time.perf_counter()

    def __call__(self, stage: str, progress: int, message: str) -> None:
        self.events.append((time.perf_counter() - self.t0, stage, progress, message))

    def stage_ms(self) -> dict[str, int]:
        """Time spent in each stage inferred from progress events (ms)."""
        out: dict[str, int] = {}
        prev_t = 0.0
        prev_stage = None
        for t, stage, _p, _m in self.events:
            if prev_stage is not None:
                out[prev_stage] = out.get(prev_stage, 0) + int((t - prev_t) * 1000)
            prev_t, prev_stage = t, stage
        return out


def _mongo_docs(doc_id: str):
    return list(mongo_utils.get_collection("chunks").find({"doc_id": doc_id}).sort("chunk_index", 1))


def _milvus_chunk_ids(doc_id: str) -> list[str]:
    client = milvus_utils.get_milvus_client()
    if not client.has_collection(settings.CHUNKS_COLLECTION):
        return []
    flt = f'doc_id == "{milvus_utils.escape_milvus_string(doc_id)}"'
    try:
        rows = client.query(
            collection_name=settings.CHUNKS_COLLECTION, filter=flt, output_fields=["chunk_id"], limit=16384
        )
    except TypeError:
        rows = client.query(collection_name=settings.CHUNKS_COLLECTION, filter=flt, output_fields=["chunk_id"])
    return sorted(r["chunk_id"] for r in rows)


def _minio_keys(prefix: str) -> list[str]:
    return sorted(minio_utils.list_prefix(settings.MINIO_BUCKET_NAME, prefix))


def _assert_indexed_consistently(doc_id: str, chunk_count: int) -> list[dict]:
    docs = _mongo_docs(doc_id)
    assert len(docs) == chunk_count
    expected_ids = [f"{doc_id}:{i:04d}" for i in range(chunk_count)]
    assert [d["_id"] for d in docs] == expected_ids
    for d in docs:
        assert d["char_count"] == len(d["text"])
        assert d["char_count"] <= settings.CHUNK_MAX_SIZE
    assert _milvus_chunk_ids(doc_id) == sorted(expected_ids)
    return docs


# --------------------------------------------------------------------- MD / TXT (no MinerU)
def test_md_import_reimport_overwrite_and_delete_real():
    ensure_collection()
    doc_id = f"it-md-{uuid.uuid4().hex[:10]}"
    filename = MD_FILE
    key = _upload(filename, doc_id, "md")
    coll = mongo_utils.get_collection("chunks")
    summary: dict = {"doc_id": doc_id}
    try:
        rec = ProgressRecorder()
        result = run_import(doc_id, key, "md", filename, f"task-{doc_id}", rec)
        summary.update(
            status=result.status,
            chunks=result.chunk_count,
            duration_ms=result.duration_ms,
            stage_ms=rec.stage_ms(),
            warnings=result.warnings,
            metadata=result.metadata,
            trace_id=result.trace_id,
        )
        print("\n[MD import]", summary)
        assert result.status == "completed", (result.error_code, result.error_message, result.warnings)
        assert result.chunk_count > 0
        assert result.md_object_key == f"markdown/{doc_id}/normalized.md"
        assert list(result.metadata.keys()) == [
            "title",
            "product_name",
            "product_type",
            "risk_level",
            "effective_date",
            "source_type",
        ]
        assert result.metadata["product_type"] == "现金管理类"
        assert result.metadata["risk_level"] == "R1"
        assert result.metadata["source_type"] == "fund_summary"

        md_key = f"markdown/{doc_id}/normalized.md"
        assert minio_utils.object_exists(settings.MINIO_BUCKET_NAME, md_key)
        md_text = minio_utils.get_bytes(settings.MINIO_BUCKET_NAME, md_key).decode("utf-8")
        assert md_text.lstrip().startswith("# 天弘余额宝货币市场基金")

        docs = _assert_indexed_consistently(doc_id, result.chunk_count)
        assert "idx_doc_chunk" in coll.index_information()
        assert docs[0]["filename"] == filename
        assert docs[0]["product_name"] == "天弘余额宝货币市场基金"
        assert docs[0]["risk_level"] == "R1"

        # Re-import the same doc_id with identical content: counts must not double.
        rec2 = ProgressRecorder()
        result2 = run_import(doc_id, key, "md", filename, f"task2-{doc_id}", rec2)
        assert result2.status == "completed", (result2.error_code, result2.error_message)
        assert result2.chunk_count == result.chunk_count
        _assert_indexed_consistently(doc_id, result.chunk_count)

        # Re-import with SHORTER content: stale higher-index chunks/vectors must be removed.
        short_md = (
            "# 天弘余额宝货币市场基金\n\n"
            "基金类型：货币市场基金。管理费 0.30%，托管费 0.07%。更新日期：2026年6月26日。\n\n"
            "本基金为货币市场基金，其预期收益和风险均低于债券型基金、混合型基金及股票型基金。" * 3
        ).encode("utf-8")
        _upload_bytes(short_md, doc_id, "md")
        rec3 = ProgressRecorder()
        result3 = run_import(doc_id, key, "md", filename, f"task3-{doc_id}", rec3)
        assert result3.status == "completed", (result3.error_code, result3.error_message)
        assert 0 < result3.chunk_count <= result.chunk_count
        docs3 = _assert_indexed_consistently(doc_id, result3.chunk_count)
        assert max(d["chunk_index"] for d in docs3) == result3.chunk_count - 1
        print(f"[MD reimport] first_chunks={result.chunk_count} second_chunks={result2.chunk_count} short_chunks={result3.chunk_count}")
    finally:
        delete_document(doc_id)

    assert _minio_keys(f"originals/{doc_id}/") == []
    assert _minio_keys(f"markdown/{doc_id}/") == []
    assert coll.count_documents({"doc_id": doc_id}) == 0
    assert _milvus_chunk_ids(doc_id) == []
    # delete_document is idempotent
    delete_document(doc_id)


def test_txt_import_real():
    doc_id = f"it-txt-{uuid.uuid4().hex[:10]}"
    key = _upload(TXT_FILE, doc_id, "txt")
    try:
        rec = ProgressRecorder()
        result = run_import(doc_id, key, "txt", TXT_FILE, f"task-{doc_id}", rec)
        print(
            f"\n[TXT import] status={result.status} chunks={result.chunk_count} "
            f"duration_ms={result.duration_ms} stage_ms={rec.stage_ms()} metadata={result.metadata} warnings={result.warnings}"
        )
        assert result.status == "completed", (result.error_code, result.error_message, result.warnings)
        assert result.chunk_count > 0
        assert result.metadata["product_type"] == "现金管理类"
        assert result.metadata["risk_level"] == "R1"
        assert result.metadata["source_type"] == "fund_summary"
        _assert_indexed_consistently(doc_id, result.chunk_count)
        # TXT path must not call MinerU
        assert all(e[0] != "converting" or e[3] == "读取 MD/TXT 文件" for e in rec.events)
    finally:
        delete_document(doc_id)
    assert _minio_keys(f"markdown/{doc_id}/") == []
    assert _mongo_docs(doc_id) == []
    assert _milvus_chunk_ids(doc_id) == []


# --------------------------------------------------------------------- PDF / DOC (MinerU)
@needs_mineru
def test_pdf_import_real_mineru():
    ensure_collection()
    doc_id = f"it-pdf-{uuid.uuid4().hex[:10]}"
    key = _upload(PDF_FILE, doc_id, "pdf")
    summary: dict = {"doc_id": doc_id}
    try:
        rec = ProgressRecorder()
        result = run_import(doc_id, key, "pdf", PDF_FILE, f"task-{doc_id}", rec)
        images_prefix = f"markdown/{doc_id}/images/"
        image_keys = _minio_keys(images_prefix)
        summary.update(
            status=result.status,
            chunks=result.chunk_count,
            images=len(image_keys),
            duration_ms=result.duration_ms,
            stage_ms=rec.stage_ms(),
            metadata=result.metadata,
            warnings=result.warnings,
        )
        print("\n[PDF import]", summary)
        print("[PDF import] mineru messages:", [e for e in rec.events if e[1] == "converting"])
        assert result.status == "completed", (result.error_code, result.error_message, result.warnings)
        assert result.chunk_count > 0
        assert result.metadata["product_type"] == "权益类"
        assert result.metadata["risk_level"] == "R5"
        assert result.metadata["source_type"] == "fund_summary"
        _assert_indexed_consistently(doc_id, result.chunk_count)
        md_text = minio_utils.get_bytes(settings.MINIO_BUCKET_NAME, f"markdown/{doc_id}/normalized.md").decode("utf-8")
        assert md_text.lstrip().startswith("# ")
        # image references in normalized.md point at images/... and the objects exist
        if image_keys:
            rels = [k[len(images_prefix):] for k in image_keys]
            assert any(rel in md_text for rel in rels)
    finally:
        delete_document(doc_id)
    assert _minio_keys(f"markdown/{doc_id}/") == []
    assert _mongo_docs(doc_id) == []
    assert _milvus_chunk_ids(doc_id) == []


@needs_mineru
def test_doc_import_real_mineru():
    doc_id = f"it-doc-{uuid.uuid4().hex[:10]}"
    key = _upload(DOC_FILE, doc_id, "doc")
    try:
        rec = ProgressRecorder()
        result = run_import(doc_id, key, "doc", DOC_FILE, f"task-{doc_id}", rec)
        print(
            f"\n[DOC import] status={result.status} error_code={result.error_code} error_message={result.error_message} "
            f"chunks={result.chunk_count} duration_ms={result.duration_ms} stage_ms={rec.stage_ms()} metadata={result.metadata}"
        )
        if result.status == "failed":
            # Supported by MinerU 4.x in principle; if the cloud rejects it, the mapped code must be
            # MINERU_UNSUPPORTED_FORMAT and the raw err_msg is in error_message (recorded in the report).
            assert result.error_code == MINERU_UNSUPPORTED_FORMAT, (result.error_code, result.error_message)
        else:
            assert result.chunk_count > 0
            assert result.metadata["product_type"] == "现金管理类"
            _assert_indexed_consistently(doc_id, result.chunk_count)
    finally:
        delete_document(doc_id)
    assert _mongo_docs(doc_id) == []
    assert _milvus_chunk_ids(doc_id) == []


def test_mineru_limits_constant_sanity():
    limits = mineru_client.zip_extract_limits_mb()
    assert limits == {"zip": 300, "extract": 500, "images": 200}
