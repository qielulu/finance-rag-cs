"""Synchronous, streaming, and simulated-handoff chat orchestration."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, AsyncIterator
from uuid import uuid4

from fastapi import HTTPException

from config.settings import DEFAULT_GUEST_LOGIN_HINT
from utils.logger import get_logger
from web.common.auth import RequestIdentity

from . import conversations as store
from . import handoffs
from . import holdings
from . import observability
from . import workflow_adapter

logger = get_logger(__name__)

PRODUCT_TYPES = {"现金管理类", "固收类", "混合类", "权益类", "其他"}
RISK_LEVELS = {"R1", "R2", "R3", "R4", "R5", "未知"}
SERVICE_UNAVAILABLE = "服务暂时不可用，请稍后重试。"
ALLOWED_STAGES = {
    "retrieving",
    "reranking",
    "generating",
    "web_search",
    "weather",
    "handoff",
}


def validate_question(question: str) -> str:
    value = question.strip()
    if not value:
        raise HTTPException(status_code=400, detail="问题不能为空")
    if len(value) > 1000:
        raise HTTPException(status_code=400, detail="问题过长（最多 1000 字）")
    return value


def normalize_filters(filters: dict[str, Any] | None) -> dict[str, str]:
    if not filters:
        return {}
    allowed = {
        "product_type": PRODUCT_TYPES,
        "risk_level": RISK_LEVELS,
    }
    normalized = {}
    for key, enum in allowed.items():
        value = filters.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or value not in enum:
            raise HTTPException(status_code=400, detail="筛选条件不合法")
        normalized[key] = value
    return normalized


def _prepare(
    conversation_id: str,
    question: str,
    filters: dict[str, Any] | None,
    identity: RequestIdentity,
    selected_products: list[str] | None,
) -> tuple[
    str,
    dict[str, str],
    dict[str, Any],
    list[dict[str, str]],
    list[str],
    dict[str, Any],
]:
    clean_question = validate_question(question)
    normalized_filters = normalize_filters(filters)
    conversation = store.get_owned_conversation(conversation_id, identity.user_id)
    history = store.get_history(conversation_id, identity.user_id)
    selected = holdings.filter_selected_products(
        identity,
        selected_products,
        conversation_id=conversation_id,
    )
    dialogue_state = store.get_dialogue_state(conversation)
    return (
        clean_question,
        normalized_filters,
        conversation,
        history,
        selected,
        dialogue_state,
    )


def _dialogue_after_result(result: Any, previous: dict[str, Any]) -> dict[str, Any]:
    raw = getattr(result, "dialogue_state", None)
    if isinstance(raw, dict) and raw:
        return store.normalize_dialogue_state(raw, fallback=previous)
    return store.normalize_dialogue_state(previous)


def _guest_final_content(
    identity: RequestIdentity,
    content: str,
    *,
    login_required: bool = False,
) -> str:
    if identity.authenticated:
        return content
    if login_required:
        return content
    if content.endswith(DEFAULT_GUEST_LOGIN_HINT):
        return content
    if not content:
        return DEFAULT_GUEST_LOGIN_HINT
    return f"{content}\n\n{DEFAULT_GUEST_LOGIN_HINT}"


def _handoff_result(result: Any, ticket_no: str) -> workflow_adapter.AnswerResultView:
    return workflow_adapter.AnswerResultView(
        answer=handoffs.fixed_handoff_answer(ticket_no),
        refused=False,
        refusal_type=None,
        citations=[],
        rewritten_query=str(getattr(result, "rewritten_query", "") or ""),
        intent="handoff",
        trace_id=getattr(result, "trace_id", None),
        latency_ms=int(getattr(result, "latency_ms", 0) or 0),
        model="rule",
        answer_source="handoff",
        dialogue_state=dict(getattr(result, "dialogue_state", {}) or {}),
        queried_funds=[],
        emotion=str(getattr(result, "emotion", "neutral") or "neutral"),
        handoff_suggested=bool(getattr(result, "handoff_suggested", False)),
        handoff_requested=True,
    )


@dataclass(slots=True)
class FinalizedResult:
    result: Any
    dialogue_state: dict[str, Any]
    content: str
    handoff: dict[str, Any] | None
    fund_links: list[dict[str, str]]


def _finalize_result(
    result: Any,
    *,
    identity: RequestIdentity,
    conversation_id: str,
    question: str,
    previous_state: dict[str, Any],
    selected_products: list[str],
    recent_messages: list[dict[str, Any]] | None = None,
    append_current_question: bool = False,
) -> FinalizedResult:
    dialogue_state = _dialogue_after_result(result, previous_state)
    dialogue_state["last_selected_products"] = list(selected_products)
    dialogue_state["last_question"] = question
    intent = str(getattr(result, "intent", "") or "").strip()
    if intent:
        dialogue_state["last_intent"] = intent
    dialogue_state["updated_at"] = store.iso_z(store.utcnow())
    handoff: dict[str, Any] | None = None
    fund_links: list[dict[str, str]] = []
    login_required = bool(getattr(result, "login_required", False))
    if login_required:
        try:
            result.handoff_suggested = False
            result.handoff_requested = False
        except (AttributeError, TypeError):
            pass
    if not login_required and bool(getattr(result, "handoff_requested", False)):
        context = handoffs.build_context(
            owner=identity.user_id,
            conversation_id=conversation_id,
            dialogue_state=dialogue_state,
            current_question=question,
            trace_id=getattr(result, "trace_id", None),
            selected_products=selected_products,
            recent_messages=recent_messages,
            append_current_question=append_current_question,
        )
        # The login account id only flows into this internal ticket document.
        internal_account_id = (
            identity.account_id if identity.authenticated else identity.user_id
        )
        ticket = handoffs.create_ticket(
            conversation_id=conversation_id,
            user_id=identity.user_id,
            account_id=internal_account_id,
            trigger="keyword",
            context=context,
        )
        handoff = handoffs.public_ticket(ticket)
        observability.update_trace_metadata(
            context.get("trace_id"),
            ticket_no=handoff["ticket_no"],
        )
        result = _handoff_result(result, handoff["ticket_no"])
        result.dialogue_state = dialogue_state
        content = handoffs.fixed_handoff_answer(handoff["ticket_no"])
    else:
        if not login_required:
            fund_links = holdings.build_fund_links(
                identity,
                getattr(result, "queried_funds", []),
            )
        content = str(getattr(result, "answer", "") or "")
    return FinalizedResult(
        result=result,
        dialogue_state=dialogue_state,
        content=_guest_final_content(
            identity,
            content,
            login_required=login_required,
        ),
        handoff=handoff,
        fund_links=fund_links,
    )


async def answer_sync(
    conversation_id: str,
    question: str,
    filters: dict[str, Any] | None,
    identity: RequestIdentity,
    web_search: bool = False,
    selected_products: list[str] | None = None,
) -> dict[str, Any]:
    (
        clean_question,
        normalized_filters,
        _conversation,
        history,
        selected,
        dialogue_state,
    ) = _prepare(
        conversation_id,
        question,
        filters,
        identity,
        selected_products,
    )
    try:
        result = await asyncio.to_thread(
            workflow_adapter.answer_question,
            clean_question,
            history=history,
            filters=normalized_filters,
            user_id=identity.user_id,
            conversation_id=conversation_id,
            web_search=bool(web_search),
            selected_products=selected,
            dialogue_state=dialogue_state,
            is_authenticated=identity.authenticated,
        )
    except Exception:
        logger.exception("同步问答工作流调用失败: conversation_id=%s", conversation_id)
        raise HTTPException(status_code=503, detail=SERVICE_UNAVAILABLE) from None

    recent = store.get_recent_messages(
        conversation_id,
        identity.user_id,
        max_messages=12,
    )
    try:
        finalized = _finalize_result(
            result,
            identity=identity,
            conversation_id=conversation_id,
            question=clean_question,
            previous_state=dialogue_state,
            selected_products=selected,
            recent_messages=recent,
            append_current_question=True,
        )
    except Exception as exc:  # noqa: BLE001 - do not log exception content/account ids
        logger.error(
            "同步问答终稿处理失败: conversation_id=%s exception_type=%s",
            conversation_id,
            type(exc).__name__,
        )
        raise HTTPException(status_code=503, detail=SERVICE_UNAVAILABLE) from None

    user_created_at = store.utcnow()
    assistant_created_at = user_created_at + timedelta(milliseconds=1)
    user_message = store.make_user_message(
        uuid4().hex,
        conversation_id,
        identity.user_id,
        clean_question,
        user_created_at,
    )
    assistant_message = store.make_assistant_message(
        uuid4().hex,
        conversation_id,
        identity.user_id,
        finalized.result,
        assistant_created_at,
        handoff=finalized.handoff,
        fund_links=finalized.fund_links,
        content=finalized.content,
    )
    store.insert_message(user_message)
    store.insert_message(assistant_message)
    updated = store.update_conversation_after_messages(
        conversation_id,
        identity.user_id,
        2,
        user_created_at,
        first_title=store.make_title(clean_question),
        dialogue_state=finalized.dialogue_state,
    )
    return {
        "conversation_id": conversation_id,
        "user_message": store.serialize_message(
            user_message,
            identity.viewer_role,
        ),
        "assistant_message": store.serialize_message(
            assistant_message,
            identity.viewer_role,
        ),
        "updated_title": updated.get("title", store.NEW_TITLE),
    }


def create_manual_handoff(
    conversation_id: str,
    identity: RequestIdentity,
) -> dict[str, Any]:
    """Create a user-action ticket and append its simulated assistant message."""
    conversation = store.get_owned_conversation(conversation_id, identity.user_id)
    dialogue_state = store.get_dialogue_state(conversation)
    recent = store.get_recent_messages(
        conversation_id,
        identity.user_id,
        max_messages=12,
    )
    context = handoffs.build_context(
        owner=identity.user_id,
        conversation_id=conversation_id,
        dialogue_state=dialogue_state,
        current_question=None,
        trace_id=None,
        recent_messages=recent,
    )
    internal_account_id = (
        identity.account_id if identity.authenticated else identity.user_id
    )
    ticket = handoffs.create_ticket(
        conversation_id=conversation_id,
        user_id=identity.user_id,
        account_id=internal_account_id,
        trigger="user_action",
        context=context,
    )
    public = handoffs.public_ticket(ticket)
    observability.update_trace_metadata(
        context.get("trace_id"),
        ticket_no=public["ticket_no"],
    )
    fixed_answer = _guest_final_content(
        identity,
        handoffs.fixed_handoff_answer(public["ticket_no"]),
    )
    result = workflow_adapter.AnswerResultView(
        answer=fixed_answer,
        refused=False,
        refusal_type=None,
        citations=[],
        rewritten_query="",
        intent="handoff",
        trace_id=None,
        latency_ms=0,
        model="rule",
        answer_source="handoff",
        dialogue_state=dialogue_state,
        handoff_requested=False,
    )
    created_at = store.later_timestamp(conversation["updated_at"])
    assistant_message = store.make_assistant_message(
        uuid4().hex,
        conversation_id,
        identity.user_id,
        result,
        created_at,
        handoff=public,
        fund_links=[],
        content=fixed_answer,
    )
    store.insert_message(assistant_message)
    store.update_conversation_after_messages(
        conversation_id,
        identity.user_id,
        1,
        created_at,
    )
    return {
        **public,
        "assistant_message": store.serialize_message(
            assistant_message,
            identity.viewer_role,
        ),
    }


@dataclass(slots=True)
class PreparedStream:
    conversation_id: str
    identity: RequestIdentity
    question: str
    filters: dict[str, str]
    history: list[dict[str, str]]
    selected_products: list[str]
    dialogue_state: dict[str, Any]
    user_message: dict[str, Any]
    assistant_message_id: str
    started_at: float
    current_conversation: dict[str, Any]
    web_search: bool = False


def prepare_stream(
    conversation_id: str,
    question: str,
    filters: dict[str, Any] | None,
    identity: RequestIdentity,
    started_at: float | None = None,
    web_search: bool = False,
    selected_products: list[str] | None = None,
) -> PreparedStream:
    request_started = started_at if started_at is not None else time.monotonic()
    (
        clean_question,
        normalized_filters,
        _conversation,
        history,
        selected,
        dialogue_state,
    ) = _prepare(
        conversation_id,
        question,
        filters,
        identity,
        selected_products,
    )
    user_message_id = uuid4().hex
    assistant_message_id = uuid4().hex
    created_at = store.utcnow()
    user_message = store.make_user_message(
        user_message_id,
        conversation_id,
        identity.user_id,
        clean_question,
        created_at,
    )
    store.insert_message(user_message)
    updated = store.update_conversation_after_messages(
        conversation_id,
        identity.user_id,
        1,
        created_at,
        first_title=store.make_title(clean_question),
    )
    return PreparedStream(
        conversation_id=conversation_id,
        identity=identity,
        question=clean_question,
        filters=normalized_filters,
        history=history,
        selected_products=selected,
        dialogue_state=dialogue_state,
        user_message=user_message,
        assistant_message_id=assistant_message_id,
        started_at=request_started,
        current_conversation=updated,
        web_search=bool(web_search),
    )


def sse_frame(event: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


def _close_iterator(iterator: Any) -> None:
    close = getattr(iterator, "close", None)
    if callable(close):
        close()


async def stream_events(prepared: PreparedStream) -> AsyncIterator[str]:
    identity = prepared.identity
    conversation_id = prepared.conversation_id
    yield sse_frame(
        "meta",
        {
            "conversation_id": conversation_id,
            "user_message_id": str(prepared.user_message["_id"]),
            "assistant_message_id": prepared.assistant_message_id,
        },
    )

    iterator: Any = None
    sentinel = object()
    body_started = False
    try:
        iterator = workflow_adapter.stream_answer(
            prepared.question,
            history=prepared.history,
            filters=prepared.filters,
            user_id=identity.user_id,
            conversation_id=conversation_id,
            web_search=prepared.web_search,
            selected_products=prepared.selected_products,
            dialogue_state=prepared.dialogue_state,
            is_authenticated=identity.authenticated,
        )
        while True:
            event = await asyncio.to_thread(next, iterator, sentinel)
            if event is sentinel:
                raise RuntimeError("检索工作流在 done 事件前结束")
            event_type = event.get("type") if isinstance(event, dict) else None
            if event_type == "meta":
                continue
            if event_type == "stage":
                stage = event.get("stage")
                message = event.get("message")
                if (
                    not body_started
                    and stage in ALLOWED_STAGES
                    and isinstance(message, str)
                    and message
                ):
                    yield sse_frame(
                        "stage", {"stage": stage, "message": message}
                    )
                continue
            if event_type == "delta":
                body_started = True
                yield sse_frame("delta", {"text": str(event.get("text", ""))})
                continue
            if event_type != "done":
                continue

            result = event.get("result")
            if result is None:
                raise RuntimeError("检索工作流 done 事件缺少 result")
            finalized = _finalize_result(
                result,
                identity=identity,
                conversation_id=conversation_id,
                question=prepared.question,
                previous_state=prepared.dialogue_state,
                selected_products=prepared.selected_products,
            )
            created_at = store.later_timestamp(prepared.user_message["created_at"])
            assistant_message = store.make_assistant_message(
                prepared.assistant_message_id,
                conversation_id,
                identity.user_id,
                finalized.result,
                created_at,
                handoff=finalized.handoff,
                fund_links=finalized.fund_links,
                content=finalized.content,
            )
            store.insert_message(assistant_message)
            conversation = store.update_conversation_after_messages(
                conversation_id,
                identity.user_id,
                1,
                created_at,
                dialogue_state=finalized.dialogue_state,
            )
            yield sse_frame(
                "done",
                {
                    "assistant_message": store.serialize_message(
                        assistant_message, identity.viewer_role
                    ),
                    "conversation": {
                        "id": str(conversation["_id"]),
                        "title": conversation.get("title", store.NEW_TITLE),
                        "message_count": int(conversation.get("message_count", 0)),
                        "updated_at": store.iso_z(conversation["updated_at"]),
                    },
                },
            )
            return
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - never log exception bodies
        logger.error(
            "流式问答处理失败: conversation_id=%s exception_type=%s",
            conversation_id,
            type(exc).__name__,
        )
        created_at = store.later_timestamp(prepared.user_message["created_at"])
        latency_ms = int((time.monotonic() - prepared.started_at) * 1000)
        error_message = store.make_error_assistant_message(
            prepared.assistant_message_id,
            conversation_id,
            identity.user_id,
            latency_ms,
            created_at,
        )
        try:
            store.insert_message(error_message)
            store.update_conversation_after_messages(
                conversation_id,
                identity.user_id,
                1,
                created_at,
            )
        except Exception:
            logger.exception(
                "流式问答错误消息落库失败: conversation_id=%s", conversation_id
            )
        yield sse_frame(
            "error",
            {
                "detail": SERVICE_UNAVAILABLE,
                "assistant_message": store.serialize_message(
                    error_message, identity.viewer_role
                ),
            },
        )
    finally:
        if iterator is not None:
            try:
                await asyncio.to_thread(_close_iterator, iterator)
            except Exception:
                logger.warning("关闭流式工作流迭代器失败", exc_info=True)


__all__ = [
    "PreparedStream",
    "answer_sync",
    "create_manual_handoff",
    "normalize_filters",
    "prepare_stream",
    "sse_frame",
    "stream_events",
    "validate_question",
]
