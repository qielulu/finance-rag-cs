"""Shared authentication for import_server and query_server.

- bcrypt password hashing; HS256 JWT stored in an HttpOnly cookie
  (``settings.AUTH_COOKIE_NAME``, default ``finrag_token``, SameSite=Lax,
  Path=/, no Domain, Secure=False for local HTTP).
- ``build_auth_router()`` provides POST /api/auth/login, POST /api/auth/logout,
  GET /api/auth/me for both services (same JWT_SECRET -> shared session).
- Contract v2.0 adds anonymous guest identities.  The random UUID is stored
  only in the HttpOnly ``finrag_guest`` cookie; ownership keys use
  ``guest:<uuid>`` while logged-in users continue to use ``username``.
- Both services must mount the shared static dir:
  ``app.mount("/static/common", StaticFiles(directory=SHARED_STATIC_DIR), name="common-static")``
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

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
    # Internal only (simulated handoff tickets).  Never serialize this field.
    account_id: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class RequestIdentity:
    """Internal request principal used by query_server ownership checks."""

    authenticated: bool
    user_id: str
    role: str | None = None
    account_id: str | None = field(default=None, repr=False)
    guest_id: str | None = None

    @property
    def is_guest(self) -> bool:
        return not self.authenticated

    @property
    def is_admin(self) -> bool:
        return self.authenticated and self.role == "admin"

    @property
    def viewer_role(self) -> str:
        return self.role or "guest"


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


# --------------------------------------------------------------- guest cookie
def _normalize_guest_id(value: str | None) -> str | None:
    if not value:
        return None
    try:
        parsed = UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return None
    if parsed.version != 4:
        return None
    return str(parsed)


def get_guest_id(request: Request) -> str | None:
    """Return the validated UUID v4 from the guest cookie, if present."""
    return _normalize_guest_id(request.cookies.get(settings.GUEST_COOKIE_NAME))


def set_guest_cookie(response: Response, guest_id: str) -> str:
    """Set the fixed HttpOnly anonymous cookie; only UUID v4 values are allowed."""
    normalized = _normalize_guest_id(guest_id)
    if normalized is None:
        raise ValueError("guest_id 必须是 UUID v4")
    response.set_cookie(
        key=settings.GUEST_COOKIE_NAME,
        value=normalized,
        max_age=max(1, int(settings.GUEST_COOKIE_MAX_AGE_DAYS)) * 24 * 60 * 60,
        httponly=True,
        samesite="lax",
        path="/",
        secure=False,
    )
    return normalized


def get_or_create_guest_id(request: Request, response: Response) -> str:
    """Reuse a valid guest UUID or mint and set a new random UUID v4."""
    current = get_guest_id(request)
    if current is not None:
        return current
    return set_guest_cookie(response, str(uuid4()))


def guest_user_id(guest_id: str) -> str:
    normalized = _normalize_guest_id(guest_id)
    if normalized is None:
        raise ValueError("guest_id 必须是 UUID v4")
    return f"guest:{normalized}"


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
            {"username": username},
            {"_id": 0, "username": 1, "role": 1, "account_id": 1},
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("校验登录用户时查询 users 失败: %s", exc)
        return None
    if not doc or doc.get("role") != role:
        return None
    account_id = doc.get("account_id")
    return CurrentUser(
        username=doc["username"],
        role=doc["role"],
        account_id=str(account_id) if account_id else None,
    )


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


def get_request_identity(
    request: Request,
    response: Response,
    user: CurrentUser | None = Depends(get_optional_user),
) -> RequestIdentity:
    """Resolve a logged-in user first; otherwise mint/reuse a guest identity."""
    if user is not None:
        return RequestIdentity(
            authenticated=True,
            user_id=user.username,
            role=user.role,
            account_id=user.account_id,
        )
    guest_id = get_or_create_guest_id(request, response)
    return RequestIdentity(
        authenticated=False,
        user_id=guest_user_id(guest_id),
        guest_id=guest_id,
    )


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
        # Keep this response backward compatible while exposing a stable user object.
        return {
            "user": {"username": doc["username"], "role": role},
            "home": home_url(role),
        }

    @router.post("/logout")
    def logout(response: Response) -> dict:
        clear_auth_cookie(response)
        return {"ok": True}

    @router.get("/me")
    def me(
        request: Request,
        response: Response,
        user: CurrentUser | None = Depends(get_optional_user),
    ) -> dict:
        if user is None:
            get_or_create_guest_id(request, response)
            return {"authenticated": False, "user": None}
        links = build_links(user.role)
        public_user = {"username": user.username, "role": user.role}
        return {
            "authenticated": True,
            "user": public_user,
            # v1.x fields remain for existing admin/user clients.
            "username": user.username,
            "role": user.role,
            "links": links,
        }

    return router


__all__ = [
    "CurrentUser",
    "RequestIdentity",
    "SHARED_STATIC_DIR",
    "LOGIN_HTML",
    "hash_password",
    "verify_password",
    "create_access_token",
    "decode_access_token",
    "set_auth_cookie",
    "clear_auth_cookie",
    "get_guest_id",
    "set_guest_cookie",
    "get_or_create_guest_id",
    "guest_user_id",
    "get_request_identity",
    "get_current_user",
    "get_optional_user",
    "require_user",
    "require_admin",
    "build_links",
    "home_url",
    "build_auth_router",
]
