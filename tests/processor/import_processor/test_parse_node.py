"""Offline tests for nodes.a_parse."""

from __future__ import annotations

import pytest

from processor.import_processor.errors import (
    DECODE_FAILED,
    EMPTY_FILE,
    INTERNAL_ERROR,
    UNSUPPORTED_FILE_TYPE,
    ImportPipelineError,
)
from processor.import_processor.nodes import a_parse


def base_state(**kw):
    state = {
        "doc_id": "doc-1",
        "original_object_key": "originals/doc-1/original.md",
        "file_type": "md",
        "filename": "测试.md",
        "warnings": [],
    }
    state.update(kw)
    return state


def test_md_utf8_sig_decoded(monkeypatch):
    text = "# 标题\n\n中文内容与费率 0.30%。"
    raw = b"\xef\xbb\xbf" + text.encode("utf-8")
    called = {}

    def fake_get(bucket, key):
        called["key"] = key
        return raw

    monkeypatch.setattr(a_parse.minio_utils, "get_bytes", fake_get)
    events = []
    out = a_parse.parse_node(base_state(), lambda s, p, m: events.append((s, p, m)))
    assert out["raw_md"] == text
    assert not out["raw_md"].startswith("\ufeff")
    assert out["images"] == {}
    assert out["image_count"] == 0
    assert called["key"] == "originals/doc-1/original.md"
    assert events == [("converting", 10, "读取 MD/TXT 文件")]


def test_txt_gb18030_decoded(monkeypatch):
    text = "基金产品资料概要：管理费 0.30%，托管费 0.07%。"
    raw = text.encode("gb18030")
    with pytest.raises(UnicodeDecodeError):
        raw.decode("utf-8-sig")
    monkeypatch.setattr(a_parse.minio_utils, "get_bytes", lambda bucket, key: raw)
    out = a_parse.parse_node(base_state(file_type="txt", filename="a.txt"))
    assert out["raw_md"] == text


def test_decode_failed_when_both_encodings_fail(monkeypatch):
    raw = b"\xff\xfe\xff\xff\x80"
    with pytest.raises(UnicodeDecodeError):
        raw.decode("gb18030")
    monkeypatch.setattr(a_parse.minio_utils, "get_bytes", lambda bucket, key: raw)
    with pytest.raises(ImportPipelineError) as ei:
        a_parse.parse_node(base_state(file_type="txt"))
    assert ei.value.code == DECODE_FAILED


def test_unsupported_file_type(monkeypatch):
    called = {"n": 0}
    monkeypatch.setattr(a_parse.minio_utils, "get_bytes", lambda *a: called.__setitem__("n", 1))
    with pytest.raises(ImportPipelineError) as ei:
        a_parse.parse_node(base_state(file_type="exe"))
    assert ei.value.code == UNSUPPORTED_FILE_TYPE
    assert called["n"] == 0


def test_empty_bytes(monkeypatch):
    monkeypatch.setattr(a_parse.minio_utils, "get_bytes", lambda bucket, key: b"")
    with pytest.raises(ImportPipelineError) as ei:
        a_parse.parse_node(base_state())
    assert ei.value.code == EMPTY_FILE


def test_read_minio_failure_maps_internal_error(monkeypatch):
    def boom(bucket, key):
        raise ConnectionError("minio down")

    monkeypatch.setattr(a_parse.minio_utils, "get_bytes", boom)
    with pytest.raises(ImportPipelineError) as ei:
        a_parse.parse_node(base_state())
    assert ei.value.code == INTERNAL_ERROR
    assert ei.value.message == "读取 MinIO 原文失败"


@pytest.mark.parametrize("file_type", ["pdf", "doc", "docx"])
def test_mineru_file_types_route_to_mineru(monkeypatch, file_type):
    seen = {}

    def fake_parse(raw_bytes, filename, doc_id, progress_cb=None):
        seen.update(raw=raw_bytes, filename=filename, doc_id=doc_id)
        return "# MinerU\n\n内容", {"a.png": b"IMG", "sub/b.jpg": b"J"}

    monkeypatch.setattr(a_parse.minio_utils, "get_bytes", lambda bucket, key: b"RAWFILE")
    monkeypatch.setattr(a_parse.mineru_client, "parse_document", fake_parse)
    out = a_parse.parse_node(base_state(file_type=file_type, filename=f"sample.{file_type}"))
    assert out["raw_md"] == "# MinerU\n\n内容"
    assert out["images"] == {"a.png": b"IMG", "sub/b.jpg": b"J"}
    assert out["image_count"] == 2
    assert seen == {"raw": b"RAWFILE", "filename": f"sample.{file_type}", "doc_id": "doc-1"}


def test_decode_text_helper():
    assert a_parse.decode_text("abc".encode("utf-8")) == "abc"
    assert a_parse.decode_text("中文".encode("gb18030")) == "中文"
