// Math for AI · 题目库前端交互
(function () {
  function q(sel, root) { return (root || document).querySelector(sel); }
  function qa(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

  // ---------- AI 出题 ----------
  var form = q("#gen-form");
  var preview = q("#gen-preview");
  var current = null;

  function renderPreview(data) {
    var qq = data.question;
    var reqs = (qq.requirements || []).map(function (r) {
      return "<li>" + escapeHtml(r) + "</li>";
    }).join("");
    var design = qq.design || {};
    var rows = Object.keys(design).map(function (k) {
      return "<div class='design-row'><span class='design-key'>" + escapeHtml(k) +
             "</span><span class='design-val'>" + escapeHtml(String(design[k])) + "</span></div>";
    }).join("");
    var badge = data.stub
      ? "<span class='status draft'>模板草稿（未调用模型）</span>"
      : "<span class='status active'>模型 " + escapeHtml(data.model) + "</span>";
    preview.innerHTML =
      "<div class='preview-head'>" + badge + "</div>" +
      "<h2>" + escapeHtml(qq.title || "") + "</h2>" +
      "<div class='md'>" + (data.statement_html || "") + "</div>" +
      (reqs ? "<h3>必须提交</h3><ol class='req-list'>" + reqs + "</ol>" : "") +
      (qq.solution ? "<details class='solution'><summary>参考答案</summary><div class='md'>" +
        "<pre class='block'>" + escapeHtml(qq.solution) + "</pre></div></details>" : "") +
      (rows ? "<details class='design'><summary>设计依据</summary><div class='design-grid'>" + rows + "</div></details>" : "") +
      "<div class='preview-actions'>" +
      "<button class='btn primary' id='save-draft'>保存为草稿</button>" +
      "<button class='btn ghost' id='regen'>重新生成</button>" +
      "</div>";
    q("#save-draft").addEventListener("click", saveDraft);
    q("#regen").addEventListener("click", function () { form.requestSubmit(); });
  }

  function saveDraft() {
    if (!current) return;
    var body = { chapter: q("#gen-chapter").value, question: current.question,
                 source: "ai", model: current.model || "" };
    fetch("/api/questions", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (r) { return r.json().then(function (j) { return [r, j]; }); })
      .then(function (pair) {
        var r = pair[0], j = pair[1];
        if (!r.ok) throw new Error(j.error || "保存失败");
        window.location.href = j.url;
      }).catch(function (e) { alert(e.message); });
  }

  if (form) {
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var fd = new FormData(form);
      var body = {};
      fd.forEach(function (v, k) { body[k] = v; });
      var btn = q("#gen-btn");
      btn.disabled = true;
      btn.textContent = "生成中…";
      q("#gen-hint").textContent = "正在生成，可能需要几秒。";
      fetch("/api/generate", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
      }).then(function (r) { return r.json().then(function (j) { return [r, j]; }); })
        .then(function (pair) {
          var r = pair[0], j = pair[1];
          if (!r.ok) throw new Error(j.error || "生成失败");
          current = j;
          renderPreview(j);
          q("#gen-hint").textContent = j.stub
            ? "当前是模板草稿：没有配置 API key，未调用模型。"
            : "已生成，请审阅后保存。";
        }).catch(function (e) {
          q("#gen-preview").innerHTML = "<div class='empty'><p class='empty-title'>生成失败</p><p class='muted'>" +
            escapeHtml(e.message) + "</p></div>";
          q("#gen-hint").textContent = "生成失败，可稍后重试。";
        }).then(function () {
          btn.disabled = false; btn.textContent = "生成草稿";
        });
    });
  }

  // ---------- 题目页操作 ----------
  qa("[data-action]").forEach(function (b) {
    b.addEventListener("click", function () {
      var id = b.getAttribute("data-id");
      var action = b.getAttribute("data-action");
      if (action === "status") {
        fetch("/api/questions/" + id + "/status", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: b.getAttribute("data-status") })
        }).then(function (r) { return r.json(); }).then(function (j) {
          if (j.error) throw new Error(j.error);
          window.location.reload();
        }).catch(function (e) { alert(e.message); });
      } else if (action === "delete") {
        if (!confirm("确定删除这道题？")) return;
        fetch("/api/questions/" + id + "/delete", { method: "POST" })
          .then(function (r) { return r.json(); }).then(function (j) {
            if (j.error) throw new Error(j.error);
            window.location.href = "/";
          }).catch(function (e) { alert(e.message); });
      }
    });
  });

  function escapeHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }
})();
