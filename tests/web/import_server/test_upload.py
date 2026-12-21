"""Upload validation, override and storage failure tests (offline)."""

from __future__ import annotations

import hashlib

import pytest

from config.settings import settings
from utils import minio_utils


def _files(*items):
    return [
        ("files", (name, data, "application/octet-stream")) for name, data in items
    ]


def test_upload_success_creates_documents_tasks_and_schedules_jobs(
    client, login, fake_db, fake_store, capture_jobs
):
    login(client)
    response = client.post(
        "/api/documents/upload",
        files=_files(
            ("C:\\fakepath\\Report.PDF", b"%PDF-1.4 fake"),
            ("Notes.md", b"# title\nbody"),
        ),
    )
    assert response.status_code == 202, response.text
    data = response.json()
    assert [item["filename"] for item in data["items"]] == [
        "Report.PDF",
        "Notes.md",
    ]
    assert all(item["status"] == "queued" for item in data["items"])
    doc_ids = [item["doc_id"] for item in data["items"]]
    task_ids = [item["task_id"] for item in data["items"]]
    assert len(set(doc_ids)) == 2
    assert len(set(task_ids)) == 2

    docs = fake_db.get_collection("documents").docs
    assert len(docs) == 2
    first = next(d for d in docs if d["_id"] == doc_ids[0])
    assert first["filename"] == "Report.PDF"
    assert first["filename_norm"] == "report.pdf"
    assert first["file_type"] == "pdf"
    assert first["file_size"] == len(b"%PDF-1.4 fake")
    assert first["sha256"] == hashlib.sha256(b"%PDF-1.4 fake").hexdigest()
    assert first["source"] == "upload"
    assert first["original_object_key"] == f"originals/{doc_ids[0]}/original.pdf"
    assert first["md_object_key"] is None
    assert first["status"] == "queued"
    assert first["error"] is None
    assert first["title"] == "Report"
    assert first["product_name"] == "Report"
    assert first["product_type"] == "其他"
    assert first["risk_level"] == "未知"
    assert first["effective_date"] is None
    assert first["source_type"] == "other"
    assert first["chunk_count"] == 0
    assert first["created_by"] == "admin"
    assert first["created_at"] is not None
    assert first["updated_at"] is not None

    tasks = fake_db.get_collection("import_tasks").docs
    assert len(tasks) == 2
    task = next(t for t in tasks if t["_id"] == task_ids[0])
    assert task["doc_id"] == doc_ids[0]
    assert task["status"] == "queued"
    assert task["stage"] == "queued"
    assert task["progress"] == 0
    assert task["message"] == "排队中"
    assert task["error"] is None
    assert task["trace_id"] is None
    assert task["started_at"] is None
    assert task["finished_at"] is None
    assert task["duration_ms"] is None
    assert task["created_by"] == "admin"

    assert fake_store.objects[f"originals/{doc_ids[0]}/original.pdf"]["content_type"] == (
        "application/pdf"
    )
    assert fake_store.objects[f"originals/{doc_ids[1]}/original.md"]["content_type"] == (
        "text/markdown; charset=utf-8"
    )

    assert len(capture_jobs) == 1
    jobs = capture_jobs[0]
    assert [job["filename"] for job in jobs] == ["Report.PDF", "Notes.md"]
    assert [job["doc_id"] for job in jobs] == doc_ids
    assert [job["task_id"] for job in jobs] == task_ids
    assert jobs[0]["original_object_key"] == first["original_object_key"]


@pytest.mark.parametrize(
    "filename,data,expected_type,expected_ct",
    [
        ("a.pdf", b"pdf", "pdf", "application/pdf"),
        ("a.md", b"md", "md", "text/markdown; charset=utf-8"),
        ("a.txt", b"txt", "txt", "text/plain; charset=utf-8"),
        ("a.doc", b"doc", "doc", "application/octet-stream"),
        ("a.docx", b"docx", "docx", "application/octet-stream"),
    ],
)
def test_upload_content_types(
    client,
    login,
    fake_db,
    fake_store,
    capture_jobs,
    filename,
    data,
    expected_type,
    expected_ct,
):
    login(client)
    response = client.post("/api/documents/upload", files=_files((filename, data)))
    assert response.status_code == 202
    doc_id = response.json()["items"][0]["doc_id"]
    key = f"originals/{doc_id}/original.{expected_type}"
    assert fake_store.objects[key]["content_type"] == expected_ct
    doc = fake_db.get_collection("documents").find_one({"_id": doc_id})
    assert doc["file_type"] == expected_type


def test_upload_empty_request_returns_400(client, login, fake_db):
    login(client)
    response = client.post("/api/documents/upload")
    assert response.status_code == 400
    body = response.json()
    assert body["detail"] == "文件校验失败"
    assert body["errors"][0]["reason"] == (
        f"一次最多上传 {settings.MAX_FILES_PER_REQUEST} 个文件"
    )
    assert fake_db.get_collection("documents").docs == []


def test_upload_too_many_files_is_rejected_without_side_effects(
    client, login, fake_db, fake_store
):
    login(client)
    files = [
        ("files", (f"f{i}.txt", b"x", "text/plain")) for i in range(11)
    ]
    response = client.post("/api/documents/upload", files=files)
    assert response.status_code == 400
    body = response.json()
    assert body["detail"] == "文件校验失败"
    assert body["errors"] == [
        {
            "filename": "",
            "reason": f"一次最多上传 {settings.MAX_FILES_PER_REQUEST} 个文件",
        }
    ]
    assert fake_db.get_collection("documents").docs == []
    assert fake_db.get_collection("import_tasks").docs == []
    assert fake_store.objects == {}


def test_upload_same_batch_duplicate_is_rejected(client, login, fake_db, fake_store):
    login(client)
    response = client.post(
        "/api/documents/upload",
        files=_files(
            ("Report.PDF", b"one"),
            (" report.pdf ", b"two"),
        ),
    )
    assert response.status_code == 400
    body = response.json()
    assert body["detail"] == "文件校验失败"
    reasons = [err["reason"] for err in body["errors"]]
    assert any(r.startswith("同一批中存在同名文件：") for r in reasons)
    assert fake_db.get_collection("documents").docs == []
    assert fake_store.objects == {}


def test_upload_validation_errors_are_all_or_nothing(client, login, fake_db, fake_store):
    login(client)
    long_name = "a" * 121 + ".txt"
    response = client.post(
        "/api/documents/upload",
        files=_files(
            ("bad.exe", b"x"),
            ("empty.txt", b""),
            (long_name, b"x"),
            ("good.txt", b"ok"),
        ),
    )
    assert response.status_code == 400
    body = response.json()
    assert body["detail"] == "文件校验失败"
    reasons = {err["filename"]: err["reason"] for err in body["errors"]}
    assert reasons["bad.exe"] == (
        "不支持的文件类型，仅支持 .pdf / .docx / .doc / .md / .txt"
    )
    assert reasons["empty.txt"] == "文件内容为空"
    assert reasons[long_name] == "文件名过长（最多 120 字符）"
    assert "good.txt" not in reasons
    assert fake_db.get_collection("documents").docs == []
    assert fake_db.get_collection("import_tasks").docs == []
    assert fake_store.objects == {}


def test_upload_empty_filename_and_oversize(
    client, login, fake_db, fake_store, monkeypatch
):
    login(client)
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    response = client.post(
        "/api/documents/upload",
        files=[
            ("files", ("   ", b"x", "text/plain")),
            ("files", ("big.txt", b"a" * (1024 * 1024 + 1), "text/plain")),
        ],
    )
    assert response.status_code == 400
    errors = response.json()["errors"]
    by_name = {err["filename"]: err["reason"] for err in errors}
    assert by_name[""] == "文件名不能为空"
    assert by_name["big.txt"] == "文件超过 1MB 限制"
    assert fake_store.objects == {}


def test_upload_filename_normalization_fullwidth_and_path(
    client, login, fake_db, capture_jobs
):
    login(client)
    response = client.post(
        "/api/documents/upload",
        files=_files(("dir/ＡＢＣ　Doc.MD", b"hello")),
    )
    assert response.status_code == 202
    doc = fake_db.get_collection("documents").docs[0]
    assert doc["filename"] == "ＡＢＣ　Doc.MD"
    assert doc["filename_norm"] == "abc doc.md"


def test_upload_active_document_conflict_returns_409(
    client, login, create_document, create_task
):
    doc = create_document(
        filename="产品公告.pdf",
        file_type="pdf",
        status="completed",
    )
    create_task(doc["_id"], status="running", stage="embedding", progress=70)
    login(client)
    response = client.post(
        "/api/documents/upload",
        files=_files(("产品公告.pdf", b"new content")),
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "文档「产品公告.pdf」正在导入中，请稍后再试"}


def test_upload_active_document_status_conflict_returns_409(
    client, login, create_document
):
    create_document(filename="处理中.md", status="chunking")
    login(client)
    response = client.post(
        "/api/documents/upload",
        files=_files(("处理中.md", b"new content")),
    )
    assert response.status_code == 409
    assert response.json() == {
        "detail": "文档「处理中.md」正在导入中，请稍后再试"
    }


def test_upload_same_name_override_reuses_doc_id_and_preserves_metadata(
    client, login, create_document, fake_db, capture_jobs
):
    old_doc = create_document(
        filename="Report.PDF",
        filename_norm="report.pdf",
        file_type="pdf",
        status="completed",
        title="旧标题",
        product_name="旧产品",
        product_type="固收类",
        risk_level="R2",
        effective_date="2026-01-01",
        source_type="fund_summary",
        chunk_count=5,
        md_object_key="markdown/old/normalized.md",
        original_object_key="originals/old/original.pdf",
    )
    login(client)
    response = client.post(
        "/api/documents/upload",
        files=_files(("report.pdf", b"new pdf bytes")),
    )
    assert response.status_code == 202
    doc_id = response.json()["items"][0]["doc_id"]
    assert doc_id == old_doc["_id"]

    docs = fake_db.get_collection("documents").docs
    assert len(docs) == 1
    updated = docs[0]
    assert updated["filename"] == "report.pdf"
    assert updated["file_size"] == len(b"new pdf bytes")
    assert updated["sha256"] == hashlib.sha256(b"new pdf bytes").hexdigest()
    assert updated["status"] == "queued"
    assert updated["error"] is None
    assert updated["original_object_key"] == f"originals/{doc_id}/original.pdf"
    assert updated["created_by"] == "admin"
    assert updated["title"] == "旧标题"
    assert updated["product_name"] == "旧产品"
    assert updated["product_type"] == "固收类"
    assert updated["risk_level"] == "R2"
    assert updated["effective_date"] == "2026-01-01"
    assert updated["source_type"] == "fund_summary"
    assert updated["chunk_count"] == 5
    assert updated["md_object_key"] == "markdown/old/normalized.md"
    assert updated["created_at"] == old_doc["created_at"]

    tasks = fake_db.get_collection("import_tasks").docs
    assert len(tasks) == 1
    assert tasks[0]["doc_id"] == doc_id
    assert tasks[0]["status"] == "queued"
    assert capture_jobs[0][0]["original_object_key"] == (
        f"originals/{doc_id}/original.pdf"
    )


def test_upload_minio_failure_cleans_up_new_objects(
    client, login, fake_db, fake_store, monkeypatch
):
    login(client)
    calls = {"n": 0}
    original = fake_store.put_bytes

    def failing_put(bucket, key, data, content_type="application/octet-stream"):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise RuntimeError("minio down")
        return original(bucket, key, data, content_type)

    monkeypatch.setattr(minio_utils, "put_bytes", failing_put)
    response = client.post(
        "/api/documents/upload",
        files=_files(("a.txt", b"aaa"), ("b.txt", b"bbb")),
    )
    assert response.status_code == 500
    assert response.json() == {"detail": "文件存储失败，请稍后重试"}
    assert fake_db.get_collection("documents").docs == []
    assert fake_db.get_collection("import_tasks").docs == []
    assert fake_store.objects == {}


def test_upload_db_failure_rolls_back_records_and_new_objects(
    client, login, fake_db, fake_store
):
    login(client)
    fake_db.get_collection("import_tasks").fail_insert = True
    response = client.post(
        "/api/documents/upload", files=_files(("a.txt", b"aaa"))
    )
    assert response.status_code == 500
    assert response.json() == {"detail": "保存文档记录失败，请稍后重试"}
    assert fake_db.get_collection("documents").docs == []
    assert fake_db.get_collection("import_tasks").docs == []
    assert fake_store.objects == {}
