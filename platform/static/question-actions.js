// Only loaded on the teacher's question pages.
(function () {
  const IS_EN = document.documentElement.lang === "en";
  function askConfirm(message, opts) {
    if (typeof window.uiConfirm === "function") return window.uiConfirm(message, opts);
    return Promise.resolve(window.confirm ? window.confirm(message) : false);
  }

  // ---------- 题目页操作 ----------
  document.querySelectorAll("[data-action]").forEach(function (b) {
    b.addEventListener("click", function () {
      var id = b.getAttribute("data-id");
      var action = b.getAttribute("data-action");
      if (action === "status") {
        fetch(window.mathUrl("/api/questions/" + id + "/status"), {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: b.getAttribute("data-status") })
        }).then(function (r) { return r.json(); }).then(function (j) {
          if (j.error) throw new Error(j.error);
          window.location.reload();
        }).catch(function (e) { alert(e.message); });
      } else if (action === "delete") {
        askConfirm("确定删除这道题？", {okText: IS_EN ? "Delete" : "删除", danger: true}).then(function (ok) {
          if (!ok) return;
          fetch(window.mathUrl("/api/questions/" + id + "/delete"), { method: "POST" })
            .then(function (r) { return r.json(); }).then(function (j) {
              if (j.error) throw new Error(j.error);
              window.location.href = window.mathUrl("/");
            }).catch(function (e) { alert(e.message); });
        });
      }
    });
  });

})();
