from __future__ import annotations

import os
import shutil
import subprocess


STATIC_DIR = "web/query_server/static"


def _read(repo_root, relative: str) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


def test_v2_static_contract_and_safe_boundaries(repo_root):
    html = _read(repo_root, f"{STATIC_DIR}/index.html")
    app_js = _read(repo_root, f"{STATIC_DIR}/app.js")
    ui_js = _read(repo_root, f"{STATIC_DIR}/query-ui.js")
    state_js = _read(repo_root, f"{STATIC_DIR}/retrieval-state.js")

    assert 'id="login-link"' in html
    assert 'href="/login?service=query"' in html
    assert 'id="holdings-picker"' in html
    assert html.index("/static/retrieval-state.js") < html.index(
        "/static/query-ui.js"
    ) < html.index("/static/app.js")

    for source in (app_js, ui_js, state_js):
        for forbidden in (
            "innerHTML",
            "EventSource",
            "localStorage",
            "sessionStorage",
            "finrag_guest",
            "authenticated_guest",
            "account_id",
        ):
            assert forbidden not in source
    assert "document.cookie" not in app_js + ui_js

    assert 'api("/api/auth/me")' in app_js
    assert 'api("/api/holdings")' in app_js
    assert "shouldLoadHoldings" in app_js
    assert "getSelectedProducts()" in app_js
    assert "createHandoffAction" in app_js
    assert '"/api/handoff"' in ui_js
    assert "message.handoff_suggested = false" in ui_js
    assert "createHandoffSummary" in app_js
    assert "createFundLinks" in app_js
    assert "replacePendingMessage" in app_js
    assert app_js.index("createFundLinks(document, message)") < app_js.index(
        'var tools = document.createElement("footer")'
    )

    assert "handoff: \"正在转接人工客服（模拟）…\"" in state_js
    assert "handoff: \"模拟人工服务\"" in state_js
    assert "selected_products = Array.isArray(selectedProducts)" in state_js


def test_v2_frontend_behavior_fixture(repo_root):
    node = shutil.which("node")
    if not node:
        return

    fixture = r"""
"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
const root = path.resolve(process.env.STATIC_DIR);
const Retrieval = require(path.join(root, "retrieval-state.js"));
const UI = require(path.join(root, "query-ui.js"));

class FakeClassList {
  constructor(element) {
    this.element = element;
  }
  tokens() {
    return this.element.className.split(/\s+/).filter(Boolean);
  }
  contains(token) {
    return this.tokens().includes(token);
  }
  add(token) {
    const next = new Set(this.tokens());
    next.add(token);
    this.element.className = Array.from(next).join(" ");
  }
  remove(token) {
    this.element.className = this.tokens().filter((item) => item !== token).join(" ");
  }
  toggle(token, force) {
    const enabled = force === undefined ? !this.contains(token) : Boolean(force);
    if (enabled) this.add(token);
    else this.remove(token);
    return enabled;
  }
}

class FakeElement {
  constructor(tagName, documentRef) {
    this.tagName = String(tagName).toUpperCase();
    this.ownerDocument = documentRef;
    this.parentNode = null;
    this.children = [];
    this.listeners = {};
    this.attributes = {};
    this.dataset = {};
    this.className = "";
    this.classList = new FakeClassList(this);
    this.textContent = "";
    this.hidden = false;
    this.disabled = false;
    this.href = "";
    this.target = "";
    this.rel = "";
    this.type = "";
  }
  appendChild(child) {
    child.parentNode = this;
    child.ownerDocument = this.ownerDocument;
    this.children.push(child);
    return child;
  }
  replaceChildren() {
    this.children.forEach((child) => {
      child.parentNode = null;
    });
    this.children = [];
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  removeAttribute(name) {
    delete this.attributes[name];
  }
  getAttribute(name) {
    return this.attributes[name];
  }
  addEventListener(type, listener) {
    if (!this.listeners[type]) this.listeners[type] = new Set();
    this.listeners[type].add(listener);
  }
  click() {
    Array.from(this.listeners.click || []).forEach((listener) => {
      listener({ target: this, preventDefault() {} });
    });
  }
}

class FakeDocument {
  createElement(tagName) {
    return new FakeElement(tagName, this);
  }
}

function walk(node, result) {
  result = result || [];
  result.push(node);
  node.children.forEach((child) => walk(child, result));
  return result;
}

function byClass(rootNode, className) {
  return walk(rootNode).filter((node) => node.classList.contains(className));
}

function visibleText(rootNode) {
  return walk(rootNode)
    .map((node) => node.textContent || "")
    .join(" ");
}

function tick() {
  return new Promise((resolve) => setImmediate(resolve));
}

async function main() {
  const documentRef = new FakeDocument();

  // Guest initialization is a normal rendered state, not a login redirect.
  const guestPayload = { authenticated: false, user: null };
  const guest = UI.normalizeIdentity(guestPayload);
  assert.deepEqual(guest, guestPayload);
  assert.deepEqual(UI.identityView(guest), {
    mode: "guest",
    summary: "",
    showLogin: true,
    loginHref: "/login?service=query",
    showLogout: false,
    adminLink: null,
  });
  const navigation = {
    adminNav: documentRef.createElement("span"),
    userSummary: documentRef.createElement("span"),
    loginLink: documentRef.createElement("a"),
    logoutButton: documentRef.createElement("button"),
  };
  UI.renderIdentityNavigation(navigation, {
    authenticated: false,
    user: null,
    account_id: "never-render-this",
  });
  assert.equal(navigation.loginLink.hidden, false);
  assert.equal(navigation.loginLink.href, "/login?service=query");
  assert.equal(navigation.loginLink.textContent, "登录");
  assert.equal(navigation.logoutButton.hidden, true);
  assert.equal(navigation.adminNav.children.length, 0);
  assert.equal(navigation.userSummary.textContent, "");
  assert.equal(UI.shouldLoadHoldings(guest), false);
  assert.ok(!visibleText(navigation.adminNav).includes("never-render-this"));

  const user = UI.normalizeIdentity({
    authenticated: true,
    user: { username: "user", role: "user", account_id: "private" },
    links: { import: "https://evil.invalid/" },
  });
  assert.equal(UI.shouldLoadHoldings(user), true);
  assert.equal(UI.identityView(user).summary, "user · 普通用户");
  assert.equal(UI.identityView(user).adminLink, null);
  assert.ok(!JSON.stringify(user).includes("private"));
  const admin = UI.normalizeIdentity({
    authenticated: true,
    user: { username: "admin", role: "admin" },
    links: { import: "/admin-import" },
  });
  assert.equal(UI.shouldLoadHoldings(admin), false);
  assert.equal(UI.identityView(admin).adminLink, "/admin-import/");

  // Holdings chips preserve visual order and both chat request shapes are explicit.
  const holdings = UI.normalizeHoldings([
    { fund_code: "005827", short_name: "蓝筹精选", username: "user" },
    { fund_code: "bad", short_name: "忽略" },
    { fund_code: "110006", short_name: "货币A", account_id: "private" },
    { fund_code: "513050", short_name: "互联网50" },
    { fund_code: "005827", short_name: "重复" },
  ]);
  assert.deepEqual(holdings, [
    { fund_code: "005827", short_name: "蓝筹精选" },
    { fund_code: "110006", short_name: "货币A" },
    { fund_code: "513050", short_name: "互联网50" },
  ]);
  const picker = documentRef.createElement("div");
  let selected = [];
  function renderPicker() {
    UI.renderHoldingsPicker(picker, holdings, selected, {
      documentRef,
      onToggle(code) {
        selected = UI.toggleSelectedProduct(selected, code);
        renderPicker();
      },
    });
  }
  renderPicker();
  let chips = byClass(picker, "holdings-chip");
  assert.equal(picker.hidden, false);
  assert.deepEqual(chips.map((chip) => chip.textContent), [
    "蓝筹精选",
    "货币A",
    "互联网50",
  ]);
  assert.deepEqual(chips.map((chip) => chip.dataset.code), [
    "005827",
    "110006",
    "513050",
  ]);
  assert.ok(chips.every((chip) => chip.getAttribute("aria-pressed") === "false"));
  chips[2].click();
  chips = byClass(picker, "holdings-chip");
  chips[0].click();
  chips = byClass(picker, "holdings-chip");
  assert.equal(chips[0].getAttribute("aria-pressed"), "true");
  assert.equal(chips[2].getAttribute("aria-pressed"), "true");
  const selectedProducts = UI.selectedProducts(holdings, selected);
  assert.deepEqual(selectedProducts, ["005827", "513050"]);

  const payload = Retrieval.chatRequestPayload(
    "conv-1",
    "比较持仓",
    {},
    false,
    selectedProducts
  );
  assert.deepEqual(payload.selected_products, ["005827", "513050"]);
  const syncRequest = Retrieval.chatRequest(
    "/api/chat",
    "conv-1",
    "同步问题",
    {},
    false,
    selectedProducts
  );
  const streamRequest = Retrieval.chatRequest(
    "/api/chat/stream",
    "conv-1",
    "流式问题",
    {},
    false,
    selectedProducts
  );
  assert.deepEqual(JSON.parse(syncRequest.options.body).selected_products, [
    "005827",
    "513050",
  ]);
  assert.deepEqual(JSON.parse(streamRequest.options.body).selected_products, [
    "005827",
    "513050",
  ]);

  const emptyPicker = documentRef.createElement("div");
  UI.renderHoldingsPicker(emptyPicker, [], [], { documentRef });
  assert.equal(emptyPicker.hidden, true);
  assert.equal(emptyPicker.children.length, 0);

  // Suggestion rendering never requests until the user clicks.
  const suggestionMessage = {
    id: "assistant-suggest",
    role: "assistant",
    content: "当前问题可转人工演示。",
    handoff_suggested: true,
    handoff: null,
  };
  let requestCalls = 0;
  let seenRequest = null;
  let finishRequest;
  let suggestionButton = null;
  let appended = null;
  let action = null;
  action = UI.createHandoffAction({
    documentRef,
    message: suggestionMessage,
    getConversationId: () => "conv-1",
    request(config) {
      requestCalls += 1;
      seenRequest = config;
      return new Promise((resolve) => {
        finishRequest = resolve;
      });
    },
    onChange() {
      suggestionButton = action.createButton();
    },
    onSuccess(assistantMessage) {
      appended = assistantMessage;
    },
  });
  suggestionButton = action.createButton();
  assert.equal(requestCalls, 0);
  assert.equal(suggestionButton.textContent, "转人工");
  assert.equal(suggestionButton.disabled, false);
  suggestionButton.click();
  await tick();
  assert.equal(requestCalls, 1);
  assert.deepEqual(JSON.parse(seenRequest.options.body), {
    conversation_id: "conv-1",
  });
  assert.equal(action.isPending(), true);
  assert.equal(suggestionButton.textContent, "转接中…");
  assert.equal(suggestionButton.disabled, true);
  suggestionButton.click();
  await tick();
  assert.equal(requestCalls, 1);
  const returnedAssistant = {
    id: "assistant-handoff",
    role: "assistant",
    content: "您好，您已进入人工客服演示。",
    handoff: {
      ticket_no: "HD-20261222-0001",
      agent_badge_no: "CS-1024",
      agent_name: "人工客服（模拟）",
      simulated: true,
    },
  };
  finishRequest({ assistant_message: returnedAssistant });
  await tick();
  await tick();
  assert.equal(action.isResolved(), true);
  assert.equal(action.createButton(), null);
  assert.equal(suggestionMessage.handoff_suggested, false);
  assert.equal(appended, returnedAssistant);
  assert.equal(
    UI.hasLaterHandoff([suggestionMessage, returnedAssistant], 0),
    true
  );

  let restoredError = null;
  const failedMessage = {
    id: "assistant-failed",
    role: "assistant",
    content: "转人工失败时保留正文。",
    handoff_suggested: true,
    handoff: null,
  };
  action = UI.createHandoffAction({
    documentRef,
    message: failedMessage,
    getConversationId: () => "conv-1",
    request() {
      return Promise.reject(new Error("network down"));
    },
    onError(error) {
      restoredError = error;
    },
  });
  suggestionButton = action.createButton();
  suggestionButton.click();
  await tick();
  await tick();
  assert.equal(restoredError.message, "network down");
  suggestionButton = action.createButton();
  assert.equal(suggestionButton.textContent, "转人工");
  assert.equal(suggestionButton.disabled, false);

  // Mock handoff cards and fund links use only safe DOM text and validated paths.
  const handoffSummary = UI.createHandoffSummary(documentRef, {
    handoff: {
      agent_name: "人工客服（模拟）",
      ticket_no: "HD-20261222-0001",
      agent_badge_no: "CS-1024",
      simulated: true,
      account_id: "private-account",
      user_id: "private-user",
    },
  });
  const handoffText = visibleText(handoffSummary);
  assert.ok(handoffText.includes("人工客服（模拟）"));
  assert.ok(handoffText.includes("HD-20261222-0001"));
  assert.ok(handoffText.includes("CS-1024"));
  assert.ok(handoffText.includes("演示用途"));
  assert.ok(handoffText.includes("模拟"));
  assert.ok(!handoffText.includes("private-account"));
  assert.ok(!handoffText.includes("private-user"));

  const fundLinks = UI.createFundLinks(documentRef, {
    fund_links: [
      {
        url: "/mock/fund/005827",
        label: '<img src=x onerror="window.__xss=1">',
      },
      { url: "javascript:alert(1)", label: "拒绝脚本链接" },
      { url: "//evil.example/mock/fund/005827", label: "拒绝外站" },
      { url: "/mock/fund/12345", label: "拒绝短代码" },
    ],
  });
  const links = byClass(fundLinks, "fund-link");
  assert.equal(links.length, 4);
  assert.equal(links[0].tagName, "A");
  assert.equal(links[0].href, "/mock/fund/005827");
  assert.equal(links[0].target, "_blank");
  assert.equal(links[0].rel, "noopener noreferrer");
  assert.equal(links[0].textContent, '<img src=x onerror="window.__xss=1">');
  assert.ok(links.slice(1).every((link) => link.tagName === "SPAN"));
  assert.equal(byClass(fundLinks, "img").length, 0);
  assert.equal(byClass(fundLinks, "script").length, 0);
  assert.equal(UI.safeFundLinkUrl("/mock/fund/123456"), "/mock/fund/123456");
  assert.equal(UI.safeFundLinkUrl("/mock/fund/123456?x=1"), null);

  // done replaces the complete pending message, including all v2 fields.
  assert.equal(
    Retrieval.stageMessage({ stage: "handoff" }),
    "正在转接人工客服（模拟）…"
  );
  assert.equal(
    Retrieval.stageMessage({ stage: "unknown", message: "不应显示" }),
    null
  );
  const pendingMessage = {
    id: "pending",
    role: "assistant",
    content: "TEMP_PREVIEW",
    citations: [{ index: 99, filename: "旧来源" }],
    streaming: true,
  };
  const finalMessage = {
    id: "final",
    role: "assistant",
    content: "模拟人工终稿",
    citations: [],
    handoff: {
      agent_name: "人工客服（模拟）",
      ticket_no: "HD-20261222-0001",
      agent_badge_no: "CS-1024",
      simulated: true,
    },
    fund_links: [
      {
        url: "/mock/fund/005827",
        label: "查看蓝筹精选模拟基金页",
      },
    ],
    handoff_suggested: false,
  };
  const messages = [pendingMessage];
  assert.equal(UI.replacePendingMessage(messages, pendingMessage, finalMessage), true);
  assert.equal(messages[0], finalMessage);
  assert.equal(messages[0].content, "模拟人工终稿");
  assert.deepEqual(messages[0].citations, []);
  assert.equal(messages[0].handoff.ticket_no, "HD-20261222-0001");
  assert.equal(messages[0].fund_links[0].url, "/mock/fund/005827");
  assert.equal(messages[0].handoff_suggested, false);
  assert.ok(!("streaming" in messages[0]));
  assert.deepEqual(
    Retrieval.answerSourceTag({ answer_source: "handoff", refused: false }),
    { source: "handoff", text: "模拟人工服务" }
  );

  console.log("worker-g static UI fixture: ok");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
"""
    completed = subprocess.run(
        [node, "-"],
        cwd=repo_root,
        env={**os.environ, "STATIC_DIR": str(repo_root / STATIC_DIR)},
        input=fixture,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "worker-g static UI fixture: ok" in completed.stdout
