from __future__ import annotations

from fastapi.testclient import TestClient

from web.common.auth import CurrentUser
from web.query_server.main import create_app


def test_health_and_shared_static_are_public(database, make_client):
    client = make_client()
    assert client.get("/api/health").json() == {
        "status": "ok",
        "service": "query-server",
    }
    base_css = client.get("/static/common/base.css")
    assert base_css.status_code == 200
    app_css = client.get("/static/app.css")
    assert app_css.status_code == 200
    for asset in ("sse.js", "retrieval-state.js", "confirm-popover.js"):
        assert client.get(f"/static/{asset}").status_code == 200


def test_guest_page_and_conversation_access(database):
    client = TestClient(create_app(startup_checks=False))
    root = client.get("/", follow_redirects=False)
    assert root.status_code == 200
    assert client.cookies.get("finrag_guest")
    set_cookie = root.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "path=/" in set_cookie
    login = client.get("/login")
    assert login.status_code == 200
    assert "易方达基金智能客服 · 登录" in login.text
    conversation = client.get("/api/conversations")
    assert conversation.status_code == 200
    assert conversation.json() == {"items": []}
    created = client.post("/api/conversations")
    assert created.status_code == 201
    assert client.get("/api/conversations").json()["items"][0]["id"] == created.json()["id"]
    client.close()


def test_logged_in_login_redirects_and_page_has_no_user_import_link(database, make_client):
    client = make_client(CurrentUser("alice", "user"))
    login = client.get("/login", follow_redirects=False)
    assert login.status_code == 302
    assert login.headers["location"] == "/"
    page = client.get("/")
    assert page.status_code == 200
    assert "<title>易方达基金智能客服</title>" in page.text
    assert "您好，我是易方达基金智能客服" in page.text
    assert "/static/common/base.css" in page.text
    assert "/static/app.js" in page.text
    assert "/static/sse.js" in page.text
    assert "/static/confirm-popover.js" in page.text
    assert "知识库导入" not in page.text


def test_admin_nav_is_built_from_shared_me_links(database, make_client):
    client = make_client(CurrentUser("root", "admin"))
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    payload = me.json()
    assert payload["role"] == "admin"
    assert set(payload["links"]) == {"import", "retrieval"}
    assert "知识库导入" in client.get("/static/app.js").text
    assert create_app(startup_checks=False).title == "易方达基金智能客服"
