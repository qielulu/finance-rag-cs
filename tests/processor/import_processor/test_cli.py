"""Offline tests for processor.import_processor.cli."""

from __future__ import annotations

import json

from processor.import_processor import cli
from processor.import_processor.service import ImportResult


def test_missing_file_returns_2(tmp_path, capsys):
    assert cli.main(["--file", str(tmp_path / "nope.md")]) == 2
    assert "不存在" in capsys.readouterr().err


def test_unsupported_extension_returns_2(tmp_path, capsys):
    p = tmp_path / "a.exe"
    p.write_bytes(b"x")
    assert cli.main(["--file", str(p)]) == 2
    assert "不支持" in capsys.readouterr().err


def test_invalid_doc_id_returns_2(tmp_path, capsys):
    p = tmp_path / "a.md"
    p.write_text("# 标题\n\n正文", encoding="utf-8")
    assert cli.main(["--file", str(p), "--doc-id", "bad_id!"]) == 2
    assert "--doc-id" in capsys.readouterr().err


def test_file_import_success_outputs_json_last_line_and_uploads_original(tmp_path, monkeypatch, capsys):
    p = tmp_path / "样例.md"
    p.write_text("# 标题\n\n正文内容", encoding="utf-8")
    calls = {}

    monkeypatch.setattr(cli.minio_utils, "ensure_bucket", lambda: "finrag-kb")
    monkeypatch.setattr(cli.minio_utils, "original_key", lambda doc_id, ext: f"originals/{doc_id}/original.{ext}")

    def fake_put(bucket, key, data, content_type="application/octet-stream"):
        calls["put"] = {"bucket": bucket, "key": key, "data": data, "content_type": content_type}
        return key

    monkeypatch.setattr(cli.minio_utils, "put_bytes", fake_put)

    def fake_run_import(doc_id, original_object_key, file_type, filename, task_id, progress_cb=None):
        calls["run_import"] = {
            "doc_id": doc_id,
            "original_object_key": original_object_key,
            "file_type": file_type,
            "filename": filename,
            "task_id": task_id,
        }
        if progress_cb:
            progress_cb("converting", 10, "读取 MD/TXT 文件")
        return ImportResult(doc_id=doc_id, status="completed", chunk_count=3, md_object_key=f"markdown/{doc_id}/normalized.md")

    monkeypatch.setattr(cli, "run_import", fake_run_import)
    rc = cli.main(["--file", str(p), "--doc-id", "cli-abc123", "--filename", "显示名.md"])
    captured = capsys.readouterr()
    assert rc == 0
    last_line = captured.out.strip().splitlines()[-1]
    payload = json.loads(last_line)
    assert payload["doc_id"] == "cli-abc123"
    assert payload["status"] == "completed"
    assert payload["chunk_count"] == 3
    assert payload["md_object_key"] == "markdown/cli-abc123/normalized.md"
    assert "[converting] 10% 读取 MD/TXT 文件" in captured.err
    assert calls["put"]["key"] == "originals/cli-abc123/original.md"
    assert calls["put"]["data"] == p.read_bytes()
    assert calls["run_import"]["doc_id"] == "cli-abc123"
    assert calls["run_import"]["file_type"] == "md"
    assert calls["run_import"]["filename"] == "显示名.md"
    assert calls["run_import"]["original_object_key"] == "originals/cli-abc123/original.md"
    assert calls["run_import"]["task_id"]


def test_file_import_generates_cli_doc_id_and_returns_1_on_failure(tmp_path, monkeypatch, capsys):
    p = tmp_path / "a.txt"
    p.write_bytes("正文".encode("gb18030"))
    monkeypatch.setattr(cli.minio_utils, "ensure_bucket", lambda: "b")
    monkeypatch.setattr(cli.minio_utils, "original_key", lambda doc_id, ext: f"originals/{doc_id}/original.{ext}")
    monkeypatch.setattr(cli.minio_utils, "put_bytes", lambda *a, **k: "k")
    seen = {}

    def fake_run_import(doc_id, original_object_key, file_type, filename, task_id, progress_cb=None):
        seen["doc_id"] = doc_id
        return ImportResult(doc_id=doc_id, status="failed", error_code="EMPTY_CONTENT", error_message="empty")

    monkeypatch.setattr(cli, "run_import", fake_run_import)
    rc = cli.main(["--file", str(p)])
    out = capsys.readouterr().out
    payload = json.loads(out.strip().splitlines()[-1])
    assert rc == 1
    assert seen["doc_id"].startswith("cli-") and len(seen["doc_id"]) == 16
    assert payload["status"] == "failed" and payload["error_code"] == "EMPTY_CONTENT"


def test_file_upload_failure_returns_1(tmp_path, monkeypatch, capsys):
    p = tmp_path / "a.md"
    p.write_text("# t\n\ncontent", encoding="utf-8")
    monkeypatch.setattr(cli.minio_utils, "ensure_bucket", lambda: "b")
    monkeypatch.setattr(cli.minio_utils, "original_key", lambda doc_id, ext: "k")

    def boom(*a, **k):
        raise ConnectionError("minio down")

    monkeypatch.setattr(cli.minio_utils, "put_bytes", boom)
    assert cli.main(["--file", str(p)]) == 1
    assert "MinIO" in capsys.readouterr().err


def test_delete_success(monkeypatch, capsys):
    deleted = []
    monkeypatch.setattr(cli, "delete_document", lambda doc_id: deleted.append(doc_id))
    rc = cli.main(["--delete", "doc-x"])
    out = capsys.readouterr().out
    assert rc == 0
    assert json.loads(out.strip().splitlines()[-1]) == {"ok": True}
    assert deleted == ["doc-x"]


def test_delete_failure_returns_1(monkeypatch, capsys):
    def boom(doc_id):
        raise ConnectionError("down")

    monkeypatch.setattr(cli, "delete_document", boom)
    assert cli.main(["--delete", "doc-x"]) == 1


class FakeMinioClient:
    def __init__(self, exists=True):
        self.exists = exists

    def bucket_exists(self, name):
        return self.exists


class FakeMilvusClient:
    def __init__(self, has_col=True):
        self.has_col = has_col

    def list_collections(self):
        return ["fin_chunks_v1"] if self.has_col else []

    def has_collection(self, name):
        return self.has_col


def test_health_all_pass(monkeypatch, capsys):
    monkeypatch.setattr(cli.mongo_utils, "ping_mongo", lambda: True)
    monkeypatch.setattr(cli.minio_utils, "get_minio_client", lambda: FakeMinioClient(True))
    monkeypatch.setattr(cli.milvus_utils, "get_milvus_client", lambda: FakeMilvusClient(True))
    monkeypatch.setattr(
        cli.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [[0.0] * 1024], "sparse": [{1: 0.5}]},
    )
    rc = cli.main(["--health"])
    out = capsys.readouterr().out
    payload = json.loads(out.strip().splitlines()[-1])
    assert rc == 0
    assert payload == {"mongo": True, "minio": True, "milvus": True, "collection_exists": True, "embedding": True}
    assert all(isinstance(v, bool) for v in payload.values())


def test_health_collection_missing_hints_and_fails(monkeypatch, capsys):
    monkeypatch.setattr(cli.mongo_utils, "ping_mongo", lambda: True)
    monkeypatch.setattr(cli.minio_utils, "get_minio_client", lambda: FakeMinioClient(True))
    monkeypatch.setattr(cli.milvus_utils, "get_milvus_client", lambda: FakeMilvusClient(False))
    monkeypatch.setattr(
        cli.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [[0.0] * 1024], "sparse": [{1: 0.5}]},
    )
    rc = cli.main(["--health"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out.strip().splitlines()[-1])
    assert rc == 1
    assert payload["milvus"] is True and payload["collection_exists"] is False
    assert "不存在" in captured.err


def test_health_embedding_failure_fails(monkeypatch, capsys):
    monkeypatch.setattr(cli.mongo_utils, "ping_mongo", lambda: True)
    monkeypatch.setattr(cli.minio_utils, "get_minio_client", lambda: FakeMinioClient(True))
    monkeypatch.setattr(cli.milvus_utils, "get_milvus_client", lambda: FakeMilvusClient(True))
    monkeypatch.setattr(
        cli.embedding_utils,
        "embed_documents",
        lambda texts: (_ for _ in ()).throw(RuntimeError("cuda oom")),
    )
    rc = cli.main(["--health"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out.strip().splitlines()[-1])
    assert rc == 1
    assert payload["embedding"] is False


def test_health_mongo_and_minio_exceptions_are_reported_as_false(monkeypatch, capsys):
    monkeypatch.setattr(cli.mongo_utils, "ping_mongo", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    monkeypatch.setattr(
        cli.minio_utils, "get_minio_client", lambda: (_ for _ in ()).throw(RuntimeError("y"))
    )
    monkeypatch.setattr(cli.milvus_utils, "get_milvus_client", lambda: (_ for _ in ()).throw(RuntimeError("z")))
    monkeypatch.setattr(
        cli.embedding_utils,
        "embed_documents",
        lambda texts: {"dense": [[0.0] * 10], "sparse": [{}]},  # wrong dim -> False
    )
    rc = cli.main(["--health"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out.strip().splitlines()[-1])
    assert rc == 1
    assert payload == {"mongo": False, "minio": False, "milvus": False, "collection_exists": False, "embedding": False}


def test_parser_requires_exclusive_action():
    import pytest

    with pytest.raises(SystemExit):
        cli.main([])
