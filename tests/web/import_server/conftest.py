"""Offline test fixtures for the import server (in-memory Mongo/MinIO stand-ins)."""

from __future__ import annotations

import copy
import re
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from config.settings import settings
from utils import minio_utils, mongo_utils
from web.common import auth as auth_module


def _sort_key(value):
    if value is None:
        return (0, 0, "")
    if isinstance(value, datetime):
        return (1, value.timestamp(), "")
    if isinstance(value, (int, float)):
        return (2, float(value), "")
    return (3, 0, str(value))


class FakeCursor:
    def __init__(self, docs):
        self._docs = docs

    def sort(self, key_or_list, direction=None):
        if isinstance(key_or_list, str):
            specs = [(key_or_list, 1 if direction is None else direction)]
        else:
            specs = list(key_or_list)
        for field, dirn in reversed(specs):
            reverse = int(dirn) < 0
            self._docs.sort(key=lambda d: _sort_key(d.get(field)), reverse=reverse)
        return self

    def skip(self, count):
        self._docs = self._docs[count:]
        return self

    def limit(self, count):
        self._docs = self._docs[:count]
        return self

    def __iter__(self):
        for doc in self._docs:
            yield copy.deepcopy(doc)


class FakeCollection:
    def __init__(self, name):
        self.name = name
        self.docs: list[dict] = []
        self.indexes: list[tuple] = []
        self.fail_update = False
        self.fail_insert = False
        self.update_calls = 0

    def create_index(self, keys, **kwargs):
        self.indexes.append((keys, kwargs))
        return kwargs.get("name") or "idx"

    def create_indexes(self, indexes):
        for spec in indexes:
            self.indexes.append((spec, {}))
        return "ok"

    def _match(self, doc, filt):
        for key, expected in (filt or {}).items():
            if key == "$or":
                if not any(self._match(doc, sub) for sub in expected):
                    return False
                continue
            if key == "$and":
                if not all(self._match(doc, sub) for sub in expected):
                    return False
                continue
            if isinstance(expected, dict) and any(
                str(op).startswith("$") for op in expected.keys()
            ):
                value = doc.get(key)
                for op, operand in expected.items():
                    if op == "$in":
                        if value not in operand:
                            return False
                    elif op == "$nin":
                        if value in operand:
                            return False
                    elif op == "$ne":
                        if value == operand:
                            return False
                    elif op == "$exists":
                        if (key in doc) != bool(operand):
                            return False
                    elif op == "$regex":
                        if not isinstance(value, str):
                            return False
                        flags = (
                            re.IGNORECASE
                            if "i" in str(expected.get("$options", ""))
                            else 0
                        )
                        if re.search(operand, value, flags) is None:
                            return False
                    elif op == "$options":
                        continue
                    else:
                        raise NotImplementedError(f"unsupported operator: {op}")
                continue
            if doc.get(key) != expected:
                return False
        return True

    def find(self, filt=None, projection=None):
        matched = [d for d in self.docs if self._match(d, filt or {})]
        return FakeCursor(matched)

    def find_one(self, filt=None, projection=None):
        for doc in self.docs:
            if self._match(doc, filt or {}):
                return copy.deepcopy(doc)
        return None

    def insert_one(self, doc):
        if self.fail_insert:
            raise RuntimeError("fake insert failure")
        self.docs.append(copy.deepcopy(doc))
        return SimpleNamespace(inserted_id=doc.get("_id"))

    def update_one(self, filt, update):
        self.update_calls += 1
        if self.fail_update:
            raise RuntimeError("fake update failure")
        for doc in self.docs:
            if self._match(doc, filt or {}):
                if "$set" in update:
                    doc.update(copy.deepcopy(update["$set"]))
                return SimpleNamespace(matched_count=1, modified_count=1)
        return SimpleNamespace(matched_count=0, modified_count=0)

    def delete_one(self, filt):
        for idx, doc in enumerate(self.docs):
            if self._match(doc, filt or {}):
                del self.docs[idx]
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)

    def delete_many(self, filt):
        keep = [d for d in self.docs if not self._match(d, filt or {})]
        deleted = len(self.docs) - len(keep)
        self.docs = keep
        return SimpleNamespace(deleted_count=deleted)

    def count_documents(self, filt=None):
        return len([d for d in self.docs if self._match(d, filt or {})])

    def distinct(self, field, filt=None):
        values = []
        for doc in self.docs:
            if not self._match(doc, filt or {}):
                continue
            value = doc.get(field)
            if value is not None and value not in values:
                values.append(value)
        return values


class FakeDB:
    def __init__(self):
        self.collections: dict[str, FakeCollection] = {}

    def get_collection(self, name):
        return self.collections.setdefault(name, FakeCollection(name))

    def __getitem__(self, name):
        return self.get_collection(name)


class FakeAdmin:
    def __init__(self):
        self.commands: list[str] = []

    def command(self, name, *args, **kwargs):
        self.commands.append(name)
        return {"ok": 1}


class FakeMongoClient:
    def __init__(self):
        self.admin = FakeAdmin()


class FakeStore:
    def __init__(self):
        self.objects: dict[str, dict] = {}
        self.ensured: list[str] = []
        self.fail_get_keys: set[str] = set()

    def ensure_bucket(self, bucket=None):
        name = bucket or settings.MINIO_BUCKET_NAME
        self.ensured.append(name)
        return name

    def put_bytes(self, bucket, key, data, content_type="application/octet-stream"):
        name = bucket or settings.MINIO_BUCKET_NAME
        self.objects[key] = {
            "bucket": name,
            "data": bytes(data),
            "content_type": content_type,
        }
        return key

    def get_bytes(self, bucket, key):
        if key in self.fail_get_keys:
            raise RuntimeError("fake minio read failure")
        if key not in self.objects:
            raise KeyError(key)
        return self.objects[key]["data"]

    def delete_prefix(self, bucket, prefix):
        keys = [k for k in self.objects if k.startswith(prefix)]
        for key in keys:
            del self.objects[key]
        return len(keys)


@pytest.fixture
def fake_db():
    return FakeDB()


@pytest.fixture
def fake_store():
    return FakeStore()


@pytest.fixture
def patched_env(monkeypatch, fake_db, fake_store):
    fake_client = FakeMongoClient()
    monkeypatch.setattr(mongo_utils, "get_collection", fake_db.get_collection)
    monkeypatch.setattr(mongo_utils, "get_mongo_client", lambda: fake_client)
    monkeypatch.setattr(auth_module, "get_collection", fake_db.get_collection)
    monkeypatch.setattr(minio_utils, "ensure_bucket", fake_store.ensure_bucket)
    monkeypatch.setattr(minio_utils, "put_bytes", fake_store.put_bytes)
    monkeypatch.setattr(minio_utils, "get_bytes", fake_store.get_bytes)
    monkeypatch.setattr(minio_utils, "delete_prefix", fake_store.delete_prefix)
    monkeypatch.setattr(settings, "WORKFLOW_MODE", "mock")
    return fake_db, fake_store


@pytest.fixture(scope="session")
def user_hashes():
    from web.common.auth import hash_password

    return {
        "admin": hash_password("admin123"),
        "user": hash_password("user123"),
    }


@pytest.fixture
def seeded(patched_env, user_hashes):
    fake_db, fake_store = patched_env
    now = datetime.now(timezone.utc)
    users = fake_db.get_collection("users")
    users.insert_one(
        {
            "username": "admin",
            "password_hash": user_hashes["admin"],
            "role": "admin",
            "created_at": now,
        }
    )
    users.insert_one(
        {
            "username": "user",
            "password_hash": user_hashes["user"],
            "role": "user",
            "created_at": now,
        }
    )
    return fake_db, fake_store


@pytest.fixture
def client(seeded):
    from web.import_server.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def login():
    def _login(test_client, username="admin", password="admin123"):
        response = test_client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )
        assert response.status_code == 200, response.text
        return response

    return _login


@pytest.fixture
def capture_jobs(monkeypatch):
    from web.import_server.services import tasks as tasks_service

    scheduled: list[list[dict]] = []

    async def _fake_process_jobs(jobs):
        scheduled.append(jobs)

    monkeypatch.setattr(tasks_service, "process_jobs", _fake_process_jobs)
    return scheduled


@pytest.fixture
def create_document(patched_env):
    fake_db, _ = patched_env
    from web.import_server.schemas import normalize_filename, utcnow

    def _create(**overrides):
        now = overrides.pop("updated_at", utcnow())
        created_at = overrides.pop("created_at", now)
        doc_id = overrides.pop("doc_id", uuid.uuid4().hex)
        filename = overrides.pop("filename", "产品公告.md")
        doc = {
            "_id": doc_id,
            "filename": filename,
            "filename_norm": overrides.pop(
                "filename_norm", normalize_filename(filename)
            ),
            "file_type": overrides.pop("file_type", "md"),
            "file_size": overrides.pop("file_size", 128),
            "sha256": overrides.pop("sha256", "a" * 64),
            "source": overrides.pop("source", "upload"),
            "original_object_key": overrides.pop(
                "original_object_key", f"originals/{doc_id}/original.md"
            ),
            "md_object_key": overrides.pop("md_object_key", None),
            "status": overrides.pop("status", "completed"),
            "error": overrides.pop("error", None),
            "title": overrides.pop("title", "产品公告"),
            "product_name": overrides.pop("product_name", "产品公告"),
            "product_type": overrides.pop("product_type", "固收类"),
            "risk_level": overrides.pop("risk_level", "R2"),
            "effective_date": overrides.pop("effective_date", "2026-01-01"),
            "source_type": overrides.pop("source_type", "fund_summary"),
            "chunk_count": overrides.pop("chunk_count", 0),
            "created_by": overrides.pop("created_by", "admin"),
            "created_at": created_at,
            "updated_at": now,
        }
        doc.update(overrides)
        fake_db.get_collection("documents").insert_one(doc)
        return doc

    return _create


@pytest.fixture
def create_task(patched_env):
    fake_db, _ = patched_env
    from web.import_server.schemas import utcnow

    def _create(doc_id, **overrides):
        now = overrides.pop("created_at", utcnow())
        task = {
            "_id": overrides.pop("task_id", uuid.uuid4().hex),
            "doc_id": doc_id,
            "status": overrides.pop("status", "completed"),
            "stage": overrides.pop("stage", "completed"),
            "progress": overrides.pop("progress", 100),
            "message": overrides.pop("message", "导入完成"),
            "error": overrides.pop("error", None),
            "trace_id": overrides.pop("trace_id", None),
            "created_by": overrides.pop("created_by", "admin"),
            "created_at": now,
            "started_at": overrides.pop("started_at", now),
            "finished_at": overrides.pop("finished_at", now),
            "duration_ms": overrides.pop("duration_ms", 120),
        }
        task.update(overrides)
        fake_db.get_collection("import_tasks").insert_one(task)
        return task

    return _create


@pytest.fixture
def create_chunk(patched_env):
    fake_db, _ = patched_env
    from web.import_server.schemas import utcnow

    def _create(doc_id, chunk_index, **overrides):
        text = overrides.pop("text", f"第 {chunk_index} 段正文")
        chunk = {
            "_id": f"{doc_id}:{chunk_index:04d}",
            "doc_id": doc_id,
            "chunk_index": chunk_index,
            "text": text,
            "char_count": overrides.pop("char_count", len(text)),
            "section_path": overrides.pop("section_path", "产品费率 > 申购费"),
            "product_name": overrides.pop("product_name", "产品公告"),
            "product_type": overrides.pop("product_type", "固收类"),
            "risk_level": overrides.pop("risk_level", "R2"),
            "source_type": overrides.pop("source_type", "fund_summary"),
            "effective_date": overrides.pop("effective_date", "2026-01-01"),
            "filename": overrides.pop("filename", "产品公告.md"),
            "title": overrides.pop("title", "产品公告"),
            "created_at": overrides.pop("created_at", utcnow()),
        }
        chunk.update(overrides)
        fake_db.get_collection("chunks").insert_one(chunk)
        return chunk

    return _create
