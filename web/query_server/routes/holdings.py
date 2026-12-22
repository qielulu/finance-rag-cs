"""Current-principal holdings endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from web.common.auth import RequestIdentity, get_request_identity
from web.query_server.services import holdings as holding_service

router = APIRouter(tags=["holdings"])


@router.get("/api/holdings")
def holdings(
    identity: RequestIdentity = Depends(get_request_identity),
) -> dict:
    return holding_service.public_holdings(identity)


__all__ = ["router"]
