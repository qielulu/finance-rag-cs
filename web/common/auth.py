"""Shared authentication for import_server and query_server.

- bcrypt password hashing; HS256 JWT stored in an HttpOnly cookie
  (``settings.AUTH_COOKIE_NAME``, default ``finrag_token``, SameSite=Lax,
  Path=/, no Domain, Secure=False for local HTTP).
- ``build_auth_router()`` provides POST /api/auth/login, POST /api/auth/logout,
  GET /api/auth/me for both services (same JWT_SECRET -> shared session).
- Both services must mount the shared static dir:
  ``app.mount("/static/common", StaticFiles(directory=SHARED_STATIC_DIR), name="common-static")``
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from config.settings import settings
from utils.logger import get_logger
from utils.mongo_utils import get_collection

logger = get_logger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"
SHARED_STATIC_DIR: Path = STATIC_DIR
LOGIN_HTML: Path = STATIC_DIR / "login.html"

JWT_ALGORITHM = "HS256"
USERS_COLLECTION = "users"


@dataclass
class CurrentUser:
    username: str
    role: str  # "admin" | "user"


# --------------------------------------------------------------- passwords
def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(pw: str, pw_hash: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), pw_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# --------------------------------------------------------------- JWT
def _secret() -> str:
    secret = settings.JWT_SECRET
    if not secret:
        raise RuntimeError("JWT_SECRET 未配置")
    return secret


def create_access_token(username: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    if not token:
        return None
    try:
        payload = jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    if not isinstance(payload, dict) or not payload.get("sub"):
        return None
    return payload


# --------------------------------------------------------------- cookies
def set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=token,
        max_age=settings.JWT_EXPIRE_MINUTES * 60,
        httponly=True,
        samesite="lax",
        path="/",
        secure=False,
    )


def clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.AUTH_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=False,
    )


# --------------------------------------------------------------- user lookup
def get_current_user(request: Request) -> CurrentUser | None:
    """Read the auth cookie, verify JWT and confirm the user still exists with the same role."""
    token = request.cookies.get(settings.AUTH_COOKIE_NAME)
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload:
        return None
    username = str(payload.get("sub", ""))
    role = str(payload.get("role", ""))
    if not username or role not in ("admin", "user"):
        return None
    try:
        doc: Any = get_collection(USERS_COLLECTION).find_one(
            {"username": username}, {"_id": 0, "username": 1, "role": 1}
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("校验登录用户时查询 users 失败: %s", exc)
        return None
    if not doc or doc.get("role") != role:
        return None
    return CurrentUser(username=doc["username"], role=doc["role"])


def get_optional_user(request: Request) -> CurrentUser | None:
    return get_current_user(request)


def require_user(user: CurrentUser | None = Depends(get_optional_user)) -> CurrentUser:
    if user is None:
        raise HTTPException(status_code=401, detail="未登录或登录已过期")
    return user


def require_admin(user: CurrentUser = Depends(require_user)) -> CurrentUser:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="无权访问")
    return user


# --------------------------------------------------------------- links / home
def build_links(role: str) -> dict:
    if role == "admin":
        return {
            "import": settings.IMPORT_BASE_URL,
            "retrieval": settings.RETRIEVAL_BASE_URL,
        }
    return {}


def home_url(role: str) -> str:
    if role == "admin":
        return settings.IMPORT_BASE_URL.rstrip("/") + "/"
    return settings.RETRIEVAL_BASE_URL.rstrip("/") + "/"


# --------------------------------------------------------------- auth router
class LoginRequest(BaseModel):
    username: str
    password: str


def build_auth_router() -> APIRouter:
    """Return the shared /api/auth router to include in each FastAPI app."""
    router = APIRouter(prefix="/api/auth", tags=["auth"])

    @router.post("/login")
    def login(body: LoginRequest, response: Response) -> dict:
        doc = get_collection(USERS_COLLECTION).find_one({"username": body.username})
        if not doc or not verify_password(body.password, str(doc.get("password_hash", ""))):
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        role = str(doc.get("role", ""))
        if role not in ("admin", "user"):
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        token = create_access_token(doc["username"], role)
        set_auth_cookie(response, token)
        return {
            "user": {"username": doc["username"], "role": role},
            "home": home_url(role),
        }

    @router.post("/logout")
    def logout(response: Response) -> dict:
        clear_auth_cookie(response)
        return {"ok": True}

    @router.get("/me")
    def me(user: CurrentUser = Depends(require_user)) -> dict:
        return {
            "username": user.username,
            "role": user.role,
            "links": build_links(user.role),
        }

    return router


__all__ = [
    "CurrentUser",
    "SHARED_STATIC_DIR",
    "LOGIN_HTML",
    "hash_password",
    "verify_password",
    "create_access_token",
    "decode_access_token",
    "set_auth_cookie",
    "clear_auth_cookie",
    "get_current_user",
    "get_optional_user",
    "require_user",
    "require_admin",
    "build_links",
    "home_url",
    "build_auth_router",
]
