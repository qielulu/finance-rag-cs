/* Lightweight Markdown renderer built exclusively with DOM nodes and textContent.
 * It never accepts raw HTML and therefore cannot execute markup from messages.
 */
(function (global) {
  "use strict";

  function appendInline(parent, source, options, documentRef) {
    var pattern = /\[(\d+)\]|`([^`\n]+)`|\*\*([\s\S]+?)\*\*/g;
    var cursor = 0;
    var match;
    var citationIndexes = options && options.citationIndexes;

    while ((match = pattern.exec(source)) !== null) {
      if (match.index > cursor) {
        parent.appendChild(documentRef.createTextNode(source.slice(cursor, match.index)));
      }
      if (match[1]) {
        if (
          options &&
          options.enableCitations &&
          citationIndexes &&
          citationIndexes.has(match[1])
        ) {
          var chip = documentRef.createElement("button");
          chip.type = "button";
          chip.className = "cite-chip";
          chip.dataset.index = match[1];
          chip.textContent = "[" + match[1] + "]";
          chip.setAttribute("aria-label", "查看参考来源 " + match[1]);
          parent.appendChild(chip);
        } else {
          parent.appendChild(documentRef.createTextNode(match[0]));
        }
      } else if (match[2]) {
        var code = documentRef.createElement("code");
        code.textContent = match[2];
        parent.appendChild(code);
      } else {
        var strong = documentRef.createElement("strong");
        appendInline(strong, match[3], options, documentRef);
        parent.appendChild(strong);
      }
      cursor = pattern.lastIndex;
    }

    if (cursor < source.length) {
      parent.appendChild(documentRef.createTextNode(source.slice(cursor)));
    }
  }

  function isBlockStart(line) {
    return (
      /^\s*```/.test(line) ||
      /^#{1,6}\s+/.test(line) ||
      /^\s*>\s?/.test(line) ||
      /^\s*[-*+]\s+/.test(line) ||
      /^\s*\d+\.\s+/.test(line)
    );
  }

  function render(source, options, documentRef) {
    var doc = documentRef || global.document;
    var opts = options || {};
    var fragment = doc.createDocumentFragment();
    var lines = String(source == null ? "" : source).replace(/\r\n?/g, "\n").split("\n");
    var index = 0;

    while (index < lines.length) {
      var line = lines[index];
      if (!line.trim()) {
        index += 1;
        continue;
      }

      if (/^\s*```/.test(line)) {
        index += 1;
        var codeLines = [];
        while (index < lines.length && !/^\s*```\s*$/.test(lines[index])) {
          codeLines.push(lines[index]);
          index += 1;
        }
        if (index < lines.length) {
          index += 1;
        }
        var pre = doc.createElement("pre");
        var codeBlock = doc.createElement("code");
        codeBlock.textContent = codeLines.join("\n");
        pre.appendChild(codeBlock);
        fragment.appendChild(pre);
        continue;
      }

      var heading = /^(#{1,6})\s+(.+)$/.exec(line);
      if (heading) {
        var headingNode = doc.createElement("h" + heading[1].length);
        appendInline(headingNode, heading[2], opts, doc);
        fragment.appendChild(headingNode);
        index += 1;
        continue;
      }

      if (/^\s*>\s?/.test(line)) {
        var quote = doc.createElement("blockquote");
        var quoteFirst = true;
        while (index < lines.length && /^\s*>\s?/.test(lines[index])) {
          if (!quoteFirst) {
            quote.appendChild(doc.createElement("br"));
          }
          appendInline(quote, lines[index].replace(/^\s*>\s?/, ""), opts, doc);
          quoteFirst = false;
          index += 1;
        }
        fragment.appendChild(quote);
        continue;
      }

      var unordered = /^\s*[-*+]\s+(.+)$/.exec(line);
      var ordered = /^\s*\d+\.\s+(.+)$/.exec(line);
      if (unordered || ordered) {
        var isOrdered = Boolean(ordered);
        var list = doc.createElement(isOrdered ? "ol" : "ul");
        var itemPattern = isOrdered ? /^\s*\d+\.\s+(.+)$/ : /^\s*[-*+]\s+(.+)$/;
        while (index < lines.length) {
          var item = itemPattern.exec(lines[index]);
          if (!item) {
            break;
          }
          var listItem = doc.createElement("li");
          appendInline(listItem, item[1], opts, doc);
          list.appendChild(listItem);
          index += 1;
        }
        fragment.appendChild(list);
        continue;
      }

      var paragraph = doc.createElement("p");
      var paragraphFirst = true;
      while (index < lines.length && lines[index].trim()) {
        if (!paragraphFirst && isBlockStart(lines[index])) {
          break;
        }
        if (!paragraphFirst) {
          paragraph.appendChild(doc.createElement("br"));
        }
        appendInline(paragraph, lines[index], opts, doc);
        paragraphFirst = false;
        index += 1;
      }
      fragment.appendChild(paragraph);
    }

    return fragment;
  }

  global.FinRagMarkdown = Object.freeze({ render: render });
})(window);

