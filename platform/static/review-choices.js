(() => {
  "use strict";
  let list = document.querySelector(".student-review-list");
  const en = document.documentElement.lang === "en";
  const messages = en ? {
    add: "Saved for practice.", remove: "Removed from saved questions.",
    later: "Set aside. Your grade is unchanged.", restore: "Restored to corrections.",
    stale: "This submission or list changed. Refresh to see its current status.",
    error: "Could not confirm the change. Refresh to check your list.",
    refresh: "Saved. Refresh to see the updated list."
  } : {
    add: "已收藏，可以随时再练。", remove: "已取消收藏。",
    later: "已收起，成绩不变。", restore: "已恢复到待订正。",
    stale: "提交、判分或列表已更新，请刷新查看。",
    error: "未能确认操作结果，请刷新列表核对。",
    refresh: "已保存，刷新后可查看最新列表。"
  };
  const reverse = {add: "remove", remove: "add", later: "restore", restore: "later"};
  let busy = false;

  function filter(input) {
    const query = input.value.trim().toLowerCase();
    let found = false;
    list.querySelectorAll("[data-search]").forEach(row => {
      row.hidden = !row.dataset.search.toLowerCase().includes(query);
      if (!row.hidden) found = true;
    });
    list.querySelector(".choice-no-match").hidden = found;
  }

  function notice(message, undo, place, refresh = false) {
    const box = list.querySelector(".choice-notice");
    // Keep Undo beside the affected question, even if that row just disappeared.
    const rows = list.querySelectorAll(".choice-row");
    if (place.index >= 0 && rows.length) {
      if (rows[place.index]) rows[place.index].before(box);
      else rows[rows.length - 1].after(box);
    }
    box.hidden = false;
    box.querySelector("span").textContent = message;
    const button = box.querySelector("button");
    button.hidden = !undo;
    button.onclick = undo ? () => change(undo, place, true) : null;
    box.querySelector("a").hidden = !refresh;
    box.tabIndex = -1;
    box.focus({preventScroll: true});
    box.scrollIntoView({block: "nearest"});
  }

  async function change(data, place, isUndo = false) {
    if (busy) return;
    busy = true;
    list.setAttribute("aria-busy", "true");
    const mark = data.choice === "add" || data.choice === "remove";
    const url = window.mathUrl("/api/student/review/" + encodeURIComponent(data.aid) +
      (mark ? "/bookmark" : "/practice/later"));
    const payload = mark ? {bookmark: data.choice === "add"} : {
      revision: data.revision, key: data.key, version: Number(data.version), later: data.choice === "later"
    };
    let saved = false;
    try {
      const response = await fetch(url, {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
      });
      if (response.status === 409) return notice(messages.stale, null, place, true);
      if (!response.ok) throw new Error();
      const result = await response.json();
      if (!result.ok || (mark && result.bookmark !== payload.bookmark)) throw new Error();
      saved = true;
      // Re-read the server's counts, filters and recommendations together.
      const page = await fetch(location.href, {cache: "no-store"});
      if (!page.ok || page.redirected) throw new Error();
      const next = new DOMParser().parseFromString(await page.text(), "text/html")
        .querySelector(".student-review-list");
      if (!next) throw new Error();
      const search = list.querySelector(".choice-picker[open] #choiceSearch")?.value ?? place.search;
      const scrollTop = list.querySelector(".choice-picker[open] ul")?.scrollTop ?? place.scrollTop;
      const keepOpen = place.pickerOpen
        && [...next.querySelectorAll("[data-search]")].some(row =>
          row.dataset.search.toLowerCase().includes(search.trim().toLowerCase()));
      if (keepOpen && next.querySelector(".choice-picker")) {
        next.querySelector(".choice-picker").open = true;
        next.querySelector("#choiceSearch").value = search;
      }
      for (const selector of [".student-review-filters", ".student-review-plan"]) {
        if (list.querySelector(selector)?.open && next.querySelector(selector)) {
          next.querySelector(selector).open = true;
        }
      }
      list.replaceWith(next);
      list = next;
      if (keepOpen && list.querySelector("#choiceSearch")) {
        filter(list.querySelector("#choiceSearch"));
        list.querySelector(".choice-picker ul").scrollTop = scrollTop;
      }
      list.querySelectorAll(".md, .math-text").forEach(el => window.proseEditor.mathIn(el));
      notice(messages[data.choice], isUndo ? null : {
        ...data, choice: reverse[data.choice], version: result.version
      }, place);
    } catch (_) {
      notice(saved ? messages.refresh : messages.error, null, place, true);
    } finally {
      busy = false;
      list.removeAttribute("aria-busy");
    }
  }

  document.addEventListener("input", event => {
    if (event.target.id === "choiceSearch") filter(event.target);
  });
  document.addEventListener("click", event => {
    const button = event.target.closest("[data-choice]");
    if (!button || !list.contains(button)) return;
    const row = button.closest(".choice-row");
    change({...button.dataset}, {
      index: [...list.querySelectorAll(".choice-row")].indexOf(row),
      pickerOpen: Boolean(list.querySelector(".choice-picker[open]")),
      search: list.querySelector("#choiceSearch")?.value || "",
      scrollTop: list.querySelector(".choice-picker ul")?.scrollTop || 0
    });
  });
})();
