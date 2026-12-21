"""HTML page routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, RedirectResponse

from web.common.auth import LOGIN_HTML, CurrentUser, get_optional_user

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"

router = APIRouter(tags=["pages"])


@router.get("/login", include_in_schema=False)
def login_page(user: CurrentUser | None = Depends(get_optional_user)):
    if user is not None:
        return RedirectResponse(url="/", status_code=302)
    return FileResponse(LOGIN_HTML)


@router.get("/", include_in_schema=False)
def retrieval_page(user: CurrentUser | None = Depends(get_optional_user)):
    if user is None:
        return RedirectResponse(url="/login?service=query", status_code=302)
    return FileResponse(STATIC_DIR / "index.html")


__all__ = ["router"]

