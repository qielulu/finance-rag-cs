"""Offline tests for processor.import_processor.mineru_client (mocked HTTP/time)."""

from __future__ import annotations

import io
import zipfile

import pytest
import requests

from processor.import_processor import mineru_client as mc
from processor.import_processor.errors import (
    MINERU_PARSE_FAILED,
    MINERU_SUBMIT_FAILED,
    MINERU_TIMEOUT,
    MINERU_UNSUPPORTED_FORMAT,
    MINERU_UPLOAD_FAILED,
    MINERU_ZIP_INVALID,
    ImportPipelineError,
)

FAKE_TOKEN = "unit-test-secret-token-should-never-leak"


class FakeResp:
    def __init__(self, status_code=200, json_data=None, chunks=None, json_error=False):
        self.status_code = status_code
        self._json = json_data
        self._json_error = json_error
        self._chunks = chunks or []
        self.closed = False

    def json(self):
        if self._json_error or self._json is None:
            raise ValueError("not json")
        return self._json

    def iter_content(self, chunk_size=1024):
        for c in self._chunks:
            yield c

    def close(self):
        self.closed = True


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += max(float(seconds), 1.0)


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(mc.settings, "MINERU_BASE_URL", "https://mineru.test/api/v4")
    monkeypatch.setattr(mc.settings, "MINERU_API_TOKEN", FAKE_TOKEN)
    monkeypatch.setattr(mc.settings, "MINERU_MODEL_VERSION", "vlm")
    monkeypatch.setattr(mc.settings, "MINERU_POLL_INTERVAL_SECONDS", 1)
    monkeypatch.setattr(mc.settings, "MINERU_TIMEOUT_SECONDS", 10)
    monkeypatch.setattr(mc.settings, "MD_ROOT_DIR", str(tmp_path))
    clock = FakeClock()
    monkeypatch.setattr(mc, "_clock", clock.now)
    monkeypatch.setattr(mc, "_sleep", clock.sleep)
    return clock


def make_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def batch_json(state="done", zip_url="https://cdn.test/result.zip", data_id="doc-1", err_msg=""):
    item = {"state": state}
    if data_id is not None:
        item["data_id"] = data_id
    if state == "done":
        item["full_zip_url"] = zip_url
    if state == "failed":
        item["err_msg"] = err_msg
    return {"code": 0, "msg": "ok", "data": {"extract_result": [item]}}


# --------------------------------------------------------------------- submit
def test_submit_success_payload_and_headers(monkeypatch, env):
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        return FakeResp(200, {"code": 0, "data": {"batch_id": "b-1", "file_urls": ["https://upload.test/x"]}})

    monkeypatch.setattr(mc.requests, "post", fake_post)
    batch_id, url = mc.submit_upload_url("a.pdf", "doc-1")
    assert (batch_id, url) == ("b-1", "https://upload.test/x")
    assert calls[0]["url"] == "https://mineru.test/api/v4/file-urls/batch"
    assert calls[0]["json"]["files"] == [{"name": "a.pdf", "data_id": "doc-1"}]
    assert calls[0]["json"]["model_version"] == "vlm"
    assert calls[0]["headers"]["Authorization"] == f"Bearer {FAKE_TOKEN}"
    assert calls[0]["headers"]["Content-Type"] == "application/json"
    assert calls[0]["timeout"] == 30


def test_submit_business_code_nonzero(monkeypatch, env):
    monkeypatch.setattr(
        mc.requests, "post", lambda *a, **k: FakeResp(200, {"code": -10002, "msg": "invalid token"})
    )
    with pytest.raises(ImportPipelineError) as ei:
        mc.submit_upload_url("a.pdf", "doc-1")
    err = ei.value
    assert err.code == MINERU_SUBMIT_FAILED
    assert "-10002" in err.message and "invalid token" in err.message
    assert FAKE_TOKEN not in err.message and FAKE_TOKEN not in str(err)


def test_submit_http_500_retries_once_then_succeeds(monkeypatch, env):
    seq = [
        FakeResp(502),
        FakeResp(200, {"code": 0, "data": {"batch_id": "b", "file_urls": ["https://u"]}}),
    ]
    calls = []

    def fake_post(*a, **k):
        calls.append(1)
        return seq.pop(0)

    monkeypatch.setattr(mc.requests, "post", fake_post)
    assert mc.submit_upload_url("a.pdf", "d") == ("b", "https://u")
    assert len(calls) == 2
    assert env.sleeps == [1.0]


def test_submit_http_500_twice_fails_without_token(monkeypatch, env):
    monkeypatch.setattr(mc.requests, "post", lambda *a, **k: FakeResp(500))
    with pytest.raises(ImportPipelineError) as ei:
        mc.submit_upload_url("a.pdf", "d")
    assert ei.value.code == MINERU_SUBMIT_FAILED
    assert "500" in ei.value.message
    assert FAKE_TOKEN not in str(ei.value)


def test_submit_http_400_no_retry(monkeypatch, env):
    calls = []

    def fake_post(*a, **k):
        calls.append(1)
        return FakeResp(400)

    monkeypatch.setattr(mc.requests, "post", fake_post)
    with pytest.raises(ImportPipelineError) as ei:
        mc.submit_upload_url("a.pdf", "d")
    assert ei.value.code == MINERU_SUBMIT_FAILED
    assert len(calls) == 1


def test_submit_network_error_retry_once(monkeypatch, env):
    calls = []

    def fake_post(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise requests.ConnectionError("boom")
        return FakeResp(200, {"code": 0, "data": {"batch_id": "b", "file_urls": ["https://u"]}})

    monkeypatch.setattr(mc.requests, "post", fake_post)
    assert mc.submit_upload_url("a.pdf", "d") == ("b", "https://u")
    assert len(calls) == 2


def test_submit_network_error_twice_fails(monkeypatch, env):
    monkeypatch.setattr(mc.requests, "post", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("x")))
    with pytest.raises(ImportPipelineError) as ei:
        mc.submit_upload_url("a.pdf", "d")
    assert ei.value.code == MINERU_SUBMIT_FAILED
    assert FAKE_TOKEN not in str(ei.value)


def test_submit_missing_batch_id_or_urls(monkeypatch, env):
    monkeypatch.setattr(mc.requests, "post", lambda *a, **k: FakeResp(200, {"code": 0, "data": {}}))
    with pytest.raises(ImportPipelineError) as ei:
        mc.submit_upload_url("a.pdf", "d")
    assert ei.value.code == MINERU_SUBMIT_FAILED


def test_submit_non_json_response(monkeypatch, env):
    monkeypatch.setattr(mc.requests, "post", lambda *a, **k: FakeResp(200, json_error=True))
    with pytest.raises(ImportPipelineError) as ei:
        mc.submit_upload_url("a.pdf", "d")
    assert ei.value.code == MINERU_SUBMIT_FAILED


# --------------------------------------------------------------------- upload
def test_upload_success_sends_raw_bytes(monkeypatch, env):
    seen = {}

    def fake_put(url, data=None, timeout=None, headers=None):
        seen.update(url=url, data=data, timeout=timeout, headers=headers)
        return FakeResp(200)

    monkeypatch.setattr(mc.requests, "put", fake_put)
    mc.upload_file("https://upload.test/x", b"RAWBYTES")
    assert seen["url"] == "https://upload.test/x"
    assert seen["data"] == b"RAWBYTES"
    assert seen["timeout"] == 120
    assert not seen["headers"]  # no Content-Type header per MinerU docs


def test_upload_4xx_fails_no_retry(monkeypatch, env):
    calls = []

    def fake_put(*a, **k):
        calls.append(1)
        return FakeResp(403)

    monkeypatch.setattr(mc.requests, "put", fake_put)
    with pytest.raises(ImportPipelineError) as ei:
        mc.upload_file("https://upload.test/x", b"x")
    assert ei.value.code == MINERU_UPLOAD_FAILED
    assert "403" in ei.value.message
    assert len(calls) == 1


def test_upload_5xx_retries_once(monkeypatch, env):
    seq = [FakeResp(503), FakeResp(200)]
    calls = []

    def fake_put(*a, **k):
        calls.append(1)
        return seq.pop(0)

    monkeypatch.setattr(mc.requests, "put", fake_put)
    mc.upload_file("https://upload.test/x", b"x")
    assert len(calls) == 2


def test_upload_network_error_twice_fails(monkeypatch, env):
    monkeypatch.setattr(mc.requests, "put", lambda *a, **k: (_ for _ in ()).throw(requests.Timeout("t")))
    with pytest.raises(ImportPipelineError) as ei:
        mc.upload_file("https://upload.test/x", b"x")
    assert ei.value.code == MINERU_UPLOAD_FAILED


# --------------------------------------------------------------------- poll
def test_poll_pending_running_done_and_progress(monkeypatch, env):
    seq = [
        FakeResp(200, batch_json("pending")),
        FakeResp(200, batch_json("running")),
        FakeResp(200, batch_json("done", zip_url="https://cdn.test/z.zip", data_id="doc-1")),
    ]
    urls = []

    def fake_get(url, headers=None, timeout=None, stream=False):
        urls.append(url)
        return seq.pop(0)

    monkeypatch.setattr(mc.requests, "get", fake_get)
    events = []
    zip_url = mc.poll_batch("b-1", "doc-1", lambda s, p, m: events.append((s, p, m)))
    assert zip_url == "https://cdn.test/z.zip"
    assert urls[0] == "https://mineru.test/api/v4/extract-results/batch/b-1"
    assert events == [
        ("converting", 10, "MinerU 解析中（pending）"),
        ("converting", 10, "MinerU 解析中（running）"),
    ]
    assert env.sleeps == [1.0, 1.0]


def test_poll_matches_data_id_in_multiple_results(monkeypatch, env):
    body = {
        "code": 0,
        "data": {
            "extract_result": [
                {"state": "running", "data_id": "other"},
                {"state": "done", "data_id": "doc-1", "full_zip_url": "https://cdn.test/mine.zip"},
            ]
        },
    }
    monkeypatch.setattr(mc.requests, "get", lambda *a, **k: FakeResp(200, body))
    assert mc.poll_batch("b", "doc-1") == "https://cdn.test/mine.zip"


def test_poll_single_item_without_data_id(monkeypatch, env):
    monkeypatch.setattr(mc.requests, "get", lambda *a, **k: FakeResp(200, batch_json("done", data_id=None)))
    assert mc.poll_batch("b", "doc-1") == "https://cdn.test/result.zip"


def test_poll_done_without_zip_url(monkeypatch, env):
    body = batch_json("done")
    body["data"]["extract_result"][0]["full_zip_url"] = ""
    monkeypatch.setattr(mc.requests, "get", lambda *a, **k: FakeResp(200, body))
    with pytest.raises(ImportPipelineError) as ei:
        mc.poll_batch("b", "doc-1")
    assert ei.value.code == MINERU_ZIP_INVALID


def test_poll_failed_unsupported_format(monkeypatch, env):
    monkeypatch.setattr(
        mc.requests, "get", lambda *a, **k: FakeResp(200, batch_json("failed", err_msg="不支持的文件格式: doc"))
    )
    with pytest.raises(ImportPipelineError) as ei:
        mc.poll_batch("b", "doc-1")
    assert ei.value.code == MINERU_UNSUPPORTED_FORMAT
    assert "不支持的文件格式" in ei.value.message


def test_poll_failed_unsupported_format_english(monkeypatch, env):
    monkeypatch.setattr(
        mc.requests, "get", lambda *a, **k: FakeResp(200, batch_json("failed", err_msg="unsupported file type"))
    )
    with pytest.raises(ImportPipelineError) as ei:
        mc.poll_batch("b", "doc-1")
    assert ei.value.code == MINERU_UNSUPPORTED_FORMAT


def test_poll_failed_other_error(monkeypatch, env):
    monkeypatch.setattr(mc.requests, "get", lambda *a, **k: FakeResp(200, batch_json("failed", err_msg="internal boom")))
    with pytest.raises(ImportPipelineError) as ei:
        mc.poll_batch("b", "doc-1")
    assert ei.value.code == MINERU_PARSE_FAILED
    assert "internal boom" in ei.value.message


def test_poll_timeout(monkeypatch, env):
    monkeypatch.setattr(mc.settings, "MINERU_TIMEOUT_SECONDS", 3)
    monkeypatch.setattr(mc.requests, "get", lambda *a, **k: FakeResp(200, batch_json("running")))
    with pytest.raises(ImportPipelineError) as ei:
        mc.poll_batch("b", "doc-1")
    assert ei.value.code == MINERU_TIMEOUT


def test_poll_consecutive_network_errors_exceed_three(monkeypatch, env):
    monkeypatch.setattr(
        mc.requests, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("reset"))
    )
    with pytest.raises(ImportPipelineError) as ei:
        mc.poll_batch("b", "doc-1")
    assert ei.value.code == MINERU_PARSE_FAILED
    assert "轮询 MinerU 结果失败" in ei.value.message


def test_poll_single_network_error_tolerated(monkeypatch, env):
    seq = [
        requests.ConnectionError("transient"),
        FakeResp(200, batch_json("done")),
    ]

    def fake_get(*a, **k):
        item = seq.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(mc.requests, "get", fake_get)
    assert mc.poll_batch("b", "doc-1") == "https://cdn.test/result.zip"


def test_poll_unknown_state_keeps_polling_then_times_out(monkeypatch, env):
    monkeypatch.setattr(mc.settings, "MINERU_TIMEOUT_SECONDS", 4)
    states = ["weird", "weird", "done"]
    calls = {"n": 0}

    def fake_get(*a, **k):
        calls["n"] += 1
        state = states.pop(0) if calls["n"] <= len(states) else "done"
        return FakeResp(200, batch_json(state))

    monkeypatch.setattr(mc.requests, "get", fake_get)
    assert mc.poll_batch("b", "doc-1") == "https://cdn.test/result.zip"
    assert calls["n"] == 3


def test_poll_business_code_nonzero(monkeypatch, env):
    monkeypatch.setattr(mc.requests, "get", lambda *a, **k: FakeResp(200, {"code": 500, "msg": "server busy"}))
    with pytest.raises(ImportPipelineError) as ei:
        mc.poll_batch("b", "doc-1")
    assert ei.value.code == MINERU_PARSE_FAILED
    assert "server busy" in ei.value.message


def test_poll_progress_callback_exception_is_swallowed(monkeypatch, env):
    seq = [FakeResp(200, batch_json("running")), FakeResp(200, batch_json("done"))]
    monkeypatch.setattr(mc.requests, "get", lambda *a, **k: seq.pop(0))

    def bad_cb(stage, progress, message):
        raise RuntimeError("cb broke")

    assert mc.poll_batch("b", "doc-1", bad_cb) == "https://cdn.test/result.zip"


# --------------------------------------------------------------------- download
def test_download_zip_ok(monkeypatch, tmp_path, env):
    payload = b"PK\x03\x04fake-zip-bytes"
    resp = FakeResp(200, chunks=[payload[:5], payload[5:]])
    monkeypatch.setattr(mc.requests, "get", lambda url, stream=False, timeout=None: resp)
    dest = tmp_path / "r.zip"
    n = mc.download_zip("https://cdn.test/z.zip", dest)
    assert n == len(payload)
    assert dest.read_bytes() == payload
    assert resp.closed


def test_download_zip_http_error(monkeypatch, tmp_path, env):
    monkeypatch.setattr(mc.requests, "get", lambda url, stream=False, timeout=None: FakeResp(404))
    with pytest.raises(ImportPipelineError) as ei:
        mc.download_zip("https://cdn.test/z.zip", tmp_path / "r.zip")
    assert ei.value.code == MINERU_ZIP_INVALID


def test_download_zip_size_limit(monkeypatch, tmp_path, env):
    monkeypatch.setattr(mc, "MAX_ZIP_BYTES", 10)
    resp = FakeResp(200, chunks=[b"a" * 8, b"b" * 8])
    monkeypatch.setattr(mc.requests, "get", lambda url, stream=False, timeout=None: resp)
    with pytest.raises(ImportPipelineError) as ei:
        mc.download_zip("https://cdn.test/z.zip", tmp_path / "r.zip")
    assert ei.value.code == MINERU_ZIP_INVALID
    assert "过大" in ei.value.message


def test_download_zip_network_error(monkeypatch, tmp_path, env):
    monkeypatch.setattr(mc.requests, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("x")))
    with pytest.raises(ImportPipelineError) as ei:
        mc.download_zip("https://cdn.test/z.zip", tmp_path / "r.zip")
    assert ei.value.code == MINERU_ZIP_INVALID


# --------------------------------------------------------------------- extract
def test_extract_full_md_and_images(tmp_path):
    zbytes = make_zip(
        {
            "full.md": "# 标题\n\n正文 ![](images/a.png)\n".encode("utf-8"),
            "images/a.png": b"PNGDATA",
            "images/sub/b.JPG": b"JPGDATA",
            "images/notes.txt": b"ignore me",
            "layout.json": b"{}",
            "middle.json": b"{}",
        }
    )
    zpath = tmp_path / "r.zip"
    zpath.write_bytes(zbytes)
    raw_md, images = mc.extract_from_zip(zpath, tmp_path / "out")
    assert raw_md.startswith("# 标题")
    assert images == {"a.png": b"PNGDATA", "sub/b.JPG": b"JPGDATA"}


def test_extract_nested_full_md_uses_sibling_images(tmp_path):
    zbytes = make_zip(
        {
            "result/full.md": "# nested".encode("utf-8"),
            "result/images/pic.png": b"P",
            "images/other.png": b"OTHER",
        }
    )
    zpath = tmp_path / "r.zip"
    zpath.write_bytes(zbytes)
    raw_md, images = mc.extract_from_zip(zpath, tmp_path / "out")
    assert raw_md == "# nested"
    assert images == {"pic.png": b"P"}


def test_extract_prefers_root_full_md(tmp_path):
    zbytes = make_zip({"full.md": b"root", "a/full.md": b"nested", "a/images/x.png": b"X", "images/y.png": b"Y"})
    zpath = tmp_path / "r.zip"
    zpath.write_bytes(zbytes)
    raw_md, images = mc.extract_from_zip(zpath, tmp_path / "out")
    assert raw_md == "root"
    assert images == {"y.png": b"Y"}


def test_extract_rejects_path_traversal(tmp_path):
    zbytes = make_zip({"../evil.txt": b"evil", "full.md": b"ok"})
    zpath = tmp_path / "r.zip"
    zpath.write_bytes(zbytes)
    with pytest.raises(ImportPipelineError) as ei:
        mc.extract_from_zip(zpath, tmp_path / "out")
    assert ei.value.code == MINERU_ZIP_INVALID
    assert not (tmp_path / "evil.txt").exists()


def test_extract_rejects_absolute_path(tmp_path):
    zbytes = make_zip({"/abs/evil.txt": b"evil", "full.md": b"ok"})
    zpath = tmp_path / "r.zip"
    zpath.write_bytes(zbytes)
    with pytest.raises(ImportPipelineError) as ei:
        mc.extract_from_zip(zpath, tmp_path / "out")
    assert ei.value.code == MINERU_ZIP_INVALID


def test_extract_rejects_windows_drive_path(tmp_path):
    zbytes = make_zip({"C:\\evil.txt": b"evil", "full.md": b"ok"})
    zpath = tmp_path / "r.zip"
    zpath.write_bytes(zbytes)
    with pytest.raises(ImportPipelineError) as ei:
        mc.extract_from_zip(zpath, tmp_path / "out")
    assert ei.value.code == MINERU_ZIP_INVALID


def test_extract_rejects_symlink_entry(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("full.md", b"ok")
        info = zipfile.ZipInfo("images/link.png")
        info.external_attr = (0o120777 << 16)  # symlink
        zf.writestr(info, b"target")
    zpath = tmp_path / "r.zip"
    zpath.write_bytes(buf.getvalue())
    with pytest.raises(ImportPipelineError) as ei:
        mc.extract_from_zip(zpath, tmp_path / "out")
    assert ei.value.code == MINERU_ZIP_INVALID


def test_extract_missing_full_md(tmp_path):
    zbytes = make_zip({"images/a.png": b"x"})
    zpath = tmp_path / "r.zip"
    zpath.write_bytes(zbytes)
    with pytest.raises(ImportPipelineError) as ei:
        mc.extract_from_zip(zpath, tmp_path / "out")
    assert ei.value.code == MINERU_ZIP_INVALID
    assert "full.md" in ei.value.message


def test_extract_invalid_zip_bytes(tmp_path):
    zpath = tmp_path / "r.zip"
    zpath.write_bytes(b"not a zip")
    with pytest.raises(ImportPipelineError) as ei:
        mc.extract_from_zip(zpath, tmp_path / "out")
    assert ei.value.code == MINERU_ZIP_INVALID


def test_extract_images_total_size_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(mc, "MAX_IMAGES_BYTES", 4)
    zbytes = make_zip({"full.md": b"ok", "images/a.png": b"12345"})
    zpath = tmp_path / "r.zip"
    zpath.write_bytes(zbytes)
    with pytest.raises(ImportPipelineError) as ei:
        mc.extract_from_zip(zpath, tmp_path / "out")
    assert ei.value.code == MINERU_ZIP_INVALID
    assert "图片" in ei.value.message


# --------------------------------------------------------------------- high level
def test_parse_document_full_flow_and_temp_cleanup(monkeypatch, tmp_path, env):
    zip_bytes = make_zip(
        {
            "full.md": "# 文档\n\n正文内容 ![](images/a.png)\n".encode("utf-8"),
            "images/a.png": b"IMG",
        }
    )
    calls = {"post": 0, "put": 0, "get": []}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["post"] += 1
        return FakeResp(200, {"code": 0, "data": {"batch_id": "batch-9", "file_urls": ["https://upload.test/u"]}})

    def fake_put(url, data=None, timeout=None):
        calls["put"] += 1
        assert data == b"%PDF-raw"
        return FakeResp(200)

    def fake_get(url, headers=None, timeout=None, stream=False):
        calls["get"].append(url)
        if "extract-results" in url:
            state = "waiting-file" if len(calls["get"]) == 1 else "done"
            return FakeResp(200, batch_json(state, zip_url="https://cdn.test/out.zip", data_id="doc-9"))
        assert stream is True
        return FakeResp(200, chunks=[zip_bytes])

    monkeypatch.setattr(mc.requests, "post", fake_post)
    monkeypatch.setattr(mc.requests, "put", fake_put)
    monkeypatch.setattr(mc.requests, "get", fake_get)

    events = []
    raw_md, images = mc.parse_document(b"%PDF-raw", "a.pdf", "doc-9", lambda s, p, m: events.append((s, p, m)))
    assert raw_md.startswith("# 文档")
    assert images == {"a.png": b"IMG"}
    assert calls["post"] == 1 and calls["put"] == 1
    assert ("converting", 10, "MinerU 解析中（submitting）") in events
    assert ("converting", 10, "MinerU 解析中（uploading）") in events
    assert ("converting", 10, "MinerU 解析中（waiting-file）") in events
    # temp dir under MD_ROOT_DIR/doc_id is cleaned up and empty parent removed
    doc_dir = tmp_path / "doc-9"
    assert not doc_dir.exists() or not any(doc_dir.iterdir())


def test_parse_document_failure_still_cleans_temp_dir(monkeypatch, tmp_path, env):
    monkeypatch.setattr(mc.requests, "post", lambda *a, **k: FakeResp(200, {"code": 1, "msg": "nope"}))
    with pytest.raises(ImportPipelineError):
        mc.parse_document(b"data", "a.pdf", "doc-fail")
    doc_dir = tmp_path / "doc-fail"
    assert not doc_dir.exists() or not any(doc_dir.iterdir())


def test_parse_document_cleans_temp_dir_when_extract_fails(monkeypatch, tmp_path, env):
    def fake_post(url, headers=None, json=None, timeout=None):
        return FakeResp(200, {"code": 0, "data": {"batch_id": "b", "file_urls": ["https://u"]}})

    def fake_get(url, headers=None, timeout=None, stream=False):
        if "extract-results" in url:
            return FakeResp(200, batch_json("done", data_id="doc-badzip"))
        return FakeResp(200, chunks=[b"not-a-zip"])

    monkeypatch.setattr(mc.requests, "post", fake_post)
    monkeypatch.setattr(mc.requests, "put", lambda *a, **k: FakeResp(200))
    monkeypatch.setattr(mc.requests, "get", fake_get)
    with pytest.raises(ImportPipelineError) as ei:
        mc.parse_document(b"data", "a.pdf", "doc-badzip")
    assert ei.value.code == MINERU_ZIP_INVALID
    doc_dir = tmp_path / "doc-badzip"
    assert not doc_dir.exists() or not any(doc_dir.iterdir())
