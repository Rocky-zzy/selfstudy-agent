/* Shared in-page confirm dialog. Native confirm() is blocked in some embedded
   webviews, which made End / delete / clear buttons look inert. */
(function () {
  "use strict";
  var appRoot = document.documentElement.dataset.appRoot || "";
  window.mathUrl = function (path) { return appRoot + path; };

  var sectionLinks = document.querySelectorAll('[data-nav-fragment]');
  function updateSectionLinks() {
    sectionLinks.forEach(function (link) {
      if (location.hash === "#" + link.dataset.navFragment) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }
  if (sectionLinks.length) {
    updateSectionLinks();
    window.addEventListener("hashchange", updateSectionLinks);
  }

  var modal = null, current = null, lastFocus = null;

  function isEnglish() {
    return (document.documentElement.lang || "").toLowerCase().indexOf("en") === 0;
  }

  window.showAssignmentProgress = function (target, progress) {
    if (!progress) return;
    const row = document.createElement('div');
    row.className = 'submission-progress';
    const complete = progress.done === progress.total;
    const link = document.createElement('a');
    link.href = progress.href;
    link.textContent = (complete ? (isEnglish() ? 'View assignment' : '查看作业')
                                 : (isEnglish() ? 'Next question' : '下一题')) + ' →';
    row.append((isEnglish() ? 'Submitted ' : '已提交 ') + progress.done + '/' + progress.total, link);
    target.prepend(row);
  };

  function ensure() {
    if (modal) return modal;
    modal = document.createElement("div");
    modal.className = "ui-modal";
    modal.hidden = true;
    modal.innerHTML =
      '<div class="ui-modal-backdrop" data-ui-cancel></div>' +
      '<div class="ui-modal-card" role="dialog" aria-modal="true" aria-labelledby="uiModalText">' +
      '<p class="ui-modal-text" id="uiModalText"></p>' +
      '<div class="ui-modal-actions">' +
      '<button type="button" class="btn ghost" data-ui-cancel></button>' +
      '<button type="button" class="btn primary" data-ui-ok></button>' +
      '</div></div>';
    document.body.appendChild(modal);
    modal.addEventListener("click", function (ev) {
      var t = ev.target;
      if (!t || !t.closest) return;
      if (t.closest("[data-ui-cancel]")) finish(false);
      else if (t.closest("[data-ui-ok]")) finish(true);
    });
    document.addEventListener("keydown", function (ev) {
      if (modal.hidden) return;
      if (ev.key === "Escape") { ev.preventDefault(); finish(false); }
      else if (ev.key === "Tab") {
        var buttons = modal.querySelectorAll(".ui-modal-actions button");
        var atEnd = document.activeElement === buttons[ev.shiftKey ? 0 : 1];
        if (atEnd || !modal.contains(document.activeElement)) {
          ev.preventDefault();
          buttons[ev.shiftKey ? 1 : 0].focus();
        }
      }
    }, true);
    return modal;
  }

  function finish(ok) {
    if (!current) return;
    var resolve = current;
    current = null;
    modal.hidden = true;
    if (lastFocus && lastFocus.focus) {
      try { lastFocus.focus(); } catch (e) {}
    }
    resolve(!!ok);
  }

  window.uiConfirm = function (message, opts) {
    opts = opts || {};
    return new Promise(function (resolve) {
      if (current) { var old = current; current = null; old(false); }
      ensure();
      lastFocus = document.activeElement;
      var text = modal.querySelector(".ui-modal-text");
      var cancel = modal.querySelector("[data-ui-cancel].btn");
      var ok = modal.querySelector("[data-ui-ok]");
      text.textContent = message || "";
      cancel.textContent = opts.cancelText || (isEnglish() ? "Cancel" : "取消");
      ok.textContent = opts.okText || (isEnglish() ? "Confirm" : "确定");
      ok.classList.toggle("danger", !!opts.danger);
      modal.hidden = false;
      current = resolve;
      (opts.focus === "ok" ? ok : cancel).focus();
    });
  };
})();
