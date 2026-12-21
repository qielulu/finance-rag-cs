"""Shared web layer (supervisor-owned): auth helpers, shared login assets."""

from web.common.auth import (
    CurrentUser,
    LOGIN_HTML,
    SHARED_STATIC_DIR,
    build_auth_router,
    build_links,
    clear_auth_cookie,
    create_access_token,
    decode_access_token,
    get_current_user,
    get_optional_user,
    hash_password,
    home_url,
    require_admin,
    require_user,
    set_auth_cookie,
    verify_password,
)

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
