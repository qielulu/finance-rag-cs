"""Conversation CRUD and message history endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from web.common.auth import CurrentUser, require_user
from web.query_server.services import conversations as service

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.get("")
def conversations(user: CurrentUser = Depends(require_user)) -> dict:
    return {"items": service.list_conversations(user.username)}


@router.post("", status_code=201)
def create_conversation(user: CurrentUser = Depends(require_user)) -> dict:
    return service.create_conversation(user.username)


@router.get("/{conversation_id}/messages")
def conversation_messages(
    conversation_id: str,
    user: CurrentUser = Depends(require_user),
) -> dict:
    return service.list_messages_for_role(
        conversation_id, user.username, user.role
    )


@router.delete("/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    user: CurrentUser = Depends(require_user),
) -> dict:
    return service.delete_conversation(conversation_id, user.username)


__all__ = ["router"]

