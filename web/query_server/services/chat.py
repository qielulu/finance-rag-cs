"""Synchronous and streaming chat orchestration."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, AsyncIterator
from uuid import uuid4

from fastapi import HTTPException

from utils.logger import get_logger
from web.common.auth import CurrentUser

from . import conversations as store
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
    normalized: dict[str, str] = {}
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
    user: CurrentUser,
) -> tuple[str, dict[str, str], dict[str, Any], list[dict[str, str]]]:
    clean_question = validate_question(question)
    normalized_filters = normalize_filters(filters)
    conversation = store.get_owned_conversation(conversation_id, user.username)
    history = store.get_history(conversation_id, user.username)
    return clean_question, normalized_filters, conversation, history


async def answer_sync(
    conversation_id: str,
    question: str,
    filters: dict[str, Any] | None,
    user: CurrentUser,
    web_search: bool = False,
) -> dict[str, Any]:
    clean_question, normalized_filters, _conversation, history = _prepare(
        conversation_id, question, filters, user
    )
    try:
        result = await asyncio.to_thread(
            workflow_adapter.answer_question,
            clean_question,
            history=history,
            filters=normalized_filters,
            user_id=user.username,
            conversation_id=conversation_id,
            web_search=bool(web_search),
        )
    except Exception:
        logger.exception("同步问答工作流调用失败: conversation_id=%s", conversation_id)
        raise HTTPException(status_code=503, detail=SERVICE_UNAVAILABLE) from None

    user_created_at = store.utcnow()
    assistant_created_at = user_created_at + timedelta(milliseconds=1)
    user_message = store.make_user_message(
        uuid4().hex,
        conversation_id,
        user.username,
        clean_question,
        user_created_at,
    )
    assistant_message = store.make_assistant_message(
        uuid4().hex,
        conversation_id,
        user.username,
        result,
        assistant_created_at,
    )
    store.insert_message(user_message)
    store.insert_message(assistant_message)
    updated = store.update_conversation_after_messages(
        conversation_id,
        user.username,
        2,
        user_created_at,
        first_title=store.make_title(clean_question),
    )
    return {
        "conversation_id": conversation_id,
        "user_message": store.serialize_message(user_message, user.role),
        "assistant_message": store.serialize_message(assistant_message, user.role),
        "updated_title": updated.get("title", store.NEW_TITLE),
    }


@dataclass(slots=True)
class PreparedStream:
    conversation_id: str
    user: CurrentUser
    question: str
    filters: dict[str, str]
    history: list[dict[str, str]]
    user_message: dict[str, Any]
    assistant_message_id: str
    started_at: float
    current_conversation: dict[str, Any]
    web_search: bool = False


def prepare_stream(
    conversation_id: str,
    question: str,
    filters: dict[str, Any] | None,
    user: CurrentUser,
    started_at: float | None = None,
    web_search: bool = False,
) -> PreparedStream:
    request_started = started_at if started_at is not None else time.monotonic()
    clean_question, normalized_filters, _conversation, history = _prepare(
        conversation_id, question, filters, user
    )
    user_message_id = uuid4().hex
    assistant_message_id = uuid4().hex
    created_at = store.utcnow()
    user_message = store.make_user_message(
        user_message_id,
        conversation_id,
        user.username,
        clean_question,
        created_at,
    )
    store.insert_message(user_message)
    updated = store.update_conversation_after_messages(
        conversation_id,
        user.username,
        1,
        created_at,
        first_title=store.make_title(clean_question),
    )
    return PreparedStream(
        conversation_id=conversation_id,
        user=user,
        question=clean_question,
        filters=normalized_filters,
        history=history,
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
    user = prepared.user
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
            user_id=user.username,
            conversation_id=conversation_id,
            web_search=prepared.web_search,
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
            created_at = store.later_timestamp(prepared.user_message["created_at"])
            assistant_message = store.make_assistant_message(
                prepared.assistant_message_id,
                conversation_id,
                user.username,
                result,
                created_at,
            )
            store.insert_message(assistant_message)
            conversation = store.update_conversation_after_messages(
                conversation_id,
                user.username,
                1,
                created_at,
            )
            yield sse_frame(
                "done",
                {
                    "assistant_message": store.serialize_message(
                        assistant_message, user.role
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
    except Exception:
        logger.exception("流式问答工作流调用失败: conversation_id=%s", conversation_id)
        created_at = store.later_timestamp(prepared.user_message["created_at"])
        latency_ms = int((time.monotonic() - prepared.started_at) * 1000)
        error_message = store.make_error_assistant_message(
            prepared.assistant_message_id,
            conversation_id,
            user.username,
            latency_ms,
            created_at,
        )
        try:
            store.insert_message(error_message)
            store.update_conversation_after_messages(
                conversation_id,
                user.username,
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
                    error_message, user.role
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
    "normalize_filters",
    "prepare_stream",
    "sse_frame",
    "stream_events",
    "validate_question",
]
