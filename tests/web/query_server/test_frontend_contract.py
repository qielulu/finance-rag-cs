from __future__ import annotations

import shutil
import subprocess


def _read(repo_root, relative: str) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


def test_v14_brand_examples_and_scripts(repo_root, database, make_client):
    from web.common.auth import CurrentUser

    page = make_client(CurrentUser("alice", "user")).get("/")
    assert page.status_code == 200
    html = page.text

    assert "<title>易方达基金智能客服</title>" in html
    assert ">易</span>" in html
    assert "易方达基金智能客服" in html
    assert "您好，我是易方达基金智能客服" in html
    assert "易方达基金产品的费率、风险等级、投资范围、申赎规则" in html

    examples = [
        "易方达货币A的基金代码、管理费和托管费分别是多少？",
        "易方达蓝筹精选混合A的申购费和赎回费规则是怎样的？",
        "易方达中国互联网50ETF的风险等级和投资范围是什么？",
        "易方达基金智能客服目前收录了哪些产品，可以咨询哪些问题？",
    ]
    for question in examples:
        assert html.count(question) >= 2  # data-question 与按钮文案

    for forbidden in ("天弘余额宝", "建信理财", "华夏科创50", "招商白酒", "兴全合润"):
        assert forbidden not in html

    for script in (
        "/static/sse.js",
        "/static/retrieval-state.js",
        "/static/citation-card.js",
        "/static/confirm-popover.js",
        "/static/markdown.js",
        "/static/app.js",
    ):
        assert script in html

    static_files = [
        repo_root / path
        for path in (
            "web/query_server/static/index.html",
            "web/query_server/static/app.js",
            "web/query_server/static/app.css",
            "web/query_server/static/sse.js",
            "web/query_server/static/retrieval-state.js",
            "web/query_server/static/citation-card.js",
            "web/query_server/static/confirm-popover.js",
            "web/query_server/static/markdown.js",
            "web/query_server/static/favicon.svg",
        )
    ]
    combined = "\n".join(path.read_text(encoding="utf-8") for path in static_files)
    for legacy in ("FinRAG", "FinRAG CS", ">FR<"):
        assert legacy not in combined

    assert 'id="web-search-toggle"' in html
    assert 'aria-pressed="false"' in html
    assert "联网搜索" in html


def test_no_native_confirm_or_alert_and_safe_rendering(repo_root):
    app_js = _read(repo_root, "web/query_server/static/app.js")
    markdown_js = _read(repo_root, "web/query_server/static/markdown.js")
    assert "window.confirm" not in app_js
    assert "window.alert" not in app_js
    assert "innerHTML" not in app_js
    assert "innerHTML" not in markdown_js
    assert "EventSource" not in app_js
    assert "确定删除该会话？" in _read(
        repo_root, "web/query_server/static/confirm-popover.js"
    )


def test_login_required_rendering_branch_precedes_regular_tools(repo_root):
    app_js = _read(repo_root, "web/query_server/static/app.js")
    query_ui_js = _read(repo_root, "web/query_server/static/query-ui.js")
    assert "shouldShowLoginRequired(" in app_js
    assert "state.authenticated" in app_js
    assert "createLoginRequiredCard(document, message)" in app_js
    assert 'message.login_required === true' in query_ui_js
    card_source = query_ui_js.split("function createLoginRequiredCard", 1)[1]
    card_source = card_source.split("function identityView", 1)[0]
    assert "link.href = LOGIN_HREF" in card_source
    assert "target" not in card_source


def test_frontend_behavior_node_suite(repo_root):
    node = shutil.which("node")
    assert node, "前端行为测试需要 Node.js"
    script = repo_root / "tests/web/query_server/frontend_behavior.test.js"
    completed = subprocess.run(
        [node, "--test", str(script)],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_main_app_uses_v14_brand():
    from web.query_server.main import create_app

    assert create_app(startup_checks=False).title == "易方达基金智能客服"
