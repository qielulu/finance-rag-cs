"""Request schemas for the query server HTTP API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    conversation_id: str
    question: str
    filters: dict[str, Any] | None = None
    web_search: StrictBool = False
    selected_products: list[str] = Field(default_factory=list)


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    value: str


class HandoffRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    conversation_id: str


__all__ = ["ChatRequest", "FeedbackRequest", "HandoffRequest"]
