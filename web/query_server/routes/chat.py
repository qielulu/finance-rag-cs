"""Synchronous chat, streaming chat, and feedback endpoints."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from web.common.auth import RequestIdentity, get_request_identity
from web.query_server.schemas import ChatRequest, FeedbackRequest
from web.query_server.services import chat as chat_service
from web.query_server.services import conversations as conversation_service
from web.query_server.services import observability

router = APIRouter(tags=["chat"])


@router.post("/api/chat")
async def chat(
    body: ChatRequest,
    identity: RequestIdentity = Depends(get_request_identity),
) -> dict:
    return await chat_service.answer_sync(
        body.conversation_id,
        body.question,
        body.filters,
        identity,
        web_search=body.web_search,
        selected_products=body.selected_products,
    )


@router.post("/api/chat/stream")
async def chat_stream(
    body: ChatRequest,
    identity: RequestIdentity = Depends(get_request_identity),
) -> StreamingResponse:
    started_at = time.monotonic()
    prepared = chat_service.prepare_stream(
        body.conversation_id,
        body.question,
        body.filters,
        identity,
        started_at=started_at,
        web_search=body.web_search,
        selected_products=body.selected_products,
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
    identity: RequestIdentity = Depends(get_request_identity),
) -> dict:
    if body.value not in ("up", "down"):
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail="反馈值不合法")
    response, trace_id = conversation_service.set_feedback_with_trace(
        message_id, identity.user_id, body.value
    )
    if trace_id:
        observability.record_user_feedback(
            trace_id,
            body.value,
            user_id=identity.user_id,
        )
    return response


__all__ = ["router"]
