(function () {
  "use strict";

  var byId = function (id) {
    return document.getElementById(id);
  };

  var els = {
    adminNav: byId("admin-nav"),
    loginLink: byId("login-link"),
    userSummary: byId("user-summary"),
    logoutButton: byId("logout-button"),
    sidebarToggle: byId("sidebar-toggle"),
    sidebar: byId("sidebar"),
    sidebarBackdrop: byId("sidebar-backdrop"),
    newConversation: byId("new-conversation"),
    conversationList: byId("conversation-list"),
    conversationEmpty: byId("conversation-empty"),
    filterProductType: byId("filter-product-type"),
    filterRiskLevel: byId("filter-risk-level"),
    clearFilters: byId("clear-filters"),
    filterSummary: byId("filter-summary"),
    holdingsPicker: byId("holdings-picker"),
    messages: byId("messages"),
    emptyState: byId("empty-state"),
    composer: byId("composer"),
    questionInput: byId("question-input"),
    sendButton: byId("send-button"),
    webSearchToggle: byId("web-search-toggle"),
    toast: byId("toast"),
  };

  var state = {
    authenticated: false,
    user: null,
    holdings: [],
    selectedCodes: [],
    handoffActions: new WeakMap(),
    conversations: [],
    activeConversationId: null,
    messages: [],
    streaming: false,
    streamToken: 0,
    loadToken: 0,
    streamController: null,
    feedbackPending: {},
    webSearch: false,
    filters: {
      product_type: null,
      risk_level: null,
    },
  };

  var toastTimer = null;
  var conversationConfirm = null;

  function ApiError(message, status, detail) {
    this.name = "ApiError";
    this.message = message;
    this.status = status;
    this.detail = detail;
  }
  ApiError.prototype = Object.create(Error.prototype);
  ApiError.prototype.constructor = ApiError;

  function showToast(message, duration) {
    if (!message) return;
    window.clearTimeout(toastTimer);
    els.toast.textContent = message;
    els.toast.hidden = false;
    window.requestAnimationFrame(function () {
      els.toast.classList.add("visible");
    });
    toastTimer = window.setTimeout(function () {
      els.toast.classList.remove("visible");
      window.setTimeout(function () {
        els.toast.hidden = true;
      }, 180);
    }, duration || 3200);
  }

  function redirectToLogin() {
    window.location.href = "/login?service=query";
  }

  async function readJson(response) {
    try {
      return await response.json();
    } catch (_error) {
      return {};
    }
  }

  async function api(path, options) {
    var requestOptions = options || {};
    var config = {
      method: requestOptions.method || "GET",
      credentials: "same-origin",
      headers: Object.assign({}, requestOptions.headers || {}),
    };
    if (Object.prototype.hasOwnProperty.call(requestOptions, "body")) {
      if (
        typeof requestOptions.body === "string" ||
        requestOptions.body instanceof FormData
      ) {
        config.body = requestOptions.body;
      } else {
        config.headers["Content-Type"] = "application/json";
        config.body = JSON.stringify(requestOptions.body);
      }
    }
    var response = await fetch(path, config);
    var data = await readJson(response);
    if (!response.ok) {
      var detail =
        typeof data.detail === "string" ? data.detail : "请求失败，请稍后重试";
      throw new ApiError(detail, response.status, detail);
    }
    return data;
  }

  function applyIdentity(payload) {
    var identity = window.FinRagQueryUI.renderIdentityNavigation(
      {
        adminNav: els.adminNav,
        userSummary: els.userSummary,
        loginLink: els.loginLink,
        logoutButton: els.logoutButton,
        adminImportLabel: "知识库导入 ↗",
      },
      payload
    );
    state.authenticated = identity.authenticated;
    state.user = identity.user;
    return identity;
  }

  function renderHoldings() {
    window.FinRagQueryUI.renderHoldingsPicker(
      els.holdingsPicker,
      state.holdings,
      state.selectedCodes,
      {
        documentRef: document,
        disabled: state.streaming,
        onToggle: function (fundCode) {
          if (state.streaming) return;
          state.selectedCodes = window.FinRagQueryUI.toggleSelectedProduct(
            state.selectedCodes,
            fundCode
          );
          renderHoldings();
        },
      }
    );
  }

  function clearSelectedProducts() {
    state.selectedCodes = [];
    renderHoldings();
  }

  function getSelectedProducts() {
    return window.FinRagQueryUI.selectedProducts(
      state.holdings,
      state.selectedCodes
    );
  }

  async function loadHoldings(identity) {
    if (!window.FinRagQueryUI.shouldLoadHoldings(identity)) {
      state.holdings = [];
      clearSelectedProducts();
      return;
    }
    try {
      var data = await api("/api/holdings");
      state.holdings =
        data && data.authenticated === true
          ? window.FinRagQueryUI.normalizeHoldings(data.items)
          : [];
    } catch (error) {
      state.holdings = [];
      showToast(error.detail || "加载持仓失败");
    }
    clearSelectedProducts();
  }

  function shortTime(iso) {
    var date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    var now = new Date();
    var sameDay =
      date.getFullYear() === now.getFullYear() &&
      date.getMonth() === now.getMonth() &&
      date.getDate() === now.getDate();
    var pad = function (value) {
      return String(value).padStart(2, "0");
    };
    if (sameDay) {
      return pad(date.getHours()) + ":" + pad(date.getMinutes());
    }
    return pad(date.getMonth() + 1) + "-" + pad(date.getDate());
  }

  function renderConversationList() {
    if (conversationConfirm) conversationConfirm.close(false);
    els.conversationList.replaceChildren();
    els.conversationEmpty.hidden = state.conversations.length > 0;

    state.conversations.forEach(function (conversation) {
      var row = document.createElement("div");
      row.className = "conversation-item";
      if (conversation.id === state.activeConversationId) {
        row.classList.add("active");
      }

      var select = document.createElement("button");
      select.type = "button";
      select.className = "conversation-select";
      select.setAttribute(
        "aria-current",
        conversation.id === state.activeConversationId ? "true" : "false"
      );

      var title = document.createElement("span");
      title.className = "conversation-title";
      title.textContent = conversation.title || "新对话";
      title.title = conversation.title || "新对话";

      var time = document.createElement("span");
      time.className = "conversation-time";
      time.textContent = shortTime(conversation.updated_at);

      select.appendChild(title);
      select.appendChild(time);
      select.addEventListener("click", function () {
        if (conversation.id !== state.activeConversationId) {
          selectConversation(conversation.id);
        } else {
          closeSidebar();
        }
      });

      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "conversation-delete";
      remove.textContent = "×";
      remove.setAttribute("aria-label", "删除会话：" + (conversation.title || "新对话"));
      remove.addEventListener("click", function (event) {
        event.stopPropagation();
        conversationConfirm.open(remove, conversation);
      });

      row.appendChild(select);
      row.appendChild(remove);
      els.conversationList.appendChild(row);
    });
  }

  async function refreshConversations(silent) {
    try {
      var data = await api("/api/conversations");
      state.conversations = data.items || [];
      renderConversationList();
    } catch (error) {
      if (error.status === 401) {
        redirectToLogin();
        return;
      }
      if (!silent) showToast(error.detail || "加载会话失败");
    }
  }

  function openSidebar() {
    els.sidebar.classList.add("open");
    els.sidebarBackdrop.hidden = false;
    els.sidebarToggle.setAttribute("aria-expanded", "true");
  }

  function closeSidebar() {
    els.sidebar.classList.remove("open");
    els.sidebarBackdrop.hidden = true;
    els.sidebarToggle.setAttribute("aria-expanded", "false");
  }

  function renderWebSearchToggle() {
    var enabled = state.webSearch === true;
    els.webSearchToggle.classList.toggle("active", enabled);
    els.webSearchToggle.setAttribute("aria-pressed", enabled ? "true" : "false");
    els.webSearchToggle.disabled = state.streaming;
  }

  function setWebSearch(enabled) {
    state.webSearch = enabled === true;
    renderWebSearchToggle();
  }

  function abortActiveStream() {
    if (state.streamController) {
      state.streamController.abort();
      state.streamController = null;
    }
  }

  function resetStreamingState() {
    state.streaming = false;
    updateComposerState();
  }

  function startNewConversation() {
    state.streamToken += 1;
    state.loadToken += 1;
    abortActiveStream();
    resetStreamingState();
    state.activeConversationId = null;
    state.messages = [];
    state.handoffActions = new WeakMap();
    setWebSearch(false);
    clearSelectedProducts();
    renderConversationList();
    renderMessages();
    closeSidebar();
    els.questionInput.focus();
  }

  async function selectConversation(conversationId) {
    state.streamToken += 1;
    abortActiveStream();
    resetStreamingState();
    state.activeConversationId = conversationId;
    state.messages = [];
    state.handoffActions = new WeakMap();
    setWebSearch(false);
    clearSelectedProducts();
    renderConversationList();
    closeSidebar();

    var loadToken = ++state.loadToken;
    try {
      var data = await api(
        "/api/conversations/" + encodeURIComponent(conversationId) + "/messages"
      );
      if (loadToken !== state.loadToken) return;
      var current = state.conversations.find(function (item) {
        return item.id === conversationId;
      });
      if (current && data.conversation && data.conversation.title) {
        current.title = data.conversation.title;
      }
      state.messages = data.items || [];
      renderConversationList();
      renderMessages();
    } catch (error) {
      if (loadToken !== state.loadToken) return;
      if (error.status === 401) {
        redirectToLogin();
        return;
      }
      if (error.status === 404) {
        state.activeConversationId = null;
        state.messages = [];
        await refreshConversations(true);
        renderMessages();
      }
      showToast(error.detail || "加载消息失败");
    }
  }

  async function performDeleteConversation(conversation) {
    var deletingActive = conversation.id === state.activeConversationId;
    await api(
      "/api/conversations/" + encodeURIComponent(conversation.id),
      { method: "DELETE" }
    );
    if (deletingActive) {
      state.streamToken += 1;
      abortActiveStream();
      resetStreamingState();
      state.activeConversationId = null;
      state.messages = [];
      state.handoffActions = new WeakMap();
      clearSelectedProducts();
    }
    await refreshConversations(true);
    if (deletingActive) {
      if (state.conversations.length > 0) {
        await selectConversation(state.conversations[0].id);
      } else {
        state.handoffActions = new WeakMap();
        renderMessages();
      }
    }
  }

  function showDeleteError(error) {
    if (error.status === 401) {
      redirectToLogin();
      return;
    }
    showToast(error.detail || "删除会话失败");
  }

  function currentConversation() {
    return state.conversations.find(function (item) {
      return item.id === state.activeConversationId;
    });
  }

  function refusalBadge(message) {
    var role = state.user ? state.user.role : null;
    var config = window.FinRagRetrieval.refusalBadge(role, message);
    if (!config) return null;
    var badge = document.createElement("span");
    badge.className = "badge";
    badge.classList.add(
      config.tone === "danger" ? "badge-danger" : "refusal-badge-warning"
    );
    badge.textContent = config.text;
    return badge;
  }

  function safeTraceUrl(rawUrl) {
    if (!rawUrl) return null;
    try {
      var parsed = new URL(rawUrl, window.location.origin);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        return parsed.href;
      }
    } catch (_error) {
      return null;
    }
    return null;
  }

  function highlightCard(card) {
    if (!card) return;
    window.clearTimeout(card._highlightTimer);
    card.classList.add("highlight");
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    card._highlightTimer = window.setTimeout(function () {
      card.classList.remove("highlight");
    }, 1500);
  }

  function renderUserMessage(container, message) {
    var row = document.createElement("article");
    row.className = "message-row user";
    var bubble = document.createElement("div");
    bubble.className = "user-bubble";
    bubble.textContent = message.content || "";
    row.appendChild(bubble);
    container.appendChild(row);
  }

  function getHandoffAction(message) {
    if (!state.handoffActions.has(message)) {
      state.handoffActions.set(
        message,
        window.FinRagQueryUI.createHandoffAction({
          documentRef: document,
          message: message,
          getConversationId: function () {
            return state.activeConversationId;
          },
          request: function (requestConfig) {
            return api(requestConfig.url, {
              method: requestConfig.options.method,
              headers: requestConfig.options.headers,
              body: requestConfig.options.body,
            });
          },
          onChange: function () {
            renderMessages();
          },
          onSuccess: function (assistantMessage, sourceMessage) {
            if (state.messages.indexOf(sourceMessage) < 0) return;
            state.messages.push(assistantMessage);
            renderMessages();
            void refreshConversations(true);
          },
          onError: function (error) {
            showToast(
              error && typeof error.detail === "string"
                ? error.detail
                : "转接人工客服失败，请稍后重试"
            );
          },
        })
      );
    }
    return state.handoffActions.get(message);
  }

  function renderAssistantMessage(container, message, options) {
    var pending = Boolean(message.streaming);
    var suppressHandoffSuggestion = Boolean(
      options && options.suppressHandoffSuggestion
    );
    var row = document.createElement("article");
    row.className = "message-row assistant";
    var card = document.createElement("div");
    card.className = "assistant-card";
    if (pending) card.classList.add("pending");

    if (
      !pending &&
      window.FinRagQueryUI.shouldShowLoginRequired(
        state.authenticated,
        message
      )
    ) {
      card.appendChild(
        window.FinRagQueryUI.createLoginRequiredCard(document, message)
      );
      row.appendChild(card);
      container.appendChild(row);
      return;
    }

    if (!pending) {
      var handoffSummary =
        window.FinRagQueryUI.createHandoffSummary(document, message);
      if (handoffSummary) card.appendChild(handoffSummary);
    }

    if (!pending && !suppressHandoffSuggestion) {
      var handoffSuggestion = getHandoffAction(message).createButton();
      if (handoffSuggestion) {
        card.appendChild(handoffSuggestion);
      }
    }

    var content = document.createElement("div");
    content.className = "assistant-content";
    var citations = Array.isArray(message.citations) ? message.citations : [];
    if (message.content) {
      var indexes = new Set(
        citations.map(function (citation) {
          return String(citation.index);
        })
      );
      content.appendChild(
        window.FinRagMarkdown.render(message.content, {
          enableCitations: !pending && citations.length > 0,
          citationIndexes: indexes,
          streaming: pending,
        })
      );
      if (pending) {
        var cursor = document.createElement("span");
        cursor.className = "pending-dots";
        cursor.setAttribute("aria-hidden", "true");
        content.appendChild(cursor);
      }
    } else if (pending) {
      var label = document.createElement("span");
      label.className = "pending-label";
      label.setAttribute("role", "status");
      label.textContent = message.progressMessage || "正在思考…";
      content.appendChild(label);
    } else {
      content.textContent = message.content || "";
    }
    if (!pending) {
      var answerSource = window.FinRagRetrieval.answerSourceTag(message);
      if (answerSource) {
        var sourceHeader = document.createElement("div");
        sourceHeader.className = "answer-source-row";
        var sourceTag = document.createElement("span");
        sourceTag.className =
          "answer-source-tag answer-source-" + answerSource.source;
        sourceTag.textContent = answerSource.text;
        sourceHeader.appendChild(sourceTag);
        card.appendChild(sourceHeader);
      }
    }
    card.appendChild(content);

    var sourceCards = {};
    if (!pending && citations.length > 0) {
      var sources = document.createElement("section");
      sources.className = "sources";
      var sourceTitle = document.createElement("h3");
      sourceTitle.className = "sources-title";
      sourceTitle.textContent = "参考来源（" + citations.length + "）";
      sources.appendChild(sourceTitle);

      var grid = document.createElement("div");
      grid.className = "source-grid";
      citations.forEach(function (citation) {
        var sourceCard = window.FinRagCitationCard.createSourceCard(
          citation,
          document
        );
        sourceCards[String(citation.index)] = sourceCard;
        grid.appendChild(sourceCard);
      });
      sources.appendChild(grid);
      card.appendChild(sources);

      content.addEventListener("click", function (event) {
        var chip = event.target.closest(".cite-chip");
        if (!chip) return;
        highlightCard(sourceCards[chip.dataset.index]);
      });
    }

    if (!pending) {
      var fundLinks = window.FinRagQueryUI.createFundLinks(document, message);
      if (fundLinks) card.appendChild(fundLinks);
    }

    var tools = document.createElement("footer");
    tools.className = "assistant-tools";
    var status = document.createElement("div");
    status.className = "assistant-status";
    var badge = refusalBadge(message);
    if (badge) status.appendChild(badge);
    if (typeof message.latency_ms === "number") {
      var latency = document.createElement("span");
      latency.className = "assistant-meta";
      latency.textContent = "耗时 " + (message.latency_ms / 1000).toFixed(1) + "s";
      status.appendChild(latency);
    }
    if (
      state.user &&
      state.user.role === "admin" &&
      typeof message.trace_url === "string" &&
      message.trace_url
    ) {
      var traceUrl = safeTraceUrl(message.trace_url);
      if (traceUrl) {
        var traceLink = document.createElement("a");
        traceLink.className = "trace-link";
        traceLink.href = traceUrl;
        traceLink.target = "_blank";
        traceLink.rel = "noopener noreferrer";
        traceLink.textContent = "查看链路 ↗";
        status.appendChild(traceLink);
      }
    }
    tools.appendChild(status);

    if (message.id && !pending) {
      var feedback = document.createElement("div");
      feedback.className = "feedback-controls";
      feedback.setAttribute("aria-label", "回答反馈");
      [
        ["up", "赞"],
        ["down", "踩"],
      ].forEach(function (entry) {
        var value = entry[0];
        var button = document.createElement("button");
        button.type = "button";
        button.className = "feedback-button";
        if (message.feedback === value) button.classList.add("active");
        button.textContent = entry[1];
        button.setAttribute("aria-pressed", message.feedback === value ? "true" : "false");
        button.setAttribute("aria-label", value === "up" ? "赞同回答" : "不赞同回答");
        button.disabled = Boolean(state.feedbackPending[message.id]);
        button.addEventListener("click", function () {
          submitFeedback(message, value);
        });
        feedback.appendChild(button);
      });
      tools.appendChild(feedback);
    }
    card.appendChild(tools);
    row.appendChild(card);
    container.appendChild(row);
  }

  function renderMessages() {
    var wasNearBottom = true;
    shiftEmptyState(wasNearBottom);
  }

  function shiftEmptyState() {
    var existing = els.messages.querySelector(".messages-inner");
    if (existing) existing.remove();
    els.emptyState.hidden = state.messages.length > 0;

    var inner = document.createElement("div");
    inner.className = "messages-inner";
    if (state.messages.length === 0) {
      inner.hidden = true;
    } else {
      state.messages.forEach(function (message, index) {
        if (message.role === "user") {
          renderUserMessage(inner, message);
        } else {
          renderAssistantMessage(inner, message, {
            suppressHandoffSuggestion:
              window.FinRagQueryUI.hasLaterHandoff(state.messages, index),
          });
        }
      });
    }
    els.messages.appendChild(inner);
    if (state.messages.length > 0) {
      window.requestAnimationFrame(function () {
        els.messages.scrollTop = els.messages.scrollHeight;
      });
    }
  }

  async function submitFeedback(message, value) {
    if (!message.id || state.feedbackPending[message.id]) return;
    var previous = message.feedback;
    message.feedback = value;
    state.feedbackPending[message.id] = true;
    renderMessages();
    try {
      var data = await api(
        "/api/messages/" + encodeURIComponent(message.id) + "/feedback",
        { method: "POST", body: { value: value } }
      );
      message.feedback = data.feedback;
    } catch (error) {
      message.feedback = previous;
      if (error.status === 401) {
        redirectToLogin();
        return;
      }
      showToast(error.detail || "反馈提交失败");
    } finally {
      delete state.feedbackPending[message.id];
      renderMessages();
    }
  }

  function getFilters() {
    var filters = {};
    if (state.filters.product_type) {
      filters.product_type = state.filters.product_type;
    }
    if (state.filters.risk_level) {
      filters.risk_level = state.filters.risk_level;
    }
    return filters;
  }

  function updateFilterSummary() {
    var product = state.filters.product_type;
    var risk = state.filters.risk_level;
    if (!product && !risk) {
      els.filterSummary.textContent = "当前未限制产品类型和风险等级";
      els.clearFilters.disabled = true;
    } else {
      els.filterSummary.textContent =
        "当前筛选：" +
        (product || "全部产品类型") +
        " · " +
        (risk || "全部风险等级");
      els.clearFilters.disabled = false;
    }
  }

  function autoSizeInput() {
    els.questionInput.style.height = "auto";
    var nextHeight = Math.min(els.questionInput.scrollHeight, 160);
    els.questionInput.style.height = nextHeight + "px";
    els.questionInput.style.overflowY =
      els.questionInput.scrollHeight > 160 ? "auto" : "hidden";
  }

  function updateComposerState() {
    var empty = els.questionInput.value.trim().length === 0;
    els.sendButton.disabled = state.streaming || empty;
    els.sendButton.textContent = state.streaming ? "生成中…" : "发送";
    els.questionInput.disabled = state.streaming;
    renderWebSearchToggle();
    renderHoldings();
  }

  function clearInput() {
    els.questionInput.value = "";
    autoSizeInput();
    updateComposerState();
  }

  function localMessage(role, content) {
    return {
      id: null,
      role: role,
      content: content,
      citations: [],
      refused: false,
      refusal_type: null,
      intent: null,
      trace_id: null,
      trace_url: null,
      latency_ms: null,
      feedback: null,
      created_at: new Date().toISOString(),
      handoff_suggested: false,
      handoff: null,
      fund_links: [],
      login_required: false,
    };
  }

  function replacePending(pending, replacement) {
    window.FinRagQueryUI.replacePendingMessage(
      state.messages,
      pending,
      replacement
    );
  }

  async function consumeStream(response, pending, token) {
    if (!response.body) {
      throw new Error("浏览器不支持流式响应");
    }
    var reader = response.body.getReader();
    var decoder = new TextDecoder("utf-8");
    var terminal = false;

    function handleFrame(parsed) {
      if (!parsed || token !== state.streamToken) return;
      var data =
        parsed.data && typeof parsed.data === "object" ? parsed.data : {};
      if (parsed.event === "meta") {
        pending.id = data.assistant_message_id || null;
        return;
      }
      if (parsed.event === "stage") {
        var progress = window.FinRagRetrieval.stageMessage(data);
        if (!progress || pending.content) return;
        pending.progressMessage = progress;
        renderMessages();
        return;
      }
      if (parsed.event === "delta") {
        if (typeof data.text === "string" && data.text) {
          pending.progressMessage = null;
          pending.content += data.text;
          renderMessages();
        }
        return;
      }
      if (parsed.event === "done") {
        replacePending(pending, data.assistant_message);
        var conversation = currentConversation();
        if (conversation && data.conversation) {
          conversation.title = data.conversation.title || conversation.title;
          conversation.message_count = data.conversation.message_count || 0;
          conversation.updated_at = data.conversation.updated_at || conversation.updated_at;
        }
        terminal = true;
        renderConversationList();
        renderMessages();
        void refreshConversations(true);
        return;
      }
      if (parsed.event === "error") {
        if (data.assistant_message) {
          replacePending(pending, data.assistant_message);
        } else {
          pending.streaming = false;
          pending.progressMessage = null;
          pending.content = data.detail || "服务暂时不可用，请稍后重试。";
          pending.localError = true;
        }
        terminal = true;
        renderMessages();
        showToast(data.detail || "服务暂时不可用，请稍后重试。");
        void refreshConversations(true);
      }
    }

    var parser = new window.FinRagSSE.Parser(handleFrame);
    while (true) {
      var read = await reader.read();
      if (read.done) break;
      parser.feed(decoder.decode(read.value, { stream: true }));
    }
    parser.feed(decoder.decode());
    parser.finish();
    if (!terminal) {
      throw new Error("连接中断");
    }
  }

  async function sendMessage(forcedText) {
    if (state.streaming) return;
    var question = (forcedText == null ? els.questionInput.value : forcedText).trim();
    if (!question) return;
    if (question.length > 1000) {
      showToast("问题过长（最多 1000 字）");
      return;
    }

    var token = ++state.streamToken;
    state.streaming = true;
    updateComposerState();
    var userMessage = localMessage("user", question);
    var pending = localMessage("assistant", "");
    pending.streaming = true;
    pending.progressMessage = "正在思考…";
    state.messages.push(userMessage, pending);
    clearInput();
    renderMessages();

    try {
      if (!state.activeConversationId) {
        var created = await api("/api/conversations", { method: "POST" });
        if (token !== state.streamToken) return;
        state.activeConversationId = created.id;
        state.conversations.unshift(created);
        renderConversationList();
      }

      var conversationId = state.activeConversationId;
      var chatRequest = window.FinRagRetrieval.chatRequest(
        "/api/chat/stream",
        conversationId,
        question,
        getFilters(),
        state.webSearch,
        getSelectedProducts()
      );
      state.streamController = new AbortController();
      var response = await fetch(chatRequest.url, Object.assign({}, chatRequest.options, {
        signal: state.streamController.signal,
      }));

      if (token !== state.streamToken) return;
      if (!response.ok) {
        var data = await readJson(response);
        var detail =
          typeof data.detail === "string" ? data.detail : "发送问题失败，请稍后重试";
        if (response.status === 401) {
          redirectToLogin();
          return;
        }
        if (response.status === 404) {
          void refreshConversations(true);
          showToast("会话不存在，已刷新会话列表");
        } else {
          showToast(detail);
        }
        pending.streaming = false;
        pending.progressMessage = null;
        pending.content = detail;
        pending.localError = true;
        renderMessages();
        return;
      }
      await consumeStream(response, pending, token);
    } catch (error) {
      if (error && error.name === "AbortError") return;
      if (token !== state.streamToken) return;
      if (pending) {
        pending.streaming = false;
        pending.progressMessage = null;
        pending.content =
          error instanceof ApiError
            ? error.detail || "请求失败，请稍后重试"
            : "连接中断，请检查服务后重试";
        pending.localError = true;
        renderMessages();
      }
      if (error instanceof ApiError && error.status === 401) {
        redirectToLogin();
        return;
      }
      showToast(
        error instanceof ApiError
          ? error.detail || "请求失败，请稍后重试"
          : "连接中断，请检查服务后重试"
      );
    } finally {
      if (token === state.streamToken) {
        state.streamController = null;
        state.streaming = false;
        updateComposerState();
      }
    }
  }

  function bindEvents() {
    els.logoutButton.addEventListener("click", async function () {
      try {
        await api("/api/auth/logout", { method: "POST" });
      } catch (_error) {
        // Clearing the local page still takes the user to the shared login screen.
      }
      redirectToLogin();
    });

    els.sidebarToggle.addEventListener("click", function () {
      if (els.sidebar.classList.contains("open")) {
        closeSidebar();
      } else {
        openSidebar();
      }
    });
    els.sidebarBackdrop.addEventListener("click", closeSidebar);
    window.addEventListener("keydown", function (event) {
      if (event.key === "Escape") closeSidebar();
    });

    els.newConversation.addEventListener("click", startNewConversation);
    els.webSearchToggle.addEventListener("click", function () {
      if (state.streaming) return;
      setWebSearch(!state.webSearch);
    });

    document.querySelectorAll(".example-question").forEach(function (button) {
      button.addEventListener("click", function () {
        if (state.streaming) return;
        sendMessage(button.dataset.question || button.textContent);
      });
    });

    els.filterProductType.addEventListener("change", function () {
      state.filters.product_type = els.filterProductType.value || null;
      updateFilterSummary();
    });
    els.filterRiskLevel.addEventListener("change", function () {
      state.filters.risk_level = els.filterRiskLevel.value || null;
      updateFilterSummary();
    });
    els.clearFilters.addEventListener("click", function () {
      state.filters.product_type = null;
      state.filters.risk_level = null;
      els.filterProductType.value = "";
      els.filterRiskLevel.value = "";
      updateFilterSummary();
    });

    els.questionInput.addEventListener("input", function () {
      autoSizeInput();
      updateComposerState();
    });
    els.questionInput.addEventListener("keydown", function (event) {
      if (
        event.key === "Enter" &&
        !event.shiftKey &&
        !event.isComposing
      ) {
        event.preventDefault();
        sendMessage();
      }
    });
    els.composer.addEventListener("submit", function (event) {
      event.preventDefault();
      sendMessage();
    });
  }

  async function initialize() {
    conversationConfirm = window.FinRagConfirm.createConfirmPopover({
      documentRef: document,
      windowRef: window,
      onConfirm: performDeleteConversation,
      onError: showDeleteError,
    });
    bindEvents();
    updateFilterSummary();
    updateComposerState();
    var identity = applyIdentity({ authenticated: false, user: null });

    try {
      identity = applyIdentity(await api("/api/auth/me"));
    } catch (error) {
      identity = applyIdentity({ authenticated: false, user: null });
      if (error.status !== 401) showToast(error.detail || "加载登录信息失败");
    }
    await loadHoldings(identity);

    try {
      var data = await api("/api/conversations");
      state.conversations = data.items || [];
      renderConversationList();
      if (state.conversations.length > 0) {
        await selectConversation(state.conversations[0].id);
      } else {
        renderMessages();
      }
    } catch (error) {
      if (error.status === 401) {
        redirectToLogin();
        return;
      }
      showToast(error.detail || "加载会话失败");
      renderMessages();
    }
  }

  initialize();
})();
