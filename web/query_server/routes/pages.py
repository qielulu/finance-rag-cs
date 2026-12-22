"""HTML page routes."""

from __future__ import annotations

import html
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from config.fund_catalog import get_fund
from web.common.auth import (
    LOGIN_HTML,
    CurrentUser,
    RequestIdentity,
    get_optional_user,
    get_request_identity,
    set_guest_cookie,
)

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"

router = APIRouter(tags=["pages"])

_MOCK_FUND_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
}


@router.get("/login", include_in_schema=False)
def login_page(user: CurrentUser | None = Depends(get_optional_user)):
    if user is not None:
        return RedirectResponse(url="/", status_code=302)
    return FileResponse(LOGIN_HTML)


@router.get("/", include_in_schema=False)
def retrieval_page(
    identity: RequestIdentity = Depends(get_request_identity),
):
    response = FileResponse(STATIC_DIR / "index.html")
    if identity.guest_id:
        set_guest_cookie(response, identity.guest_id)
    return response


@router.get("/mock/fund/{fund_code}", include_in_schema=False)
def mock_fund_page(fund_code: str):
    product = get_fund(fund_code)
    if product is None:
        body = (
            "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
            "<title>模拟基金页不存在</title></head><body>"
            "<h1>未找到该模拟基金页</h1>"
            "<p>本页面仅展示目录中已有的演示基金。</p></body></html>"
        )
        return HTMLResponse(body, status_code=404, headers=_MOCK_FUND_HEADERS)

    values = {
        "name": html.escape(product.product_name),
        "short": html.escape(product.short_name),
        "share": html.escape(product.share_class),
        "code": html.escape(product.fund_code),
    }
    body = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{values["short"]} · 模拟基金页</title>
  <style>
    body {{ margin: 0; font: 16px/1.7 system-ui, sans-serif; color: #1f2937;
            background: #f5f7fb; }}
    main {{ max-width: 720px; margin: 48px auto; padding: 32px;
            background: #fff; border: 1px solid #dbe3ef; border-radius: 16px; }}
    .notice {{ padding: 14px 16px; color: #8a4b08; background: #fff7e8;
               border: 1px solid #f1d29c; border-radius: 10px; font-weight: 600; }}
    dt {{ color: #64748b; }} dd {{ margin: 0 0 12px; font-weight: 600; }}
  </style>
</head>
<body>
  <main>
    <h1>{values["name"]}</h1>
    <p class="notice">本页面仅用于产品演示，不代表真实交易、净值或申购入口。</p>
    <dl>
      <dt>基金全称</dt><dd>{values["name"]}</dd>
      <dt>基金简称 / 份额</dt><dd>{values["short"]} · {values["share"]}</dd>
      <dt>基金代码</dt><dd>{values["code"]}</dd>
    </dl>
    <p>本页为站内静态演示信息，不提供净值、交易、申购或跳转服务。</p>
  </main>
</body>
</html>"""
    return HTMLResponse(body, headers=_MOCK_FUND_HEADERS)


__all__ = ["router"]
