"""Auth, page redirect and admin-gating tests (offline)."""

from __future__ import annotations

import pytest

from config.settings import settings


def test_health_is_public(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "import-server"}


def test_login_page_uses_shared_login_html(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert "/static/common/login.js" in response.text
    assert "易方达基金智能客服" in response.text

    response = client.get("/login?service=import")
    assert response.status_code == 200


def test_admin_login_sets_cookie_and_redirects_to_import(client, login):
    response = login(client, "admin", "admin123")
    data = response.json()
    assert data["user"] == {"username": "admin", "role": "admin"}
    assert data["home"] == settings.IMPORT_BASE_URL.rstrip("/") + "/"

    set_cookie = response.headers.get("set-cookie", "")
    assert settings.AUTH_COOKIE_NAME in set_cookie
    assert "HttpOnly" in set_cookie
    assert "samesite=lax" in set_cookie.lower()
    assert "Path=/" in set_cookie
    assert "Secure" not in set_cookie

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["authenticated"] is True
    assert body["user"] == {"username": "admin", "role": "admin"}
    assert "account_id" not in body and "account_id" not in body["user"]
    assert body["username"] == "admin"
    assert body["role"] == "admin"
    assert body["links"]["import"] == settings.IMPORT_BASE_URL
    assert body["links"]["retrieval"] == settings.RETRIEVAL_BASE_URL


def test_wrong_password_returns_401(client):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "wrong"}
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "用户名或密码错误"}


def test_logout_clears_session(client, login):
    login(client, "admin")
    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"authenticated": False, "user": None}


def test_user_login_home_is_retrieval(client, login):
    response = login(client, "user", "user123")
    data = response.json()
    assert data["user"] == {"username": "user", "role": "user"}
    assert data["home"] == settings.RETRIEVAL_BASE_URL.rstrip("/") + "/"
    me = client.get("/api/auth/me").json()
    assert me["links"] == {}


def test_root_redirects_when_not_logged_in(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/login"


def test_user_root_redirects_to_retrieval(client, login):
    login(client, "user", "user123")
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == (
        settings.RETRIEVAL_BASE_URL.rstrip("/") + "/"
    )


def test_admin_root_returns_import_page(client, login):
    login(client, "admin")
    response = client.get("/")
    assert response.status_code == 200
    assert "易方达基金智能客服" in response.text
    assert "<title>易方达基金智能客服 · 导入工作台</title>" in response.text
    assert "导入工作台" in response.text
    assert "/static/common/base.css" in response.text
    assert "/static/app.js" in response.text


def test_login_redirects_when_already_logged_in(client, login):
    login(client, "admin")
    admin_redirect = client.get("/login", follow_redirects=False)
    assert admin_redirect.status_code == 302
    assert admin_redirect.headers["location"] == "/"

    client.cookies.clear()
    login(client, "user", "user123")
    user_redirect = client.get("/login", follow_redirects=False)
    assert user_redirect.status_code == 302
    assert user_redirect.headers["location"] == (
        settings.RETRIEVAL_BASE_URL.rstrip("/") + "/"
    )


def test_unauthenticated_api_returns_401(client):
    response = client.get("/api/documents")
    assert response.status_code == 401
    assert response.json() == {"detail": "未登录或登录已过期"}


def test_user_api_returns_403(client, login):
    login(client, "user", "user123")
    response = client.get("/api/documents")
    assert response.status_code == 403
    assert response.json() == {"detail": "无权访问"}


@pytest.mark.parametrize(
    "method,path,kwargs",
    [
        ("GET", "/api/documents", {}),
        (
            "POST",
            "/api/documents/upload",
            {"files": {"files": ("a.txt", b"hello", "text/plain")}},
        ),
        ("POST", "/api/documents/paste", {"json": {"content": "hello"}}),
        ("GET", "/api/documents/some-doc", {}),
        ("GET", "/api/documents/some-doc/chunks", {}),
        ("POST", "/api/documents/some-doc/reimport", {}),
        ("DELETE", "/api/documents/some-doc", {}),
        ("GET", "/api/tasks/some-task", {}),
    ],
)
def test_all_business_routes_enforce_admin(client, login, method, path, kwargs):
    response = client.request(method, path, **kwargs)
    assert response.status_code == 401
    assert response.json() == {"detail": "未登录或登录已过期"}

    login(client, "user", "user123")
    response = client.request(method, path, **kwargs)
    assert response.status_code == 403
    assert response.json() == {"detail": "无权访问"}


def test_shared_and_own_static_assets_are_served(client):
    assert client.get("/static/common/base.css").status_code == 200
    assert client.get("/static/common/login.js").status_code == 200
    assert client.get("/static/app.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_frontend_has_no_dynamic_html_injection(client, repo_root):
    js = (repo_root / "web" / "import_server" / "static" / "app.js").read_text(
        encoding="utf-8"
    )
    forbidden = [
        "inner" + "HTML",
        "outer" + "HTML",
        "insertAdjacent" + "HTML",
        "document.write",
    ]
    for token in forbidden:
        assert token not in js
    assert "window.confirm" not in js
    assert "window.alert" not in js

    html = (repo_root / "web" / "import_server" / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    for required in [
        "点击选择文件，或将文件拖拽到此处，也可 Ctrl+V 粘贴剪贴板中的文件",
        "粘贴文本-日期时间.md",
        "MinerU 解析",
        "暂无文档，请先上传或粘贴文本",
        "前往检索",
        "易方达基金智能客服",
        "confirm-popover",
        "list-loading",
        "list-error",
        "/static/common/base.css",
        "/static/app.css",
    ]:
        assert required in html
    assert "FinRAG" not in html
    assert ">FR<" not in html


def test_lifespan_creates_indexes_and_bucket(client, fake_store):
    assert fake_store.ensured
    collections = client.app  # touch app to make sure lifespan ran
    assert collections is not None
