"""Page routes: shared login page and the admin import page."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, RedirectResponse

from config.settings import settings
from web.common.auth import LOGIN_HTML, CurrentUser, get_optional_user

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"

router = APIRouter(tags=["pages"])


def _retrieval_home() -> str:
    return settings.RETRIEVAL_BASE_URL.rstrip("/") + "/"


@router.get("/login")
def login_page(user: CurrentUser | None = Depends(get_optional_user)):
    if user is not None:
        if user.role == "admin":
            return RedirectResponse(url="/", status_code=302)
        return RedirectResponse(url=_retrieval_home(), status_code=302)
    return FileResponse(LOGIN_HTML)


@router.get("/")
def index_page(user: CurrentUser | None = Depends(get_optional_user)):
    if user is None:
        return RedirectResponse(url="/login", status_code=302)
    if user.role != "admin":
        return RedirectResponse(url=_retrieval_home(), status_code=302)
    return FileResponse(STATIC_DIR / "index.html")


__all__ = ["STATIC_DIR", "router"]
