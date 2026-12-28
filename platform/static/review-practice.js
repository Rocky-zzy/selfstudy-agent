(() => {
  "use strict";
  const root = document.getElementById("practice");
  const get = selector => root.querySelector(selector);
  const en = document.documentElement.lang === "en";
  const box = get("#scratch"), status = get("#practiceStatus"), confirm = get(".practice-confirm");
  const save = get("#saveScratch"), restore = get("#restoreScratch"), compare = get("#compare");
  const panel = get("#comparison"), compareLabel = compare.textContent;
  const base = window.mathUrl("/api/student/review/" + encodeURIComponent(root.dataset.aid) + "/practice/");
  const revision = root.dataset.revision;
  const limit = Number(box.dataset.limit);
  const query = "?" + new URLSearchParams({revision, lang: en ? "en" : "zh"});
  let version = Number(root.dataset.version);
  let previous = !restore.hidden, saved = "", pending = false, compared = false, previewTimer;
  const label = en ? {
    replace: "Replace your saved draft with this attempt?",
    discard: "Replace your current text with the saved draft?",
    loading: "Loading…", saving: "Saving…", saved: "Draft saved.", dirty: "Unsaved changes",
    loaded: "Saved draft restored.", empty: "No draft to load.",
    long: "The draft is over " + limit + " characters. Shorten it to save. Your input is intact.",
    conflict: "The draft changed in another tab. Your text is still here. Copy it before loading the newer draft.",
    stale: "The submission changed. Copy your text before refreshing.",
    failed: "The request failed. Your text is still here. Try again.",
    hide: "Hide comparison", noAnswer: "No written response was submitted.",
    noSolution: "This submission has no reference solution."
  } : {
    replace: "用这次的内容覆盖之前保存的草稿？", discard: "用上次保存的草稿替换当前内容？",
    loading: "正在读取…", saving: "正在保存…", saved: "草稿已保存。", dirty: "有未保存的修改",
    loaded: "已恢复上次草稿。", empty: "暂无草稿。",
    long: "草稿已超过 " + limit + " 字，请缩短后保存。当前输入已保留。",
    conflict: "另一窗口已更新草稿。当前内容已保留，请先复制，再恢复最新草稿。",
    stale: "原提交已更新。请先复制当前内容，再刷新页面。",
    failed: "操作失败，当前输入已保留，请重试。",
    hide: "隐藏对照", noAnswer: "交卷时没有填写正文。", noSolution: "这次提交没有可对照的参考解答。"
  };

  function controls() {
    save.disabled = pending || !box.value.trim() || box.value === saved || Array.from(box.value).length > limit;
    restore.disabled = compare.disabled = pending;
  }
  function feedback(text, error = false) {
    if (!pending && Array.from(box.value).length > limit) {
      text = label.long;
      error = true;
    }
    status.textContent = text;
    status.classList.toggle("is-error", error);
  }
  function confirmAction(message, action) {
    get(".practice-confirm span").textContent = message;
    confirm.hidden = false;
    get("#confirmChange").onclick = () => { confirm.hidden = true; action(); };
    get("#confirmChange").focus();
  }
  get("#cancelChange").onclick = () => { confirm.hidden = true; box.focus(); };

  async function request(action, receive, write = null) {
    if (pending) return;
    pending = true;
    controls();
    confirm.hidden = true;
    feedback(write ? label.saving : label.loading);
    try {
      const response = await fetch(base + action + query, write ? {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({revision, version, text: write})
      } : {cache: "no-store"});
      const result = await response.json();
      if (response.status === 409) {
        const stale = result.code === "revision_changed";
        if (!stale && action === "scratch") restore.hidden = false;
        feedback(stale ? label.stale : label.conflict, true);
        return;
      }
      if (!response.ok || !result.ok) throw new Error();
      receive(result);
    } catch (_) {
      feedback(label.failed, true);
    } finally {
      pending = false;
      controls();
      if (Array.from(box.value).length > limit) feedback(label.long, true);
    }
  }

  function renderCurrent() {
    const text = get("#currentWork .practice-text");
    get("#currentWork").hidden = !box.value.trim();
    text.textContent = box.value;
    window.proseEditor.mathIn(text);
  }
  function saveText() {
    const text = box.value;
    request("scratch", result => {
      version = result.version;
      saved = text;
      previous = false;
      restore.hidden = false;
      feedback(box.value === saved ? label.saved : label.dirty);
    }, text);
  }
  save.onclick = () => previous ? confirmAction(label.replace, saveText) : saveText();
  function restoreText() {
    const before = box.value;
    request("scratch", result => {
      if (before !== box.value) return feedback(label.dirty);
      if (!result.text) return feedback(label.empty);
      saved = box.value = result.text;
      version = result.version;
      previous = false;
      if (!panel.hidden) renderCurrent();
      feedback(label.loaded);
      box.focus();
    });
  }
  restore.onclick = () => {
    if (box.value.trim() && box.value !== saved) confirmAction(label.discard, restoreText);
    else restoreText();
  };
  box.addEventListener("input", () => {
    confirm.hidden = true;
    controls();
    if (!pending) feedback(box.value !== saved ? label.dirty : "");
    clearTimeout(previewTimer);
    if (!panel.hidden) previewTimer = setTimeout(renderCurrent, 250);
  });
  window.addEventListener("beforeunload", event => {
    if (box.value !== saved && box.value.trim()) {
      event.preventDefault();
      event.returnValue = "";
    }
  });

  function showComparison() {
    renderCurrent();
    panel.hidden = false;
    compare.textContent = label.hide;
    compare.setAttribute("aria-expanded", "true");
    feedback(box.value !== saved ? label.dirty : "");
    panel.focus({preventScroll: true});
    panel.scrollIntoView({block: "start"});
  }
  function hideComparison() {
    panel.hidden = true;
    compare.textContent = compareLabel;
    compare.setAttribute("aria-expanded", "false");
    box.focus();
  }
  get("#hideComparison").onclick = hideComparison;
  compare.onclick = () => {
    if (!panel.hidden) return hideComparison();
    if (compared) return showComparison();
    request("compare", result => {
      get("#original").textContent = result.text || (result.anchors.length ? "" : label.noAnswer);
      const values = get("#submittedValues");
      values.replaceChildren();
      result.anchors.forEach(anchor => {
        const name = document.createElement("dt"), value = document.createElement("dd");
        name.textContent = anchor.label;
        value.textContent = anchor.value;
        values.append(name, value);
      });
      const reference = get("#reference");
      if (result.solution_html) {
        // Only the same server-rendered reference Markdown as in the feedback view.
        reference.innerHTML = result.solution_html;
        reference.querySelectorAll("a").forEach(a => {
          if (!["http:", "https:"].includes(a.protocol)) a.removeAttribute("href");
        });
      } else reference.textContent = label.noSolution;
      [get("#original"), values, reference].forEach(el => window.proseEditor.mathIn(el));
      compared = true;
      showComparison();
    });
  };
  controls();
})();
