"""Background executor tests (offline, no MinerU/BGE/GPU)."""

from __future__ import annotations

import pytest

from web.import_server.services import mock_adapter
from web.import_server.services import tasks as tasks_service
from web.import_server.services import workflow_adapter
from web.import_server.services.workflow_adapter import ImportResultView


def _job(doc_id, task_id, filename="产品公告.md", file_type="md"):
    return {
        "doc_id": doc_id,
        "task_id": task_id,
        "original_object_key": f"originals/{doc_id}/original.{file_type}",
        "file_type": file_type,
        "filename": filename,
    }


def _seed_queued(create_document, create_task, **doc_overrides):
    filename = doc_overrides.pop("filename", "产品公告.md")
    fields = {"status": "queued", "filename": filename}
    fields.update(doc_overrides)
    doc = create_document(**fields)
    task = create_task(
        doc["_id"],
        status="queued",
        stage="queued",
        progress=0,
        message="排队中",
        started_at=None,
        finished_at=None,
        duration_ms=None,
    )
    return doc, task


async def test_executor_with_mock_adapter_completes_task_and_document(
    monkeypatch, create_document, create_task, fake_db, fake_store
):
    monkeypatch.setattr(mock_adapter, "STAGE_DELAY", 0)
    doc, task = _seed_queued(
        create_document,
        create_task,
        filename="稳健固收报告.pdf",
        file_type="pdf",
        status="queued",
        chunk_count=9,
        md_object_key="markdown/old/normalized.md",
    )
    await tasks_service.process_jobs([_job(doc["_id"], task["_id"], "稳健固收报告.pdf", "pdf")])

    saved_task = fake_db.get_collection("import_tasks").find_one({"_id": task["_id"]})
    assert saved_task["status"] == "completed"
    assert saved_task["stage"] == "completed"
    assert saved_task["progress"] == 100
    assert saved_task["message"] == "导入完成"
    assert saved_task["error"] is None
    assert saved_task["started_at"] is not None
    assert saved_task["finished_at"] is not None
    assert isinstance(saved_task["duration_ms"], int)

    saved_doc = fake_db.get_collection("documents").find_one({"_id": doc["_id"]})
    assert saved_doc["status"] == "completed"
    assert saved_doc["error"] is None
    assert saved_doc["chunk_count"] == 3
    assert saved_doc["md_object_key"] is None
    assert saved_doc["title"] == "稳健固收报告"
    assert saved_doc["product_name"] == "稳健固收报告"
    assert saved_doc["product_type"] == "固收类"
    assert saved_doc["risk_level"] == "R2"
    assert saved_doc["source_type"] == "periodic_report"
    assert saved_doc["effective_date"] == ""


async def test_executor_progress_callbacks_update_task_and_document(
    monkeypatch, create_document, create_task, fake_db
):
    doc, task = _seed_queued(create_document, create_task)
    snapshots = []

    def fake_run_import(
        doc_id, original_object_key, file_type, filename, task_id, progress_cb
    ):
        progress_cb("converting", 10, "解析中")
        snapshots.append(
            (
                fake_db.get_collection("import_tasks").find_one({"_id": task_id}),
                fake_db.get_collection("documents").find_one({"_id": doc_id}),
            )
        )
        progress_cb("cleaning", 30, "清洗中")
        progress_cb("metadata", 40, "元数据")
        progress_cb("chunking", 50, "分块")
        progress_cb("embedding", 55, "向量 1")
        progress_cb("embedding", 85, "向量 2")
        progress_cb("indexing", 90, "入库 1")
        progress_cb("indexing", 98, "入库 2")
        progress_cb("completed", 100, "不应处理")
        snapshots.append(
            (
                fake_db.get_collection("import_tasks").find_one({"_id": task_id}),
                fake_db.get_collection("documents").find_one({"_id": doc_id}),
            )
        )
        return ImportResultView(
            doc_id=doc_id,
            status="completed",
            chunk_count=4,
            md_object_key=f"markdown/{doc_id}/normalized.md",
            metadata={
                "title": "新标题",
                "product_name": "新产品",
                "product_type": "混合类",
                "risk_level": "R3",
                "effective_date": "2026-05-01",
                "source_type": "fund_prospectus",
            },
            duration_ms=321,
            trace_id="trace-abc",
        )

    monkeypatch.setattr(workflow_adapter, "run_import", fake_run_import)
    await tasks_service.process_jobs([_job(doc["_id"], task["_id"])])

    first_task, first_doc = snapshots[0]
    assert first_task["status"] == "running"
    assert first_task["stage"] == "converting"
    assert first_task["progress"] == 10
    assert first_task["message"] == "解析中"
    assert first_doc["status"] == "converting"

    before_finish_task, _ = snapshots[-1]
    assert before_finish_task["stage"] == "indexing"
    assert before_finish_task["progress"] == 98
    assert before_finish_task["message"] == "入库 2"

    saved_task = fake_db.get_collection("import_tasks").find_one({"_id": task["_id"]})
    assert saved_task["status"] == "completed"
    assert saved_task["stage"] == "completed"
    assert saved_task["progress"] == 100
    assert saved_task["message"] == "导入完成"
    assert saved_task["error"] is None
    assert saved_task["trace_id"] == "trace-abc"
    assert saved_task["duration_ms"] == 321
    assert saved_task["finished_at"] is not None
    assert saved_task["started_at"] is not None

    saved_doc = fake_db.get_collection("documents").find_one({"_id": doc["_id"]})
    assert saved_doc["status"] == "completed"
    assert saved_doc["chunk_count"] == 4
    assert saved_doc["md_object_key"] == f"markdown/{doc['_id']}/normalized.md"
    assert saved_doc["title"] == "新标题"
    assert saved_doc["product_name"] == "新产品"
    assert saved_doc["product_type"] == "混合类"
    assert saved_doc["risk_level"] == "R3"
    assert saved_doc["effective_date"] == "2026-05-01"
    assert saved_doc["source_type"] == "fund_prospectus"


async def test_executor_uses_asyncio_to_thread(
    monkeypatch, create_document, create_task
):
    doc, task = _seed_queued(create_document, create_task)
    recorded = {}

    async def fake_to_thread(func, *args):
        recorded["func"] = func
        recorded["args"] = args
        return func(*args)

    def fake_run_import(doc_id, key, file_type, filename, task_id, progress_cb):
        assert doc_id == doc["_id"]
        assert key == f"originals/{doc_id}/original.md"
        assert file_type == "md"
        assert filename == "产品公告.md"
        assert task_id == task["_id"]
        assert callable(progress_cb)
        return ImportResultView(
            doc_id=doc_id,
            status="completed",
            chunk_count=1,
            metadata={},
            duration_ms=10,
        )

    monkeypatch.setattr(tasks_service.asyncio, "to_thread", fake_to_thread)
    monkeypatch.setattr(workflow_adapter, "run_import", fake_run_import)
    await tasks_service.process_jobs([_job(doc["_id"], task["_id"])])
    assert recorded["func"] is fake_run_import
    assert recorded["args"][0] == doc["_id"]
    assert recorded["args"][4] == task["_id"]
    assert callable(recorded["args"][5])


@pytest.mark.parametrize(
    "error_code,expected_chunk_count",
    [
        ("MINERU_PARSE_FAILED", 5),
        ("EMPTY_CONTENT", 5),
        ("EMBEDDING_FAILED", 5),
        ("MILVUS_WRITE_FAILED", 0),
        ("MONGO_WRITE_FAILED", 0),
    ],
)
async def test_executor_failed_result_and_chunk_count_rules(
    monkeypatch,
    create_document,
    create_task,
    fake_db,
    error_code,
    expected_chunk_count,
):
    doc, task = _seed_queued(
        create_document,
        create_task,
        status="completed",
        chunk_count=5,
        md_object_key="markdown/old/normalized.md",
        title="旧标题",
        product_name="旧产品",
        product_type="固收类",
        risk_level="R2",
        effective_date="2026-02-02",
        source_type="fund_summary",
        error=None,
    )
    # _seed_queued passed status="queued" first and again via overrides; force queued.
    fake_db.get_collection("documents").update_one(
        {"_id": doc["_id"]}, {"$set": {"status": "queued"}}
    )

    def fake_run_import(
        doc_id, original_object_key, file_type, filename, task_id, progress_cb
    ):
        progress_cb("metadata", 40, "元数据")
        return ImportResultView(
            doc_id=doc_id,
            status="failed",
            error_code=error_code,
            error_message="导入失败原因",
            duration_ms=77,
            trace_id="trace-fail",
        )

    monkeypatch.setattr(workflow_adapter, "run_import", fake_run_import)
    await tasks_service.process_jobs([_job(doc["_id"], task["_id"])])

    saved_task = fake_db.get_collection("import_tasks").find_one({"_id": task["_id"]})
    assert saved_task["status"] == "failed"
    assert saved_task["stage"] == "failed"
    assert saved_task["progress"] == 40
    assert saved_task["message"] == "导入失败"
    assert saved_task["error"] == {
        "code": error_code,
        "message": "导入失败原因",
    }
    assert saved_task["trace_id"] == "trace-fail"
    assert saved_task["duration_ms"] == 77
    assert saved_task["finished_at"] is not None

    saved_doc = fake_db.get_collection("documents").find_one({"_id": doc["_id"]})
    assert saved_doc["status"] == "failed"
    assert saved_doc["error"] == {
        "code": error_code,
        "message": "导入失败原因",
    }
    assert saved_doc["chunk_count"] == expected_chunk_count
    assert saved_doc["md_object_key"] == "markdown/old/normalized.md"
    assert saved_doc["title"] == "旧标题"
    assert saved_doc["product_name"] == "旧产品"
    assert saved_doc["product_type"] == "固收类"
    assert saved_doc["risk_level"] == "R2"
    assert saved_doc["effective_date"] == "2026-02-02"
    assert saved_doc["source_type"] == "fund_summary"


async def test_executor_exception_maps_internal_error_without_leaking_stack(
    monkeypatch, create_document, create_task, fake_db
):
    doc, task = _seed_queued(
        create_document,
        create_task,
        chunk_count=7,
        md_object_key="markdown/old/normalized.md",
    )

    def fake_run_import(
        doc_id, original_object_key, file_type, filename, task_id, progress_cb
    ):
        raise RuntimeError("super secret internal detail")

    monkeypatch.setattr(workflow_adapter, "run_import", fake_run_import)
    await tasks_service.process_jobs([_job(doc["_id"], task["_id"])])

    saved_task = fake_db.get_collection("import_tasks").find_one({"_id": task["_id"]})
    assert saved_task["status"] == "failed"
    assert saved_task["stage"] == "failed"
    assert saved_task["progress"] == 0
    assert saved_task["message"] == "导入失败"
    assert saved_task["error"] == {
        "code": "INTERNAL_ERROR",
        "message": "导入过程发生未预期错误，请查看服务端日志",
    }
    assert "secret" not in saved_task["error"]["message"]
    assert saved_task["finished_at"] is not None
    assert isinstance(saved_task["duration_ms"], int)

    saved_doc = fake_db.get_collection("documents").find_one({"_id": doc["_id"]})
    assert saved_doc["status"] == "failed"
    assert saved_doc["error"] == saved_task["error"]
    assert saved_doc["chunk_count"] == 7
    assert saved_doc["md_object_key"] == "markdown/old/normalized.md"


async def test_executor_swallows_progress_callback_exceptions(
    monkeypatch, create_document, create_task, fake_db
):
    doc, task = _seed_queued(create_document, create_task)
    tasks_collection = fake_db.get_collection("import_tasks")
    original_update = tasks_collection.update_one
    raised = {"done": False}

    def flaky_update(filt, update):
        set_doc = update.get("$set", {})
        if "stage" in set_doc and not raised["done"]:
            raised["done"] = True
            raise RuntimeError("callback db update failed")
        return original_update(filt, update)

    def fake_run_import(
        doc_id, original_object_key, file_type, filename, task_id, progress_cb
    ):
        progress_cb("converting", 10, "解析中")
        progress_cb("cleaning", 30, "清洗中")
        return ImportResultView(
            doc_id=doc_id,
            status="completed",
            chunk_count=2,
            metadata={},
            duration_ms=25,
        )

    monkeypatch.setattr(tasks_collection, "update_one", flaky_update)
    monkeypatch.setattr(workflow_adapter, "run_import", fake_run_import)
    await tasks_service.process_jobs([_job(doc["_id"], task["_id"])])

    assert raised["done"] is True
    saved_task = fake_db.get_collection("import_tasks").find_one({"_id": task["_id"]})
    assert saved_task["status"] == "completed"
    assert saved_task["progress"] == 100
    saved_doc = fake_db.get_collection("documents").find_one({"_id": doc["_id"]})
    assert saved_doc["status"] == "completed"
    assert saved_doc["chunk_count"] == 2


async def test_process_jobs_runs_multiple_jobs_sequentially(
    monkeypatch, create_document, create_task, fake_db
):
    doc1 = create_document(status="queued", filename="one.md")
    task1 = create_task(
        doc1["_id"],
        status="queued",
        stage="queued",
        progress=0,
        started_at=None,
        finished_at=None,
        duration_ms=None,
    )
    doc2 = create_document(status="queued", filename="two.md")
    task2 = create_task(
        doc2["_id"],
        status="queued",
        stage="queued",
        progress=0,
        started_at=None,
        finished_at=None,
        duration_ms=None,
    )
    order = []

    def fake_run_import(
        doc_id, original_object_key, file_type, filename, task_id, progress_cb
    ):
        order.append(doc_id)
        return ImportResultView(
            doc_id=doc_id,
            status="completed",
            chunk_count=1,
            metadata={"title": filename, "product_name": filename},
            duration_ms=5,
        )

    monkeypatch.setattr(workflow_adapter, "run_import", fake_run_import)
    await tasks_service.process_jobs(
        [
            _job(doc1["_id"], task1["_id"], "one.md"),
            _job(doc2["_id"], task2["_id"], "two.md"),
        ]
    )
    assert order == [doc1["_id"], doc2["_id"]]
    for task_id in (task1["_id"], task2["_id"]):
        saved = fake_db.get_collection("import_tasks").find_one({"_id": task_id})
        assert saved["status"] == "completed"
