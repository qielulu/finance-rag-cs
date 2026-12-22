"""FastAPI application for FinRAG CS retrieval and conversation management."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from config.settings import settings
from utils import mongo_utils
from utils.logger import get_logger
from web.common.auth import SHARED_STATIC_DIR, build_auth_router
from web.query_server.routes import chat, conversations, handoff, holdings, pages

logger = get_logger(__name__)
QUERY_STATIC_DIR = pages.STATIC_DIR


def _initialize_mongo() -> None:
    mongo_utils.get_mongo_client().admin.command("ping")
    conversations = mongo_utils.get_collection("conversations")
    messages = mongo_utils.get_collection("messages")
    users = mongo_utils.get_collection("users")
    holdings_collection = mongo_utils.get_collection("holdings")
    tickets = mongo_utils.get_collection("handoff_tickets")
    conversations.create_index(
        [("user_id", 1), ("updated_at", -1)],
        name="user_updated_at",
    )
    messages.create_index(
        [("conversation_id", 1), ("created_at", 1)],
        name="conversation_created_at",
    )
    users.create_index("username", unique=True, name="uniq_username")
    holdings_collection.create_index(
        [("username", 1), ("fund_code", 1)],
        unique=True,
        name="uniq_holding_user_fund",
    )
    tickets.create_index(
        "ticket_no",
        unique=True,
        name="uniq_handoff_ticket_no",
    )
    tickets.create_index(
        [("conversation_id", 1), ("created_at", -1)],
        name="idx_handoff_conversation_created",
    )
    tickets.create_index(
        [("account_id", 1), ("created_at", -1)],
        name="idx_handoff_account_created",
    )


def create_app(*, startup_checks: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if startup_checks:
            if settings.WORKFLOW_MODE not in ("real", "mock"):
                raise RuntimeError("WORKFLOW_MODE 必须是 real 或 mock")
            _initialize_mongo()
        yield

    app = FastAPI(
        title="易方达基金智能客服",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.include_router(build_auth_router())
    app.include_router(chat.router)
    app.include_router(conversations.router)
    app.include_router(holdings.router)
    app.include_router(handoff.router)
    app.include_router(pages.router)

    app.mount(
        "/static/common",
        StaticFiles(directory=SHARED_STATIC_DIR),
        name="common-static",
    )
    app.mount(
        "/static",
        StaticFiles(directory=QUERY_STATIC_DIR),
        name="query-static",
    )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "query-server"}

    @app.exception_handler(Exception)
    async def unhandled_exception(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception("未处理的请求异常", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "服务内部错误，请稍后重试"},
        )

    return app


app = create_app()


__all__ = ["app", "create_app"]
