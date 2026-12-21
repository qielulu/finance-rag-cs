"""Offline tests for nodes.f_index (mocked Milvus / Mongo / MinIO) and service-level
ensure_collection / delete_document."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from processor.import_processor import service
from processor.import_processor.errors import (
    MILVUS_WRITE_FAILED,
    MINIO_WRITE_FAILED,
    MONGO_WRITE_FAILED,
    ImportPipelineError,
)
from processor.import_processor.nodes import f_index


class FakeCollection:
    def __init__(self, events, fail_on=None):
        self.events = events
        self.fail_on = fail_on
        self.inserted = None
        self.indexes = []

    def create_index(self, keys, name=None):
        self.events.append(("mongo.create_index", name, list(keys)))
        if self.fail_on == "create_index":
            raise RuntimeError("index fail")
        self.indexes.append((name, keys))
        return name

    def delete_many(self, flt):
        self.events.append(("mongo.delete_many", dict(flt)))
        if self.fail_on == "delete_many_first" and self._first_delete():
            raise RuntimeError("delete fail")
        return None

    def _first_delete(self):
        seen = [e for e in self.events if e[0] == "mongo.delete_many"]
        return len(seen) == 1

    def insert_many(self, docs, ordered=True):
        self.events.append(("mongo.insert_many", len(docs), ordered))
        if self.fail_on == "insert_many":
            raise RuntimeError("insert fail")
        self.inserted = docs
        return None


class FakeMilvus:
    def __init__(self, events, collection_exists=True, fail_ensure=False, fail_delete_times=0, fail_insert=False):
        self.events = events
        self.collection_exists = collection_exists
        self.fail_ensure = fail_ensure
        self.fail_delete_times = fail_delete_times
        self.fail_insert = fail_insert

    def has_collection(self, name):
        self.events.append(("milvus.has_collection", name))
        return self.collection_exists

    def delete(self, collection_name=None, filter=None):
        self.events.append(("milvus.delete", collection_name, filter))
        if self.fail_delete_times > 0:
            self.fail_delete_times -= 1
            raise RuntimeError("delete fail")
        return {"delete_count": 1}

    def insert(self, collection_name=None, data=None):
        self.events.append(("milvus.insert", collection_name, data))
        if self.fail_insert:
            raise RuntimeError("insert fail")
        return {"insert_count": len(data)}

    def flush(self, collection_name):
        self.events.append(("milvus.flush", collection_name))
        return {}


class Env:
    def __init__(self, events):
        self.events = events
        self.milvus = FakeMilvus(events)
        self.collection = FakeCollection(events)
        self.fail_put = False
        self.fail_delete_prefix = False
        self.fail_ensure_milvus = False
        self.fail_get_client = False
        self.fail_get_collection = False

    def get_milvus_client(self):
        self.events.append(("milvus.get_client",))
        if self.fail_get_client:
            raise RuntimeError("connect fail")
        return self.milvus

    def get_collection(self, name):
        assert name == "chunks"
        if self.fail_get_collection:
            raise RuntimeError("mongo connect fail")
        return self.collection

    def ensure_chunks_collection(self):
        self.events.append(("milvus.ensure",))
        if self.fail_ensure_milvus:
            raise RuntimeError("ensure fail")
        return "fin_chunks_v1"

    def delete_prefix(self, bucket, prefix):
        self.events.append(("minio.delete_prefix", bucket, prefix))
        if self.fail_delete_prefix and "images/" in prefix:
            raise RuntimeError("minio delete fail")
        return 0

    def put_bytes(self, bucket, key, data, content_type="application/octet-stream"):
        self.events.append(("minio.put_bytes", bucket, key, content_type, len(data)))
        if self.fail_put:
            raise RuntimeError("minio put fail")
        return key


@pytest.fixture
def env(monkeypatch):
    events: list = []
    e = Env(events)
    monkeypatch.setattr(f_index.milvus_utils, "get_milvus_client", e.get_milvus_client)
    monkeypatch.setattr(f_index.milvus_utils, "ensure_chunks_collection", e.ensure_chunks_collection)
    monkeypatch.setattr(f_index.mongo_utils, "get_collection", e.get_collection)
    monkeypatch.setattr(f_index.minio_utils, "delete_prefix", e.delete_prefix)
    monkeypatch.setattr(f_index.minio_utils, "put_bytes", e.put_bytes)
    return e


def make_state(doc_id="doc-1", with_images=True):
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)
    chunks = []
    for i in range(2):
        chunks.append(
            {
                "_id": f"{doc_id}:{i:04d}",
                "doc_id": doc_id,
                "chunk_index": i,
                "text": f"正文{i}",
                "char_count": 3,
                "section_path": "S",
                "product_name": "产品A",
                "product_type": "固收类",
                "risk_level": "R2",
                "source_type": "fund_summary",
                "effective_date": "2026-01-01",
                "filename": "a.pdf",
                "title": "标题",
                "created_at": now,
            }
        )
    return {
        "doc_id": doc_id,
        "chunks": chunks,
        "dense_vectors": [[0.1, 0.2], [0.3, 0.4]],
        "sparse_vectors": [{1: 0.5}, {2: 0.6}],
        "images": {"a.png": b"PNG", "sub/b.jpg": b"JPG"} if with_images else {},
        "metadata": {
            "title": "标题",
            "product_name": "产品A",
            "product_type": "固收类",
            "risk_level": "R2",
            "effective_date": "2026-01-01",
            "source_type": "fund_summary",
        },
        "warnings": [],
    }


def test_index_success_order_and_payload(env):
    state = make_state()
    events = []
    f_index.index_node(state, lambda s, p, m: events.append((s, p, m)))

    kinds = [e[0] for e in env.events]
    assert kinds == [
        "milvus.ensure",
        "mongo.create_index",
        "milvus.get_client",
        "milvus.delete",
        "milvus.flush",
        "mongo.delete_many",
        "minio.delete_prefix",
        "minio.put_bytes",
        "minio.put_bytes",
        "mongo.insert_many",
        "milvus.insert",
        "milvus.flush",
    ]
    # index spec
    idx_event = env.events[1]
    assert idx_event[1] == "idx_doc_chunk"
    assert [k[0] for k in idx_event[2]] == ["doc_id", "chunk_index"]
    # milvus delete filter (followed by a flush so the deletion is immediately visible)
    assert env.events[3] == ("milvus.delete", "fin_chunks_v1", 'doc_id == "doc-1"')
    assert env.events[4] == ("milvus.flush", "fin_chunks_v1")
    # mongo delete old
    assert env.events[5] == ("mongo.delete_many", {"doc_id": "doc-1"})
    # old images prefix removed
    assert env.events[6] == ("minio.delete_prefix", "finrag-kb", "markdown/doc-1/images/")
    # images uploaded with content types
    assert env.events[7] == ("minio.put_bytes", "finrag-kb", "markdown/doc-1/images/a.png", "image/png", 3)
    assert env.events[8] == ("minio.put_bytes", "finrag-kb", "markdown/doc-1/images/sub/b.jpg", "image/jpeg", 3)
    # mongo insert payload
    assert env.events[9] == ("mongo.insert_many", 2, True)
    assert env.collection.inserted == state["chunks"]
    # milvus rows
    row_event = env.events[10]
    assert row_event[1] == "fin_chunks_v1"
    rows = row_event[2]
    assert [r["chunk_id"] for r in rows] == ["doc-1:0000", "doc-1:0001"]
    for r, i in zip(rows, range(2)):
        assert set(r.keys()) == {
            "chunk_id",
            "doc_id",
            "product_name",
            "product_type",
            "risk_level",
            "dense_vector",
            "sparse_vector",
        }
        assert r["doc_id"] == "doc-1"
        assert r["product_name"] == "产品A"
        assert r["product_type"] == "固收类"
        assert r["risk_level"] == "R2"
        assert r["dense_vector"] == state["dense_vectors"][i]
        assert r["sparse_vector"] == state["sparse_vectors"][i]
    # progress mapping
    assert events == [
        ("indexing", 90, "正在写入分块存储与向量库"),
        ("indexing", 92, "正在写入分块存储与向量库"),
        ("indexing", 98, "正在写入分块存储与向量库"),
    ]
    assert state["warnings"] == []


def test_index_without_images_skips_put_bytes(env):
    f_index.index_node(make_state(with_images=False))
    assert not [e for e in env.events if e[0] == "minio.put_bytes"]


def test_index_milvus_insert_failure_cleans_up_and_warns(env):
    env.milvus.fail_insert = True
    state = make_state()
    with pytest.raises(ImportPipelineError) as ei:
        f_index.index_node(state)
    assert ei.value.code == MILVUS_WRITE_FAILED
    assert state["warnings"] == [f_index.CLEANUP_WARNING]
    # cleanup: mongo delete, milvus delete, images prefix delete happen after the failed insert
    insert_idx = next(i for i, e in enumerate(env.events) if e[0] == "milvus.insert")
    after = env.events[insert_idx + 1 :]
    assert ("mongo.delete_many", {"doc_id": "doc-1"}) in after
    assert ("milvus.delete", "fin_chunks_v1", 'doc_id == "doc-1"') in after
    assert ("minio.delete_prefix", "finrag-kb", "markdown/doc-1/images/") in after


def test_index_mongo_insert_failure_cleans_up(env):
    env.collection.fail_on = "insert_many"
    state = make_state()
    with pytest.raises(ImportPipelineError) as ei:
        f_index.index_node(state)
    assert ei.value.code == MONGO_WRITE_FAILED
    assert state["warnings"] == [f_index.CLEANUP_WARNING]
    insert_idx = next(i for i, e in enumerate(env.events) if e[0] == "mongo.insert_many")
    after = env.events[insert_idx + 1 :]
    assert ("mongo.delete_many", {"doc_id": "doc-1"}) in after
    assert ("milvus.delete", "fin_chunks_v1", 'doc_id == "doc-1"') in after
    assert not any(e[0] == "milvus.insert" for e in env.events)


def test_index_minio_image_failure_cleans_up(env):
    env.fail_put = True
    state = make_state()
    with pytest.raises(ImportPipelineError) as ei:
        f_index.index_node(state)
    assert ei.value.code == MINIO_WRITE_FAILED
    assert state["warnings"] == [f_index.CLEANUP_WARNING]
    assert not any(e[0] == "mongo.insert_many" for e in env.events)
    assert not any(e[0] == "milvus.insert" for e in env.events)
    assert ("mongo.delete_many", {"doc_id": "doc-1"}) in env.events
    assert ("milvus.delete", "fin_chunks_v1", 'doc_id == "doc-1"') in env.events


def test_index_milvus_delete_old_failure(env):
    env.milvus.fail_delete_times = 100
    env.fail_ensure_milvus = False
    state = make_state()
    with pytest.raises(ImportPipelineError) as ei:
        f_index.index_node(state)
    assert ei.value.code == MILVUS_WRITE_FAILED
    assert state["warnings"] == [f_index.CLEANUP_WARNING]


def test_index_mongo_delete_old_failure(env):
    env.collection.fail_on = "delete_many_first"
    state = make_state()
    with pytest.raises(ImportPipelineError) as ei:
        f_index.index_node(state)
    assert ei.value.code == MONGO_WRITE_FAILED
    assert state["warnings"] == [f_index.CLEANUP_WARNING]


def test_index_minio_delete_old_images_failure(env):
    env.fail_delete_prefix = True
    state = make_state()
    with pytest.raises(ImportPipelineError) as ei:
        f_index.index_node(state)
    assert ei.value.code == MINIO_WRITE_FAILED


def test_index_ensure_milvus_failure_maps_milvus_write_failed(env):
    env.fail_ensure_milvus = True
    state = make_state()
    with pytest.raises(ImportPipelineError) as ei:
        f_index.index_node(state)
    assert ei.value.code == MILVUS_WRITE_FAILED
    assert state["warnings"] == []


def test_index_mongo_index_failure_maps_mongo_write_failed(env):
    env.collection.fail_on = "create_index"
    with pytest.raises(ImportPipelineError) as ei:
        f_index.index_node(make_state())
    assert ei.value.code == MONGO_WRITE_FAILED


def test_index_vector_count_mismatch(env):
    state = make_state()
    state["dense_vectors"] = state["dense_vectors"][:1]
    with pytest.raises(ImportPipelineError) as ei:
        f_index.index_node(state)
    assert ei.value.code == "INTERNAL_ERROR"


def test_milvus_delete_filter_escapes_doc_id(env):
    state = make_state(doc_id='a"b')
    f_index.index_node(state)
    delete_events = [e for e in env.events if e[0] == "milvus.delete"]
    assert delete_events[0][2] == 'doc_id == "a\\"b"'


# --------------------------------------------------------------------- ensure_collection / delete_document
def test_service_ensure_collection_calls_milvus_and_mongo(monkeypatch):
    calls = []
    monkeypatch.setattr(f_index.milvus_utils, "ensure_chunks_collection", lambda: calls.append("milvus") or "fin_chunks_v1")
    monkeypatch.setattr(f_index, "ensure_mongo_chunks_index", lambda: calls.append("mongo"))
    service.ensure_collection()
    assert calls == ["milvus", "mongo"]


def test_service_ensure_collection_propagates_errors(monkeypatch):
    def boom():
        raise RuntimeError("milvus down")

    monkeypatch.setattr(f_index.milvus_utils, "ensure_chunks_collection", boom)
    monkeypatch.setattr(f_index, "ensure_mongo_chunks_index", lambda: None)
    with pytest.raises(RuntimeError):
        service.ensure_collection()


def test_service_delete_document_cleans_all_stores_idempotent(env):
    service.delete_document("doc-9")
    service.delete_document("doc-9")
    deletes = [e for e in env.events if e[0] == "minio.delete_prefix"]
    assert ("minio.delete_prefix", "finrag-kb", "originals/doc-9/") in deletes
    assert ("minio.delete_prefix", "finrag-kb", "markdown/doc-9/") in deletes
    mongo_deletes = [e for e in env.events if e[0] == "mongo.delete_many"]
    assert mongo_deletes.count(("mongo.delete_many", {"doc_id": "doc-9"})) == 2
    milvus_deletes = [e for e in env.events if e[0] == "milvus.delete"]
    assert milvus_deletes.count(("milvus.delete", "fin_chunks_v1", 'doc_id == "doc-9"')) == 2


def test_service_delete_document_skips_missing_collection(env):
    env.milvus.collection_exists = False
    service.delete_document("doc-missing")
    assert not any(e[0] == "milvus.delete" for e in env.events)
    assert any(e == ("mongo.delete_many", {"doc_id": "doc-missing"}) for e in env.events)
