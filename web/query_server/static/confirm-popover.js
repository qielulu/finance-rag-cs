/* Accessible, non-modal confirmation popover anchored to its trigger. */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.FinRagConfirm = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var popoverSequence = 0;

  function createConfirmPopover(options) {
    var config = options || {};
    var documentRef =
      config.documentRef || (typeof document !== "undefined" ? document : null);
    var windowRef =
      config.windowRef ||
      (documentRef && documentRef.defaultView) ||
      (typeof window !== "undefined" ? window : null);
    if (!documentRef || !documentRef.body || !windowRef) {
      throw new Error("确认气泡缺少浏览器文档环境");
    }

    var popover = null;
    var trigger = null;
    var context = null;
    var submitBusy = false;
    var confirmButton = null;
    var cancelButton = null;
    var listenersAttached = false;

    function element(tag, className, text) {
      var node = documentRef.createElement(tag);
      if (className) node.className = className;
      if (text != null) node.textContent = text;
      return node;
    }

    function position() {
      if (!popover || !trigger) return;
      var triggerRect = trigger.getBoundingClientRect();
      var popoverRect = popover.getBoundingClientRect();
      var margin = 8;
      var gap = 6;
      var left = triggerRect.right - popoverRect.width;
      left = Math.max(
        margin,
        Math.min(left, windowRef.innerWidth - popoverRect.width - margin)
      );
      var top = triggerRect.bottom + gap;
      if (top + popoverRect.height > windowRef.innerHeight - margin) {
        top = Math.max(margin, triggerRect.top - popoverRect.height - gap);
      }
      popover.style.left = Math.round(left) + "px";
      popover.style.top = Math.round(top) + "px";
    }

    function outsidePointer(event) {
      if (!popover || !trigger) return;
      if (popover.contains(event.target) || trigger.contains(event.target)) return;
      close(false);
    }

    function escapeKey(event) {
      if (event.key !== "Escape") return;
      if (typeof event.preventDefault === "function") event.preventDefault();
      close(true);
    }

    function attachListeners() {
      if (listenersAttached) return;
      documentRef.addEventListener("pointerdown", outsidePointer, true);
      documentRef.addEventListener("keydown", escapeKey, true);
      windowRef.addEventListener("resize", position);
      listenersAttached = true;
    }

    function detachListeners() {
      if (!listenersAttached) return;
      documentRef.removeEventListener("pointerdown", outsidePointer, true);
      documentRef.removeEventListener("keydown", escapeKey, true);
      windowRef.removeEventListener("resize", position);
      listenersAttached = false;
    }

    function close(restoreFocus) {
      if (!popover) return;
      detachListeners();
      if (trigger) trigger.setAttribute("aria-expanded", "false");
      if (popover.parentNode) popover.parentNode.removeChild(popover);
      var previousTrigger = trigger;
      popover = null;
      trigger = null;
      context = null;
      submitBusy = false;
      confirmButton = null;
      cancelButton = null;
      if (restoreFocus && previousTrigger && typeof previousTrigger.focus === "function") {
        previousTrigger.focus();
      }
    }

    function submitConfirmation() {
      if (submitBusy || !popover) return;
      submitBusy = true;
      confirmButton.disabled = true;
      cancelButton.disabled = true;
      confirmButton.textContent = "删除中…";
      Promise.resolve()
        .then(function () {
          return config.onConfirm(context);
        })
        .then(function () {
          close(true);
        })
        .catch(function (error) {
          if (!popover) return;
          submitBusy = false;
          confirmButton.disabled = false;
          cancelButton.disabled = false;
          confirmButton.textContent = "删除";
          if (typeof config.onError === "function") {
            config.onError(error, context);
          }
        });
    }

    function open(newTrigger, newContext) {
      if (!newTrigger) return;
      if (popover && trigger === newTrigger) {
        close(true);
        return;
      }
      close(false);

      trigger = newTrigger;
      context = newContext;
      submitBusy = false;
      popoverSequence += 1;
      var textId = "conversation-confirm-text-" + popoverSequence;
      popover = element("div", "conversation-confirm");
      popover.id = "conversation-confirm-" + popoverSequence;
      popover.setAttribute("role", "dialog");
      popover.setAttribute("aria-modal", "false");
      popover.setAttribute("aria-describedby", textId);

      var message = element(
        "p",
        "conversation-confirm-text",
        "确定删除该会话？"
      );
      message.id = textId;
      popover.appendChild(message);

      var actions = element("div", "conversation-confirm-actions");
      cancelButton = element(
        "button",
        "conversation-confirm-cancel",
        "取消"
      );
      cancelButton.type = "button";
      cancelButton.addEventListener("click", function () {
        close(true);
      });
      confirmButton = element(
        "button",
        "conversation-confirm-delete",
        "删除"
      );
      confirmButton.type = "button";
      confirmButton.addEventListener("click", submitConfirmation);
      actions.appendChild(cancelButton);
      actions.appendChild(confirmButton);
      popover.appendChild(actions);

      documentRef.body.appendChild(popover);
      trigger.setAttribute("aria-expanded", "true");
      trigger.setAttribute("aria-controls", popover.id);
      position();
      attachListeners();
      cancelButton.focus();
    }

    return {
      open: open,
      close: close,
      isOpen: function () {
        return Boolean(popover);
      },
    };
  }

  return Object.freeze({
    createConfirmPopover: createConfirmPopover,
  });
});
