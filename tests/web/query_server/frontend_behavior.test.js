"use strict";

const assert = require("node:assert/strict");
const path = require("node:path");
const test = require("node:test");

const STATIC_DIR = path.resolve(__dirname, "../../../web/query_server/static");
const SSE = require(path.join(STATIC_DIR, "sse.js"));
const Retrieval = require(path.join(STATIC_DIR, "retrieval-state.js"));
const QueryUI = require(path.join(STATIC_DIR, "query-ui.js"));
const CitationCard = require(path.join(STATIC_DIR, "citation-card.js"));
const Confirm = require(path.join(STATIC_DIR, "confirm-popover.js"));

function flushPromises() {
  return new Promise((resolve) => setImmediate(resolve));
}

function makeEvent(type, overrides) {
  return Object.assign(
    {
      type: type,
      defaultPrevented: false,
      preventDefault: function () {
        this.defaultPrevented = true;
      },
    },
    overrides || {}
  );
}

class FakeClassList {
  constructor(element) {
    this.element = element;
  }

  _tokens() {
    return this.element.className.split(/\s+/).filter(Boolean);
  }

  add() {
    const tokens = new Set(this._tokens());
    Array.from(arguments).forEach((token) => tokens.add(token));
    this.element.className = Array.from(tokens).join(" ");
  }

  remove() {
    const removed = new Set(arguments);
    this.element.className = this._tokens()
      .filter((token) => !removed.has(token))
      .join(" ");
  }

  contains(token) {
    return this._tokens().includes(token);
  }
}

class FakeElement {
  constructor(tagName, documentRef) {
    this.tagName = String(tagName || "div").toUpperCase();
    this.ownerDocument = documentRef;
    this.parentNode = null;
    this.children = [];
    this.listeners = {};
    this.attributes = {};
    this.dataset = {};
    this.style = {};
    this.className = "";
    this.classList = new FakeClassList(this);
    this.textContent = "";
    this.id = "";
    this.disabled = false;
    this.rect = {
      left: 0,
      top: 0,
      right: 220,
      bottom: 90,
      width: 220,
      height: 90,
    };
  }

  appendChild(child) {
    if (child.parentNode) child.parentNode.removeChild(child);
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  removeChild(child) {
    const index = this.children.indexOf(child);
    if (index >= 0) this.children.splice(index, 1);
    child.parentNode = null;
    return child;
  }

  contains(candidate) {
    if (candidate === this) return true;
    return this.children.some((child) => child.contains(candidate));
  }

  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name === "id") this.id = String(value);
  }

  getAttribute(name) {
    return this.attributes[name];
  }

  addEventListener(type, listener) {
    if (!this.listeners[type]) this.listeners[type] = new Set();
    this.listeners[type].add(listener);
  }

  removeEventListener(type, listener) {
    if (this.listeners[type]) this.listeners[type].delete(listener);
  }

  emit(type, overrides) {
    const event = makeEvent(type, Object.assign({ target: this }, overrides || {}));
    Array.from(this.listeners[type] || []).forEach((listener) => listener(event));
    return event;
  }

  click() {
    this.emit("click");
  }

  focus() {
    if (this.ownerDocument) this.ownerDocument.activeElement = this;
  }

  getBoundingClientRect() {
    return this.rect;
  }

  querySelector(selector) {
    const className = selector.startsWith(".") ? selector.slice(1) : null;
    for (const child of this.children) {
      const matches = className
        ? child.classList.contains(className)
        : child.tagName.toLowerCase() === selector.toLowerCase();
      if (matches) return child;
      const found = child.querySelector(selector);
      if (found) return found;
    }
    return null;
  }
}

class FakeDocument {
  constructor() {
    this.listeners = {};
    this.activeElement = null;
    this.defaultView = new FakeWindow();
    this.body = new FakeElement("body", this);
  }

  createElement(tagName) {
    return new FakeElement(tagName, this);
  }

  addEventListener(type, listener) {
    if (!this.listeners[type]) this.listeners[type] = new Set();
    this.listeners[type].add(listener);
  }

  removeEventListener(type, listener) {
    if (this.listeners[type]) this.listeners[type].delete(listener);
  }

  emit(type, overrides) {
    const event = makeEvent(type, overrides || {});
    Array.from(this.listeners[type] || []).forEach((listener) => listener(event));
    return event;
  }
}

class FakeWindow {
  constructor() {
    this.innerWidth = 1024;
    this.innerHeight = 768;
    this.listeners = {};
  }

  addEventListener(type, listener) {
    if (!this.listeners[type]) this.listeners[type] = new Set();
    this.listeners[type].add(listener);
  }

  removeEventListener(type, listener) {
    if (this.listeners[type]) this.listeners[type].delete(listener);
  }
}

function makeConfirmHarness(options) {
  const documentRef = new FakeDocument();
  const windowRef = documentRef.defaultView;
  const trigger = documentRef.createElement("button");
  trigger.rect = { left: 170, top: 70, right: 200, bottom: 100, width: 30, height: 30 };
  documentRef.body.appendChild(trigger);
  const controller = Confirm.createConfirmPopover(
    Object.assign(
      {
        documentRef: documentRef,
        windowRef: windowRef,
      },
      options || {}
    )
  );
  return { documentRef, windowRef, trigger, controller };
}

test("SSE parser handles split CRLF stage frames and ignores comments", () => {
  const frames = [];
  const parser = new SSE.Parser((frame) => frames.push(frame));

  parser.feed(": keep-alive\r");
  parser.feed("\n\r");
  parser.feed("\nevent: stage\r");
  parser.feed(
    '\ndata: {"stage":"retrieving","message":"正在检索知识库…"}\r'
  );
  parser.feed("\n\r");
  assert.equal(frames.length, 0);
  parser.feed("\n");
  assert.deepEqual(frames, [
    {
      event: "stage",
      data: { stage: "retrieving", message: "正在检索知识库…" },
    },
  ]);

  parser.feed(
    'event: unknown\ndata: {"value":1}\n\nevent: stage\ndata: {"stage":"generating","message":"大模型生成中…"}'
  );
  parser.finish();
  assert.equal(frames.length, 3);
  assert.deepEqual(frames[1], {
    event: "unknown",
    data: { value: 1 },
  });
  assert.equal(frames[2].event, "stage");
  assert.equal(frames[2].data.stage, "generating");
});

test("stage state maps known stages and ignores unknown payloads", () => {
  assert.equal(
    Retrieval.stageMessage({
      stage: "retrieving",
      message: "正在检索知识库…",
    }),
    "正在检索知识库…"
  );
  assert.equal(
    Retrieval.stageMessage({
      stage: "reranking",
      message: "正在重排相关资料…",
    }),
    "正在重排相关资料…"
  );
  assert.equal(
    Retrieval.stageMessage({
      stage: "generating",
      message: "大模型生成中…",
    }),
    "大模型生成中…"
  );
  assert.equal(
    Retrieval.stageMessage({
      stage: "web_search",
      message: "正在联网搜索…",
    }),
    "正在联网搜索…"
  );
  assert.equal(
    Retrieval.stageMessage({ stage: "weather", message: "正在查询天气…" }),
    "正在查询天气…"
  );
  assert.equal(
    Retrieval.stageMessage({ stage: "unknown", message: "不应显示" }),
    null
  );
  assert.equal(Retrieval.stageMessage(null), null);
});

test("refusal badges render for admin only", () => {
  const refused = { refused: true, refusal_type: "no_evidence" };
  assert.equal(Retrieval.refusalBadge("user", refused), null);
  assert.deepEqual(Retrieval.refusalBadge("admin", refused), {
    text: "无依据 · 未作答",
    tone: "danger",
  });
  assert.deepEqual(
    Retrieval.refusalBadge("admin", {
      refused: true,
      refusal_type: "investment_advice",
    }),
    { text: "已拒答 · 投资建议", tone: "warning" }
  );
  assert.deepEqual(
    Retrieval.refusalBadge("admin", {
      refused: true,
      refusal_type: "return_guarantee",
    }),
    { text: "已拒答 · 收益承诺", tone: "warning" }
  );
  assert.deepEqual(
    Retrieval.refusalBadge("admin", { refused: true, refusal_type: null }),
    null
  );
  assert.equal(
    Retrieval.refusalBadge("admin", {
      refused: true,
      refusal_type: "out_of_scope",
    }),
    null
  );
  assert.equal(
    Retrieval.refusalBadge("admin", {
      refused: false,
      refusal_type: null,
      answer_source: "weather",
    }),
    null
  );
  assert.equal(Retrieval.refusalBadge("admin", { refused: false }), null);
  for (const role of ["user", "admin"]) {
    for (const message of [
      { refused: false, refusal_type: null, answer_source: "weather" },
      { refused: false, refusal_type: null, answer_source: "general" },
      { refused: false, refusal_type: null, answer_source: "web" },
      { refused: false, refusal_type: null, answer_source: "kb" },
      {
        refused: false,
        refusal_type: null,
        intent: "general_qa",
        answer_source: "general",
      },
    ]) {
      assert.equal(Retrieval.refusalBadge(role, message), null);
    }
  }
});

test("answer source labels distinguish tools, general answers, and refusals", () => {
  assert.deepEqual(
    Retrieval.answerSourceTag({ answer_source: "weather", refused: false }),
    { source: "weather", text: "天气信息" }
  );
  assert.deepEqual(
    Retrieval.answerSourceTag({ answer_source: "web", refused: false }),
    { source: "web", text: "网页搜索" }
  );
  assert.deepEqual(
    Retrieval.answerSourceTag({ answer_source: "general", refused: false }),
    { source: "general", text: "通用回答" }
  );
  assert.deepEqual(Retrieval.answerSourceTag({ refused: false }), {
    source: "kb",
    text: "知识库回答",
  });
  assert.deepEqual(
    Retrieval.answerSourceTag({
      refused: true,
      refusal_type: "no_evidence",
    }),
    { source: "refusal", text: "模型拒答" }
  );
  assert.equal(
    Retrieval.answerSourceTag({ refused: true, refusal_type: null }),
    null
  );
  assert.equal(
    Retrieval.answerSourceTag({
      answer_source: "login_required",
      login_required: true,
      refused: false,
    }),
    null
  );
});

test("guest login-required card is neutral, same-tab, and field-driven", () => {
  const documentRef = new FakeDocument();
  const guestMessage = {
    login_required: true,
    content:
      "登录后可使用天气查询、通用问答与闲聊等更多功能。请点击“去登录”继续。",
    refused: false,
    citations: [{ index: 1 }],
    handoff_suggested: true,
    fund_links: [{ url: "/mock/fund/110011", label: "不应展示" }],
  };

  assert.equal(QueryUI.shouldShowLoginRequired(false, guestMessage), true);
  assert.equal(QueryUI.shouldShowLoginRequired(true, guestMessage), false);
  assert.equal(
    QueryUI.shouldShowLoginRequired(false, {
      ...guestMessage,
      login_required: false,
    }),
    false
  );
  assert.equal(
    QueryUI.shouldShowLoginRequired(false, { content: guestMessage.content }),
    false
  );
  assert.equal(
    Retrieval.refusalBadge("admin", guestMessage),
    null
  );

  const card = QueryUI.createLoginRequiredCard(documentRef, guestMessage);
  assert.equal(card.className, "login-required-card");
  assert.equal(
    card.querySelector(".login-required-content").textContent,
    guestMessage.content
  );
  const link = card.querySelector(".login-required-link");
  assert.ok(link);
  assert.equal(link.tagName, "A");
  assert.equal(link.href, "/login?service=query");
  assert.equal(link.target, undefined);
  assert.equal(link.getAttribute("target"), undefined);
  assert.equal(link.textContent, "去登录");
  assert.equal(card.querySelector("button"), null);
  assert.equal(card.querySelector(".refused"), null);
  assert.equal(card.querySelector(".sources"), null);
  assert.equal(card.querySelector(".handoff-suggestion"), null);
  assert.equal(card.querySelector(".fund-links"), null);
  assert.equal(card.querySelector(".feedback-controls"), null);
});

test("chat request payload always carries an explicit web_search boolean", () => {
  assert.deepEqual(
    Retrieval.chatRequestPayload("conv-1", "问题", [], false),
    {
      conversation_id: "conv-1",
      question: "问题",
      filters: {},
      web_search: false,
    }
  );
  assert.deepEqual(
    Retrieval.chatRequestPayload("conv-1", "问题", { risk_level: "R2" }, true),
    {
      conversation_id: "conv-1",
      question: "问题",
      filters: { risk_level: "R2" },
      web_search: true,
    }
  );
  assert.equal(
    Retrieval.chatRequestPayload("conv-1", "问题", null).web_search,
    false
  );
  const syncRequest = Retrieval.chatRequest(
    "/api/chat",
    "conv-1",
    "同步问题",
    {},
    false
  );
  const streamRequest = Retrieval.chatRequest(
    "/api/chat/stream",
    "conv-1",
    "流式问题",
    { product_type: "固收类" },
    true
  );
  assert.deepEqual(JSON.parse(syncRequest.options.body), {
    conversation_id: "conv-1",
    question: "同步问题",
    filters: {},
    web_search: false,
  });
  assert.deepEqual(JSON.parse(streamRequest.options.body), {
    conversation_id: "conv-1",
    question: "流式问题",
    filters: { product_type: "固收类" },
    web_search: true,
  });
});

test("web and weather citation cards render untrusted fields safely", () => {
  const documentRef = new FakeDocument();
  const safeWeb = CitationCard.createSourceCard(
    {
      index: 1,
      source: "web",
      title: "易方达官网",
      url: "https://www.efunds.com.cn/report?id=1",
      hostname: "spoofed.example",
      snippet: "网页摘要",
    },
    documentRef
  );
  assert.equal(safeWeb.dataset.idx, "1");
  assert.equal(safeWeb.dataset.source, "web");
  const link = safeWeb.querySelector(".source-file");
  assert.equal(link.tagName, "A");
  assert.equal(link.href, "https://www.efunds.com.cn/report?id=1");
  assert.equal(link.target, "_blank");
  assert.equal(link.rel, "noopener noreferrer");
  assert.equal(safeWeb.querySelector(".source-hostname").textContent, "www.efunds.com.cn");

  const unsafeWeb = CitationCard.createSourceCard(
    {
      index: 2,
      source: "web",
      title: '<img src=x onerror="window.__xss=1">',
      url: "javascript:window.__xss=1",
      hostname: "<script>alert(1)</script>",
      snippet: '<svg onload="window.__xss=1">',
    },
    documentRef
  );
  assert.equal(unsafeWeb.querySelector("a"), null);
  assert.equal(unsafeWeb.querySelector("img"), null);
  assert.equal(unsafeWeb.querySelector("script"), null);
  assert.equal(
    unsafeWeb.querySelector(".source-file").textContent,
    '<img src=x onerror="window.__xss=1">'
  );
  assert.equal(
    unsafeWeb.querySelector(".source-snippet").textContent,
    '<svg onload="window.__xss=1">'
  );
  assert.equal(Retrieval.safeHttpUrl("data:text/html,alert(1)"), null);
  assert.equal(Retrieval.safeHttpUrl("javascript:alert(1)"), null);

  const weather = CitationCard.createSourceCard(
    {
      index: 3,
      source: "weather",
      provider: "open-meteo",
      title: "深圳市天气预报",
      url: "https://open-meteo.com/",
      snippet: "晴，18～25℃",
    },
    documentRef
  );
  const provider = weather.querySelector(".source-provider");
  assert.equal(provider.textContent, "Open-Meteo");
  assert.equal(provider.tagName, "A");
  assert.equal(provider.rel, "noopener noreferrer");

  const fallbackWeather = CitationCard.createSourceCard(
    {
      index: 4,
      source: "weather",
      provider: "wttr.in",
      title: "备用天气",
      url: "not-a-url",
      snippet: "多云",
    },
    documentRef
  );
  assert.equal(fallbackWeather.querySelector(".source-provider").textContent, "wttr.in");
  assert.equal(fallbackWeather.querySelector("a"), null);

  const kb = CitationCard.createSourceCard(
    {
      index: 5,
      filename: "产品概要.pdf",
      product_name: "易方达货币A",
      risk_level: "R1",
      section_path: "费率",
      snippet: "管理费",
    },
    documentRef
  );
  assert.equal(kb.dataset.source, "kb");
  assert.equal(kb.querySelector(".source-file").textContent, "产品概要.pdf");
});

test("confirmation popover cancels by button, outside click, and Escape", () => {
  let confirmCount = 0;
  const harness = makeConfirmHarness({
    onConfirm: function () {
      confirmCount += 1;
    },
  });

  harness.controller.open(harness.trigger, { id: "one" });
  let popover = harness.documentRef.body.querySelector(".conversation-confirm");
  assert.ok(popover);
  assert.equal(harness.documentRef.activeElement, popover.querySelector(".conversation-confirm-cancel"));
  popover.querySelector(".conversation-confirm-cancel").click();
  assert.equal(harness.controller.isOpen(), false);
  assert.equal(confirmCount, 0);

  harness.controller.open(harness.trigger, { id: "two" });
  const outside = harness.documentRef.createElement("button");
  harness.documentRef.body.appendChild(outside);
  harness.documentRef.emit("pointerdown", { target: outside });
  assert.equal(harness.controller.isOpen(), false);

  harness.controller.open(harness.trigger, { id: "three" });
  const escape = harness.documentRef.emit("keydown", { key: "Escape" });
  assert.equal(escape.defaultPrevented, true);
  assert.equal(harness.controller.isOpen(), false);
  assert.equal(confirmCount, 0);
});

test("confirmation popover disables during submit and closes on success", async () => {
  let resolveConfirmation;
  const context = { id: "delete-me" };
  let receivedContext = null;
  const harness = makeConfirmHarness({
    onConfirm: function (value) {
      receivedContext = value;
      return new Promise((resolve) => {
        resolveConfirmation = resolve;
      });
    },
  });

  harness.controller.open(harness.trigger, context);
  const popover = harness.documentRef.body.querySelector(".conversation-confirm");
  const deleteButton = popover.querySelector(".conversation-confirm-delete");
  deleteButton.click();
  await flushPromises();
  assert.equal(receivedContext, context);
  assert.equal(deleteButton.disabled, true);
  assert.equal(deleteButton.textContent, "删除中…");
  assert.equal(popover.querySelector(".conversation-confirm-cancel").disabled, true);

  resolveConfirmation({ ok: true });
  await flushPromises();
  assert.equal(harness.controller.isOpen(), false);
});

test("confirmation popover re-enables and reports an error on failure", async () => {
  const failure = new Error("delete failed");
  let sawFailure = null;
  const harness = makeConfirmHarness({
    onConfirm: function () {
      return Promise.reject(failure);
    },
    onError: function (error) {
      sawFailure = error;
    },
  });

  harness.controller.open(harness.trigger, { id: "keep-open" });
  const popover = harness.documentRef.body.querySelector(".conversation-confirm");
  const deleteButton = popover.querySelector(".conversation-confirm-delete");
  deleteButton.click();
  await flushPromises();
  assert.equal(sawFailure, failure);
  assert.equal(harness.controller.isOpen(), true);
  assert.equal(deleteButton.disabled, false);
  assert.equal(deleteButton.textContent, "删除");
  assert.equal(popover.querySelector(".conversation-confirm-cancel").disabled, false);
});
