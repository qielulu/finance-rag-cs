"""Reset the FinRAG CS knowledge base and conversation data (supervisor tool).

Usage:
  uv run python scripts/reset_kb.py --yes

Scope (ONLY the namespaces from settings; old ragproject data is never touched):
  - MongoDB database ``MONGO_DB_NAME`` (default finance_rag): clears documents,
    import_tasks, chunks, conversations, messages. ``users`` is KEPT.
  - Milvus collection ``CHUNKS_COLLECTION`` (default fin_chunks_v1): drops and
    recreates the empty collection via utils.milvus_utils.ensure_chunks_collection().
  - MinIO bucket ``MINIO_BUCKET_NAME`` (default finrag-kb): deletes every object
    under ``originals/`` and ``markdown/``.

Never touches ``kb001`` / ``kb_chunks`` / ``knowledge-base``. Prints deletion counts.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.settings import settings  # noqa: E402
from utils.logger import get_logger  # noqa: E402
from utils.milvus_utils import ensure_chunks_collection, get_milvus_client  # noqa: E402
from utils.minio_utils import delete_prefix, get_minio_client  # noqa: E402
from utils.mongo_utils import get_db, get_mongo_client  # noqa: E402

logger = get_logger("reset_kb")

KEEP_COLLECTIONS = {"users"}
CLEAR_COLLECTIONS = ["messages", "conversations", "chunks", "import_tasks", "documents"]
FORBIDDEN_DBS = {"kb001", "admin", "local", "config"}
FORBIDDEN_COLLECTIONS = {"kb_chunks", "kb_item_names", "kb002_chunks"}
FORBIDDEN_BUCKETS = {"knowledge-base"}


def _guard() -> None:
    """Refuse to run against legacy/foreign namespaces."""
    if settings.MONGO_DB_NAME in FORBIDDEN_DBS:
        raise SystemExit(f"拒绝执行：MONGO_DB_NAME={settings.MONGO_DB_NAME!r} 不是本项目的库")
    if settings.CHUNKS_COLLECTION in FORBIDDEN_COLLECTIONS:
        raise SystemExit(f"拒绝执行：CHUNKS_COLLECTION={settings.CHUNKS_COLLECTION!r} 是旧集合")
    if settings.MINIO_BUCKET_NAME in FORBIDDEN_BUCKETS:
        raise SystemExit(f"拒绝执行：MINIO_BUCKET_NAME={settings.MINIO_BUCKET_NAME!r} 是旧桶")


def reset_kb() -> dict:
    _guard()
    summary: dict = {
        "targets": {
            "mongo_db": settings.MONGO_DB_NAME,
            "milvus_collection": settings.CHUNKS_COLLECTION,
            "minio_bucket": settings.MINIO_BUCKET_NAME,
        },
        "mongo": {},
        "milvus": {},
        "minio": {},
    }

    # ---------- MongoDB ----------
    db = get_db()
    users_before = db["users"].count_documents({})
    mongo_counts: dict[str, dict[str, int]] = {}
    for name in CLEAR_COLLECTIONS:
        before = db[name].count_documents({})
        result = db[name].delete_many({})
        after = db[name].count_documents({})
        mongo_counts[name] = {"before": before, "deleted": int(result.deleted_count), "after": after}
        logger.info("Mongo %s: before=%s deleted=%s after=%s", name, before, result.deleted_count, after)
    users_after = db["users"].count_documents({})
    summary["mongo"] = {
        "collections": mongo_counts,
        "users": {"before": users_before, "after": users_after, "kept": True},
    }

    # ---------- Milvus ----------
    client = get_milvus_client()
    collection = settings.CHUNKS_COLLECTION
    rows_before = 0
    existed = client.has_collection(collection)
    if existed:
        try:
            rows_before = int(client.get_collection_stats(collection).get("row_count", 0))
        except Exception:  # noqa: BLE001
            rows_before = 0
        client.drop_collection(collection)
        logger.info("Milvus drop_collection(%s)，清理前 row_count=%s", collection, rows_before)
    ensure_chunks_collection()
    rows_after = int(client.get_collection_stats(collection).get("row_count", 0))
    summary["milvus"] = {
        "collection": collection,
        "existed": existed,
        "rows_before": rows_before,
        "recreated": True,
        "rows_after": rows_after,
    }

    # ---------- MinIO ----------
    bucket = settings.MINIO_BUCKET_NAME
    removed_originals = delete_prefix(bucket, "originals/")
    removed_markdown = delete_prefix(bucket, "markdown/")
    logger.info("MinIO 删除 originals/=%s markdown/=%s", removed_originals, removed_markdown)
    summary["minio"] = {
        "bucket": bucket,
        "originals_deleted": removed_originals,
        "markdown_deleted": removed_markdown,
    }

    # ---------- Isolation verification (read-only) ----------
    mongo_client = get_mongo_client()
    minio_client = get_minio_client()
    dbs = set(mongo_client.list_database_names())
    collections = set(client.list_collections())
    old_bucket_exists = False
    try:
        old_bucket_exists = bool(minio_client.bucket_exists("knowledge-base"))
    except Exception:  # noqa: BLE001
        old_bucket_exists = False
    summary["isolation"] = {
        "old_db_kb001_exists": "kb001" in dbs,
        "old_collection_kb_chunks_exists": "kb_chunks" in collections,
        "old_bucket_knowledge_base_exists": old_bucket_exists,
        "note": "旧库/旧集合/旧桶仅做只读存在性检查，未做任何修改",
    }

    # ---------- Post-conditions ----------
    problems: list[str] = []
    for name in CLEAR_COLLECTIONS:
        if db[name].count_documents({}) != 0:
            problems.append(f"Mongo {name} 非空")
    if db["users"].count_documents({}) != users_before:
        problems.append("users 数量发生变化")
    if rows_after != 0:
        problems.append(f"Milvus {collection} row_count={rows_after}")
    summary["ok"] = not problems
    summary["problems"] = problems
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset finance_rag / fin_chunks_v1 / finrag-kb (keeps users)")
    parser.add_argument("--yes", action="store_true", help="skip interactive confirmation")
    args = parser.parse_args()
    _guard()
    if not args.yes:
        print(
            f"将清空 Mongo 库 {settings.MONGO_DB_NAME}（保留 users）、Milvus 集合 {settings.CHUNKS_COLLECTION}、"
            f"MinIO 桶 {settings.MINIO_BUCKET_NAME} 的 originals/ 与 markdown/。"
        )
        if input("输入 RESET 以确认: ").strip() != "RESET":
            print("已取消")
            return 1
    summary = reset_kb()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
