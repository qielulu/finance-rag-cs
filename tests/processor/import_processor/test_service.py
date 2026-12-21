"""Offline tests for service.py (ImportResult contract, error mapping, progress, tracer)."""

from __future__ import annotations

from dataclasses import fields

import pytest

import processor.import_processor.service as service
from processor.import_processor import observability
from processor.import_processor.errors import (
    ALL_ERROR_CODES,
    EMBEDDING_FAILED,
    INTERNAL_ERROR,
    MINERU_TIMEOUT,
    UNSUPPORTED_FILE_TYPE,
    ImportPipelineError,
)
from processor.import_processor.service import ImportResult, delete_document, ensure_collection, run_import


def test_import_result_field_names_and_defaults_exactly_match_contract():
    names = [f.name for f in fields(ImportResult)]
    assert names == [
        "doc_id",
        "status",
        "chunk_count",
        "md_object_key",
        "metadata",
        "warnings",
        "error_code",
        "error_message",
        "duration_ms",
        "trace_id",
    ]
    r = ImportResult(doc_id="d", status="completed")
    assert r.chunk_count == 0
    assert r.md_object_key is None
    assert r.metadata == {}
    assert r.warnings == []
    assert r.error_code is None and r.error_message is None
    assert r.duration_ms == 0
    assert r.trace_id is None


def test_public_api_imports():
    from processor.import_processor.service import (  # noqa: F401
        ImportResult as R,
        delete_document as dd,
        ensure_collection as ec,
        run_import as ri,
    )

    assert callable(ri) and callable(dd) and callable(ec) and callable(R)
    assert callable(delete_document) and callable(ensure_collection)


def test_error_codes_match_contract_set():
    assert set(ALL_ERROR_CODES) == {
        "UNSUPPORTED_FILE_TYPE",
        "EMPTY_FILE",
        "MINERU_SUBMIT_FAILED",
        "MINERU_UPLOAD_FAILED",
        "MINERU_PARSE_FAILED",
        "MINERU_TIMEOUT",
        "MINERU_UNSUPPORTED_FORMAT",
        "MINERU_ZIP_INVALID",
        "DECODE_FAILED",
        "EMPTY_CONTENT",
        "EMBEDDING_FAILED",
        "MILVUS_WRITE_FAILED",
        "MINIO_WRITE_FAILED",
        "MONGO_WRITE_FAILED",
        "INTERNAL_ERROR",
    }


def test_run_import_completed_result(monkeypatch):
    def fake_pipeline(state, progress_cb, tracer):
        progress_cb("converting", 10, "x")
        state["metadata"] = {"title": "T", "product_name": "P", "product_type": "固收类", "risk_level": "R2", "effective_date": "", "source_type": "fund_summary"}
        state["md_object_key"] = "markdown/doc-1/normalized.md"
        state["chunks"] = [{"_id": "doc-1:0000"}, {"_id": "doc-1:0001"}]
        state["warnings"].append("w1")
        return state

    monkeypatch.setattr(service.graph, "run_pipeline", fake_pipeline)
    events = []
    result = run_import(
        doc_id="doc-1",
        original_object_key="originals/doc-1/original.md",
        file_type="md",
        filename="a.md",
        task_id="task-1",
        progress_cb=lambda s, p, m: events.append((s, p, m)),
    )
    assert isinstance(result, ImportResult)
    assert result.doc_id == "doc-1"
    assert result.status == "completed"
    assert result.chunk_count == 2
    assert result.md_object_key == "markdown/doc-1/normalized.md"
    assert result.metadata["risk_level"] == "R2"
    assert result.warnings == ["w1"]
    assert result.error_code is None and result.error_message is None
    assert result.duration_ms >= 0
    assert result.trace_id is None  # Langfuse not configured in offline env
    assert events == [("converting", 10, "x"), ("completed", 100, "导入完成")]


def test_run_import_progress_callback_exception_is_swallowed(monkeypatch):
    def fake_pipeline(state, progress_cb, tracer):
        progress_cb("cleaning", 30, "m")
        state["chunks"] = [{"_id": "doc-1:0000"}]
        return state

    monkeypatch.setattr(service.graph, "run_pipeline", fake_pipeline)

    def bad_cb(stage, progress, message):
        raise RuntimeError("callback exploded")

    result = run_import("doc-1", "k", "md", "a.md", "t1", progress_cb=bad_cb)
    assert result.status == "completed"
    assert result.chunk_count == 1


def test_run_import_business_error_returns_failed_without_raising(monkeypatch):
    def fake_pipeline(state, progress_cb, tracer):
        state["warnings"].append("some warning")
        raise ImportPipelineError(MINERU_TIMEOUT, "MinerU 解析超时（超过 600 秒）")

    monkeypatch.setattr(service.graph, "run_pipeline", fake_pipeline)
    events = []
    result = run_import("doc-2", "k", "pdf", "a.pdf", "t2", progress_cb=lambda s, p, m: events.append((s, p, m)))
    assert result.status == "failed"
    assert result.error_code == MINERU_TIMEOUT
    assert result.error_message == "MinerU 解析超时（超过 600 秒）"
    assert result.chunk_count == 0
    assert result.warnings == ["some warning"]
    assert result.duration_ms >= 0
    # no completed 100 event on failure
    assert ("completed", 100, "导入完成") not in events


def test_run_import_partial_state_on_failure(monkeypatch):
    def fake_pipeline(state, progress_cb, tracer):
        state["metadata"] = {"title": "T"}
        state["md_object_key"] = "markdown/doc-3/normalized.md"
        state["chunks"] = [{"_id": "doc-3:0000"}]
        raise ImportPipelineError(EMBEDDING_FAILED, "本地 BGE-M3 编码失败")

    monkeypatch.setattr(service.graph, "run_pipeline", fake_pipeline)
    result = run_import("doc-3", "k", "md", "a.md", "t3")
    assert result.status == "failed"
    assert result.error_code == EMBEDDING_FAILED
    assert result.chunk_count == 0  # not indexed
    assert result.metadata == {"title": "T"}
    assert result.md_object_key == "markdown/doc-3/normalized.md"


def test_run_import_unexpected_exception_maps_internal_error_without_leaking(monkeypatch, caplog):
    def fake_pipeline(state, progress_cb, tracer):
        raise RuntimeError("secret-detail-xyz should not leak")

    monkeypatch.setattr(service.graph, "run_pipeline", fake_pipeline)
    with caplog.at_level("ERROR"):
        result = run_import("doc-4", "k", "md", "a.md", "t4")
    assert result.status == "failed"
    assert result.error_code == INTERNAL_ERROR
    assert "secret-detail-xyz" not in (result.error_message or "")
    assert result.error_message == service.INTERNAL_ERROR_MESSAGE
    assert result.duration_ms >= 0
    # traceback was logged
    assert any("导入发生未预期异常" in rec.message or "secret-detail-xyz" in str(rec.exc_info[1] if rec.exc_info else "") for rec in caplog.records)


def test_run_import_unsupported_type_from_real_pipeline(monkeypatch, tmp_path):
    # Exercise the real graph until the parse node rejects the type; no infra touched.
    result = run_import("doc-5", "originals/doc-5/original.exe", "exe", "a.exe", "t5")
    assert result.status == "failed"
    assert result.error_code == UNSUPPORTED_FILE_TYPE
    assert result.chunk_count == 0
    assert result.md_object_key is None


def test_run_import_missing_minio_object_is_internal_error(monkeypatch):
    # Real parse node path; get_bytes is patched to simulate an unreachable/unreadable object.
    from processor.import_processor.nodes import a_parse

    def boom(bucket, key):
        raise ConnectionError("minio unreachable")

    monkeypatch.setattr(a_parse.minio_utils, "get_bytes", boom)
    result = run_import("doc-6", "originals/doc-6/original.md", "md", "a.md", "t6")
    assert result.status == "failed"
    assert result.error_code == INTERNAL_ERROR
    assert result.error_message == "读取 MinIO 原文失败"


def test_run_import_trace_id_when_langfuse_fake_enabled(monkeypatch):
    class FakeObs:
        def __init__(self, name, trace_id=None):
            self.name = name
            self.trace_id = trace_id or "trace-abc"
            self.outputs = []
            self.ended = False

        def start_observation(self, name, **kwargs):
            return FakeObs(name, self.trace_id)

        def update(self, **kwargs):
            self.outputs.append(kwargs)

        def end(self):
            self.ended = True

    class FakeLangfuse:
        created = []

        def __init__(self, public_key=None, secret_key=None, host=None):
            self.root = FakeObs("root", "trace-abc")
            self.flushed = False
            FakeLangfuse.created.append(self)

        def start_observation(self, name, input=None):
            self.root.name = name
            self.root.input = input
            return self.root

        def flush(self):
            self.flushed = True

    from types import SimpleNamespace

    monkeypatch.setattr(
        observability,
        "settings",
        SimpleNamespace(
            langfuse_configured=lambda: True,
            LANGFUSE_PUBLIC_KEY="pk",
            LANGFUSE_SECRET_KEY="sk",
            LANGFUSE_HOST="http://langfuse.test",
        ),
    )
    monkeypatch.setattr(observability, "_get_langfuse_class", lambda: FakeLangfuse)

    def fake_pipeline(state, progress_cb, tracer):
        with tracer.span("parse") as info:
            info["raw_chars"] = 10
        state["chunks"] = [{"_id": "doc-7:0000"}]
        return state

    monkeypatch.setattr(service.graph, "run_pipeline", fake_pipeline)
    result = run_import("doc-7", "k", "md", "a.md", "t7")
    assert result.status == "completed"
    assert result.trace_id == "trace-abc"
    lf = FakeLangfuse.created[-1]
    assert lf.root.name == "import-pipeline"
    assert lf.root.input == {"doc_id": "doc-7", "filename": "a.md", "file_type": "md", "task_id": "t7"}
    assert lf.root.outputs and lf.root.outputs[-1]["output"]["status"] == "completed"
    assert lf.root.ended and lf.flushed


def test_run_import_survives_langfuse_init_failure(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        observability,
        "settings",
        SimpleNamespace(
            langfuse_configured=lambda: True,
            LANGFUSE_PUBLIC_KEY="pk",
            LANGFUSE_SECRET_KEY="sk",
            LANGFUSE_HOST="http://langfuse.test",
        ),
    )
    monkeypatch.setattr(observability, "_get_langfuse_class", lambda: (_ for _ in ()).throw(RuntimeError("langfuse down")))

    def fake_pipeline(state, progress_cb, tracer):
        state["chunks"] = [{"_id": "doc-8:0000"}]
        return state

    monkeypatch.setattr(service.graph, "run_pipeline", fake_pipeline)
    result = run_import("doc-8", "k", "md", "a.md", "t8")
    assert result.status == "completed"
    assert result.trace_id is None


def test_real_graph_progress_sequence_with_mocked_infra(monkeypatch, tmp_path):
    """Run the real node chain with all external I/O mocked; verify progress mapping."""
    from processor.import_processor.nodes import (
        a_parse,
        c_metadata,
        d_chunk,
        e_embed,
        f_index,
    )

    md = (
        "# 天弘余额宝货币市场基金基金产品资料概要（更新）\n\n"
        "基金类型：货币市场基金\n\n"
        "更新日期：2026年6月26日\n\n"
        "管理费 0.30%，托管费 0.07%。" + "本基金为货币市场基金，其预期收益和风险均低于债券型基金。" * 30
    )
    monkeypatch.setattr(a_parse.minio_utils, "get_bytes", lambda bucket, key: md.encode("utf-8"))
    monkeypatch.setattr(c_metadata.llm_utils, "chat_json", lambda *a, **k: {})
    written = {}

    def fake_put(bucket, key, data, content_type="application/octet-stream"):
        written[key] = (data, content_type)
        return key

    monkeypatch.setattr(c_metadata.minio_utils, "put_bytes", fake_put)
    monkeypatch.setattr(c_metadata.minio_utils, "normalized_md_key", lambda doc_id: f"markdown/{doc_id}/normalized.md")
    monkeypatch.setattr(e_embed.settings, "BGE_BATCH_SIZE", 2)
    monkeypatch.setattr(
        e_embed.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [[0.0] * 1024 for _ in texts], "sparse": [{1: 0.5} for _ in texts]},
    )

    class Milvus:
        def has_collection(self, name):
            return True

        def delete(self, **k):
            return {}

        def insert(self, **k):
            return {}

        def flush(self, collection_name=None):
            return {}

    class Coll:
        def create_index(self, *a, **k):
            return "idx"

        def delete_many(self, flt):
            return None

        def insert_many(self, docs, ordered=True):
            return None

    monkeypatch.setattr(f_index.milvus_utils, "ensure_chunks_collection", lambda: "fin_chunks_v1")
    monkeypatch.setattr(f_index.milvus_utils, "get_milvus_client", lambda: Milvus())
    monkeypatch.setattr(f_index.mongo_utils, "get_collection", lambda name: Coll())
    monkeypatch.setattr(f_index.minio_utils, "delete_prefix", lambda bucket, prefix: 0)
    monkeypatch.setattr(f_index.minio_utils, "put_bytes", lambda *a, **k: "k")

    events = []
    result = run_import(
        doc_id="doc-real",
        original_object_key="originals/doc-real/original.md",
        file_type="md",
        filename="天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.md",
        task_id="task-real",
        progress_cb=lambda s, p, m: events.append((s, p, m)),
    )
    assert result.status == "completed", (result.error_code, result.error_message)
    assert result.chunk_count >= 1
    assert result.md_object_key == "markdown/doc-real/normalized.md"
    assert result.metadata["product_type"] == "现金管理类"
    assert result.metadata["risk_level"] == "R1"
    assert result.metadata["source_type"] == "fund_summary"
    assert result.metadata["effective_date"] == "2026-06-26"
    stages = [e[0] for e in events]
    # ordered stages per contract
    order = ["converting", "cleaning", "metadata", "chunking", "embedding", "indexing", "completed"]
    assert [s for s in order if s in stages] == order
    assert stages.index("converting") < stages.index("cleaning") < stages.index("metadata")
    assert ("cleaning", 30, "正在清洗与规范化 Markdown") in events
    assert ("metadata", 40, "正在抽取文档元数据") in events
    assert ("chunking", 50, "正在按章节结构分块") in events
    embed_events = [(p, m) for s, p, m in events if s == "embedding"]
    assert embed_events[0][0] == 55 and embed_events[-1][0] == 85
    index_progress = [p for s, p, m in events if s == "indexing"]
    assert index_progress == [90, 92, 98]
    assert events[-1] == ("completed", 100, "导入完成")
