"""FastAPI application entry point: ``uvicorn web.import_server.main:app``."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pymongo import ASCENDING, DESCENDING

from config.settings import settings
from utils import minio_utils, mongo_utils
from utils.logger import get_logger
from web.common.auth import SHARED_STATIC_DIR, build_auth_router
from web.import_server.errors import ApiError
from web.import_server.routes import documents as document_routes
from web.import_server.routes import pages as page_routes

logger = get_logger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"


async def _startup() -> None:
    mode = (settings.WORKFLOW_MODE or "").strip().lower()
    if mode not in ("real", "mock"):
        raise RuntimeError(
            f"WORKFLOW_MODE 必须是 real 或 mock，当前值非法: {settings.WORKFLOW_MODE!r}"
        )

    client = mongo_utils.get_mongo_client()
    client.admin.command("ping")

    users = mongo_utils.get_collection("users")
    documents = mongo_utils.get_collection("documents")
    tasks = mongo_utils.get_collection("import_tasks")

    users.create_index("username", unique=True, name="uniq_username")
    documents.create_index(
        "filename_norm", unique=True, name="uniq_filename_norm"
    )
    documents.create_index(
        [("updated_at", DESCENDING)], name="idx_documents_updated_at"
    )
    documents.create_index("status", name="idx_documents_status")
    tasks.create_index(
        [("doc_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_tasks_doc_created",
    )
    tasks.create_index("status", name="idx_tasks_status")

    minio_utils.ensure_bucket()
    logger.info("import_server 启动完成: WORKFLOW_MODE=%s", mode)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await _startup()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="易方达基金智能客服 · 知识库导入服务", lifespan=lifespan)

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError):
        content: dict = {"detail": exc.detail}
        if exc.errors is not None:
            content["errors"] = exc.errors
        return JSONResponse(status_code=exc.status_code, content=content)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "service": "import-server"}

    app.include_router(build_auth_router())
    app.include_router(page_routes.router)
    app.include_router(document_routes.router)

    app.mount(
        "/static/common",
        StaticFiles(directory=str(SHARED_STATIC_DIR)),
        name="common-static",
    )
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app


app = create_app()

__all__ = ["STATIC_DIR", "app", "create_app", "lifespan"]
