"""MinerU cloud API v4 client + safe zip extraction.

Flow (PDF / DOC / DOCX):
  1. POST {MINERU_BASE_URL}/file-urls/batch   -> batch_id + presigned upload URL
  2. PUT  <upload url>                        -> raw file bytes (no Content-Type header)
  3. GET  {MINERU_BASE_URL}/extract-results/batch/{batch_id} -> poll until done/failed
  4. download full_zip_url (streamed, <= 300MB) -> safe unzip -> full.md + images/

Security notes:
  * The MinerU token is only placed in request headers; it is never logged or included
    in exception messages. Failure messages include HTTP status / business ``code/msg`` only.
  * Zip entries are validated against absolute paths, ``..`` traversal and non-regular files;
    total uncompressed and image sizes are capped.
"""

from __future__ import annotations

import re
import shutil
import stat
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

import requests

from config.settings import settings
from processor.import_processor.errors import (
    MINERU_PARSE_FAILED,
    MINERU_SUBMIT_FAILED,
    MINERU_TIMEOUT,
    MINERU_UNSUPPORTED_FORMAT,
    MINERU_UPLOAD_FAILED,
    MINERU_ZIP_INVALID,
    ImportPipelineError,
)
from processor.import_processor.state import ProgressCb
from utils.logger import get_logger

logger = get_logger(__name__)

MAX_ZIP_BYTES = 300 * 1024 * 1024
MAX_EXTRACT_BYTES = 500 * 1024 * 1024
MAX_IMAGES_BYTES = 200 * 1024 * 1024

IMAGE_CONTENT_TYPES: dict[str, str] = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "gif": "image/gif",
    "bmp": "image/bmp",
}
IMAGE_EXTS: frozenset[str] = frozenset(IMAGE_CONTENT_TYPES)

_UNSUPPORTED_KEYWORDS = ("格式", "不支持", "file type", "unsupported", "not support", "not supported")
_PENDING_STATES = frozenset({"waiting-file", "pending", "running", "converting"})
_READ_CHUNK = 256 * 1024

# Indirections so tests can control time without sleeping for real.
_clock = time.monotonic
_sleep = time.sleep


# --------------------------------------------------------------------- helpers
def _emit(progress_cb: ProgressCb | None, stage: str, progress: int, message: str) -> None:
    if progress_cb is None:
        return
    try:
        progress_cb(stage, progress, message)
    except Exception:  # noqa: BLE001 - callbacks must never break parsing
        logger.debug("progress_cb 异常（已忽略）", exc_info=True)


def _headers(*, json_body: bool = False) -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {settings.MINERU_API_TOKEN}",
        "Accept": "application/json",
    }
    if json_body:
        headers["Content-Type"] = "application/json"
    return headers


def _base_url() -> str:
    return settings.MINERU_BASE_URL.rstrip("/")


def _safe_dir_name(doc_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.\-]", "_", doc_id or "")
    if not safe or safe in (".", ".."):
        safe = "doc"
    return safe


def image_content_type(name: str) -> str:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return IMAGE_CONTENT_TYPES.get(ext, "application/octet-stream")


# --------------------------------------------------------------------- 1. submit
def submit_upload_url(filename: str, doc_id: str) -> tuple[str, str]:
    """Request an upload URL batch; returns ``(batch_id, file_url)``."""
    url = _base_url() + "/file-urls/batch"
    payload = {
        "files": [{"name": filename, "data_id": doc_id}],
        "model_version": settings.MINERU_MODEL_VERSION,
    }
    last_err = ""
    for attempt in range(2):
        try:
            resp = requests.post(url, headers=_headers(json_body=True), json=payload, timeout=30)
        except requests.RequestException as exc:
            last_err = f"网络错误 {type(exc).__name__}"
            if attempt == 0:
                _sleep(1.0)
                continue
            raise ImportPipelineError(MINERU_SUBMIT_FAILED, f"申请 MinerU 上传链接失败：{last_err}") from None

        if resp.status_code >= 500 and attempt == 0:
            last_err = f"HTTP {resp.status_code}"
            _sleep(1.0)
            continue
        if resp.status_code != 200:
            raise ImportPipelineError(
                MINERU_SUBMIT_FAILED, f"申请 MinerU 上传链接失败：HTTP {resp.status_code}"
            )
        try:
            body = resp.json()
        except ValueError:
            raise ImportPipelineError(MINERU_SUBMIT_FAILED, "申请 MinerU 上传链接失败：响应不是合法 JSON") from None
        code = body.get("code") if isinstance(body, dict) else None
        if code != 0:
            msg = str(body.get("msg", "") if isinstance(body, dict) else "")[:200]
            raise ImportPipelineError(
                MINERU_SUBMIT_FAILED, f"申请 MinerU 上传链接失败：code={code}, msg={msg}"
            )
        data = body.get("data") or {}
        batch_id = data.get("batch_id")
        file_urls = data.get("file_urls") or []
        if not batch_id or not file_urls:
            raise ImportPipelineError(MINERU_SUBMIT_FAILED, "申请 MinerU 上传链接失败：响应缺少 batch_id 或 file_urls")
        return str(batch_id), str(file_urls[0])
    raise ImportPipelineError(MINERU_SUBMIT_FAILED, f"申请 MinerU 上传链接失败：{last_err or '未知错误'}")


# --------------------------------------------------------------------- 2. upload
def upload_file(file_url: str, raw_bytes: bytes) -> None:
    """PUT the raw bytes to the presigned URL (no Content-Type header)."""
    last_err = ""
    for attempt in range(2):
        try:
            resp = requests.put(file_url, data=raw_bytes, timeout=120)
        except requests.RequestException as exc:
            last_err = f"网络错误 {type(exc).__name__}"
            if attempt == 0:
                _sleep(1.0)
                continue
            raise ImportPipelineError(MINERU_UPLOAD_FAILED, f"上传文件到 MinerU 失败：{last_err}") from None

        if resp.status_code == 200:
            return
        if resp.status_code >= 500 and attempt == 0:
            last_err = f"HTTP {resp.status_code}"
            _sleep(1.0)
            continue
        raise ImportPipelineError(MINERU_UPLOAD_FAILED, f"上传文件到 MinerU 失败：HTTP {resp.status_code}")
    raise ImportPipelineError(MINERU_UPLOAD_FAILED, f"上传文件到 MinerU 失败：{last_err or '未知错误'}")


# --------------------------------------------------------------------- 3. poll
def _pick_extract_item(results: list[Any], doc_id: str) -> dict[str, Any] | None:
    dicts = [it for it in results if isinstance(it, dict)]
    for item in dicts:
        if str(item.get("data_id") or "") == doc_id:
            return item
    if len(dicts) == 1 and not dicts[0].get("data_id"):
        return dicts[0]
    return None


def poll_batch(batch_id: str, doc_id: str, progress_cb: ProgressCb | None = None) -> str:
    """Poll the batch result until ``done``; returns ``full_zip_url``."""
    url = _base_url() + f"/extract-results/batch/{batch_id}"
    timeout = float(settings.MINERU_TIMEOUT_SECONDS)
    interval = max(0.0, float(settings.MINERU_POLL_INTERVAL_SECONDS))
    deadline = _clock() + timeout
    consecutive_errors = 0
    last_state: str | None = None

    while True:
        if _clock() >= deadline:
            raise ImportPipelineError(MINERU_TIMEOUT, f"MinerU 解析超时（超过 {int(timeout)} 秒）")

        try:
            resp = requests.get(url, headers=_headers(), timeout=30)
        except requests.RequestException as exc:
            consecutive_errors += 1
            if consecutive_errors > 3:
                raise ImportPipelineError(
                    MINERU_PARSE_FAILED, f"轮询 MinerU 结果失败：连续网络错误（{type(exc).__name__}）"
                ) from None
            _sleep(interval)
            continue

        if resp.status_code != 200:
            consecutive_errors += 1
            if consecutive_errors > 3:
                raise ImportPipelineError(
                    MINERU_PARSE_FAILED, f"轮询 MinerU 结果失败：HTTP {resp.status_code}"
                )
            _sleep(interval)
            continue

        try:
            body = resp.json()
        except ValueError:
            consecutive_errors += 1
            if consecutive_errors > 3:
                raise ImportPipelineError(MINERU_PARSE_FAILED, "轮询 MinerU 结果失败：响应不是合法 JSON")
            _sleep(interval)
            continue

        consecutive_errors = 0
        code = body.get("code") if isinstance(body, dict) else None
        if code != 0:
            msg = str(body.get("msg", "") if isinstance(body, dict) else "")[:200]
            raise ImportPipelineError(MINERU_PARSE_FAILED, f"MinerU 解析失败：code={code}, msg={msg}")
        data = body.get("data") or {}
        extract_results = data.get("extract_result") or []
        item = _pick_extract_item(extract_results, doc_id)
        if item is None:
            _sleep(interval)
            continue

        state = str(item.get("state") or "")
        if state == "done":
            zip_url = str(item.get("full_zip_url") or "").strip()
            if not zip_url:
                raise ImportPipelineError(MINERU_ZIP_INVALID, "MinerU 解析完成但未返回结果压缩包下载链接")
            return zip_url
        if state == "failed":
            err_msg = str(item.get("err_msg") or item.get("error") or "").strip()
            low = err_msg.lower()
            if any(k in low for k in _UNSUPPORTED_KEYWORDS):
                raise ImportPipelineError(
                    MINERU_UNSUPPORTED_FORMAT,
                    f"MinerU 不支持该文件格式：{err_msg[:200] or '未提供原因'}",
                )
            raise ImportPipelineError(MINERU_PARSE_FAILED, f"MinerU 解析失败：{err_msg[:200] or '未提供原因'}")
        if state in _PENDING_STATES:
            if state != last_state:
                _emit(progress_cb, "converting", 10, f"MinerU 解析中（{state}）")
                last_state = state
        # unknown states: keep polling until timeout
        _sleep(interval)


# --------------------------------------------------------------------- 4. zip
def download_zip(zip_url: str, dest_path: Path) -> int:
    """Stream-download the result zip to ``dest_path`` (<= 300MB); returns bytes written."""
    try:
        resp = requests.get(zip_url, stream=True, timeout=120)
    except requests.RequestException as exc:
        raise ImportPipelineError(MINERU_ZIP_INVALID, f"下载 MinerU 结果压缩包失败：网络错误 {type(exc).__name__}") from None

    written = 0
    try:
        if resp.status_code != 200:
            raise ImportPipelineError(MINERU_ZIP_INVALID, f"下载 MinerU 结果压缩包失败：HTTP {resp.status_code}")
        with open(dest_path, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=_READ_CHUNK):
                if not chunk:
                    continue
                written += len(chunk)
                if written > MAX_ZIP_BYTES:
                    raise ImportPipelineError(
                        MINERU_ZIP_INVALID, f"MinerU 结果压缩包过大（超过 {MAX_ZIP_BYTES // (1024 * 1024)}MB）"
                    )
                fh.write(chunk)
    except ImportPipelineError:
        raise
    except Exception as exc:  # noqa: BLE001 - connection reset while streaming, etc.
        raise ImportPipelineError(MINERU_ZIP_INVALID, f"下载 MinerU 结果压缩包失败：{type(exc).__name__}") from None
    finally:
        close = getattr(resp, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # noqa: BLE001
                pass
    if written == 0:
        raise ImportPipelineError(MINERU_ZIP_INVALID, "MinerU 结果压缩包为空")
    return written


def _normalize_member_name(name: str) -> str | None:
    """Validate a zip member name; returns a normalized relative path (``/`` separated).

    Raises ``MINERU_ZIP_INVALID`` for absolute paths, drive letters or ``..`` components.
    Returns ``None`` for entries that normalize to nothing (e.g. ``./``).
    """
    if not name or "\x00" in name:
        raise ImportPipelineError(MINERU_ZIP_INVALID, "压缩包包含非法条目名")
    raw = name.replace("\\", "/")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ImportPipelineError(MINERU_ZIP_INVALID, "压缩包包含绝对路径条目，已拒绝解压")
    parts = raw.split("/")
    if any(p == ".." for p in parts):
        raise ImportPipelineError(MINERU_ZIP_INVALID, "压缩包包含路径穿越条目（..），已拒绝解压")
    clean = [p for p in parts if p not in ("", ".")]
    if not clean:
        return None
    return "/".join(clean)


def _is_regular_or_dir(info: zipfile.ZipInfo) -> bool:
    mode = info.external_attr >> 16
    if not mode:
        return True
    ftype = stat.S_IFMT(mode)
    return ftype in (0, stat.S_IFREG, stat.S_IFDIR)


def _iter_zip_entries(zf: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, str]]:
    """Validate every entry name/type and return ``(info, rel)`` for regular files."""
    entries: list[tuple[zipfile.ZipInfo, str]] = []
    total_declared = 0
    for info in zf.infolist():
        rel = _normalize_member_name(info.filename)
        if rel is None:
            continue
        if info.is_dir() or info.filename.replace("\\", "/").endswith("/"):
            continue
        if not _is_regular_or_dir(info):
            raise ImportPipelineError(MINERU_ZIP_INVALID, "压缩包包含非常规文件条目（如符号链接），已拒绝解压")
        total_declared += int(info.file_size or 0)
        if total_declared > MAX_EXTRACT_BYTES:
            raise ImportPipelineError(
                MINERU_ZIP_INVALID,
                f"压缩包解压后总大小超过 {MAX_EXTRACT_BYTES // (1024 * 1024)}MB 限制",
            )
        entries.append((info, rel))
    return entries


def _extract_one(zf: zipfile.ZipFile, info: zipfile.ZipInfo, work_dir_resolved: Path, rel: str, budget: list[int]) -> bytes:
    dest = (work_dir_resolved / rel).resolve()
    try:
        dest.relative_to(work_dir_resolved)
    except ValueError:
        raise ImportPipelineError(MINERU_ZIP_INVALID, "压缩包条目路径越界，已拒绝解压") from None
    dest.parent.mkdir(parents=True, exist_ok=True)
    data_parts: list[bytes] = []
    try:
        with zf.open(info, "r") as src, open(dest, "wb") as dst:
            while True:
                buf = src.read(_READ_CHUNK)
                if not buf:
                    break
                budget[0] += len(buf)
                if budget[0] > MAX_EXTRACT_BYTES:
                    raise ImportPipelineError(
                        MINERU_ZIP_INVALID,
                        f"压缩包解压后总大小超过 {MAX_EXTRACT_BYTES // (1024 * 1024)}MB 限制",
                    )
                dst.write(buf)
                data_parts.append(buf)
    except ImportPipelineError:
        raise
    except (zipfile.BadZipFile, OSError, RuntimeError, EOFError) as exc:
        raise ImportPipelineError(MINERU_ZIP_INVALID, f"MinerU 结果压缩包损坏或无法解压：{type(exc).__name__}") from None
    return b"".join(data_parts)


def extract_from_zip(zip_path: Path, work_dir: Path) -> tuple[str, dict[str, bytes]]:
    """Safely extract ``full.md`` + sibling ``images/`` from the result zip.

    Returns ``(raw_md, images)`` where ``images`` maps the path relative to the
    ``images/`` directory (``/`` separated) to raw bytes.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    work_dir_resolved = work_dir.resolve()
    try:
        zf = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ImportPipelineError(MINERU_ZIP_INVALID, f"MinerU 结果压缩包无效：{type(exc).__name__}") from None

    with zf:
        entries = _iter_zip_entries(zf)

        md_candidates = [rel for _, rel in entries if rel.rsplit("/", 1)[-1] == "full.md"]
        if not md_candidates:
            raise ImportPipelineError(MINERU_ZIP_INVALID, "MinerU 结果压缩包中缺少 full.md")
        if "full.md" in md_candidates:
            md_rel = "full.md"
        else:
            md_rel = min(md_candidates, key=lambda r: (r.count("/"), len(r), r))
        md_dir = md_rel.rsplit("/", 1)[0] if "/" in md_rel else ""
        images_prefix = f"{md_dir}/images/" if md_dir else "images/"

        budget = [0]
        md_bytes: bytes | None = None
        images: dict[str, bytes] = {}
        images_total = 0
        for info, rel in entries:
            if rel == md_rel:
                md_bytes = _extract_one(zf, info, work_dir_resolved, rel, budget)
                continue
            if not rel.startswith(images_prefix):
                continue
            key = rel[len(images_prefix):]
            if not key or key.endswith("/"):
                continue
            ext = key.rsplit(".", 1)[-1].lower() if "." in key.rsplit("/", 1)[-1] else ""
            if ext not in IMAGE_EXTS:
                continue
            data = _extract_one(zf, info, work_dir_resolved, rel, budget)
            images_total += len(data)
            if images_total > MAX_IMAGES_BYTES:
                raise ImportPipelineError(
                    MINERU_ZIP_INVALID,
                    f"MinerU 抽取的图片总大小超过 {MAX_IMAGES_BYTES // (1024 * 1024)}MB 限制",
                )
            images[key] = data

    if md_bytes is None:
        raise ImportPipelineError(MINERU_ZIP_INVALID, "MinerU 结果压缩包中缺少 full.md")
    raw_md = md_bytes.decode("utf-8", errors="replace")
    return raw_md, images


# --------------------------------------------------------------------- high level
def parse_document(
    raw_bytes: bytes,
    filename: str,
    doc_id: str,
    progress_cb: ProgressCb | None = None,
) -> tuple[str, dict[str, bytes]]:
    """Run the full MinerU v4 flow for one file; returns ``(raw_md, images)``."""
    _emit(progress_cb, "converting", 10, "MinerU 解析中（submitting）")
    batch_id, file_url = submit_upload_url(filename, doc_id)

    _emit(progress_cb, "converting", 10, "MinerU 解析中（uploading）")
    upload_file(file_url, raw_bytes)

    zip_url = poll_batch(batch_id, doc_id, progress_cb)

    root = settings.md_root_dir / _safe_dir_name(doc_id)
    root.mkdir(parents=True, exist_ok=True)
    tmpdir = Path(tempfile.mkdtemp(dir=str(root)))
    try:
        zip_path = tmpdir / "result.zip"
        download_zip(zip_url, zip_path)
        raw_md, images = extract_from_zip(zip_path, tmpdir / "extracted")
        return raw_md, images
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
        try:
            if root.exists() and not any(root.iterdir()):
                root.rmdir()
        except OSError:
            pass


def zip_extract_limits_mb() -> dict[str, int]:
    """Diagnostic helper for reports/health (limits in MB)."""
    return {
        "zip": MAX_ZIP_BYTES // (1024 * 1024),
        "extract": MAX_EXTRACT_BYTES // (1024 * 1024),
        "images": MAX_IMAGES_BYTES // (1024 * 1024),
    }


__all__ = [
    "MAX_ZIP_BYTES",
    "MAX_EXTRACT_BYTES",
    "MAX_IMAGES_BYTES",
    "IMAGE_EXTS",
    "IMAGE_CONTENT_TYPES",
    "image_content_type",
    "submit_upload_url",
    "upload_file",
    "poll_batch",
    "download_zip",
    "extract_from_zip",
    "parse_document",
]
