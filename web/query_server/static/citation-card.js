/* Safe citation-card rendering for KB, web, and weather sources. */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory(require("./retrieval-state.js"));
  } else {
    root.FinRagCitationCard = factory(root.FinRagRetrieval);
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function (retrieval) {
  "use strict";

  function text(value) {
    return value == null ? "" : String(value);
  }

  function element(documentRef, tag, className, content) {
    var node = documentRef.createElement(tag);
    if (className) node.className = className;
    if (content != null) node.textContent = text(content);
    return node;
  }

  function externalOrText(documentRef, tag, className, label, rawUrl) {
    var safeUrl = retrieval.safeHttpUrl(rawUrl);
    var node = element(documentRef, safeUrl ? "a" : tag, className, label);
    if (safeUrl) {
      node.href = safeUrl;
      node.target = "_blank";
      node.rel = "noopener noreferrer";
    }
    return node;
  }

  function appendSnippet(card, documentRef, citation) {
    if (!citation.snippet) return;
    var snippet = element(documentRef, "p", "source-snippet", citation.snippet);
    snippet.title = text(citation.snippet);
    card.appendChild(snippet);
  }

  function appendKbFields(card, documentRef, citation) {
    var metaParts = [];
    if (citation.product_name && citation.product_name !== citation.filename) {
      metaParts.push(text(citation.product_name));
    }
    if (citation.product_type) metaParts.push(text(citation.product_type));
    if (citation.risk_level) metaParts.push("风险等级 " + text(citation.risk_level));
    if (metaParts.length) {
      card.appendChild(
        element(documentRef, "p", "source-meta", metaParts.join(" · "))
      );
    }
    if (citation.section_path) {
      card.appendChild(
        element(documentRef, "p", "source-section", citation.section_path)
      );
    }
    appendSnippet(card, documentRef, citation);
  }

  function createSourceCard(citation, documentRef) {
    var source = retrieval.citationSource(citation);
    var card = element(
      documentRef,
      "article",
      "source-card source-card-" + source
    );
    card.dataset.idx = text(citation.index);
    card.dataset.source = source;

    var head = element(documentRef, "div", "source-head");
    head.appendChild(
      element(documentRef, "span", "source-index", "[" + text(citation.index) + "]")
    );
    card.appendChild(head);

    if (source === "web") {
      var webTitle = text(citation.title) || retrieval.citationHostname(citation) || "网页来源";
      head.appendChild(
        externalOrText(documentRef, "span", "source-file", webTitle, citation.url)
      );
      var hostname = retrieval.citationHostname(citation);
      if (hostname) {
        card.appendChild(
          element(documentRef, "p", "source-meta source-hostname", hostname)
        );
      }
      appendSnippet(card, documentRef, citation);
      return card;
    }

    if (source === "weather") {
      var weatherTitle = text(citation.title) || "天气预报";
      head.appendChild(
        externalOrText(documentRef, "span", "source-file", weatherTitle, citation.url)
      );
      card.appendChild(
        externalOrText(
          documentRef,
          "span",
          "source-provider",
          retrieval.providerLabel(citation.provider),
          citation.url
        )
      );
      appendSnippet(card, documentRef, citation);
      return card;
    }

    head.appendChild(
      element(
        documentRef,
        "span",
        "source-file",
        citation.filename || citation.title || "未知来源"
      )
    );
    appendKbFields(card, documentRef, citation);
    return card;
  }

  return Object.freeze({ createSourceCard: createSourceCard });
});
