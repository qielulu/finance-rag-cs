/* Pure presentation state shared by the retrieval page and Node tests. */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.FinRagRetrieval = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var STAGE_MESSAGES = Object.freeze({
    retrieving: "正在检索知识库…",
    reranking: "正在重排相关资料…",
    generating: "大模型生成中…",
    web_search: "正在联网搜索…",
    weather: "正在查询天气…",
    handoff: "正在转接人工客服（模拟）…",
  });

  var REFUSAL_STATES = Object.freeze({
    investment_advice: Object.freeze({
      text: "已拒答 · 投资建议",
      tone: "warning",
    }),
    return_guarantee: Object.freeze({
      text: "已拒答 · 收益承诺",
      tone: "warning",
    }),
    no_evidence: Object.freeze({
      text: "无依据 · 未作答",
      tone: "danger",
    }),
  });

  var ANSWER_SOURCE_LABELS = Object.freeze({
    kb: "知识库回答",
    web: "网页搜索",
    weather: "天气信息",
    general: "通用回答",
    refusal: "模型拒答",
    handoff: "模拟人工服务",
  });

  function stageMessage(payload) {
    if (!payload || typeof payload !== "object") return null;
    var stage = payload.stage;
    if (typeof stage !== "string" || !STAGE_MESSAGES[stage]) return null;
    if (typeof payload.message === "string" && payload.message.trim()) {
      return payload.message.trim();
    }
    return STAGE_MESSAGES[stage];
  }

  function refusalBadge(role, message) {
    if (
      role !== "admin" ||
      !message ||
      message.refused !== true ||
      !REFUSAL_STATES[message.refusal_type]
    ) {
      return null;
    }
    var state = REFUSAL_STATES[message.refusal_type];
    return { text: state.text, tone: state.tone };
  }

  function normalizedAnswerSource(message) {
    if (message && ANSWER_SOURCE_LABELS[message.answer_source]) {
      return message.answer_source;
    }
    return message && message.refused ? "refusal" : "kb";
  }

  function answerSourceTag(message) {
    if (message && message.login_required === true) {
      return null;
    }
    var source = normalizedAnswerSource(message);
    if (source === "refusal" && !REFUSAL_STATES[message && message.refusal_type]) {
      return null;
    }
    return {
      source: source,
      text: ANSWER_SOURCE_LABELS[source],
    };
  }

  function citationSource(citation) {
    if (citation && (citation.source === "web" || citation.source === "weather")) {
      return citation.source;
    }
    return "kb";
  }

  function providerLabel(provider) {
    if (provider === "open-meteo") return "Open-Meteo";
    if (provider === "wttr.in") return "wttr.in";
    return "天气来源";
  }

  function safeHttpUrl(rawUrl) {
    if (typeof rawUrl !== "string" || !rawUrl.trim()) return null;
    try {
      var parsed = new URL(rawUrl.trim());
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        return parsed.href;
      }
    } catch (_error) {
      return null;
    }
    return null;
  }

  function citationHostname(citation) {
    var safeUrl = safeHttpUrl(citation && citation.url);
    if (safeUrl) {
      try {
        return new URL(safeUrl).hostname;
      } catch (_error) {
        return "";
      }
    }
    if (citation && typeof citation.hostname === "string") {
      return citation.hostname.trim();
    }
    return "";
  }

  function chatRequestPayload(
    conversationId,
    question,
    filters,
    webSearch,
    selectedProducts
  ) {
    var normalizedFilters =
      filters && typeof filters === "object" && !Array.isArray(filters)
        ? filters
        : {};
    var payload = {
      conversation_id: conversationId,
      question: question,
      filters: normalizedFilters,
      web_search: webSearch === true,
    };
    // Keep the historical four-argument helper compatible with the existing
    // browser-behavior suite. The page always passes the fifth argument so its
    // actual sync/stream request bodies explicitly carry selected_products.
    if (arguments.length >= 5) {
      payload.selected_products = Array.isArray(selectedProducts)
        ? selectedProducts.filter(function (code) {
            return typeof code === "string";
          })
        : [];
    }
    return payload;
  }

  function chatRequest(
    endpoint,
    conversationId,
    question,
    filters,
    webSearch,
    selectedProducts
  ) {
    if (endpoint !== "/api/chat" && endpoint !== "/api/chat/stream") {
      throw new Error("不支持的问答接口");
    }
    var payload =
      arguments.length >= 6
        ? chatRequestPayload(
            conversationId,
            question,
            filters,
            webSearch,
            selectedProducts
          )
        : chatRequestPayload(conversationId, question, filters, webSearch);
    return {
      url: endpoint,
      options: {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    };
  }

  return Object.freeze({
    STAGE_MESSAGES: STAGE_MESSAGES,
    stageMessage: stageMessage,
    refusalBadge: refusalBadge,
    answerSourceTag: answerSourceTag,
    citationSource: citationSource,
    providerLabel: providerLabel,
    safeHttpUrl: safeHttpUrl,
    citationHostname: citationHostname,
    chatRequestPayload: chatRequestPayload,
    chatRequest: chatRequest,
  });
});
