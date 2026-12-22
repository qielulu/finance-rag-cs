"""Conversation CRUD and message history endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from web.common.auth import RequestIdentity, get_request_identity
from web.query_server.services import conversations as service

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.get("")
def conversations(identity: RequestIdentity = Depends(get_request_identity)) -> dict:
    return {"items": service.list_conversations(identity.user_id)}


@router.post("", status_code=201)
def create_conversation(
    identity: RequestIdentity = Depends(get_request_identity),
) -> dict:
    return service.create_conversation(identity.user_id)


@router.get("/{conversation_id}/messages")
def conversation_messages(
    conversation_id: str,
    identity: RequestIdentity = Depends(get_request_identity),
) -> dict:
    return service.list_messages_for_role(
        conversation_id, identity.user_id, identity.viewer_role
    )


@router.delete("/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    identity: RequestIdentity = Depends(get_request_identity),
) -> dict:
    return service.delete_conversation(conversation_id, identity.user_id)


__all__ = ["router"]
