"""Paste-text endpoint tests (offline)."""

from __future__ import annotations

import hashlib
import re

import pytest

from config.settings import settings


def test_paste_default_filename_and_storage(
    client, login, fake_db, fake_store, capture_jobs
):
    login(client)
    response = client.post(
        "/api/documents/paste", json={"content": "# 标题\\n\\n正文内容"}
    )
    assert response.status_code == 202, response.text
    data = response.json()
    assert data["status"] == "queued"
    assert re.fullmatch(r"粘贴文本-\d{8}-\d{6}\.md", data["filename"])
    assert set(data.keys()) == {"doc_id", "task_id", "filename", "status"}

    doc = fake_db.get_collection("documents").find_one({"_id": data["doc_id"]})
    assert doc["source"] == "paste"
    assert doc["file_type"] == "md"
    assert doc["filename"] == data["filename"]
    payload = "# 标题\\n\\n正文内容".encode("utf-8")
    assert doc["file_size"] == len(payload)
    assert doc["sha256"] == hashlib.sha256(payload).hexdigest()
    key = f"originals/{data['doc_id']}/original.md"
    assert doc["original_object_key"] == key
    assert fake_store.objects[key]["data"] == payload
    assert fake_store.objects[key]["content_type"] == "text/markdown; charset=utf-8"
    assert capture_jobs[0][0]["doc_id"] == data["doc_id"]
    assert capture_jobs[0][0]["file_type"] == "md"
    assert capture_jobs[0][0]["filename"] == data["filename"]


@pytest.mark.parametrize(
    "provided,expected",
    [
        ("notes", "notes.md"),
        ("notes.md", "notes.md"),
        ("notes.MD", "notes.MD"),
        ("dir\\sub/report.txt", "report.txt.md"),
        ("  spaced  ", "spaced.md"),
    ],
)
def test_paste_filename_normalization(
    client, login, fake_db, capture_jobs, provided, expected
):
    login(client)
    response = client.post(
        "/api/documents/paste",
        json={"filename": provided, "content": "hello"},
    )
    assert response.status_code == 202, response.text
    assert response.json()["filename"] == expected
    doc = fake_db.get_collection("documents").docs[0]
    assert doc["filename"] == expected
    assert doc["filename_norm"] == expected.lower()


def test_paste_analytics_empty_content_returns_400(client, login):
    login(client)
    for payload in [{"content": ""}, {"content": "   \n\t "}, {}]:
        response = client.post("/api/documents/paste", json=payload)
        assert response.status_code == 400
        assert response.json() == {"detail": "粘贴内容不能为空"}


def test_paste_content_too_long(client, login, monkeypatch):
    login(client)
    monkeypatch.setattr(settings, "MAX_PASTE_CHARS", 5)
    response = client.post("/api/documents/paste", json={"content": "123456"})
    assert response.status_code == 400
    assert response.json() == {"detail": "粘贴内容过长（最多 5 字符）"}


def test_paste_filename_too_long(client, login):
    login(client)
    long_name = "a" * 118 + ".md"
    response = client.post(
        "/api/documents/paste",
        json={"filename": long_name, "content": "hello"},
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "文件名过长（最多 120 字符）"}


def test_paste_active_conflict_returns_409(
    client, login, create_document, create_task
):
    doc = create_document(filename="same.md", status="completed")
    create_task(doc["_id"], status="queued", stage="queued", progress=0)
    login(client)
    response = client.post(
        "/api/documents/paste",
        json={"filename": "same", "content": "hello"},
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "文档「same.md」正在导入中，请稍后再试"}


def test_paste_override_reuses_doc_id_and_marks_source_paste(
    client, login, create_document, fake_db, fake_store, capture_jobs
):
    old_doc = create_document(
        filename="笔记.md",
        filename_norm="笔记.md",
        source="upload",
        status="completed",
        title="旧标题",
        product_name="旧产品",
        chunk_count=2,
        md_object_key="markdown/old/normalized.md",
    )
    login(client)
    response = client.post(
        "/api/documents/paste",
        json={"filename": "笔记", "content": "新的粘贴内容"},
    )
    assert response.status_code == 202
    data = response.json()
    assert data["doc_id"] == old_doc["_id"]
    assert data["filename"] == "笔记.md"

    docs = fake_db.get_collection("documents").docs
    assert len(docs) == 1
    updated = docs[0]
    assert updated["source"] == "paste"
    assert updated["file_type"] == "md"
    assert updated["status"] == "queued"
    assert updated["error"] is None
    assert updated["title"] == "旧标题"
    assert updated["chunk_count"] == 2
    assert updated["md_object_key"] == "markdown/old/normalized.md"
    key = f"originals/{old_doc['_id']}/original.md"
    assert updated["original_object_key"] == key
    assert fake_store.objects[key]["data"] == "新的粘贴内容".encode("utf-8")
    assert capture_jobs[0][0]["original_object_key"] == key
