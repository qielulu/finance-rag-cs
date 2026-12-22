/* Identity, holdings, handoff, and mock-fund UI helpers for the retrieval page. */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.FinRagQueryUI = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var LOGIN_HREF = "/login?service=query";
  var HANDOFF_AGENT = "人工客服（模拟）";
  var FUND_CODE = /^[0-9]{6}$/;
  var MOCK_FUND_PATH = /^\/mock\/fund\/[0-9]{6}$/;

  function text(value) {
    return value == null ? "" : String(value);
  }

  function trimText(value) {
    return typeof value === "string" ? value.trim() : "";
  }

  function plainObject(value) {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
  }

  function element(documentRef, tagName, className, content) {
    var node = documentRef.createElement(tagName);
    if (className) node.className = className;
    if (content != null) node.textContent = text(content);
    return node;
  }

  function safeInternalPath(rawUrl) {
    var url = trimText(rawUrl);
    if (!url || url.charAt(0) !== "/" || url.slice(0, 2) === "//") {
      return null;
    }
    if (url.indexOf("\\") !== -1) return null;
    return url;
  }

  function normalizeIdentity(payload) {
    if (
      !plainObject(payload) ||
      payload.authenticated !== true ||
      !plainObject(payload.user)
    ) {
      return { authenticated: false, user: null };
    }
    var username = trimText(payload.user.username);
    var role = payload.user.role;
    if (!username || (role !== "user" && role !== "admin")) {
      return { authenticated: false, user: null };
    }
    var links = {};
    var sourceLinks = plainObject(payload.links)
      ? payload.links
      : plainObject(payload.user.links)
        ? payload.user.links
        : {};
    if (role === "admin") {
      var importUrl = safeInternalPath(sourceLinks.import);
      if (importUrl) {
        links.import = importUrl.replace(/\/?$/, "/");
      }
    }
    return {
      authenticated: true,
      user: {
        username: username,
        role: role,
        links: links,
      },
    };
  }

  function shouldShowLoginRequired(authenticated, message) {
    return Boolean(
      authenticated !== true &&
        plainObject(message) &&
        message.login_required === true
    );
  }

  function createLoginRequiredCard(documentRef, message) {
    var card = element(documentRef, "section", "login-required-card");
    card.setAttribute("aria-label", "登录后可用的更多功能");
    card.appendChild(
      element(
        documentRef,
        "p",
        "login-required-content",
        message && message.content
      )
    );
    var link = element(documentRef, "a", "login-required-link", "去登录");
    link.href = LOGIN_HREF;
    card.appendChild(link);
    return card;
  }

  function identityView(identity) {
    var normalized = normalizeIdentity(identity);
    if (!normalized.authenticated) {
      return {
        mode: "guest",
        summary: "",
        showLogin: true,
        loginHref: LOGIN_HREF,
        showLogout: false,
        adminLink: null,
      };
    }
    return {
      mode: normalized.user.role,
      summary:
        normalized.user.username +
        " · " +
        (normalized.user.role === "admin" ? "管理员" : "普通用户"),
      showLogin: false,
      loginHref: LOGIN_HREF,
      showLogout: true,
      adminLink:
        normalized.user.role === "admin"
          ? normalized.user.links.import || null
          : null,
    };
  }

  function renderIdentityNavigation(elements, payload) {
    var identity = normalizeIdentity(payload);
    var view = identityView(identity);
    elements.adminNav.replaceChildren();
    elements.userSummary.textContent = view.summary;

    elements.loginLink.textContent = view.showLogin ? "登录" : "";
    elements.loginLink.hidden = !view.showLogin;
    if (view.showLogin) {
      elements.loginLink.href = view.loginHref;
    } else {
      elements.loginLink.removeAttribute("href");
    }

    elements.logoutButton.hidden = !view.showLogout;
    if (view.adminLink) {
      var link = element(
        elements.adminNav.ownerDocument,
        "a",
        "topbar-link",
        elements.adminImportLabel || "知识库导入 ↗"
      );
      link.href = view.adminLink;
      link.target = "_self";
      elements.adminNav.appendChild(link);
    }
    return identity;
  }

  function shouldLoadHoldings(identity) {
    return (
      Boolean(identity) &&
      identity.authenticated === true &&
      Boolean(identity.user) &&
      identity.user.role === "user"
    );
  }

  function normalizeHoldings(items) {
    if (!Array.isArray(items)) return [];
    var seen = Object.create(null);
    var normalized = [];
    items.forEach(function (item) {
      if (!plainObject(item)) return;
      var code = trimText(item.fund_code);
      if (!FUND_CODE.test(code) || seen[code]) return;
      seen[code] = true;
      normalized.push({
        fund_code: code,
        short_name: trimText(item.short_name) || code,
      });
    });
    return normalized;
  }

  function toggleSelectedProduct(selectedCodes, fundCode) {
    var current = Array.isArray(selectedCodes)
      ? selectedCodes.filter(function (code) {
          return typeof code === "string" && FUND_CODE.test(code);
        })
      : [];
    if (typeof fundCode !== "string" || !FUND_CODE.test(fundCode)) {
      return current;
    }
    var position = current.indexOf(fundCode);
    if (position >= 0) {
      current.splice(position, 1);
    } else {
      current.push(fundCode);
    }
    return current;
  }

  function selectedProducts(holdings, selectedCodes) {
    var selected = Object.create(null);
    (Array.isArray(selectedCodes) ? selectedCodes : []).forEach(function (code) {
      selected[code] = true;
    });
    return (Array.isArray(holdings) ? holdings : [])
      .map(function (item) {
        return item && item.fund_code;
      })
      .filter(function (code) {
        return typeof code === "string" && FUND_CODE.test(code) && selected[code];
      });
  }

  function createHoldingChip(
    documentRef,
    holding,
    selected,
    disabled
  ) {
    var button = element(
      documentRef,
      "button",
      "holdings-chip",
      holding.short_name
    );
    button.type = "button";
    button.dataset.code = holding.fund_code;
    button.setAttribute("aria-pressed", selected ? "true" : "false");
    button.setAttribute(
      "aria-label",
      (selected ? "取消选择持仓：" : "选择持仓：") + holding.short_name
    );
    button.classList.toggle("active", selected === true);
    button.disabled = disabled === true;
    return button;
  }

  function renderHoldingsPicker(parent, holdings, selectedCodes, options) {
    var settings = options || {};
    var items = Array.isArray(holdings) ? holdings : [];
    parent.replaceChildren();
    parent.hidden = items.length === 0;
    if (!items.length) return;

    parent.appendChild(
      element(settings.documentRef || parent.ownerDocument, "span", "holdings-label", "我的持仓")
    );
    items.forEach(function (holding) {
      var selected =
        Array.isArray(selectedCodes) && selectedCodes.indexOf(holding.fund_code) >= 0;
      var button = createHoldingChip(
        settings.documentRef || parent.ownerDocument,
        holding,
        selected,
        settings.disabled === true
      );
      button.addEventListener("click", function () {
        if (settings.disabled === true) return;
        if (typeof settings.onToggle === "function") {
          settings.onToggle(holding.fund_code);
        }
      });
      parent.appendChild(button);
    });
  }

  function shouldSuggestHandoff(message) {
    return Boolean(
      message &&
        plainObject(message) &&
        message.role !== "user" &&
        message.handoff_suggested === true &&
        message.handoff == null &&
        message.handoffResolved !== true
    );
  }

  function hasLaterHandoff(messages, messageIndex) {
    if (!Array.isArray(messages) || !Number.isInteger(messageIndex)) return false;
    for (var index = messageIndex + 1; index < messages.length; index += 1) {
      if (messages[index] && messages[index].handoff) return true;
    }
    return false;
  }

  function createHandoffSuggestion(documentRef, message, pending) {
    if (!shouldSuggestHandoff(message)) return null;
    var button = element(
      documentRef,
      "button",
      "handoff-suggestion",
      pending ? "转接中…" : "转人工"
    );
    button.type = "button";
    button.disabled = pending === true;
    button.setAttribute(
      "aria-label",
      pending ? "正在转接人工客服（模拟）" : "转人工客服（模拟）"
    );
    return button;
  }

  function handoffRequest(conversationId) {
    if (!trimText(conversationId)) {
      throw new Error("当前会话尚未建立");
    }
    return {
      url: "/api/handoff",
      options: {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ conversation_id: conversationId }),
      },
    };
  }

  function normalizeHandoff(handoff) {
    if (!plainObject(handoff)) return null;
    return {
      agent_name: trimText(handoff.agent_name) || HANDOFF_AGENT,
      ticket_no: trimText(handoff.ticket_no) || "未提供",
      agent_badge_no: trimText(handoff.agent_badge_no) || "未提供",
      simulated: true,
    };
  }

  function createHandoffSummary(documentRef, message) {
    var handoff = normalizeHandoff(message && message.handoff);
    if (!handoff) return null;

    var card = element(documentRef, "section", "handoff-card");
    card.setAttribute("aria-label", "人工客服（模拟）");
    var head = element(documentRef, "div", "handoff-card-head");
    head.appendChild(
      element(documentRef, "span", "handoff-demo-badge", "演示用途 · 模拟服务")
    );
    head.appendChild(
      element(documentRef, "strong", "handoff-agent-title", HANDOFF_AGENT)
    );
    card.appendChild(head);

    var details = element(documentRef, "dl", "handoff-details");
    [
      ["服务名称", handoff.agent_name],
      ["工单号", handoff.ticket_no],
      ["客服工牌号", handoff.agent_badge_no],
    ].forEach(function (entry) {
      var row = element(documentRef, "div", "handoff-detail-row");
      row.appendChild(element(documentRef, "dt", "", entry[0]));
      row.appendChild(element(documentRef, "dd", "", entry[1]));
      details.appendChild(row);
    });
    card.appendChild(details);
    return card;
  }

  function createHandoffAction(options) {
    var settings = options || {};
    var message = settings.message;
    var pending = false;
    var resolved = Boolean(message && message.handoffResolved === true);

    function notify() {
      if (typeof settings.onChange === "function") settings.onChange(message);
    }

    function createButton() {
      if (pending || resolved) {
        return pending
          ? createHandoffSuggestion(settings.documentRef, message, true)
          : null;
      }
      var button = createHandoffSuggestion(
        settings.documentRef,
        message,
        false
      );
      if (button) {
        button.addEventListener("click", function () {
          void request();
        });
      }
      return button;
    }

    async function request() {
      if (pending || resolved || !shouldSuggestHandoff(message)) return null;
      var requestConfig;
      try {
        requestConfig = handoffRequest(
          typeof settings.getConversationId === "function"
            ? settings.getConversationId()
            : null
        );
      } catch (error) {
        if (typeof settings.onError === "function") settings.onError(error);
        return null;
      }

      pending = true;
      notify();
      var result = null;
      try {
        result = await settings.request(requestConfig, message);
        if (
          !plainObject(result) ||
          !plainObject(result.assistant_message)
        ) {
          throw new Error("转接响应缺少客服消息");
        }
        resolved = true;
        message.handoff_suggested = false;
        message.handoffResolved = true;
        if (typeof settings.onSuccess === "function") {
          settings.onSuccess(result.assistant_message, message, result);
        }
      } catch (error) {
        result = null;
        if (typeof settings.onError === "function") settings.onError(error);
      } finally {
        pending = false;
        notify();
      }
      return result;
    }

    return Object.freeze({
      message: message,
      isPending: function () {
        return pending;
      },
      isResolved: function () {
        return resolved;
      },
      createButton: createButton,
      request: request,
    });
  }

  function safeFundLinkUrl(rawUrl) {
    return typeof rawUrl === "string" && MOCK_FUND_PATH.test(rawUrl)
      ? rawUrl
      : null;
  }

  function createFundLinks(documentRef, message) {
    var links = Array.isArray(message && message.fund_links)
      ? message.fund_links
      : [];
    if (!links.length) return null;

    var section = element(documentRef, "section", "fund-links");
    section.setAttribute("aria-label", "模拟基金页面");
    section.appendChild(
      element(documentRef, "h3", "fund-links-title", "模拟基金页面")
    );
    var list = element(documentRef, "div", "fund-link-list");
    links.forEach(function (link) {
      if (!plainObject(link)) return;
      var label = trimText(link.label) || "查看模拟基金页";
      var safeUrl = safeFundLinkUrl(link.url);
      var node = element(
        documentRef,
        safeUrl ? "a" : "span",
        safeUrl ? "fund-link" : "fund-link fund-link-invalid",
        label
      );
      if (safeUrl) {
        node.href = safeUrl;
        node.target = "_blank";
        node.rel = "noopener noreferrer";
      }
      list.appendChild(node);
    });
    if (list.children.length) {
      section.appendChild(list);
      return section;
    }
    return null;
  }

  function replacePendingMessage(messages, pending, replacement) {
    if (!Array.isArray(messages) || !plainObject(replacement)) return false;
    var position = messages.indexOf(pending);
    if (position < 0) return false;
    messages[position] = replacement;
    return true;
  }

  return Object.freeze({
    LOGIN_HREF: LOGIN_HREF,
    HANDOFF_AGENT: HANDOFF_AGENT,
    normalizeIdentity: normalizeIdentity,
    shouldShowLoginRequired: shouldShowLoginRequired,
    createLoginRequiredCard: createLoginRequiredCard,
    identityView: identityView,
    renderIdentityNavigation: renderIdentityNavigation,
    shouldLoadHoldings: shouldLoadHoldings,
    normalizeHoldings: normalizeHoldings,
    toggleSelectedProduct: toggleSelectedProduct,
    selectedProducts: selectedProducts,
    createHoldingChip: createHoldingChip,
    renderHoldingsPicker: renderHoldingsPicker,
    shouldSuggestHandoff: shouldSuggestHandoff,
    hasLaterHandoff: hasLaterHandoff,
    createHandoffSuggestion: createHandoffSuggestion,
    handoffRequest: handoffRequest,
    normalizeHandoff: normalizeHandoff,
    createHandoffSummary: createHandoffSummary,
    createHandoffAction: createHandoffAction,
    safeFundLinkUrl: safeFundLinkUrl,
    createFundLinks: createFundLinks,
    replacePendingMessage: replacePendingMessage,
  });
});
