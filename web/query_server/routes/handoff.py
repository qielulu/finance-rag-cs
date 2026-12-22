"""Explicit user-action simulated handoff endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from web.common.auth import RequestIdentity, get_request_identity
from web.query_server.schemas import HandoffRequest
from web.query_server.services import chat as chat_service

router = APIRouter(tags=["handoff"])


@router.post("/api/handoff")
def handoff(
    body: HandoffRequest,
    identity: RequestIdentity = Depends(get_request_identity),
) -> dict:
    return chat_service.create_manual_handoff(body.conversation_id, identity)


__all__ = ["router"]
