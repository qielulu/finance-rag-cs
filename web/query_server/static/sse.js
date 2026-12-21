/* Incremental Server-Sent Events frame parser for fetch + ReadableStream.
 * TextDecoder remains the caller's responsibility so UTF-8 can span chunks.
 */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.FinRagSSE = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function parseFrame(frame) {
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

  function Parser(onFrame) {
    if (!(this instanceof Parser)) return new Parser(onFrame);
    this._onFrame = typeof onFrame === "function" ? onFrame : function () {};
    this._buffer = "";
  }

  Parser.prototype._emit = function (frame) {
    var parsed = parseFrame(frame);
    if (parsed) this._onFrame(parsed);
  };

  Parser.prototype._drain = function (flush) {
    var boundary = /\r?\n\r?\n/.exec(this._buffer);
    while (boundary) {
      var frame = this._buffer.slice(0, boundary.index);
      this._buffer = this._buffer.slice(boundary.index + boundary[0].length);
      this._emit(frame);
      boundary = /\r?\n\r?\n/.exec(this._buffer);
    }
    if (flush && this._buffer.trim()) {
      var remaining = this._buffer;
      this._buffer = "";
      this._emit(remaining);
    }
  };

  Parser.prototype.feed = function (chunk) {
    this._buffer += String(chunk == null ? "" : chunk);
    this._drain(false);
    return this;
  };

  Parser.prototype.finish = function () {
    this._drain(true);
    return this;
  };

  return Object.freeze({
    Parser: Parser,
    parseFrame: parseFrame,
  });
});
