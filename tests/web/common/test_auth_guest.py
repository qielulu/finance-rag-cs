from __future__ import annotations

from uuid import UUID

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from config.settings import settings
from web.common.auth import (
    CurrentUser,
    RequestIdentity,
    build_auth_router,
    get_optional_user,
    get_request_identity,
)


def _app(user: CurrentUser | None = None):
    app = FastAPI()
    app.include_router(build_auth_router())
    app.dependency_overrides[get_optional_user] = lambda: user

    @app.get("/who")
    def who(identity: RequestIdentity = Depends(get_request_identity)) -> dict:
        return {
            "authenticated": identity.authenticated,
            "user_id": identity.user_id,
            "role": identity.role,
            "has_account": bool(identity.account_id),
        }

    return app


def test_guest_me_returns_200_and_sets_reusable_httponly_cookie():
    client = TestClient(_app())
    first = client.get("/api/auth/me")

    assert first.status_code == 200
    assert first.json() == {"authenticated": False, "user": None}
    cookie = first.headers["set-cookie"]
    assert settings.GUEST_COOKIE_NAME in cookie
    assert "HttpOnly" in cookie
    assert "Path=/" in cookie
    guest_uuid = client.cookies.get(settings.GUEST_COOKIE_NAME)
    assert UUID(guest_uuid).version == 4

    who = client.get("/who")
    assert who.json() == {
        "authenticated": False,
        "user_id": f"guest:{guest_uuid}",
        "role": None,
        "has_account": False,
    }
    assert client.get("/api/auth/me").json() == {
        "authenticated": False,
        "user": None,
    }
    assert client.cookies.get(settings.GUEST_COOKIE_NAME) == guest_uuid
    client.close()


def test_invalid_guest_cookie_is_replaced():
    client = TestClient(_app())
    client.cookies.set(
        settings.GUEST_COOKIE_NAME, "not-a-uuid", domain="testserver.local"
    )

    response = client.get("/api/auth/me")

    assert response.status_code == 200
    replacement = client.cookies.get(settings.GUEST_COOKIE_NAME)
    assert UUID(replacement).version == 4
    assert replacement != "not-a-uuid"
    client.close()


def test_logged_in_me_keeps_old_fields_without_exposing_account_id():
    user = CurrentUser(
        username="user", role="user", account_id="ACCT-INTERNAL-SECRET"
    )
    client = TestClient(_app(user))

    response = client.get("/api/auth/me")

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "authenticated": True,
        "user": {"username": "user", "role": "user"},
        "username": "user",
        "role": "user",
        "links": {},
    }
    assert "ACCT-INTERNAL-SECRET" not in response.text
    who = client.get("/who").json()
    assert who["user_id"] == "user"
    assert who["authenticated"] is True
    client.close()
