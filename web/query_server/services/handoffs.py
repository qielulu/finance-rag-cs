"""Simulated handoff ticket creation and privacy-preserving ticket context."""

from __future__ import annotations

import copy
import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pymongo.errors import DuplicateKeyError

from utils import mongo_utils

from . import conversations as store

HANDOFF_TICKETS = "handoff_tickets"
AGENT_BADGE_NO = "CS-1024"
AGENT_NAME = "人工客服（模拟）"
FIXED_HANDOFF_TEMPLATE = (
    "您好，您已进入人工客服演示。工单号：{ticket_no}，人工客服工牌号：{agent_badge_no}。"
    "当前为模拟服务，不会接入真实坐席。请保留工单号以便后续演示。"
)

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)(password|passwd|pwd|api[_-]?key|access[_-]?token|token|secret|"
    r"authorization|bearer|密码|口令|令牌|密钥)\s*(?:(?:is|是|为)\s*|[:=：]\s*)?"
    r"(?:bearer\s+)?[^\s,，。;；]+"
)
_SECRET_TOKEN = re.compile(
    r"(?i)(?:\bsk-[a-z0-9_-]{6,}\b|\beyj[a-z0-9_-]{10,}\.[a-z0-9_-]+\.[a-z0-9_-]+)"
)


def _tickets():
    return mongo_utils.get_collection(HANDOFF_TICKETS)


def redact_context_text(value: Any) -> str:
    """Remove common credential forms from ticket summaries."""
    text = "" if value is None else str(value)
    text = _SECRET_ASSIGNMENT.sub("[已脱敏凭据]", text)
    text = _SECRET_TOKEN.sub("[已脱敏凭据]", text)
    if len(text) > 2000:
        return text[:2000] + "…"
    return text


def fixed_handoff_answer(ticket_no: str) -> str:
    return FIXED_HANDOFF_TEMPLATE.format(
        ticket_no=ticket_no,
        agent_badge_no=AGENT_BADGE_NO,
    )


def public_ticket(ticket: dict[str, Any]) -> dict[str, Any]:
    return {
        "ticket_no": str(ticket["ticket_no"]),
        "agent_badge_no": AGENT_BADGE_NO,
        "agent_name": AGENT_NAME,
        "simulated": True,
    }


def build_context(
    *,
    owner: str,
    conversation_id: str,
    dialogue_state: dict[str, Any],
    current_question: str | None,
    trace_id: str | None,
    selected_products: list[str] | None = None,
    recent_messages: list[dict[str, Any]] | None = None,
    append_current_question: bool = False,
) -> dict[str, Any]:
    """Build the fixed, sanitized six-turn ticket context."""
    state = store.normalize_dialogue_state(dialogue_state)
    source = copy.deepcopy(
        recent_messages
        if recent_messages is not None
        else store.get_recent_messages(
            conversation_id,
            owner,
            max_messages=12,
        )
    )
    if append_current_question and current_question:
        source.append({"role": "user", "content": current_question})
    source = source[-12:]
    recent_turns = [
        {
            "role": str(item.get("role", "")),
            "content": redact_context_text(item.get("content", "")),
        }
        for item in source
        if isinstance(item, dict)
    ]

    last_question = current_question or ""
    if not last_question:
        last_question = next(
            (
                str(item.get("content", ""))
                for item in reversed(source)
                if item.get("role") == "user"
            ),
            "",
        )
    resolved_trace_id = trace_id or store.get_last_assistant_trace_id(
        conversation_id,
        owner,
    )
    selected = (
        list(selected_products)
        if selected_products is not None
        else list(state.get("last_selected_products") or [])
    )
    return {
        "recent_turns": recent_turns,
        "last_intent": state.get("last_intent"),
        "slots": copy.deepcopy(state.get("slots") or {}),
        "selected_products": selected,
        "last_question": redact_context_text(last_question),
        "trace_id": str(resolved_trace_id) if resolved_trace_id else None,
    }


def _is_duplicate_key(exc: Exception) -> bool:
    return isinstance(exc, DuplicateKeyError) or getattr(exc, "code", None) == 11000


def _next_ticket_no(day: str) -> str:
    prefix = f"HD-{day}-"
    highest = 0
    for item in _tickets().find({}, {"_id": 0, "ticket_no": 1}):
        number = str(item.get("ticket_no", ""))
        if not number.startswith(prefix):
            continue
        suffix = number[len(prefix) :]
        if suffix.isdigit():
            highest = max(highest, int(suffix))
    return f"{prefix}{highest + 1:04d}"


def create_ticket(
    *,
    conversation_id: str,
    user_id: str,
    account_id: str | None,
    trigger: str,
    context: dict[str, Any],
    created_at: datetime | None = None,
) -> dict[str, Any]:
    """Create a daily sequential ticket; the unique index resolves insert races."""
    if trigger not in {"keyword", "user_action"}:
        raise ValueError("invalid handoff trigger")
    now = created_at or store.utcnow()
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    day = now.strftime("%Y%m%d")
    for _attempt in range(32):
        doc = {
            "_id": uuid4().hex,
            "ticket_no": _next_ticket_no(day),
            "conversation_id": conversation_id,
            "user_id": user_id,
            "account_id": account_id,
            "agent_badge_no": AGENT_BADGE_NO,
            "agent_name": AGENT_NAME,
            "simulated": True,
            "trigger": trigger,
            "status": "open_simulated",
            "context": copy.deepcopy(context),
            "created_at": now,
        }
        try:
            _tickets().insert_one(doc)
            return doc
        except Exception as exc:  # noqa: BLE001 - inspect duplicate code only
            if not _is_duplicate_key(exc):
                # Never chain a driver error that may embed the internal ticket doc.
                raise RuntimeError("创建模拟工单失败") from None
    raise RuntimeError("无法分配唯一模拟工单号")


__all__ = [
    "AGENT_BADGE_NO",
    "AGENT_NAME",
    "build_context",
    "create_ticket",
    "fixed_handoff_answer",
    "public_ticket",
    "redact_context_text",
]
