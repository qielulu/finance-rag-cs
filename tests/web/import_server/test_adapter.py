"""Workflow adapter tests: mock stages + real lazy import conversion."""

from __future__ import annotations

import sys
import types

import pytest

from config.settings import settings
from web.import_server.services import mock_adapter, workflow_adapter
from web.import_server.services.workflow_adapter import ImportResultView


def test_mock_adapter_stage_sequence_and_result(monkeypatch):
    monkeypatch.setattr(settings, "WORKFLOW_MODE", "mock")
    monkeypatch.setattr(mock_adapter, "STAGE_DELAY", 0)
    events = []

    def progress_cb(stage, progress, message):
        events.append((stage, progress, message))

    result = workflow_adapter.run_import(
        "doc1",
        "originals/doc1/original.pdf",
        "pdf",
        "稳健固收产品报告.pdf",
        "task1",
        progress_cb,
    )
    assert isinstance(result, ImportResultView)
    assert [(stage, prog) for stage, prog, _ in events] == [
        ("converting", 10),
        ("cleaning", 30),
        ("metadata", 40),
        ("chunking", 50),
        ("embedding", 55),
        ("embedding", 70),
        ("embedding", 85),
        ("indexing", 90),
        ("indexing", 98),
    ]
    assert all(isinstance(msg, str) and msg for _, _, msg in events)
    assert result.doc_id == "doc1"
    assert result.status == "completed"
    assert result.chunk_count == 3
    assert result.md_object_key is None
    assert result.error_code is None
    assert result.error_message is None
    assert result.trace_id is None
    assert result.duration_ms >= 0
    metadata = result.metadata
    assert set(metadata.keys()) == {
        "title",
        "product_name",
        "product_type",
        "risk_level",
        "effective_date",
        "source_type",
    }
    assert metadata["title"] == "稳健固收产品报告"
    assert metadata["product_name"] == "稳健固收产品报告"
    assert metadata["product_type"] in {"现金管理类", "固收类", "混合类", "权益类", "其他"}
    assert metadata["risk_level"] in {"R1", "R2", "R3", "R4", "R5", "未知"}
    assert metadata["source_type"] in {
        "fund_prospectus",
        "fund_summary",
        "fund_contract",
        "periodic_report",
        "wealth_manual",
        "risk_disclosure",
        "other",
    }
    assert metadata["effective_date"] == ""


def test_mock_adapter_only_lists_allowed_stage_enums():
    monkeypatch_delay = mock_adapter.STAGE_DELAY
    mock_adapter.STAGE_DELAY = 0
    try:
        events = []
        mock_adapter.run_import(
            "d",
            "k",
            "md",
            "普通文件.md",
            "t",
            lambda *args: events.append(args),
        )
    finally:
        mock_adapter.STAGE_DELAY = monkeypatch_delay
    assert {stage for stage, _, _ in events} <= {
        "converting",
        "cleaning",
        "metadata",
        "chunking",
        "embedding",
        "indexing",
    }
    assert mock_adapter.delete_document("d") is None


def test_real_adapter_raises_clear_runtime_error_when_module_missing(
    monkeypatch,
):
    monkeypatch.setattr(settings, "WORKFLOW_MODE", "real")
    monkeypatch.setitem(sys.modules, "processor.import_processor.service", None)
    with pytest.raises(RuntimeError) as exc_info:
        workflow_adapter.run_import("d", "k", "md", "f.md", "t", None)
    assert str(exc_info.value).startswith("导入工作流模块未就绪：")
    with pytest.raises(RuntimeError) as exc_info:
        workflow_adapter.delete_document("d")
    assert str(exc_info.value).startswith("导入工作流模块未就绪：")


def test_real_adapter_converts_attributes_and_delegates(monkeypatch):
    monkeypatch.setattr(settings, "WORKFLOW_MODE", "real")
    calls = {}
    service_module = types.ModuleType("processor.import_processor.service")

    class ExternalResult:
        doc_id = "external-doc"
        status = "completed"
        chunk_count = 12
        md_object_key = "markdown/d/normalized.md"
        metadata = {
            "title": "T",
            "product_name": "P",
            "product_type": "权益类",
            "risk_level": "R4",
            "effective_date": "2026-01-02",
            "source_type": "fund_prospectus",
        }
        warnings = ["w1"]
        error_code = None
        error_message = None
        duration_ms = 456
        trace_id = "trace-1"

    def external_run_import(
        doc_id, original_object_key, file_type, filename, task_id, progress_cb=None
    ):
        calls["run"] = {
            "doc_id": doc_id,
            "original_object_key": original_object_key,
            "file_type": file_type,
            "filename": filename,
            "task_id": task_id,
            "progress_cb": progress_cb,
        }
        if progress_cb:
            progress_cb("converting", 10, "解析中")
        return ExternalResult()

    def external_delete_document(doc_id):
        calls["delete"] = doc_id

    service_module.run_import = external_run_import
    service_module.delete_document = external_delete_document
    parent_module = types.ModuleType("processor.import_processor")
    parent_module.__path__ = []
    monkeypatch.setitem(sys.modules, "processor.import_processor", parent_module)
    monkeypatch.setitem(
        sys.modules, "processor.import_processor.service", service_module
    )

    events = []
    result = workflow_adapter.run_import(
        "doc-1",
        "originals/doc-1/original.md",
        "md",
        "f.md",
        "task-1",
        lambda *args: events.append(args),
    )
    assert isinstance(result, ImportResultView)
    assert result.doc_id == "external-doc"
    assert result.status == "completed"
    assert result.chunk_count == 12
    assert result.md_object_key == "markdown/d/normalized.md"
    assert result.metadata == ExternalResult.metadata
    assert result.warnings == ["w1"]
    assert result.duration_ms == 456
    assert result.trace_id == "trace-1"
    assert events == [("converting", 10, "解析中")]
    assert calls["run"]["original_object_key"] == "originals/doc-1/original.md"
    assert calls["run"]["file_type"] == "md"
    assert calls["run"]["filename"] == "f.md"
    assert calls["run"]["task_id"] == "task-1"

    workflow_adapter.delete_document("doc-1")
    assert calls["delete"] == "doc-1"
