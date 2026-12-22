"""Mongo-backed conversation and message persistence."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from pymongo import ReturnDocument

from config.settings import settings
from utils import mongo_utils

CONVERSATIONS = "conversations"
MESSAGES = "messages"
NEW_TITLE = "新对话"

CITATION_FIELDS = (
    "index",
    "source",
    "chunk_id",
    "doc_id",
    "filename",
    "title",
    "product_name",
    "product_type",
    "risk_level",
    "section_path",
    "snippet",
    "score",
    "url",
    "hostname",
    "provider",
)
VALID_CITATION_SOURCES = {"kb", "web", "weather"}
VALID_ANSWER_SOURCES = {"kb", "web", "weather", "general", "refusal"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso_z(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _conversations():
    return mongo_utils.get_collection(CONVERSATIONS)


def _messages():
    return mongo_utils.get_collection(MESSAGES)


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _optional_text(value: Any) -> str | None:
    return None if value is None else str(value)


def _optional_score(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _citation_source(value: Any) -> str:
    source = _text(value).strip().lower()
    return source if source in VALID_CITATION_SOURCES else "kb"


def _answer_source(value: Any, refused: bool) -> str:
    source = _text(value).strip().lower()
    if source in VALID_ANSWER_SOURCES:
        return source
    return "refusal" if refused else "kb"


def _citation_dict(value: Any) -> dict[str, Any]:
    if is_dataclass(value):
        raw = asdict(value)
    elif isinstance(value, dict):
        raw = value
    else:
        raw = {name: getattr(value, name, None) for name in CITATION_FIELDS}
    return {
        "index": int(raw.get("index", 0) or 0),
        "source": _citation_source(raw.get("source", "kb")),
        "chunk_id": _optional_text(raw.get("chunk_id")),
        "doc_id": _optional_text(raw.get("doc_id")),
        "filename": _text(raw.get("filename")),
        "title": _text(raw.get("title")),
        "product_name": _text(raw.get("product_name")),
        "product_type": _text(raw.get("product_type")),
        "risk_level": _text(raw.get("risk_level")),
        "section_path": _text(raw.get("section_path")),
        "snippet": _text(raw.get("snippet")),
        "score": _optional_score(raw.get("score")),
        "url": _optional_text(raw.get("url")),
        "hostname": _optional_text(raw.get("hostname")),
        "provider": _optional_text(raw.get("provider")),
    }


def serialize_message(doc: dict[str, Any], viewer_role: str) -> dict[str, Any]:
    trace_id = doc.get("trace_id")
    refused = bool(doc.get("refused", False))
    trace_url = None
    if viewer_role == "admin" and trace_id and settings.LANGFUSE_TRACE_URL_TEMPLATE:
        trace_url = settings.LANGFUSE_TRACE_URL_TEMPLATE.replace("{trace_id}", str(trace_id))
    return {
        "id": str(doc["_id"]),
        "role": doc.get("role"),
        "content": doc.get("content", ""),
        "citations": [
            _citation_dict(item) for item in (doc.get("citations") or [])
        ],
        "refused": refused,
        "refusal_type": doc.get("refusal_type"),
        "intent": doc.get("intent"),
        "answer_source": _answer_source(doc.get("answer_source"), refused),
        "trace_id": trace_id,
        "trace_url": trace_url,
        "latency_ms": doc.get("latency_ms"),
        "feedback": doc.get("feedback"),
        "created_at": iso_z(doc["created_at"]),
    }


def serialize_conversation(doc: dict[str, Any], *, include_created: bool = True) -> dict[str, Any]:
    result = {
        "id": str(doc["_id"]),
        "title": doc.get("title", NEW_TITLE),
        "message_count": int(doc.get("message_count", 0)),
        "updated_at": iso_z(doc["updated_at"]),
    }
    if include_created:
        result["created_at"] = iso_z(doc["created_at"])
    return result


def list_conversations(username: str) -> list[dict[str, Any]]:
    cursor = _conversations().find({"user_id": username}).sort("updated_at", -1)
    return [serialize_conversation(doc) for doc in cursor]


def create_conversation(username: str) -> dict[str, Any]:
    now = utcnow()
    doc = {
        "_id": uuid4().hex,
        "user_id": username,
        "title": NEW_TITLE,
        "message_count": 0,
        "created_at": now,
        "updated_at": now,
    }
    _conversations().insert_one(doc)
    return serialize_conversation(doc)


def get_owned_conversation(conversation_id: str, username: str) -> dict[str, Any]:
    doc = _conversations().find_one({"_id": conversation_id, "user_id": username})
    if not doc:
        raise HTTPException(status_code=404, detail="会话不存在")
    return doc


def list_messages_for_role(
    conversation_id: str, username: str, viewer_role: str
) -> dict[str, Any]:
    conversation = get_owned_conversation(conversation_id, username)
    cursor = _messages().find(
        {"conversation_id": conversation_id, "user_id": username}
    ).sort([("created_at", 1), ("_id", 1)])
    return {
        "conversation": {
            "id": str(conversation["_id"]),
            "title": conversation.get("title", NEW_TITLE),
        },
        "items": [serialize_message(doc, viewer_role) for doc in cursor],
    }


def delete_conversation(conversation_id: str, username: str) -> dict[str, bool]:
    get_owned_conversation(conversation_id, username)
    _messages().delete_many(
        {"conversation_id": conversation_id, "user_id": username}
    )
    _conversations().delete_one({"_id": conversation_id, "user_id": username})
    return {"ok": True}


def get_history(
    conversation_id: str, username: str, max_messages: int | None = None
) -> list[dict[str, str]]:
    limit = max_messages if max_messages is not None else settings.HISTORY_MAX_TURNS * 2
    cursor = _messages().find(
        {"conversation_id": conversation_id, "user_id": username},
        {"_id": 0, "role": 1, "content": 1},
    ).sort([("created_at", 1), ("_id", 1)])
    source = list(cursor)
    if limit <= 0:
        return []
    return [
        {"role": str(item.get("role", "")), "content": str(item.get("content", ""))}
        for item in source[-limit:]
    ]


def make_title(question: str) -> str:
    collapsed = " ".join(question.split())
    return collapsed[:24] + "…" if len(collapsed) > 24 else collapsed


def make_user_message(
    message_id: str,
    conversation_id: str,
    username: str,
    content: str,
    created_at: datetime,
) -> dict[str, Any]:
    return {
        "_id": message_id,
        "conversation_id": conversation_id,
        "user_id": username,
        "role": "user",
        "content": content,
        "citations": [],
        "refused": False,
        "refusal_type": None,
        "intent": None,
        "answer_source": "kb",
        "rewritten_query": None,
        "trace_id": None,
        "latency_ms": None,
        "feedback": None,
        "created_at": created_at,
    }


def make_assistant_message(
    message_id: str,
    conversation_id: str,
    username: str,
    result: Any,
    created_at: datetime,
) -> dict[str, Any]:
    citations = getattr(result, "citations", []) or []
    refused = bool(getattr(result, "refused", False))
    return {
        "_id": message_id,
        "conversation_id": conversation_id,
        "user_id": username,
        "role": "assistant",
        "content": str(getattr(result, "answer", "")),
        "citations": [_citation_dict(item) for item in citations],
        "refused": refused,
        "refusal_type": getattr(result, "refusal_type", None),
        "intent": getattr(result, "intent", None),
        "answer_source": _answer_source(
            getattr(result, "answer_source", None), refused
        ),
        "rewritten_query": getattr(result, "rewritten_query", None),
        "trace_id": getattr(result, "trace_id", None),
        "latency_ms": int(getattr(result, "latency_ms", 0) or 0),
        "feedback": None,
        "created_at": created_at,
    }


def make_error_assistant_message(
    message_id: str,
    conversation_id: str,
    username: str,
    latency_ms: int,
    created_at: datetime,
) -> dict[str, Any]:
    return {
        "_id": message_id,
        "conversation_id": conversation_id,
        "user_id": username,
        "role": "assistant",
        "content": "抱歉，服务暂时不可用，请稍后重试。",
        "citations": [],
        "refused": True,
        "refusal_type": None,
        "intent": None,
        "answer_source": "refusal",
        "rewritten_query": None,
        "trace_id": None,
        "latency_ms": max(0, int(latency_ms)),
        "feedback": None,
        "created_at": created_at,
    }


def insert_message(doc: dict[str, Any]) -> None:
    _messages().insert_one(doc)


def update_conversation_after_messages(
    conversation_id: str,
    username: str,
    added_count: int,
    updated_at: datetime,
    first_title: str | None = None,
) -> dict[str, Any]:
    collection = _conversations()
    updated = None
    if first_title is not None:
        updated = collection.find_one_and_update(
            {"_id": conversation_id, "user_id": username, "message_count": 0},
            {
                "$set": {"title": first_title, "updated_at": updated_at},
                "$inc": {"message_count": added_count},
            },
            return_document=ReturnDocument.AFTER,
        )
    if updated is None:
        updated = collection.find_one_and_update(
            {"_id": conversation_id, "user_id": username},
            {
                "$set": {"updated_at": updated_at},
                "$inc": {"message_count": added_count},
            },
            return_document=ReturnDocument.AFTER,
        )
    if updated is None:
        raise RuntimeError("会话在写入消息时已不存在")
    return updated


def later_timestamp(previous: datetime) -> datetime:
    return max(utcnow(), previous + timedelta(milliseconds=1))


def set_feedback(message_id: str, username: str, value: str) -> dict[str, Any]:
    updated = _messages().find_one_and_update(
        {"_id": message_id, "user_id": username, "role": "assistant"},
        {"$set": {"feedback": value}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="消息不存在")
    return {"ok": True, "feedback": value}


__all__ = [
    "create_conversation",
    "delete_conversation",
    "get_history",
    "get_owned_conversation",
    "insert_message",
    "later_timestamp",
    "list_conversations",
    "list_messages_for_role",
    "make_assistant_message",
    "make_error_assistant_message",
    "make_title",
    "make_user_message",
    "serialize_conversation",
    "serialize_message",
    "set_feedback",
    "update_conversation_after_messages",
    "utcnow",
]
