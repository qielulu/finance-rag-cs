"""Mongo-backed conversation and message persistence."""

from __future__ import annotations

import copy
import re
from dataclasses import asdict, is_dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from pymongo import ReturnDocument

from config.fund_catalog import get_fund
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
VALID_ANSWER_SOURCES = {"kb", "web", "weather", "general", "refusal", "handoff"}
SLOT_FIELDS = {
    "product_name",
    "fund_code",
    "share_class",
    "fee_type",
    "product_type",
    "risk_level",
    "date_range",
    "city",
    "district",
}
HANDOFF_BADGE = "CS-1024"
HANDOFF_AGENT_NAME = "人工客服（模拟）"
TICKET_NO_RE = re.compile(r"^HD-\d{8}-\d{4,}$")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso_z(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _state_time(value: Any, fallback: str) -> str:
    if isinstance(value, datetime):
        return iso_z(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return fallback


def _normalize_slots(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return {
        key: copy.deepcopy(item)
        for key, item in value.items()
        if key in SLOT_FIELDS and item is not None and item != ""
    }


def _normalize_pending(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    return {
        "kind": _text(value.get("kind")),
        "prompt": _text(value.get("prompt")),
        "slots": _normalize_slots(value.get("slots")),
        "candidates": copy.deepcopy(value.get("candidates") or []),
    }


def _normalize_products(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    products: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, dict):
            continue
        code = _text(raw.get("fund_code")).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        products.append(
            {
                "fund_code": code,
                "product_name": _text(raw.get("product_name")),
                "short_name": _text(raw.get("short_name")),
                "share_class": _text(raw.get("share_class")),
            }
        )
    return products


def _normalize_selected(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for raw in value:
        code = _text(raw).strip()
        if code and code not in seen:
            seen.add(code)
            result.append(code)
    return result


def normalize_dialogue_state(
    value: Any,
    *,
    fallback: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return the complete v2 dialogue state and never expose it to clients."""
    timestamp = iso_z(now or utcnow())
    fallback_state = (
        normalize_dialogue_state(fallback, now=now)
        if isinstance(fallback, dict) and fallback
        else None
    )
    base = fallback_state or {
        "version": 1,
        "last_intent": None,
        "slots": {},
        "pending_clarification": None,
        "last_products": [],
        "last_selected_products": [],
        "last_question": "",
        "updated_at": timestamp,
    }
    if not isinstance(value, dict) or not value:
        return copy.deepcopy(base)

    result = copy.deepcopy(base)
    if "last_intent" in value:
        result["last_intent"] = (
            None if value.get("last_intent") is None else _text(value.get("last_intent"))
        )
    if "slots" in value:
        result["slots"] = _normalize_slots(value.get("slots"))
    if "pending_clarification" in value:
        result["pending_clarification"] = _normalize_pending(
            value.get("pending_clarification")
        )
    if "last_products" in value:
        result["last_products"] = _normalize_products(value.get("last_products"))
    if "last_selected_products" in value:
        result["last_selected_products"] = _normalize_selected(
            value.get("last_selected_products")
        )
    if "last_question" in value:
        result["last_question"] = _text(value.get("last_question"))
    if "updated_at" in value:
        result["updated_at"] = _state_time(value.get("updated_at"), timestamp)
    result["version"] = 1
    return result


def empty_dialogue_state(now: datetime | None = None) -> dict[str, Any]:
    return normalize_dialogue_state({}, now=now)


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


def public_handoff(value: Any) -> dict[str, Any] | None:
    """Project a stored ticket reference to its four public fields."""
    if not isinstance(value, dict):
        return None
    ticket_no = _text(value.get("ticket_no")).strip()
    if not TICKET_NO_RE.fullmatch(ticket_no):
        return None
    return {
        "ticket_no": ticket_no,
        "agent_badge_no": HANDOFF_BADGE,
        "agent_name": HANDOFF_AGENT_NAME,
        "simulated": True,
    }


def _fund_link_dicts(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, dict):
            continue
        code = _text(raw.get("fund_code")).strip()
        product = get_fund(code)
        if product is None or code in seen:
            continue
        seen.add(code)
        result.append(
            {
                "fund_code": product.fund_code,
                "fund_name": product.product_name,
                "short_name": product.short_name,
                "url": f"/mock/fund/{product.fund_code}",
                "label": f"查看 {product.short_name} 模拟基金页",
            }
        )
    return result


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
        "handoff_suggested": bool(doc.get("handoff_suggested", False)),
        "handoff": public_handoff(doc.get("handoff")),
        "fund_links": _fund_link_dicts(doc.get("fund_links")),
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
        "dialogue_state": empty_dialogue_state(now),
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


def get_dialogue_state(conversation: dict[str, Any]) -> dict[str, Any]:
    return normalize_dialogue_state(conversation.get("dialogue_state"))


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


def get_recent_messages(
    conversation_id: str,
    username: str,
    *,
    max_messages: int = 12,
) -> list[dict[str, Any]]:
    cursor = _messages().find(
        {"conversation_id": conversation_id, "user_id": username},
        {"_id": 0, "role": 1, "content": 1},
    ).sort([("created_at", 1), ("_id", 1)])
    source = list(cursor)
    if max_messages <= 0:
        return []
    return [
        {
            "role": str(item.get("role", "")),
            "content": str(item.get("content", "")),
        }
        for item in source[-max_messages:]
    ]


def get_last_assistant_trace_id(conversation_id: str, username: str) -> str | None:
    cursor = _messages().find(
        {
            "conversation_id": conversation_id,
            "user_id": username,
            "role": "assistant",
        },
        {"_id": 0, "trace_id": 1},
    ).sort([("created_at", -1), ("_id", -1)])
    for item in cursor:
        trace_id = item.get("trace_id")
        if trace_id:
            return str(trace_id)
    return None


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
        "handoff_suggested": False,
        "handoff_requested": False,
        "handoff": None,
        "fund_links": [],
        "created_at": created_at,
    }


def make_assistant_message(
    message_id: str,
    conversation_id: str,
    username: str,
    result: Any,
    created_at: datetime,
    *,
    handoff: dict[str, Any] | None = None,
    fund_links: list[dict[str, str]] | None = None,
    content: str | None = None,
) -> dict[str, Any]:
    citations = getattr(result, "citations", []) or []
    refused = bool(getattr(result, "refused", False))
    if fund_links is None:
        fund_links = _fund_link_dicts(getattr(result, "fund_links", []))
    return {
        "_id": message_id,
        "conversation_id": conversation_id,
        "user_id": username,
        "role": "assistant",
        "content": (
            str(content)
            if content is not None
            else str(getattr(result, "answer", ""))
        ),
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
        "handoff_suggested": bool(getattr(result, "handoff_suggested", False)),
        "handoff_requested": bool(getattr(result, "handoff_requested", False)),
        "handoff": public_handoff(handoff),
        "fund_links": _fund_link_dicts(fund_links),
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
        "handoff_suggested": False,
        "handoff_requested": False,
        "handoff": None,
        "fund_links": [],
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
    dialogue_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    collection = _conversations()
    set_fields: dict[str, Any] = {"updated_at": updated_at}
    if dialogue_state is not None:
        set_fields["dialogue_state"] = normalize_dialogue_state(
            dialogue_state, now=updated_at
        )
    updated = None
    if first_title is not None:
        first_fields = {**set_fields, "title": first_title}
        updated = collection.find_one_and_update(
            {"_id": conversation_id, "user_id": username, "message_count": 0},
            {
                "$set": first_fields,
                "$inc": {"message_count": added_count},
            },
            return_document=ReturnDocument.AFTER,
        )
    if updated is None:
        updated = collection.find_one_and_update(
            {"_id": conversation_id, "user_id": username},
            {
                "$set": set_fields,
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
    response, _trace_id = set_feedback_with_trace(message_id, username, value)
    return response


def set_feedback_with_trace(
    message_id: str, username: str, value: str
) -> tuple[dict[str, Any], str | None]:
    updated = _messages().find_one_and_update(
        {"_id": message_id, "user_id": username, "role": "assistant"},
        {"$set": {"feedback": value}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="消息不存在")
    trace_id = updated.get("trace_id")
    return (
        {"ok": True, "feedback": value},
        str(trace_id) if trace_id else None,
    )


__all__ = [
    "create_conversation",
    "delete_conversation",
    "empty_dialogue_state",
    "get_dialogue_state",
    "get_history",
    "get_last_assistant_trace_id",
    "get_owned_conversation",
    "get_recent_messages",
    "insert_message",
    "later_timestamp",
    "list_conversations",
    "list_messages_for_role",
    "make_assistant_message",
    "make_error_assistant_message",
    "make_title",
    "make_user_message",
    "normalize_dialogue_state",
    "public_handoff",
    "serialize_conversation",
    "serialize_message",
    "set_feedback",
    "set_feedback_with_trace",
    "update_conversation_after_messages",
    "utcnow",
]
