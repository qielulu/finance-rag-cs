"""MongoDB client / database singletons and helpers."""

from __future__ import annotations

import threading

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from config.settings import settings
from utils.logger import get_logger

logger = get_logger(__name__)

_client: MongoClient | None = None
_lock = threading.Lock()


def get_mongo_client() -> MongoClient:
    """Return the process-wide MongoClient singleton (lazy, thread-safe)."""
    global _client
    if _client is not None:
        return _client
    with _lock:
        if _client is None:
            if not settings.MONGO_URL:
                raise RuntimeError("MONGO_URL 未配置，无法连接 MongoDB")
            client = MongoClient(
                settings.MONGO_URL,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
                tz_aware=True,
            )
            client.admin.command("ping")
            _client = client
    return _client


def get_db() -> Database:
    return get_mongo_client()[settings.MONGO_DB_NAME]


def get_collection(name: str) -> Collection:
    return get_db()[name]


def ping_mongo() -> bool:
    try:
        get_mongo_client().admin.command("ping")
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("MongoDB ping 失败: %s", exc)
        return False


def reset_mongo_client() -> None:
    """Close and drop the cached client (mainly for tests)."""
    global _client
    with _lock:
        if _client is not None:
            try:
                _client.close()
            except Exception:  # noqa: BLE001
                pass
        _client = None


__all__ = [
    "get_mongo_client",
    "get_db",
    "get_collection",
    "ping_mongo",
    "reset_mongo_client",
]
