"""CLI for the import workflow.

Usage (from the repository root)::

    uv run python -m processor.import_processor.cli --file data/seed/<file>.pdf
    uv run python -m processor.import_processor.cli --file <path> --doc-id my-doc-1 --filename 显示名.pdf
    uv run python -m processor.import_processor.cli --delete <doc_id>
    uv run python -m processor.import_processor.cli --health

Progress messages go to stderr; stdout's last line is always a JSON object.
It never writes ``documents`` / ``import_tasks``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
from dataclasses import asdict
from pathlib import Path

from config.settings import settings
from processor.import_processor.errors import SUPPORTED_FILE_TYPES
from processor.import_processor.service import delete_document, run_import
from utils import embedding_utils, milvus_utils, minio_utils, mongo_utils
from utils.logger import get_logger

logger = get_logger(__name__)

_DOC_ID_RE = re.compile(r"^[A-Za-z0-9-]+$")


def _print_progress(stage: str, progress: int, message: str) -> None:
    print(f"[{stage}] {progress}% {message}", file=sys.stderr, flush=True)


def _cmd_file(file_path: str, doc_id: str | None, filename: str | None) -> int:
    path = Path(file_path)
    if not path.is_file():
        print(f"错误：文件不存在: {file_path}", file=sys.stderr)
        return 2
    ext = path.suffix.lower().lstrip(".")
    if ext not in SUPPORTED_FILE_TYPES:
        print(
            f"错误：不支持的文件扩展名 .{ext}（支持: {', '.join(sorted(SUPPORTED_FILE_TYPES))}）",
            file=sys.stderr,
        )
        return 2

    resolved_doc_id = doc_id or f"cli-{uuid.uuid4().hex[:12]}"
    if not _DOC_ID_RE.match(resolved_doc_id):
        print("错误：--doc-id 只允许字母、数字和连字符（-）", file=sys.stderr)
        return 2
    display_name = filename or path.name

    try:
        raw = path.read_bytes()
        minio_utils.ensure_bucket()
        object_key = minio_utils.original_key(resolved_doc_id, ext)
        minio_utils.put_bytes(
            settings.MINIO_BUCKET_NAME,
            object_key,
            raw,
            content_type="application/octet-stream",
        )
    except Exception as exc:  # noqa: BLE001
        print(f"错误：上传原始文件到 MinIO 失败: {type(exc).__name__}", file=sys.stderr)
        return 1

    result = run_import(
        doc_id=resolved_doc_id,
        original_object_key=object_key,
        file_type=ext,
        filename=display_name,
        task_id=uuid.uuid4().hex,
        progress_cb=_print_progress,
    )
    print(json.dumps(asdict(result), ensure_ascii=False))
    return 0 if result.status == "completed" else 1


def _cmd_delete(doc_id: str) -> int:
    try:
        delete_document(doc_id)
    except Exception as exc:  # noqa: BLE001
        print(f"错误：删除文档失败: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True}, ensure_ascii=False))
    return 0


def _cmd_health() -> int:
    checks: dict[str, bool] = {}

    try:
        checks["mongo"] = bool(mongo_utils.ping_mongo())
    except Exception as exc:  # noqa: BLE001
        checks["mongo"] = False
        print(f"mongo 检查失败: {type(exc).__name__}", file=sys.stderr)

    try:
        checks["minio"] = bool(minio_utils.get_minio_client().bucket_exists(settings.MINIO_BUCKET_NAME))
        if not checks["minio"]:
            print(f"提示: MinIO 桶 {settings.MINIO_BUCKET_NAME} 不存在或不可访问", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001
        checks["minio"] = False
        print(f"minio 检查失败: {type(exc).__name__}", file=sys.stderr)

    checks["milvus"] = False
    checks["collection_exists"] = False
    try:
        client = milvus_utils.get_milvus_client()
        client.list_collections()
        checks["milvus"] = True
        exists = bool(client.has_collection(settings.CHUNKS_COLLECTION))
        checks["collection_exists"] = exists
        if not exists:
            print(
                f"提示: Milvus collection {settings.CHUNKS_COLLECTION} 不存在，请先调用 ensure_collection() 或导入一次文档",
                file=sys.stderr,
            )
    except Exception as exc:  # noqa: BLE001
        print(f"milvus 检查失败: {type(exc).__name__}", file=sys.stderr)

    checks["embedding"] = False
    try:
        out = embedding_utils.embed_documents(["健康检查"])
        dense = out.get("dense") or []
        sparse = out.get("sparse") or []
        ok = (
            len(dense) == 1
            and len(dense[0]) == int(settings.EMBEDDING_DIM)
            and len(sparse) == 1
            and isinstance(sparse[0], dict)
            and len(sparse[0]) > 0
        )
        checks["embedding"] = bool(ok)
        if not ok:
            print("BGE 编码返回校验失败（dense 维度或 sparse 非空检查未通过）", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001
        print(f"BGE 编码检查失败: {type(exc).__name__}: {str(exc)[:160]}", file=sys.stderr)

    print(json.dumps(checks, ensure_ascii=False))
    return 0 if all(checks.values()) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m processor.import_processor.cli",
        description="FinRAG CS 导入工作流 CLI（--file / --delete / --health）",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--file", dest="file_path", help="要导入的本地文件（pdf/docx/doc/md/txt）")
    group.add_argument("--delete", dest="delete_doc_id", help="删除指定 doc_id 的分块、向量与 MinIO 对象")
    group.add_argument("--health", action="store_true", help="检查 Mongo / MinIO / Milvus / BGE 连接")
    parser.add_argument("--doc-id", dest="doc_id", default=None, help="指定 doc_id（仅字母数字连字符）")
    parser.add_argument("--filename", dest="filename", default=None, help="覆盖写入元数据的显示文件名")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.file_path:
        return _cmd_file(args.file_path, args.doc_id, args.filename)
    if args.delete_doc_id:
        return _cmd_delete(args.delete_doc_id)
    return _cmd_health()


if __name__ == "__main__":
    raise SystemExit(main())
