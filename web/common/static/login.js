/* Shared login page logic for 易方达基金智能客服. Subtitle adapts to ?service=import|query. */
(function () {
  "use strict";

  var params = new URLSearchParams(window.location.search);
  var service = (params.get("service") || "").toLowerCase();
  var subtitleEl = document.getElementById("login-subtitle");
  if (subtitleEl) {
    if (service === "import") {
      subtitleEl.textContent = "知识库导入后台";
    } else if (service === "query") {
      subtitleEl.textContent = "智能问答登录";
    }
  }

  var form = document.getElementById("login-form");
  var usernameEl = document.getElementById("username");
  var passwordEl = document.getElementById("password");
  var submitEl = document.getElementById("login-submit");
  var errorEl = document.getElementById("login-error");

  function showError(msg) {
    if (errorEl) errorEl.textContent = msg || "";
  }

  function setLoading(loading) {
    if (!submitEl) return;
    submitEl.disabled = loading;
    submitEl.textContent = loading ? "登录中…" : "登录";
  }

  if (!form) return;

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    showError("");
    var username = (usernameEl.value || "").trim();
    var password = passwordEl.value || "";
    if (!username || !password) {
      showError("请输入用户名和密码");
      return;
    }
    setLoading(true);
    fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ username: username, password: password }),
    })
      .then(function (res) {
        return res
          .json()
          .catch(function () {
            return {};
          })
          .then(function (data) {
            if (!res.ok) {
              var detail = typeof data.detail === "string" ? data.detail : "登录失败，请稍后重试";
              throw new Error(detail);
            }
            return data;
          });
      })
      .then(function (data) {
        window.location.href = data.home || "/";
      })
      .catch(function (err) {
        setLoading(false);
        showError(err && err.message ? err.message : "登录失败，请稍后重试");
      });
  });
})();
