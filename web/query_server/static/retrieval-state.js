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
  });

  var BADGE_STATES = Object.freeze({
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
    out_of_scope: Object.freeze({
      text: "越界问题 · 已拒答",
      tone: "warning",
    }),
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
    if (role !== "admin" || !message || !message.refused) return null;
    var state = BADGE_STATES[message.refusal_type];
    if (!state) {
      return { text: "服务异常", tone: "danger" };
    }
    return { text: state.text, tone: state.tone };
  }

  return Object.freeze({
    STAGE_MESSAGES: STAGE_MESSAGES,
    stageMessage: stageMessage,
    refusalBadge: refusalBadge,
  });
});
