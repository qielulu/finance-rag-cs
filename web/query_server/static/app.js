(function () {
  "use strict";

  var byId = function (id) {
    return document.getElementById(id);
  };

  var els = {
    adminNav: byId("admin-nav"),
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
    messages: byId("messages"),
    emptyState: byId("empty-state"),
    composer: byId("composer"),
    questionInput: byId("question-input"),
    sendButton: byId("send-button"),
    toast: byId("toast"),
  };

  var state = {
    user: null,
    conversations: [],
    activeConversationId: null,
    messages: [],
    streaming: false,
    streamToken: 0,
    loadToken: 0,
    streamController: null,
    feedbackPending: {},
    filters: {
      product_type: null,
      risk_level: null,
    },
  };

  var toastTimer = null;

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

  function roleLabel(role) {
    return role === "admin" ? "管理员" : "普通用户";
  }

  function renderIdentity() {
    els.userSummary.textContent =
      state.user.username + " · " + roleLabel(state.user.role);
    els.adminNav.replaceChildren();
    if (state.user.role !== "admin" || !state.user.links) return;
    var importUrl = state.user.links.import;
    if (!importUrl) return;
    var link = document.createElement("a");
    link.className = "topbar-link";
    link.href = importUrl.replace(/\/?$/, "/");
    link.target = "_self";
    link.textContent = "知识库导入 ↗";
    els.adminNav.appendChild(link);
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
        deleteConversation(conversation);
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

  async function deleteConversation(conversation) {
    if (!window.confirm("确定删除该会话？")) return;
    var deletingActive = conversation.id === state.activeConversationId;
    try {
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
      }
      await refreshConversations(true);
      if (deletingActive) {
        if (state.conversations.length > 0) {
          await selectConversation(state.conversations[0].id);
        } else {
          renderMessages();
        }
      }
    } catch (error) {
      if (error.status === 401) {
        redirectToLogin();
        return;
      }
      showToast(error.detail || "删除会话失败");
    }
  }

  function currentConversation() {
    return state.conversations.find(function (item) {
      return item.id === state.activeConversationId;
    });
  }

  function refusalBadge(message) {
    if (!message.refused) return null;
    var labels = {
      investment_advice: "已拒答 · 投资建议",
      return_guarantee: "已拒答 · 收益承诺",
      no_evidence: "无依据 · 未作答",
      out_of_scope: "越界问题 · 已拒答",
    };
    var badge = document.createElement("span");
    badge.className = "badge";
    if (
      message.refusal_type === "no_evidence" ||
      message.refusal_type === "out_of_scope" ||
      message.refusal_type == null
    ) {
      badge.classList.add("badge-danger");
    } else {
      badge.classList.add("refusal-badge-warning");
    }
    badge.textContent = labels[message.refusal_type] || "服务异常";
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

  function renderAssistantMessage(container, message) {
    var pending = Boolean(message.streaming);
    var row = document.createElement("article");
    row.className = "message-row assistant";
    var card = document.createElement("div");
    card.className = "assistant-card";
    if (pending) card.classList.add("pending");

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
      label.textContent = "正在思考";
      var dots = document.createElement("span");
      dots.className = "pending-dots";
      dots.setAttribute("aria-hidden", "true");
      label.appendChild(dots);
      content.appendChild(label);
    } else {
      content.textContent = message.content || "";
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
        var sourceCard = document.createElement("article");
        sourceCard.className = "source-card";
        sourceCard.dataset.index = String(citation.index);
        sourceCards[String(citation.index)] = sourceCard;

        var head = document.createElement("div");
        head.className = "source-head";
        var number = document.createElement("span");
        number.className = "source-index";
        number.textContent = "[" + citation.index + "]";
        var filename = document.createElement("span");
        filename.className = "source-file";
        filename.textContent = citation.filename || "未知来源";
        head.appendChild(number);
        head.appendChild(filename);
        sourceCard.appendChild(head);

        var metaParts = [];
        if (citation.product_name && citation.product_name !== citation.filename) {
          metaParts.push(citation.product_name);
        }
        if (citation.product_type) metaParts.push(citation.product_type);
        if (citation.risk_level) metaParts.push("风险等级 " + citation.risk_level);
        if (metaParts.length) {
          var meta = document.createElement("p");
          meta.className = "source-meta";
          meta.textContent = metaParts.join(" · ");
          sourceCard.appendChild(meta);
        }

        if (citation.section_path) {
          var section = document.createElement("p");
          section.className = "source-section";
          section.textContent = citation.section_path;
          sourceCard.appendChild(section);
        }

        if (citation.snippet) {
          var snippet = document.createElement("p");
          snippet.className = "source-snippet";
          snippet.textContent = citation.snippet;
          snippet.title = citation.snippet;
          sourceCard.appendChild(snippet);
        }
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
      state.messages.forEach(function (message) {
        if (message.role === "user") {
          renderUserMessage(inner, message);
        } else {
          renderAssistantMessage(inner, message);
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
    };
  }

  function parseSseFrame(frame) {
    if (!frame || !frame.trim()) return null;
    var eventName = "message";
    var dataLines = [];
    frame.split(/\r?\n/).forEach(function (line) {
      if (!line || line.startsWith(":")) return;
      var colon = line.indexOf(":");
      var field = colon === -1 ? line : line.slice(0, colon);
      var value = colon === -1 ? "" : line.slice(colon + 1);
      if (value.startsWith(" ")) value = value.slice(1);
      if (field === "event") eventName = value;
      if (field === "data") dataLines.push(value);
    });
    if (!dataLines.length) return null;
    return { event: eventName, data: JSON.parse(dataLines.join("\n")) };
  }

  function replacePending(pending, replacement) {
    var position = state.messages.indexOf(pending);
    if (position >= 0) {
      state.messages[position] = replacement;
    }
  }

  async function consumeStream(response, pending, token) {
    if (!response.body) {
      throw new Error("浏览器不支持流式响应");
    }
    var reader = response.body.getReader();
    var decoder = new TextDecoder("utf-8");
    var buffer = "";
    var terminal = false;

    async function handleFrame(frame) {
      var parsed = parseSseFrame(frame);
      if (!parsed || token !== state.streamToken) return;
      var data = parsed.data;
      if (parsed.event === "meta") {
        pending.id = data.assistant_message_id || null;
        return;
      }
      if (parsed.event === "delta") {
        pending.content += typeof data.text === "string" ? data.text : "";
        renderMessages();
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
          pending.content = data.detail || "服务暂时不可用，请稍后重试。";
          pending.localError = true;
        }
        terminal = true;
        renderMessages();
        showToast(data.detail || "服务暂时不可用，请稍后重试。");
        void refreshConversations(true);
      }
    }

    while (true) {
      var read = await reader.read();
      if (read.done) break;
      buffer += decoder.decode(read.value, { stream: true });
      var boundary = /\r?\n\r?\n/.exec(buffer);
      while (boundary) {
        var frame = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        await handleFrame(frame);
        boundary = /\r?\n\r?\n/.exec(buffer);
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) {
      await handleFrame(buffer);
    }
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
    var pending = null;
    var displayedError = false;

    try {
      if (!state.activeConversationId) {
        var created = await api("/api/conversations", { method: "POST" });
        if (token !== state.streamToken) return;
        state.activeConversationId = created.id;
        state.conversations.unshift(created);
        renderConversationList();
      }

      var conversationId = state.activeConversationId;
      var userMessage = localMessage("user", question);
      pending = localMessage("assistant", "");
      pending.streaming = true;
      state.messages.push(userMessage, pending);
      clearInput();
      renderMessages();

      state.streamController = new AbortController();
      var response = await fetch("/api/chat/stream", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          conversation_id: conversationId,
          question: question,
          filters: getFilters(),
        }),
        signal: state.streamController.signal,
      });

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
        pending.content = detail;
        pending.localError = true;
        displayedError = true;
        renderMessages();
        return;
      }
      await consumeStream(response, pending, token);
    } catch (error) {
      if (error && error.name === "AbortError") return;
      if (token !== state.streamToken) return;
      if (pending && !displayedError) {
        pending.streaming = false;
        pending.content = "连接中断，请检查服务后重试";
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
    bindEvents();
    updateFilterSummary();
    updateComposerState();

    try {
      state.user = await api("/api/auth/me");
    } catch (error) {
      if (error.status === 401) {
        redirectToLogin();
        return;
      }
      showToast(error.detail || "加载登录信息失败");
      return;
    }
    renderIdentity();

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

