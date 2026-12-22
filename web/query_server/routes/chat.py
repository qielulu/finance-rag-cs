"""Synchronous chat, streaming chat, and feedback endpoints."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from web.common.auth import CurrentUser, require_user
from web.query_server.schemas import ChatRequest, FeedbackRequest
from web.query_server.services import chat as chat_service
from web.query_server.services import conversations as conversation_service

router = APIRouter(tags=["chat"])


@router.post("/api/chat")
async def chat(
    body: ChatRequest,
    user: CurrentUser = Depends(require_user),
) -> dict:
    return await chat_service.answer_sync(
        body.conversation_id,
        body.question,
        body.filters,
        user,
        web_search=body.web_search,
    )


@router.post("/api/chat/stream")
async def chat_stream(
    body: ChatRequest,
    user: CurrentUser = Depends(require_user),
) -> StreamingResponse:
    started_at = time.monotonic()
    prepared = chat_service.prepare_stream(
        body.conversation_id,
        body.question,
        body.filters,
        user,
        started_at=started_at,
        web_search=body.web_search,
    )
    return StreamingResponse(
        chat_service.stream_events(prepared),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/api/messages/{message_id}/feedback")
def message_feedback(
    message_id: str,
    body: FeedbackRequest,
    user: CurrentUser = Depends(require_user),
) -> dict:
    if body.value not in ("up", "down"):
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail="反馈值不合法")
    return conversation_service.set_feedback(
        message_id, user.username, body.value
    )


__all__ = ["router"]
