/* E Fund import page logic. All dynamic content is rendered via textContent/createElement. */
(function () {
  "use strict";

  var MAX_FILES = 10;
  var MAX_FILE_BYTES = 20 * 1024 * 1024;
  var MAX_PASTE_CHARS = 200000;
  var MAX_FILENAME_LEN = 120;
  var ALLOWED_EXT = ["pdf", "docx", "doc", "md", "txt"];
  var LIST_PAGE_SIZE = 20;
  var CHUNK_PAGE_SIZE = 20;
  var POLL_INTERVAL_MS = 1000;
  var POLL_STOP_STATUSES = { completed: true, failed: true };
  var ACTIVE_DOC_STATUSES = {
    queued: true,
    converting: true,
    cleaning: true,
    metadata: true,
    chunking: true,
    embedding: true,
    indexing: true,
  };

  var STEPS = [
    { stage: "converting", label: "MinerU 解析" },
    { stage: "cleaning", label: "清洗" },
    { stage: "metadata", label: "元数据" },
    { stage: "chunking", label: "分块" },
    { stage: "embedding", label: "向量化" },
    { stage: "indexing", label: "入库" },
  ];

  var TASK_STATUS_LABELS = {
    queued: "排队中",
    running: "进行中",
    completed: "已完成",
    failed: "失败",
  };

  var TASK_STATUS_CLASSES = {
    queued: "badge-queued",
    running: "badge-info",
    completed: "badge-success",
    failed: "badge-danger",
  };

  var DOC_STATUS_LABELS = {
    queued: "排队中",
    converting: "MinerU 解析中",
    cleaning: "清洗中",
    metadata: "元数据抽取中",
    chunking: "分块中",
    embedding: "向量化中",
    indexing: "入库中",
    completed: "已完成",
    failed: "失败",
  };

  var SOURCE_TYPE_LABELS = {
    fund_prospectus: "基金招募说明书",
    fund_summary: "基金产品资料概要",
    fund_contract: "基金合同",
    periodic_report: "定期报告",
    wealth_manual: "理财产品说明书",
    risk_disclosure: "风险揭示书",
    other: "其他",
  };

  var state = {
    user: null,
    pendingFiles: [],
    uploadSubmitting: false,
    pasteSubmitting: false,
    tasks: new Map(),
    list: { page: 1, pageSize: LIST_PAGE_SIZE, total: 0, q: "", status: "", items: [] },
    detail: {
      docId: null,
      document: null,
      chunksPage: 1,
      chunksPageSize: CHUNK_PAGE_SIZE,
      chunksTotal: 0,
    },
  };

  var pendingSeq = 0;
  var searchTimer = null;
  var deleteConfirmState = {
    anchor: null,
    docId: null,
    filename: null,
    busy: false,
  };

  var els = {
    retrievalLink: document.getElementById("retrieval-link"),
    userLabel: document.getElementById("user-label"),
    logoutBtn: document.getElementById("logout-btn"),
    tabUpload: document.getElementById("tab-upload"),
    tabPaste: document.getElementById("tab-paste"),
    panelUpload: document.getElementById("panel-upload"),
    panelPaste: document.getElementById("panel-paste"),
    dropzone: document.getElementById("dropzone"),
    fileInput: document.getElementById("file-input"),
    uploadErrors: document.getElementById("upload-errors"),
    pendingWrap: document.getElementById("pending-wrap"),
    pendingCount: document.getElementById("pending-count"),
    pendingList: document.getElementById("pending-list"),
    uploadBtn: document.getElementById("upload-btn"),
    pasteFilename: document.getElementById("paste-filename"),
    pasteContent: document.getElementById("paste-content"),
    pasteCount: document.getElementById("paste-count"),
    pasteMax: document.getElementById("paste-max"),
    pasteBtn: document.getElementById("paste-btn"),
    progressCard: document.getElementById("progress-card"),
    progressEmpty: document.getElementById("progress-empty"),
    progressSummary: document.getElementById("progress-summary"),
    progressList: document.getElementById("progress-list"),
    searchInput: document.getElementById("search-input"),
    statusFilter: document.getElementById("status-filter"),
    refreshBtn: document.getElementById("refresh-btn"),
    tableWrap: document.getElementById("table-wrap"),
    docTbody: document.getElementById("doc-tbody"),
    listLoading: document.getElementById("list-loading"),
    emptyState: document.getElementById("empty-state"),
    listError: document.getElementById("list-error"),
    listErrorText: document.getElementById("list-error-text"),
    listRetryBtn: document.getElementById("list-retry-btn"),
    listStats: document.getElementById("list-stats"),
    pageTotal: document.getElementById("page-total"),
    prevPage: document.getElementById("prev-page"),
    nextPage: document.getElementById("next-page"),
    pageInfo: document.getElementById("page-info"),
    detailModal: document.getElementById("detail-modal"),
    detailBackdrop: document.getElementById("detail-backdrop"),
    detailTitle: document.getElementById("detail-title"),
    detailStatus: document.getElementById("detail-status"),
    detailCloseX: document.getElementById("detail-close-x"),
    detailMeta: document.getElementById("detail-meta"),
    detailError: document.getElementById("detail-error"),
    detailMd: document.getElementById("detail-md"),
    detailMdEmpty: document.getElementById("detail-md-empty"),
    detailChunkTotal: document.getElementById("detail-chunk-total"),
    detailChunks: document.getElementById("detail-chunks"),
    detailChunksEmpty: document.getElementById("detail-chunks-empty"),
    chunkPrev: document.getElementById("chunk-prev"),
    chunkNext: document.getElementById("chunk-next"),
    chunkPageInfo: document.getElementById("chunk-page-info"),
    detailReimport: document.getElementById("detail-reimport"),
    detailDelete: document.getElementById("detail-delete"),
    detailClose: document.getElementById("detail-close"),
    confirmPopover: document.getElementById("confirm-popover"),
    confirmMessage: document.getElementById("confirm-message"),
    confirmCancel: document.getElementById("confirm-cancel"),
    confirmOk: document.getElementById("confirm-ok"),
    toastContainer: document.getElementById("toast-container"),
  };

  function ApiFailure(message, status, data) {
    this.name = "ApiFailure";
    this.message = message;
    this.status = status;
    this.data = data;
  }
  ApiFailure.prototype = Object.create(Error.prototype);
  ApiFailure.prototype.constructor = ApiFailure;

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function pad2(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function formatSize(bytes) {
    var num = Number(bytes);
    if (bytes === null || bytes === undefined || isNaN(num)) return "—";
    if (num < 1024) return num + " B";
    if (num < 1024 * 1024) return (num / 1024).toFixed(1) + " KB";
    return (num / (1024 * 1024)).toFixed(1) + " MB";
  }

  function formatLocalTime(iso) {
    if (!iso) return "—";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    return (
      d.getFullYear() +
      "-" +
      pad2(d.getMonth() + 1) +
      "-" +
      pad2(d.getDate()) +
      " " +
      pad2(d.getHours()) +
      ":" +
      pad2(d.getMinutes())
    );
  }

  function sourceTypeLabel(value) {
    if (!value) return "—";
    return SOURCE_TYPE_LABELS[value] || String(value);
  }

  function taskStatusLabel(status) {
    return TASK_STATUS_LABELS[status] || status || "未知";
  }

  function taskStatusClass(status) {
    return TASK_STATUS_CLASSES[status] || "badge-queued";
  }

  function docStatusLabel(status) {
    return DOC_STATUS_LABELS[status] || status || "未知";
  }

  function docStatusClass(status) {
    if (status === "completed") return "badge-success";
    if (status === "failed") return "badge-danger";
    if (status === "queued") return "badge-queued";
    return "badge-info";
  }

  function setBadge(node, label, cls) {
    node.className = "badge " + (cls || "badge-queued");
    node.textContent = label || "";
  }

  function apiJson(url, options) {
    var opts = options || {};
    if (!opts.credentials) opts.credentials = "same-origin";
    return fetch(url, opts).then(
      function (res) {
        if (res.status === 401) {
          window.location.href = "/login";
          throw new ApiFailure("未登录或登录已过期", 401, null);
        }
        return res
          .json()
          .catch(function () {
            return null;
          })
          .then(function (data) {
            if (!res.ok) {
              var detail =
                data && typeof data.detail === "string"
                  ? data.detail
                  : "请求失败，请稍后重试";
              throw new ApiFailure(detail, res.status, data);
            }
            return data || {};
          });
      },
      function () {
        throw new ApiFailure("网络异常，请稍后重试", 0, null);
      }
    );
  }

  function showToast(message, type) {
    var isError = type === "error";
    var box = el("div", "toast" + (isError ? " error" : ""));
    box.setAttribute("role", isError ? "alert" : "status");
    var msg = el("div", "toast-msg", message === null || message === undefined ? "" : message);
    box.appendChild(msg);
    var timer = null;
    function hide() {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      if (box.parentNode) box.parentNode.removeChild(box);
    }
    if (isError) {
      var closeBtn = el("button", "toast-close", "×");
      closeBtn.type = "button";
      closeBtn.setAttribute("aria-label", "关闭提示");
      closeBtn.addEventListener("click", hide);
      box.appendChild(closeBtn);
    }
    els.toastContainer.appendChild(box);
    timer = window.setTimeout(hide, 3000);
  }

  // ------------------------------------------------------------ tabs
  function switchTab(tab) {
    var isUpload = tab !== "paste";
    els.tabUpload.classList.toggle("active", isUpload);
    els.tabPaste.classList.toggle("active", !isUpload);
    els.tabUpload.setAttribute("aria-selected", isUpload ? "true" : "false");
    els.tabPaste.setAttribute("aria-selected", isUpload ? "false" : "true");
    els.panelUpload.hidden = !isUpload;
    els.panelPaste.hidden = isUpload;
  }

  // ------------------------------------------------------------ pending files
  function normalizeName(name) {
    var s = name === null || name === undefined ? "" : String(name);
    if (s.normalize) s = s.normalize("NFKC");
    return s.trim().toLowerCase().replace(/\s+/g, " ");
  }

  function clearUploadErrors() {
    els.uploadErrors.replaceChildren();
    els.uploadErrors.hidden = true;
  }

  function showUploadErrors(errors) {
    els.uploadErrors.replaceChildren();
    if (!errors || !errors.length) {
      els.uploadErrors.hidden = true;
      return;
    }
    errors.forEach(function (err) {
      var row = el("div", "form-error-item");
      var filename = err && err.filename ? String(err.filename) : "";
      var reason = err && err.reason ? String(err.reason) : "校验失败";
      row.textContent = filename ? filename + "：" + reason : reason;
      els.uploadErrors.appendChild(row);
    });
    els.uploadErrors.hidden = false;
  }

  function addFiles(fileList) {
    clearUploadErrors();
    var files = Array.prototype.slice.call(fileList || []);
    if (!files.length) return;
    var errors = [];
    files.forEach(function (file) {
      var rawName = file && file.name ? String(file.name) : "";
      var name = rawName.replace(/\\/g, "/").split("/").pop().trim();
      if (!name) {
        errors.push({ filename: rawName, reason: "文件名不能为空" });
        return;
      }
      if (name.length > MAX_FILENAME_LEN) {
        errors.push({ filename: name, reason: "文件名过长（最多 " + MAX_FILENAME_LEN + " 字符）" });
        return;
      }
      var ext = name.indexOf(".") >= 0 ? name.split(".").pop().toLowerCase() : "";
      if (ALLOWED_EXT.indexOf(ext) < 0) {
        errors.push({ filename: name, reason: "不支持的文件类型，仅支持 .pdf / .docx / .doc / .md / .txt" });
        return;
      }
      if (!file.size) {
        errors.push({ filename: name, reason: "文件内容为空" });
        return;
      }
      if (file.size > MAX_FILE_BYTES) {
        errors.push({ filename: name, reason: "文件超过 20MB 限制" });
        return;
      }
      if (state.pendingFiles.length >= MAX_FILES) {
        errors.push({ filename: name, reason: "一次最多上传 " + MAX_FILES + " 个文件" });
        return;
      }
      var norm = normalizeName(name);
      var duplicated = state.pendingFiles.some(function (item) {
        return item.norm === norm;
      });
      if (duplicated) {
        errors.push({ filename: name, reason: "同一批中存在同名文件：" + name });
        return;
      }
      state.pendingFiles.push({
        id: ++pendingSeq,
        file: file,
        name: name,
        size: file.size,
        norm: norm,
      });
    });
    if (errors.length) {
      showUploadErrors(errors);
      errors.forEach(function (err) {
        showToast((err.filename ? err.filename + "：" : "") + err.reason, "error");
      });
    }
    renderPending();
    if (files.length) switchTab("upload");
  }

  function removePending(id) {
    state.pendingFiles = state.pendingFiles.filter(function (item) {
      return item.id !== id;
    });
    renderPending();
  }

  function renderPending() {
    els.pendingList.replaceChildren();
    state.pendingFiles.forEach(function (item) {
      var li = el("li", "pending-item");
      var info = el("div", "pending-info");
      var nameNode = el("span", "pending-name", item.name);
      nameNode.title = item.name;
      info.appendChild(nameNode);
      info.appendChild(el("span", "pending-size", formatSize(item.size)));
      var removeBtn = el("button", "icon-btn", "×");
      removeBtn.type = "button";
      removeBtn.setAttribute("aria-label", "移除 " + item.name);
      removeBtn.addEventListener("click", function () {
        removePending(item.id);
      });
      li.appendChild(info);
      li.appendChild(removeBtn);
      els.pendingList.appendChild(li);
    });
    var count = state.pendingFiles.length;
    els.pendingWrap.hidden = count === 0;
    els.pendingCount.textContent = count ? count + " / " + MAX_FILES : "";
    els.uploadBtn.disabled = count === 0 || state.uploadSubmitting;
    els.uploadBtn.textContent = state.uploadSubmitting ? "导入中…" : "开始导入";
  }

  function submitUpload() {
    if (state.uploadSubmitting || state.pendingFiles.length === 0) return;
    clearUploadErrors();
    state.uploadSubmitting = true;
    renderPending();
    var form = new FormData();
    state.pendingFiles.forEach(function (item) {
      form.append("files", item.file, item.name);
    });
    apiJson("/api/documents/upload", { method: "POST", body: form })
      .then(function (data) {
        var items = data && Array.isArray(data.items) ? data.items : [];
        state.pendingFiles = [];
        renderPending();
        items.forEach(function (item) {
          addTask({
            task_id: item.task_id,
            doc_id: item.doc_id,
            filename: item.filename,
            status: item.status || "queued",
          });
        });
        showToast("已提交 " + items.length + " 个文件，开始导入", "success");
        loadDocuments();
      })
      .catch(function (err) {
        if (err && err.status === 401) return;
        if (err && err.status === 400 && err.data && Array.isArray(err.data.errors)) {
          showUploadErrors(err.data.errors);
          showToast((err.data && err.data.detail) || "文件校验失败", "error");
        } else {
          showToast((err && err.message) || "上传失败，请稍后重试", "error");
        }
      })
      .then(function () {
        state.uploadSubmitting = false;
        renderPending();
      });
  }

  // ------------------------------------------------------------ paste
  function updatePasteCounter() {
    var len = els.pasteContent.value.length;
    els.pasteCount.textContent = String(len);
    els.pasteCount.classList.toggle("over-limit", len > MAX_PASTE_CHARS);
  }

  function setPasteButton() {
    els.pasteBtn.disabled = state.pasteSubmitting;
    els.pasteBtn.textContent = state.pasteSubmitting ? "导入中…" : "导入为 Markdown";
  }

  function submitPaste() {
    if (state.pasteSubmitting) return;
    var content = els.pasteContent.value;
    var filename = els.pasteFilename.value.trim();
    if (!content.trim()) {
      showToast("粘贴内容不能为空", "error");
      return;
    }
    if (content.length > MAX_PASTE_CHARS) {
      showToast("粘贴内容过长（最多 " + MAX_PASTE_CHARS + " 字符）", "error");
      return;
    }
    state.pasteSubmitting = true;
    setPasteButton();
    var payload = { content: content };
    if (filename) payload.filename = filename;
    apiJson("/api/documents/paste", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (data) {
        els.pasteContent.value = "";
        els.pasteFilename.value = "";
        updatePasteCounter();
        addTask({
          task_id: data.task_id,
          doc_id: data.doc_id,
          filename: data.filename,
          status: data.status || "queued",
        });
        showToast("已提交，开始导入", "success");
        loadDocuments();
      })
      .catch(function (err) {
        if (err && err.status === 401) return;
        showToast((err && err.message) || "导入失败，请稍后重试", "error");
      })
      .then(function () {
        state.pasteSubmitting = false;
        setPasteButton();
      });
  }

  // ------------------------------------------------------------ progress tasks
  function stageIndexFromProgress(progress) {
    var p = Number(progress) || 0;
    if (p >= 90) return 5;
    if (p >= 55) return 4;
    if (p >= 50) return 3;
    if (p >= 40) return 2;
    if (p >= 30) return 1;
    if (p >= 10) return 0;
    return -1;
  }

  function applyStepStates(nodes, status, stage, progress) {
    var currentIdx = -1;
    for (var i = 0; i < STEPS.length; i += 1) {
      if (STEPS[i].stage === stage) {
        currentIdx = i;
        break;
      }
    }
    var failedIdx = -1;
    if (status === "failed") {
      if (stage !== "failed" && currentIdx >= 0) failedIdx = currentIdx;
      else failedIdx = stageIndexFromProgress(progress);
    }
    nodes.forEach(function (node, idx) {
      node.classList.remove("done", "current", "failed");
      node.setAttribute("data-state", "pending");
      var cls = "";
      if (status === "completed") {
        cls = "done";
      } else if (status === "failed") {
        if (failedIdx >= 0) {
          if (idx < failedIdx) cls = "done";
          else if (idx === failedIdx) cls = "failed";
        }
      } else if (status === "running") {
        if (currentIdx >= 0) {
          if (idx < currentIdx) cls = "done";
          else if (idx === currentIdx) cls = "current";
        }
      }
      if (cls) {
        node.classList.add(cls);
        node.setAttribute("data-state", cls);
      }
    });
  }

  function buildTaskCard(task) {
    var card = el("div", "task-card");
    var head = el("div", "task-head");
    var name = el("div", "task-name", task.filename);
    name.title = task.filename;
    var headRight = el("div", "task-head-right");
    var badge = el("span", "badge badge-queued", "排队中");
    var cancelBtn = el("button", "task-cancel", "取消");
    cancelBtn.type = "button";
    cancelBtn.setAttribute("aria-label", "取消任务");
    cancelBtn.title = "取消任务";
    cancelBtn.addEventListener("click", function () {
      removeTask(task);
    });
    headRight.appendChild(badge);
    headRight.appendChild(cancelBtn);
    head.appendChild(name);
    head.appendChild(headRight);

    var progressRow = el("div", "task-progress-row");
    var stepsEl = el("div", "task-steps");
    stepsEl.setAttribute("role", "progressbar");
    stepsEl.setAttribute("aria-valuemin", "0");
    stepsEl.setAttribute("aria-valuemax", "100");
    stepsEl.setAttribute("aria-valuenow", "0");
    var stepNodes = STEPS.map(function (step, idx) {
      var wrap = el("div", "task-step");
      wrap.setAttribute("data-state", "pending");
      wrap.setAttribute("data-stage", step.stage);
      wrap.title = step.label;
      wrap.appendChild(el("span", "task-step-fill"));
      wrap.appendChild(el("span", "task-step-label", step.label));
      stepsEl.appendChild(wrap);
      return wrap;
    });
    var statusText = el("div", "task-status-text");
    var percent = el("div", "task-percent", "0%");
    progressRow.appendChild(stepsEl);
    progressRow.appendChild(statusText);
    progressRow.appendChild(percent);

    var errorBox = el("div", "task-error");
    errorBox.hidden = true;
    var errorText = el("div", "task-error-text");
    var errorCode = el("div", "task-error-code");
    errorBox.appendChild(errorText);
    errorBox.appendChild(errorCode);

    card.appendChild(head);
    card.appendChild(progressRow);
    card.appendChild(errorBox);

    task.elements = {
      card: card,
      badge: badge,
      cancelBtn: cancelBtn,
      steps: stepNodes,
      stepsEl: stepsEl,
      statusText: statusText,
      percent: percent,
      errorBox: errorBox,
      errorText: errorText,
      errorCode: errorCode,
    };
    return card;
  }

  function applyTaskView(task, data) {
    var status = data.status || "queued";
    var stage = data.stage || "queued";
    var progress = clamp(Number(data.progress) || 0, 0, 100);
    var message = data.message || "";
    task.status = status;
    task.stage = stage;
    task.progress = progress;
    task.message = message;
    task.error = data.error || null;
    var e = task.elements;
    if (!e) return;
    setBadge(e.badge, taskStatusLabel(status), taskStatusClass(status));
    e.stepsEl.setAttribute("aria-valuenow", String(progress));
    e.percent.textContent = progress + "%";
    var statusMessage = message || (status === "queued" ? "排队中" : "");
    e.statusText.textContent = statusMessage;
    e.statusText.title = statusMessage;
    e.card.classList.toggle("is-completed", status === "completed");
    e.card.classList.toggle("is-failed", status === "failed");
    applyStepStates(e.steps, status, stage, progress);
    if (status === "failed" && data.error) {
      e.errorBox.hidden = false;
      e.errorText.textContent = data.error.message ? String(data.error.message) : "导入失败";
      e.errorCode.textContent = data.error.code ? "错误码：" + String(data.error.code) : "";
    } else {
      e.errorBox.hidden = true;
      e.errorText.textContent = "";
      e.errorCode.textContent = "";
    }
    var isTerminal = status === "completed" || status === "failed";
    e.cancelBtn.textContent = isTerminal ? "关闭" : "取消";
    e.cancelBtn.setAttribute("aria-label", isTerminal ? "关闭任务" : "取消任务");
    e.cancelBtn.title = isTerminal ? "关闭任务" : "取消任务";
  }

  function updateProgressVisibility() {
    var count = state.tasks.size;
    els.progressCard.hidden = false;
    els.progressEmpty.hidden = count > 0;
    els.progressSummary.textContent = count ? "共 " + count + " 个任务" : "";
  }

  function addTask(info) {
    if (!info || !info.task_id) return;
    if (state.tasks.has(info.task_id)) return;
    var task = {
      taskId: info.task_id,
      docId: info.doc_id || null,
      filename: info.filename || "未知文件",
      status: info.status || "queued",
      stage: "queued",
      progress: 0,
      message: "",
      error: null,
      terminal: false,
      timer: null,
      polling: false,
      elements: null,
    };
    var card = buildTaskCard(task);
    els.progressList.prepend(card);
    state.tasks.set(task.taskId, task);
    applyTaskView(task, {
      status: task.status,
      stage: "queued",
      progress: 0,
      message: task.status === "queued" ? "排队中" : "",
      error: null,
    });
    updateProgressVisibility();
    if (POLL_STOP_STATUSES[task.status]) {
      task.terminal = true;
    } else {
      task.timer = window.setInterval(function () {
        pollTask(task);
      }, POLL_INTERVAL_MS);
    }
  }

  function removeTask(task) {
    if (!task) return;
    if (task.timer) {
      clearInterval(task.timer);
      task.timer = null;
    }
    if (task.elements && task.elements.card && task.elements.card.parentNode) {
      task.elements.card.parentNode.removeChild(task.elements.card);
    }
    state.tasks.delete(task.taskId);
    updateProgressVisibility();
  }

  function finalizeTask(task, data) {
    if (task.terminal) return;
    task.terminal = true;
    if (task.timer) {
      clearInterval(task.timer);
      task.timer = null;
    }
    applyTaskView(task, data);
    if (data && data.status === "completed") {
      showToast("《" + task.filename + "》导入完成", "success");
    } else {
      var detail =
        data && data.error && data.error.message ? data.error.message : "导入失败";
      showToast("《" + task.filename + "》导入失败：" + detail, "error");
    }
    loadDocuments();
  }

  function pollTask(task) {
    if (!task || task.terminal || task.polling) return;
    task.polling = true;
    fetch("/api/tasks/" + encodeURIComponent(task.taskId), { credentials: "same-origin" })
      .then(function (res) {
        if (res.status === 401) {
          window.location.href = "/login";
          return null;
        }
        return res
          .json()
          .catch(function () {
            return {};
          })
          .then(function (data) {
            return { res: res, data: data };
          });
      })
      .then(function (result) {
        if (!result) return;
        var res = result.res;
        var data = result.data || {};
        if (!res.ok) {
          if (res.status === 404) {
            finalizeTask(task, {
              status: "failed",
              stage: "failed",
              progress: task.progress || 0,
              message: "导入失败",
              error: {
                code: "TASK_NOT_FOUND",
                message: typeof data.detail === "string" ? data.detail : "任务不存在",
              },
            });
          }
          return;
        }
        if (POLL_STOP_STATUSES[data.status]) finalizeTask(task, data);
        else applyTaskView(task, data);
      })
      .catch(function () {
        // transient network error: keep polling silently
      })
      .then(function () {
        task.polling = false;
      });
  }

  // ------------------------------------------------------------ document list
  function buildActionButton(label, className, handler) {
    var btn = el("button", className, label);
    btn.type = "button";
    btn.addEventListener("click", handler);
    return btn;
  }

  function makeTextCell(text, className) {
    var value = text === null || text === undefined || text === "" ? "—" : String(text);
    var td = el("td", className || "", value);
    td.title = value;
    return td;
  }

  function makeBadgeCell(label, badgeClass) {
    var td = el("td", "badge-cell");
    var badge = el("span", "badge " + (badgeClass || "badge-neutral"), label || "—");
    td.appendChild(badge);
    td.title = label || "—";
    return td;
  }

  function buildDocRow(doc) {
    var tr = el("tr");
    var tdName = el("td", "filename-td");
    var nameSpan = el("span", "filename-cell", doc.filename || "—");
    nameSpan.title = doc.filename || "";
    tdName.title = doc.filename || "";
    tdName.appendChild(nameSpan);
    tr.appendChild(tdName);
    tr.appendChild(makeTextCell(doc.product_name || "—", "product-cell"));
    tr.appendChild(makeBadgeCell(doc.product_type || "—", "badge-neutral"));
    tr.appendChild(makeBadgeCell(doc.risk_level || "—", "badge-neutral"));
    tr.appendChild(
      makeBadgeCell(docStatusLabel(doc.status), docStatusClass(doc.status))
    );
    tr.appendChild(
      makeTextCell(
        String(
          doc.chunk_count === null || doc.chunk_count === undefined
            ? 0
            : doc.chunk_count
        ),
        "num-cell"
      )
    );
    tr.appendChild(makeTextCell(formatLocalTime(doc.updated_at), "time-cell"));

    var tdActions = el("td", "actions-cell");
    var actions = el("div", "row-actions");
    var viewBtn = buildActionButton("查看", "btn btn-xs", function () {
      openDetail(doc.doc_id);
    });
    var reimportBtn = buildActionButton("重新导入", "btn btn-xs", function () {
      reimportDocument(doc.doc_id, doc.filename);
    });
    var deleteBtn = buildActionButton("删除", "btn btn-xs btn-danger", function () {
      deleteDocumentItem(doc.doc_id, doc.filename, deleteBtn);
    });
    if (ACTIVE_DOC_STATUSES[doc.status]) {
      var tip = "文档正在导入中，请稍后再试";
      reimportBtn.disabled = true;
      deleteBtn.disabled = true;
      reimportBtn.title = tip;
      deleteBtn.title = tip;
    }
    actions.appendChild(viewBtn);
    actions.appendChild(reimportBtn);
    actions.appendChild(deleteBtn);
    tdActions.appendChild(actions);
    tr.appendChild(tdActions);
    return tr;
  }

  function showListState(kind, message) {
    els.tableWrap.hidden = true;
    els.listLoading.hidden = true;
    els.emptyState.hidden = true;
    els.listError.hidden = true;
    if (kind === "loading") {
      els.listLoading.hidden = false;
      els.listStats.textContent = "加载中…";
      els.pageTotal.textContent = "加载中…";
    } else if (kind === "empty") {
      els.emptyState.hidden = false;
    } else if (kind === "error") {
      els.listError.hidden = false;
      els.listErrorText.textContent = message || "加载文档列表失败";
      els.listStats.textContent = "加载失败";
      els.pageTotal.textContent = "加载失败";
    }
  }

  function hideListState() {
    els.listLoading.hidden = true;
    els.emptyState.hidden = true;
    els.listError.hidden = true;
    els.tableWrap.hidden = false;
  }

  function renderDocuments() {
    els.docTbody.replaceChildren();
    var items = state.list.items;
    items.forEach(function (doc) {
      els.docTbody.appendChild(buildDocRow(doc));
    });
    var isEmpty = items.length === 0;
    var totalPages = Math.max(1, Math.ceil(state.list.total / (state.list.pageSize || LIST_PAGE_SIZE)));
    els.pageInfo.textContent = "第 " + state.list.page + " / " + totalPages + " 页";
    els.pageTotal.textContent = "共 " + state.list.total + " 条";
    els.listStats.textContent = "共 " + state.list.total + " 条";
    els.prevPage.disabled = state.list.page <= 1;
    els.nextPage.disabled = state.list.page >= totalPages;
    if (isEmpty) showListState("empty");
    else hideListState();
  }

  function loadDocuments() {
    var params = new URLSearchParams();
    params.set("page", String(state.list.page));
    params.set("page_size", String(LIST_PAGE_SIZE));
    if (state.list.q) params.set("q", state.list.q);
    if (state.list.status) params.set("status", state.list.status);
    var hasItems = state.list.items && state.list.items.length > 0;
    if (!hasItems) showListState("loading");
    els.refreshBtn.disabled = true;
    return apiJson("/api/documents?" + params.toString())
      .then(function (data) {
        var items = data && Array.isArray(data.items) ? data.items : [];
        var total = Number(data.total) || 0;
        var page = Number(data.page) || state.list.page;
        var pageSize = Number(data.page_size) || LIST_PAGE_SIZE;
        var maxPage = Math.max(1, Math.ceil(total / pageSize));
        if (page > maxPage) {
          state.list.page = maxPage;
          return loadDocuments();
        }
        state.list.page = page;
        state.list.pageSize = pageSize;
        state.list.total = total;
        state.list.items = items;
        renderDocuments();
        return null;
      })
      .catch(function (err) {
        els.refreshBtn.disabled = false;
        if (err && err.status === 401) return;
        var message = (err && err.message) || "加载文档列表失败";
        showListState("error", message);
        showToast(message, "error");
      })
      .then(function () {
        els.refreshBtn.disabled = false;
      });
  }

  function applySearch() {
    var q = els.searchInput.value.trim();
    if (q === state.list.q) return;
    state.list.q = q;
    state.list.page = 1;
    loadDocuments();
  }

  function reimportDocument(docId, filename) {
    apiJson("/api/documents/" + encodeURIComponent(docId) + "/reimport", { method: "POST" })
      .then(function (data) {
        addTask({
          task_id: data.task_id,
          doc_id: data.doc_id || docId,
          filename: filename,
          status: data.status || "queued",
        });
        showToast("《" + filename + "》已开始重新导入", "success");
        if (state.detail.docId === docId) closeDetail();
        loadDocuments();
      })
      .catch(function (err) {
        if (err && err.status === 401) return;
        showToast((err && err.message) || "重新导入失败，请稍后重试", "error");
      });
  }

  function closeConfirmPopover() {
    if (els.confirmPopover.hidden) return;
    els.confirmPopover.hidden = true;
    els.confirmPopover.style.top = "";
    els.confirmPopover.style.left = "";
    els.confirmPopover.style.visibility = "";
    els.confirmOk.disabled = false;
    els.confirmCancel.disabled = false;
    els.confirmOk.textContent = "确定删除";
    deleteConfirmState.anchor = null;
    deleteConfirmState.docId = null;
    deleteConfirmState.filename = null;
    deleteConfirmState.busy = false;
  }

  function positionConfirmPopover(anchor) {
    els.confirmPopover.hidden = false;
    els.confirmPopover.style.visibility = "hidden";
    els.confirmPopover.style.top = "0px";
    els.confirmPopover.style.left = "0px";
    var rect = anchor.getBoundingClientRect();
    var pop = els.confirmPopover.getBoundingClientRect();
    var margin = 8;
    var width = pop.width || 300;
    var height = pop.height || 120;
    var left = rect.right - width;
    if (left < margin) left = margin;
    if (left + width > window.innerWidth - margin) {
      left = Math.max(margin, window.innerWidth - margin - width);
    }
    var top = rect.bottom + margin;
    if (top + height > window.innerHeight - margin) {
      top = rect.top - margin - height;
      if (top < margin) top = margin;
    }
    els.confirmPopover.style.left = Math.round(left) + "px";
    els.confirmPopover.style.top = Math.round(top) + "px";
    els.confirmPopover.style.visibility = "visible";
  }

  function openDeleteConfirm(docId, filename, anchor) {
    if (!anchor) return;
    if (!els.confirmPopover.hidden) closeConfirmPopover();
    deleteConfirmState.anchor = anchor;
    deleteConfirmState.docId = docId;
    deleteConfirmState.filename = filename;
    deleteConfirmState.busy = false;
    els.confirmMessage.textContent =
      "确定删除《" +
      filename +
      "》？将同时清除其分块、向量与文件，不可恢复。";
    els.confirmOk.textContent = "确定删除";
    els.confirmOk.disabled = false;
    els.confirmCancel.disabled = false;
    positionConfirmPopover(anchor);
    try {
      els.confirmCancel.focus({ preventScroll: true });
    } catch (err) {
      // older browsers ignore focus options
    }
  }

  function confirmDeleteDocument() {
    if (deleteConfirmState.busy || !deleteConfirmState.docId) return;
    var docId = deleteConfirmState.docId;
    var filename = deleteConfirmState.filename;
    deleteConfirmState.busy = true;
    els.confirmOk.disabled = true;
    els.confirmCancel.disabled = true;
    els.confirmOk.textContent = "删除中…";
    apiJson("/api/documents/" + encodeURIComponent(docId), { method: "DELETE" })
      .then(function () {
        closeConfirmPopover();
        showToast("已删除《" + filename + "》", "success");
        if (state.detail.docId === docId) closeDetail();
        loadDocuments();
      })
      .catch(function (err) {
        if (err && err.status === 401) {
          closeConfirmPopover();
          return;
        }
        showToast((err && err.message) || "删除失败，请稍后重试", "error");
        if (err && err.status === 404) {
          closeConfirmPopover();
          loadDocuments();
          return;
        }
        if (!els.confirmPopover.hidden) {
          deleteConfirmState.busy = false;
          els.confirmOk.disabled = false;
          els.confirmCancel.disabled = false;
          els.confirmOk.textContent = "确定删除";
        }
      });
  }

  function deleteDocumentItem(docId, filename, anchor) {
    openDeleteConfirm(docId, filename, anchor);
  }

  // ------------------------------------------------------------ detail modal
  function openDetail(docId) {
    closeConfirmPopover();
    state.detail.docId = docId;
    state.detail.document = null;
    state.detail.chunksPage = 1;
    state.detail.chunksTotal = 0;
    els.detailModal.hidden = false;
    document.body.classList.add("modal-open");
    els.detailTitle.textContent = "加载中…";
    setBadge(els.detailStatus, "", "badge-queued");
    els.detailMeta.replaceChildren();
    els.detailError.hidden = true;
    els.detailError.replaceChildren();
    els.detailMd.textContent = "";
    els.detailMd.hidden = true;
    els.detailMdEmpty.hidden = true;
    els.detailChunks.replaceChildren();
    els.detailChunksEmpty.hidden = true;
    els.detailChunkTotal.textContent = "";
    els.detailReimport.disabled = true;
    els.detailDelete.disabled = true;
    apiJson("/api/documents/" + encodeURIComponent(docId))
      .then(function (data) {
        if (state.detail.docId !== docId) return null;
        renderDetail(data);
        return loadChunks(docId, 1);
      })
      .catch(function (err) {
        if (err && err.status === 401) return;
        showToast((err && err.message) || "加载文档详情失败", "error");
        closeDetail();
      });
  }

  function renderDetail(data) {
    var doc = (data && data.document) || {};
    state.detail.document = doc;
    els.detailTitle.textContent = doc.filename || "文档详情";
    setBadge(els.detailStatus, docStatusLabel(doc.status), docStatusClass(doc.status));

    var rows = [
      ["标题", doc.title || "—"],
      ["产品名", doc.product_name || "—"],
      ["产品类型", doc.product_type || "—"],
      ["风险等级", doc.risk_level || "—"],
      ["生效日期", doc.effective_date || "—"],
      ["来源类型", sourceTypeLabel(doc.source_type)],
      ["文件类型", doc.file_type ? String(doc.file_type).toUpperCase() : "—"],
      ["文件大小", formatSize(doc.file_size)],
      ["分块数", String(doc.chunk_count === null || doc.chunk_count === undefined ? 0 : doc.chunk_count)],
      ["创建人", doc.created_by || "—"],
      ["创建时间", formatLocalTime(doc.created_at)],
      ["更新时间", formatLocalTime(doc.updated_at)],
    ];
    els.detailMeta.replaceChildren();
    rows.forEach(function (pair) {
      var item = el("div", "meta-item");
      item.appendChild(el("dt", "", pair[0]));
      item.appendChild(el("dd", "", pair[1]));
      els.detailMeta.appendChild(item);
    });

    if (doc.status === "failed" && doc.error) {
      els.detailError.hidden = false;
      els.detailError.replaceChildren();
      els.detailError.appendChild(el("span", "detail-error-msg", doc.error.message || "导入失败"));
      if (doc.error.code) {
        els.detailError.appendChild(el("span", "detail-error-code", "错误码：" + doc.error.code));
      }
    } else {
      els.detailError.hidden = true;
      els.detailError.replaceChildren();
    }

    var md = typeof data.md_preview === "string" ? data.md_preview : "";
    if (md) {
      els.detailMd.textContent = md;
      els.detailMd.hidden = false;
      els.detailMdEmpty.hidden = true;
    } else {
      els.detailMd.textContent = "";
      els.detailMd.hidden = true;
      els.detailMdEmpty.hidden = false;
    }

    var active = !!ACTIVE_DOC_STATUSES[doc.status];
    els.detailReimport.disabled = active;
    els.detailDelete.disabled = active;
    var tip = active ? "文档正在导入中，请稍后再试" : "";
    els.detailReimport.title = tip;
    els.detailDelete.title = tip;
  }

  function loadChunks(docId, page) {
    var params = new URLSearchParams();
    params.set("page", String(page));
    params.set("page_size", String(CHUNK_PAGE_SIZE));
    return apiJson(
      "/api/documents/" + encodeURIComponent(docId) + "/chunks?" + params.toString()
    )
      .then(function (data) {
        if (state.detail.docId !== docId) return;
        var items = data && Array.isArray(data.items) ? data.items : [];
        var total = Number(data.total) || 0;
        var pageSize = Number(data.page_size) || CHUNK_PAGE_SIZE;
        var maxPage = Math.max(1, Math.ceil(total / pageSize));
        var current = Math.min(Number(data.page) || page, maxPage);
        state.detail.chunksPage = current;
        state.detail.chunksPageSize = pageSize;
        state.detail.chunksTotal = total;
        renderChunks(items, total, current, maxPage);
      })
      .catch(function (err) {
        if (err && err.status === 401) return;
        showToast((err && err.message) || "加载分块失败", "error");
      });
  }

  function renderChunks(items, total, page, maxPage) {
    els.detailChunks.replaceChildren();
    els.detailChunksEmpty.hidden = items.length > 0;
    els.detailChunkTotal.textContent = total ? "（共 " + total + " 个）" : "";
    items.forEach(function (chunk) {
      var item = el("div", "chunk-item");
      var head = el("div", "chunk-head");
      head.appendChild(el("span", "chunk-index", "#" + chunk.chunk_index));
      var section = el("span", "chunk-section", chunk.section_path || "正文");
      section.title = chunk.section_path || "正文";
      head.appendChild(section);
      head.appendChild(el("span", "chunk-chars", (chunk.char_count || 0) + " 字"));
      item.appendChild(head);

      var body = el("div", "chunk-text");
      var fullText = typeof chunk.text === "string" ? chunk.text : "";
      var limit = 200;
      if (fullText.length > limit) {
        var expanded = false;
        body.textContent = fullText.slice(0, limit) + "…";
        var toggle = el("button", "btn btn-sm chunk-toggle", "展开");
        toggle.type = "button";
        toggle.addEventListener("click", function () {
          expanded = !expanded;
          body.textContent = expanded ? fullText : fullText.slice(0, limit) + "…";
          toggle.textContent = expanded ? "收起" : "展开";
        });
        item.appendChild(body);
        item.appendChild(toggle);
      } else {
        body.textContent = fullText;
        item.appendChild(body);
      }
      els.detailChunks.appendChild(item);
    });
    els.chunkPageInfo.textContent = "第 " + page + " / " + maxPage + " 页";
    els.chunkPrev.disabled = page <= 1;
    els.chunkNext.disabled = page >= maxPage;
  }

  function changeChunkPage(delta) {
    var docId = state.detail.docId;
    if (!docId) return;
    var pageSize = state.detail.chunksPageSize || CHUNK_PAGE_SIZE;
    var maxPage = Math.max(1, Math.ceil((state.detail.chunksTotal || 0) / pageSize));
    var target = clamp((state.detail.chunksPage || 1) + delta, 1, maxPage);
    if (target === state.detail.chunksPage) return;
    loadChunks(docId, target);
  }

  function closeDetail() {
    closeConfirmPopover();
    state.detail.docId = null;
    state.detail.document = null;
    els.detailModal.hidden = true;
    document.body.classList.remove("modal-open");
  }

  // ------------------------------------------------------------ event wiring
  els.tabUpload.addEventListener("click", function () {
    switchTab("upload");
  });
  els.tabPaste.addEventListener("click", function () {
    switchTab("paste");
  });

  els.dropzone.addEventListener("click", function () {
    els.fileInput.click();
  });
  els.dropzone.addEventListener("keydown", function (event) {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      els.fileInput.click();
    }
  });
  els.fileInput.addEventListener("click", function (event) {
    event.stopPropagation();
  });
  els.fileInput.addEventListener("change", function () {
    addFiles(els.fileInput.files);
    els.fileInput.value = "";
  });

  ["dragenter", "dragover"].forEach(function (evt) {
    els.dropzone.addEventListener(evt, function (event) {
      event.preventDefault();
      event.stopPropagation();
      els.dropzone.classList.add("dragover");
    });
  });
  ["dragleave", "dragend"].forEach(function (evt) {
    els.dropzone.addEventListener(evt, function (event) {
      event.preventDefault();
      event.stopPropagation();
      els.dropzone.classList.remove("dragover");
    });
  });
  els.dropzone.addEventListener("drop", function (event) {
    event.preventDefault();
    event.stopPropagation();
    els.dropzone.classList.remove("dragover");
    var files = event.dataTransfer ? event.dataTransfer.files : null;
    if (files && files.length) addFiles(files);
  });
  ["dragover", "drop"].forEach(function (evt) {
    document.addEventListener(evt, function (event) {
      event.preventDefault();
    });
  });

  document.addEventListener("paste", function (event) {
    var clipboard = event.clipboardData;
    if (!clipboard) return;
    var files = clipboard.files;
    if (files && files.length > 0) {
      event.preventDefault();
      addFiles(files);
      return;
    }
    var active = document.activeElement;
    var inInput = !!(
      active &&
      (active.tagName === "INPUT" ||
        active.tagName === "TEXTAREA" ||
        active.isContentEditable)
    );
    if (inInput) return;
    var text = clipboard.getData ? clipboard.getData("text/plain") : "";
    if (text && text.trim()) {
      event.preventDefault();
      switchTab("paste");
      els.pasteContent.value = text;
      updatePasteCounter();
      showToast("已粘贴文本内容", "success");
    }
  });

  els.uploadBtn.addEventListener("click", submitUpload);
  els.pasteBtn.addEventListener("click", submitPaste);
  els.pasteContent.addEventListener("input", updatePasteCounter);

  els.searchInput.addEventListener("input", function () {
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = window.setTimeout(function () {
      searchTimer = null;
      applySearch();
    }, 300);
  });
  els.searchInput.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      if (searchTimer) {
        clearTimeout(searchTimer);
        searchTimer = null;
      }
      applySearch();
    }
  });
  els.statusFilter.addEventListener("change", function () {
    state.list.status = els.statusFilter.value;
    state.list.page = 1;
    loadDocuments();
  });
  els.refreshBtn.addEventListener("click", function () {
    loadDocuments();
  });
  els.listRetryBtn.addEventListener("click", function () {
    loadDocuments();
  });
  els.prevPage.addEventListener("click", function () {
    if (state.list.page <= 1) return;
    state.list.page -= 1;
    loadDocuments();
  });
  els.nextPage.addEventListener("click", function () {
    state.list.page += 1;
    loadDocuments();
  });

  els.detailBackdrop.addEventListener("click", closeDetail);
  els.detailCloseX.addEventListener("click", closeDetail);
  els.detailClose.addEventListener("click", closeDetail);
  els.detailReimport.addEventListener("click", function () {
    var doc = state.detail.document;
    if (!doc) return;
    reimportDocument(doc.doc_id, doc.filename);
  });
  els.detailDelete.addEventListener("click", function () {
    var doc = state.detail.document;
    if (!doc) return;
    deleteDocumentItem(doc.doc_id, doc.filename, els.detailDelete);
  });
  els.confirmCancel.addEventListener("click", closeConfirmPopover);
  els.confirmOk.addEventListener("click", confirmDeleteDocument);
  document.addEventListener("click", function (event) {
    if (els.confirmPopover.hidden) return;
    var target = event.target;
    if (els.confirmPopover.contains(target)) return;
    if (deleteConfirmState.anchor && deleteConfirmState.anchor.contains(target)) return;
    closeConfirmPopover();
  });
  window.addEventListener("resize", function () {
    if (!els.confirmPopover.hidden && deleteConfirmState.anchor) {
      positionConfirmPopover(deleteConfirmState.anchor);
    }
  });
  window.addEventListener(
    "scroll",
    function () {
      if (!els.confirmPopover.hidden) closeConfirmPopover();
    },
    true
  );
  els.chunkPrev.addEventListener("click", function () {
    changeChunkPage(-1);
  });
  els.chunkNext.addEventListener("click", function () {
    changeChunkPage(1);
  });
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    if (!els.confirmPopover.hidden) {
      event.preventDefault();
      closeConfirmPopover();
      return;
    }
    if (!els.detailModal.hidden) closeDetail();
  });

  els.logoutBtn.addEventListener("click", function () {
    els.logoutBtn.disabled = true;
    fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" })
      .catch(function () {
        return null;
      })
      .then(function () {
        window.location.href = "/login?service=import";
      });
  });

  window.addEventListener("beforeunload", function () {
    state.tasks.forEach(function (task) {
      if (task.timer) {
        clearInterval(task.timer);
        task.timer = null;
      }
    });
    if (searchTimer) {
      clearTimeout(searchTimer);
      searchTimer = null;
    }
  });

  // ------------------------------------------------------------ init
  function init() {
    els.pasteMax.textContent = String(MAX_PASTE_CHARS);
    updatePasteCounter();
    renderPending();
    updateProgressVisibility();
    apiJson("/api/auth/me")
      .then(function (me) {
        if (!me || me.role !== "admin") {
          var target = me && me.links && me.links.retrieval ? me.links.retrieval : "/";
          window.location.href = target;
          return;
        }
        state.user = me;
        els.userLabel.textContent = (me.username || "") + " · 管理员";
        var retrieval = me.links && me.links.retrieval ? String(me.links.retrieval) : "";
        if (retrieval) {
          els.retrievalLink.href = retrieval.replace(/\/+$/, "") + "/";
          els.retrievalLink.hidden = false;
        } else {
          els.retrievalLink.hidden = true;
        }
        loadDocuments();
      })
      .catch(function (err) {
        if (err && err.status === 401) return;
        showToast((err && err.message) || "加载用户信息失败，请刷新重试", "error");
      });
  }

  init();
})();
