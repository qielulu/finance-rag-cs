"""Lifespan startup checks (Mongo ping, indexes, bucket, mode validation)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from config.settings import settings
from utils import mongo_utils


def test_lifespan_creates_indexes_and_ensures_bucket(patched_env, user_hashes):
    fake_db, fake_store = patched_env
    from web.import_server.main import app

    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200

    user_indexes = [kwargs.get("name") for _, kwargs in fake_db.get_collection("users").indexes]
    doc_indexes = [
        kwargs.get("name") for _, kwargs in fake_db.get_collection("documents").indexes
    ]
    task_indexes = [
        kwargs.get("name") for _, kwargs in fake_db.get_collection("import_tasks").indexes
    ]
    assert "uniq_username" in user_indexes
    assert "uniq_filename_norm" in doc_indexes
    assert "idx_documents_updated_at" in doc_indexes
    assert "idx_documents_status" in doc_indexes
    assert "idx_tasks_doc_created" in task_indexes
    assert "idx_tasks_status" in task_indexes
    assert fake_store.ensured


def test_lifespan_fails_fast_when_mongo_ping_fails(patched_env, monkeypatch):
    from web.import_server.main import app

    class FailingAdmin:
        def command(self, name, *args, **kwargs):
            raise RuntimeError("mongo ping failed")

    class FailingClient:
        admin = FailingAdmin()

    monkeypatch.setattr(mongo_utils, "get_mongo_client", lambda: FailingClient())
    with pytest.raises(RuntimeError, match="mongo ping failed"):
        with TestClient(app):
            pass


def test_lifespan_rejects_invalid_workflow_mode(patched_env, monkeypatch):
    from web.import_server.main import app

    monkeypatch.setattr(settings, "WORKFLOW_MODE", "weird")
    with pytest.raises(RuntimeError, match="WORKFLOW_MODE"):
        with TestClient(app):
            pass
