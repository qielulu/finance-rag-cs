"""Integration tests (real MongoDB/MinIO; skipped automatically when unavailable)."""

from __future__ import annotations

import importlib.util
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config.settings import settings
from utils import minio_utils, mongo_utils
from web.import_server.services import mock_adapter


def _admin_available() -> bool:
    users = mongo_utils.get_collection("users")
    return users.find_one({"username": settings.SEED_ADMIN_USERNAME}) is not None


@pytest.mark.integration
def test_mock_mode_full_flow_against_real_infra(monkeypatch):
    try:
        if not mongo_utils.ping_mongo():
            pytest.skip("MongoDB 不可用")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"MongoDB 不可用: {exc}")
    try:
        minio_utils.ensure_bucket()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"MinIO 不可用: {exc}")
    if not _admin_available():
        pytest.skip("admin 用户不存在，请先运行 scripts/seed_users.py")

    monkeypatch.setattr(settings, "WORKFLOW_MODE", "mock")
    monkeypatch.setattr(mock_adapter, "STAGE_DELAY", 0)
    from web.import_server.main import app

    unique = uuid.uuid4().hex[:10]
    filename = f"itest-mock-{unique}.txt"
    doc_id = None
    with TestClient(app) as client:
        login = client.post(
            "/api/auth/login",
            json={
                "username": settings.SEED_ADMIN_USERNAME,
                "password": settings.SEED_ADMIN_PASSWORD,
            },
        )
        assert login.status_code == 200
        try:
            upload = client.post(
                "/api/documents/upload",
                files={"files": (filename, b"integration mock test content", "text/plain")},
            )
            assert upload.status_code == 202, upload.text
            item = upload.json()["items"][0]
            doc_id = item["doc_id"]
            task_id = item["task_id"]
            task = None
            for _ in range(50):
                task = client.get(f"/api/tasks/{task_id}").json()
                if task["status"] in ("completed", "failed"):
                    break
                time.sleep(0.1)
            assert task is not None
            assert task["status"] == "completed"
            assert task["progress"] == 100
            assert task["trace_url"] is None

            listed = client.get(f"/api/documents?q={filename}")
            assert listed.status_code == 200
            assert listed.json()["total"] == 1
            assert listed.json()["items"][0]["doc_id"] == doc_id

            detail = client.get(f"/api/documents/{doc_id}")
            assert detail.status_code == 200
            detail_body = detail.json()
            assert detail_body["document"]["status"] == "completed"
            assert detail_body["document"]["chunk_count"] == 3
            assert detail_body["latest_task_id"] == task_id
            assert detail_body["md_preview"] == ""

            reimport = client.post(f"/api/documents/{doc_id}/reimport")
            assert reimport.status_code == 202
            re_task_id = reimport.json()["task_id"]
            re_task = None
            for _ in range(50):
                re_task = client.get(f"/api/tasks/{re_task_id}").json()
                if re_task["status"] in ("completed", "failed"):
                    break
                time.sleep(0.1)
            assert re_task is not None
            assert re_task["status"] == "completed"

            deleted = client.delete(f"/api/documents/{doc_id}")
            assert deleted.status_code == 200
            assert deleted.json() == {"ok": True}
            assert client.get(f"/api/documents/{doc_id}").status_code == 404
            doc_id = None
        finally:
            if doc_id:
                try:
                    client.delete(f"/api/documents/{doc_id}")
                except Exception:  # noqa: BLE001
                    pass
        logout = client.post("/api/auth/logout")
        assert logout.status_code == 200
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json() == {"authenticated": False, "user": None}


@pytest.mark.integration
def test_real_mode_full_flow_with_import_processor(monkeypatch):
    try:
        has_import_processor = (
            importlib.util.find_spec("processor.import_processor.service") is not None
        )
    except (ImportError, ModuleNotFoundError, ValueError):
        has_import_processor = False
    if not has_import_processor:
        pytest.skip("processor.import_processor.service 不可用，real 集成测试跳过")
    try:
        if not mongo_utils.ping_mongo():
            pytest.skip("MongoDB 不可用")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"MongoDB 不可用: {exc}")
    try:
        minio_utils.ensure_bucket()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"MinIO 不可用: {exc}")
    if not _admin_available():
        pytest.skip("admin 用户不存在，请先运行 scripts/seed_users.py")

    seed_dir = Path(__file__).resolve().parents[3] / "data" / "seed"
    pdfs = sorted(seed_dir.glob("*.pdf"), key=lambda p: p.stat().st_size)
    if not pdfs:
        pytest.skip("data/seed 下没有可用的 PDF 语料")
    pdf = pdfs[0]

    monkeypatch.setattr(settings, "WORKFLOW_MODE", "real")
    from web.import_server.main import app

    unique = uuid.uuid4().hex[:10]
    filename = f"itest-real-{unique}.pdf"
    doc_id = None
    with TestClient(app) as client:
        login = client.post(
            "/api/auth/login",
            json={
                "username": settings.SEED_ADMIN_USERNAME,
                "password": settings.SEED_ADMIN_PASSWORD,
            },
        )
        assert login.status_code == 200
        try:
            upload = client.post(
                "/api/documents/upload",
                files={"files": (filename, pdf.read_bytes(), "application/pdf")},
            )
            assert upload.status_code == 202, upload.text
            item = upload.json()["items"][0]
            doc_id = item["doc_id"]
            task_id = item["task_id"]
            deadline = time.time() + max(settings.MINERU_TIMEOUT_SECONDS + 60, 120)
            task = None
            while time.time() < deadline:
                task = client.get(f"/api/tasks/{task_id}").json()
                if task["status"] in ("completed", "failed"):
                    break
                time.sleep(2)
            assert task is not None
            assert task["status"] == "completed", task

            detail = client.get(f"/api/documents/{doc_id}").json()
            assert detail["document"]["status"] == "completed"
            assert detail["document"]["chunk_count"] > 0
            assert detail["document"]["md_object_key"]
            assert detail["md_preview"]
            chunks = client.get(
                f"/api/documents/{doc_id}/chunks?page=1&page_size=100"
            ).json()
            assert chunks["total"] == detail["document"]["chunk_count"]
            first_count = chunks["total"]

            reimport = client.post(f"/api/documents/{doc_id}/reimport")
            assert reimport.status_code == 202
            re_task_id = reimport.json()["task_id"]
            deadline = time.time() + max(settings.MINERU_TIMEOUT_SECONDS + 60, 120)
            re_task = None
            while time.time() < deadline:
                re_task = client.get(f"/api/tasks/{re_task_id}").json()
                if re_task["status"] in ("completed", "failed"):
                    break
                time.sleep(2)
            assert re_task is not None
            assert re_task["status"] == "completed", re_task
            chunks_after = client.get(
                f"/api/documents/{doc_id}/chunks?page=1&page_size=100"
            ).json()
            assert chunks_after["total"] == first_count

            deleted = client.delete(f"/api/documents/{doc_id}")
            assert deleted.status_code == 200
            assert client.get(f"/api/documents/{doc_id}").status_code == 404
            assert mongo_utils.get_collection("chunks").count_documents({"doc_id": doc_id}) == 0
            assert minio_utils.list_prefix(
                settings.MINIO_BUCKET_NAME, f"originals/{doc_id}/"
            ) == []
            assert minio_utils.list_prefix(
                settings.MINIO_BUCKET_NAME, f"markdown/{doc_id}/"
            ) == []
            doc_id = None
        finally:
            if doc_id:
                try:
                    client.delete(f"/api/documents/{doc_id}")
                except Exception:  # noqa: BLE001
                    pass
