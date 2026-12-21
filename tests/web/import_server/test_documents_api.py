"""Documents/chunks/reimport/delete/tasks API tests (offline)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from config.settings import settings
from web.import_server.routes import documents as document_routes
from web.import_server.services import workflow_adapter


def test_list_documents_pagination_sorting_and_exact_fields(
    client, login, create_document
):
    base = datetime.now(timezone.utc)
    create_document(
        doc_id="d-old",
        filename="old.md",
        updated_at=base - timedelta(hours=2),
    )
    create_document(
        doc_id="d-new",
        filename="new.md",
        updated_at=base,
        status="failed",
        error={"code": "MINERU_PARSE_FAILED", "message": "解析失败"},
        chunk_count=4,
        file_size=999,
    )
    create_document(
        doc_id="d-mid",
        filename="mid.md",
        updated_at=base - timedelta(hours=1),
    )
    login(client)
    response = client.get("/api/documents")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 3
    assert data["page"] == 1
    assert data["page_size"] == 20
    assert [item["doc_id"] for item in data["items"]] == ["d-new", "d-mid", "d-old"]
    expected_keys = {
        "doc_id",
        "filename",
        "file_type",
        "title",
        "product_name",
        "product_type",
        "risk_level",
        "status",
        "chunk_count",
        "error",
        "file_size",
        "updated_at",
    }
    for item in data["items"]:
        assert set(item.keys()) == expected_keys
    first = data["items"][0]
    assert first["error"] == {"code": "MINERU_PARSE_FAILED", "message": "解析失败"}
    assert first["chunk_count"] == 4
    assert first["file_size"] == 999
    assert first["updated_at"].endswith("Z")
    assert data["items"][2]["error"] is None

    page2 = client.get("/api/documents?page=2&page_size=2")
    assert page2.status_code == 200
    body = page2.json()
    assert body["page"] == 2
    assert body["page_size"] == 2
    assert body["total"] == 3
    assert [item["doc_id"] for item in body["items"]] == ["d-old"]


def test_list_documents_status_filter_and_invalid_status(
    client, login, create_document
):
    create_document(filename="a.md", status="completed")
    create_document(filename="b.md", status="failed", error={"code": "X", "message": "y"})
    create_document(filename="c.pdf", status="queued")
    login(client)

    completed = client.get("/api/documents?status=completed").json()
    assert completed["total"] == 1
    assert completed["items"][0]["filename"] == "a.md"

    queued = client.get("/api/documents?status=queued").json()
    assert queued["total"] == 1
    assert queued["items"][0]["filename"] == "c.pdf"

    invalid = client.get("/api/documents?status=bogus")
    assert invalid.status_code == 400
    assert invalid.json() == {"detail": "无效的状态筛选"}


def test_list_documents_search_is_case_insensitive_and_escapes_regex(
    client, login, create_document
):
    create_document(
        filename="Alpha.Beta(1).md",
        title="招募说明书",
        product_name="稳健理财A",
    )
    create_document(
        filename="other.md",
        title="Other",
        product_name="Other",
    )
    login(client)

    by_filename = client.get("/api/documents?q=alpha.beta(1)").json()
    assert by_filename["total"] == 1
    assert by_filename["items"][0]["filename"] == "Alpha.Beta(1).md"

    by_title = client.get("/api/documents?q=招募").json()
    assert by_title["total"] == 1
    assert by_title["items"][0]["filename"] == "Alpha.Beta(1).md"

    by_product = client.get("/api/documents?q=稳健理财a").json()
    assert by_product["total"] == 1

    literal = client.get("/api/documents?q=.*").json()
    assert literal["total"] == 0


def test_document_detail_preview_latest_task_and_fields(
    client, login, create_document, create_task, fake_store
):
    content = "甲" * 9000
    key = "markdown/d1/normalized.md"
    fake_store.put_bytes(settings.MINIO_BUCKET_NAME, key, content.encode("utf-8"))
    base = datetime.now(timezone.utc)
    doc = create_document(
        doc_id="d1",
        filename="产品.md",
        md_object_key=key,
        status="completed",
        chunk_count=2,
        created_at=base - timedelta(days=1),
        updated_at=base,
    )
    create_task(doc["_id"], task_id="task-old", created_at=base - timedelta(hours=1))
    create_task(doc["_id"], task_id="task-new", created_at=base)
    login(client)

    response = client.get("/api/documents/d1")
    assert response.status_code == 200
    data = response.json()
    assert set(data.keys()) == {"document", "md_preview", "latest_task_id"}
    assert data["latest_task_id"] == "task-new"
    assert len(data["md_preview"]) == 8000
    assert data["md_preview"] == content[:8000]
    document = data["document"]
    assert set(document.keys()) == {
        "doc_id",
        "filename",
        "file_type",
        "title",
        "product_name",
        "product_type",
        "risk_level",
        "status",
        "chunk_count",
        "error",
        "file_size",
        "source",
        "sha256",
        "effective_date",
        "source_type",
        "original_object_key",
        "md_object_key",
        "created_by",
        "created_at",
        "updated_at",
    }
    assert document["doc_id"] == "d1"
    assert document["md_object_key"] == key
    assert document["error"] is None
    assert document["created_at"].endswith("Z")
    assert document["updated_at"].endswith("Z")


def test_document_detail_md_read_failure_and_missing_document(
    client, login, create_document, fake_store
):
    create_document(
        doc_id="d2",
        filename="missing-md.md",
        md_object_key="markdown/d2/normalized.md",
    )
    fake_store.fail_get_keys.add("markdown/d2/normalized.md")
    login(client)
    response = client.get("/api/documents/d2")
    assert response.status_code == 200
    assert response.json()["md_preview"] == ""

    create_document(doc_id="d3", filename="no-md.md", md_object_key=None)
    response = client.get("/api/documents/d3")
    assert response.status_code == 200
    assert response.json()["md_preview"] == ""
    assert response.json()["latest_task_id"] is None

    missing = client.get("/api/documents/nope")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "文档不存在"}


def test_document_detail_includes_error_object(
    client, login, create_document, create_task
):
    doc = create_document(
        doc_id="d-fail",
        filename="fail.md",
        status="failed",
        error={"code": "EMPTY_CONTENT", "message": "内容为空"},
    )
    create_task(doc["_id"], task_id="t-fail", status="failed", stage="failed")
    login(client)
    data = client.get("/api/documents/d-fail").json()
    assert data["document"]["error"] == {
        "code": "EMPTY_CONTENT",
        "message": "内容为空",
    }
    assert data["latest_task_id"] == "t-fail"


def test_document_detail_effective_date_is_always_string(
    client, login, create_document
):
    create_document(
        doc_id="d-queued-ed",
        filename="queued-ed.md",
        status="queued",
        effective_date="",
    )
    create_document(
        doc_id="d-completed-ed",
        filename="completed-ed.md",
        status="completed",
        effective_date="2026-12-01",
    )
    create_document(
        doc_id="d-legacy-null-ed",
        filename="legacy-ed.md",
        status="completed",
        effective_date=None,
    )
    login(client)

    queued = client.get("/api/documents/d-queued-ed").json()["document"]
    assert queued["effective_date"] == ""
    assert isinstance(queued["effective_date"], str)

    completed = client.get("/api/documents/d-completed-ed").json()["document"]
    assert completed["effective_date"] == "2026-12-01"
    assert isinstance(completed["effective_date"], str)

    legacy = client.get("/api/documents/d-legacy-null-ed").json()["document"]
    assert legacy["effective_date"] == ""
    assert isinstance(legacy["effective_date"], str)


def test_chunks_pagination_ordering_and_missing_document(
    client, login, create_document, create_chunk
):
    create_document(doc_id="d-chunks", filename="chunks.md")
    for idx in [2, 0, 1]:
        create_chunk("d-chunks", idx, text=f"text-{idx}", section_path=f"S{idx}")
    login(client)

    page1 = client.get("/api/documents/d-chunks/chunks?page=1&page_size=2")
    assert page1.status_code == 200
    data = page1.json()
    assert data["total"] == 3
    assert data["page"] == 1
    assert data["page_size"] == 2
    assert [item["chunk_index"] for item in data["items"]] == [0, 1]
    assert [item["chunk_id"] for item in data["items"]] == [
        "d-chunks:0000",
        "d-chunks:0001",
    ]
    assert set(data["items"][0].keys()) == {
        "chunk_id",
        "chunk_index",
        "section_path",
        "char_count",
        "text",
    }
    assert data["items"][0]["section_path"] == "S0"
    assert data["items"][0]["char_count"] == len("text-0")
    assert data["items"][0]["text"] == "text-0"

    page2 = client.get("/api/documents/d-chunks/chunks?page=2&page_size=2").json()
    assert [item["chunk_index"] for item in page2["items"]] == [2]

    missing = client.get("/api/documents/no-such/chunks")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "文档不存在"}


def test_reimport_not_found_and_active_conflict(
    client, login, create_document, create_task
):
    login(client)
    missing = client.post("/api/documents/nope/reimport")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "文档不存在"}

    doc = create_document(doc_id="d-active", filename="active.md", status="completed")
    create_task(doc["_id"], status="running", stage="embedding", progress=70)
    conflict = client.post("/api/documents/d-active/reimport")
    assert conflict.status_code == 409
    assert conflict.json() == {"detail": "文档正在导入中，请稍后再试"}


def test_reimport_success_preserves_metadata_and_schedules_job(
    client, login, create_document, create_task, fake_db, capture_jobs
):
    base = datetime.now(timezone.utc) - timedelta(minutes=5)
    doc = create_document(
        doc_id="d-re",
        filename="reimport.pdf",
        file_type="pdf",
        status="completed",
        title="标题",
        product_name="产品",
        product_type="权益类",
        risk_level="R4",
        effective_date="2026-03-03",
        source_type="fund_prospectus",
        chunk_count=6,
        md_object_key="markdown/d-re/normalized.md",
        original_object_key="originals/d-re/original.pdf",
        updated_at=base,
    )
    create_task(doc["_id"], task_id="old-task")
    login(client)
    response = client.post("/api/documents/d-re/reimport")
    assert response.status_code == 202
    data = response.json()
    assert set(data.keys()) == {"doc_id", "task_id", "status"}
    assert data["doc_id"] == "d-re"
    assert data["status"] == "queued"
    assert data["task_id"] != "old-task"

    saved_doc = fake_db.get_collection("documents").find_one({"_id": "d-re"})
    assert saved_doc["status"] == "queued"
    assert saved_doc["error"] is None
    assert saved_doc["updated_at"] > base
    assert saved_doc["title"] == "标题"
    assert saved_doc["product_name"] == "产品"
    assert saved_doc["product_type"] == "权益类"
    assert saved_doc["risk_level"] == "R4"
    assert saved_doc["effective_date"] == "2026-03-03"
    assert saved_doc["source_type"] == "fund_prospectus"
    assert saved_doc["chunk_count"] == 6
    assert saved_doc["md_object_key"] == "markdown/d-re/normalized.md"

    tasks = fake_db.get_collection("import_tasks").docs
    new_task = next(t for t in tasks if t["_id"] == data["task_id"])
    assert new_task["doc_id"] == "d-re"
    assert new_task["status"] == "queued"
    assert new_task["stage"] == "queued"
    assert new_task["progress"] == 0
    assert new_task["message"] == "排队中"
    assert new_task["created_by"] == "admin"
    assert new_task["started_at"] is None
    assert new_task["finished_at"] is None
    assert new_task["duration_ms"] is None
    assert len(tasks) == 2

    assert capture_jobs[0] == [
        {
            "doc_id": "d-re",
            "task_id": data["task_id"],
            "original_object_key": "originals/d-re/original.pdf",
            "file_type": "pdf",
            "filename": "reimport.pdf",
        }
    ]


def test_delete_document_not_found_and_active_conflict(
    client, login, create_document, create_task
):
    login(client)
    missing = client.delete("/api/documents/nope")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "文档不存在"}

    doc = create_document(doc_id="d-del-active", filename="active.md", status="completed")
    create_task(doc["_id"], status="queued", stage="queued", progress=0)
    conflict = client.delete("/api/documents/d-del-active")
    assert conflict.status_code == 409
    assert conflict.json() == {"detail": "文档正在导入中，请稍后再试"}


def test_delete_document_calls_adapter_and_cleans_records(
    client, login, create_document, create_task, fake_db, fake_store, monkeypatch
):
    doc = create_document(
        doc_id="d-del",
        filename="del.md",
        original_object_key="originals/d-del/original.md",
    )
    other = create_document(doc_id="d-keep", filename="keep.md")
    create_task(doc["_id"], task_id="t1", status="completed")
    create_task(doc["_id"], task_id="t2", status="failed")
    create_task(other["_id"], task_id="t-other", status="completed")
    fake_store.put_bytes(
        settings.MINIO_BUCKET_NAME, "originals/d-del/original.md", b"data"
    )
    fake_store.put_bytes(
        settings.MINIO_BUCKET_NAME, "markdown/d-del/normalized.md", b"md"
    )
    called = {}

    def fake_delete_document(doc_id):
        called["doc_id"] = doc_id

    monkeypatch.setattr(document_routes.adapter, "delete_document", fake_delete_document)
    login(client)
    response = client.delete("/api/documents/d-del")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert called["doc_id"] == "d-del"
    assert fake_db.get_collection("documents").find_one({"_id": "d-del"}) is None
    assert fake_db.get_collection("documents").find_one({"_id": "d-keep"}) is not None
    remaining_tasks = fake_db.get_collection("import_tasks").docs
    assert [t["_id"] for t in remaining_tasks] == ["t-other"]
    assert "originals/d-del/original.md" not in fake_store.objects
    # markdown/{doc_id}/ is owned by the workflow adapter (real mode).
    assert "markdown/d-del/normalized.md" in fake_store.objects


def test_delete_document_adapter_failure_returns_500_and_keeps_records(
    client, login, create_document, create_task, fake_db, fake_store, monkeypatch
):
    doc = create_document(doc_id="d-del2", filename="del2.md")
    create_task(doc["_id"], task_id="t-del2")
    fake_store.put_bytes(settings.MINIO_BUCKET_NAME, "originals/d-del2/original.md", b"x")

    def failing_delete(doc_id):
        raise RuntimeError("workflow delete failed")

    monkeypatch.setattr(document_routes.adapter, "delete_document", failing_delete)
    login(client)
    response = client.delete("/api/documents/d-del2")
    assert response.status_code == 500
    assert response.json() == {"detail": "删除文档数据失败，请稍后重试"}
    assert fake_db.get_collection("documents").find_one({"_id": "d-del2"}) is not None
    assert (
        fake_db.get_collection("import_tasks").find_one({"_id": "t-del2"}) is not None
    )
    assert "originals/d-del2/original.md" in fake_store.objects


def test_task_endpoint_fields_and_trace_url(
    client, login, create_document, create_task, monkeypatch
):
    doc = create_document(doc_id="d-task", filename="task.md")
    create_task(
        doc["_id"],
        task_id="task-1",
        status="completed",
        stage="completed",
        progress=100,
        message="导入完成",
        trace_id="abc123",
        duration_ms=888,
    )
    login(client)

    monkeypatch.setattr(
        settings,
        "LANGFUSE_TRACE_URL_TEMPLATE",
        "http://lf.local/project/p1/traces/{trace_id}",
    )
    response = client.get("/api/tasks/task-1")
    assert response.status_code == 200
    data = response.json()
    assert set(data.keys()) == {
        "task_id",
        "doc_id",
        "status",
        "stage",
        "progress",
        "message",
        "error",
        "trace_id",
        "trace_url",
        "duration_ms",
    }
    assert data["task_id"] == "task-1"
    assert data["doc_id"] == "d-task"
    assert data["trace_id"] == "abc123"
    assert data["trace_url"] == "http://lf.local/project/p1/traces/abc123"
    assert data["duration_ms"] == 888
    assert data["error"] is None

    create_task(doc["_id"], task_id="task-2", trace_id=None)
    no_trace = client.get("/api/tasks/task-2").json()
    assert no_trace["trace_url"] is None

    create_task(doc["_id"], task_id="task-3", trace_id="zzz")
    monkeypatch.setattr(settings, "LANGFUSE_TRACE_URL_TEMPLATE", "")
    no_template = client.get("/api/tasks/task-3").json()
    assert no_template["trace_url"] is None
    assert no_template["trace_id"] == "zzz"

    missing = client.get("/api/tasks/nope")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "任务不存在"}


def test_task_error_serialization(client, login, create_document, create_task):
    doc = create_document(doc_id="d-task-err", filename="task-err.md")
    create_task(
        doc["_id"],
        task_id="task-fail",
        status="failed",
        stage="failed",
        progress=40,
        message="导入失败",
        error={"code": "EMBEDDING_FAILED", "message": "向量化失败"},
        duration_ms=50,
    )
    login(client)
    data = client.get("/api/tasks/task-fail").json()
    assert data["error"] == {"code": "EMBEDDING_FAILED", "message": "向量化失败"}
    assert data["status"] == "failed"
    assert data["stage"] == "failed"
