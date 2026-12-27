(() => {
  "use strict";
  const download = document.querySelector("[data-paper-download]");
  if (download) {
    const address = new URL(location.href);
    address.searchParams.delete("download");
    history.replaceState(null, "", address);
    download.click();
  }
  const form = document.querySelector("[data-paper-builder]");
  const english = document.documentElement.lang === "en";
  if (form) {
    const rows = new Map(Array.from(form.querySelectorAll("[data-question]"), row => [row.dataset.question, row]));
    const sources = new Map();
    for (const [id, row] of rows) {
      const source = row.querySelector("select");
      if (source) {
        const field = source.closest("label");
        field.remove();
        sources.set(id, field);
      }
    }
    const chosen = JSON.parse(form.querySelector("[data-paper-selection]").textContent).filter(id => rows.has(id));
    const order = form.querySelector("[data-paper-order]");
    const total = form.querySelector("[data-paper-total]");
    const submit = form.querySelector("[data-paper-submit]");
    const error = form.querySelector("[data-paper-error]");
    const search = form.querySelector("[data-filter-text]");
    const section = form.querySelector("[data-filter-section]");
    const relation = form.querySelector("[data-filter-relation]");
    const unused = form.querySelector("[data-filter-unused]");
    const refresh = focus => {
      order.replaceChildren();
      let points = 0;
      chosen.forEach((id, index) => {
        const row = rows.get(id);
        points += Number(row.dataset.points);
        const entry = document.createElement("li");
        const input = document.createElement("input");
        input.type = "hidden";
        input.name = "choices";
        input.value = id;
        const label = document.createElement("span");
        label.textContent = row.dataset.label + " ";
        entry.append(input, label);
        for (const [symbol, shift, name] of [
          ["↑", -1, english ? "Move up" : "上移"],
          ["↓", 1, english ? "Move down" : "下移"],
          ["×", 0, english ? "Remove" : "移除"],
        ]) {
          const button = document.createElement("button");
          button.type = "button";
          button.className = "btn ghost";
          button.textContent = symbol;
          button.setAttribute("aria-label", name + " " + row.dataset.label);
          const target = index + shift;
          button.disabled = target < 0 || target >= chosen.length;
          button.addEventListener("click", () => {
            if (shift) {
              [chosen[index], chosen[target]] = [chosen[target], chosen[index]];
              refresh({id, name});
            } else {
              row.querySelector("input").checked = false;
              chosen.splice(index, 1);
              refresh();
              if (!row.hidden) row.querySelector("input").focus();
              else search.focus();
            }
          });
          entry.append(button);
          if (focus && focus.id === id && focus.name === name) {
            requestAnimationFrame(() => (button.disabled ? entry.querySelector("button:not(:disabled)") : button)?.focus());
          }
        }
        if (sources.has(id)) entry.append(sources.get(id));
        order.append(entry);
      });
      const questionCount = english ? (chosen.length === 1 ? " question" : " questions") : " 题";
      total.textContent = chosen.length + questionCount + " · " + Number(points.toFixed(2)) + (english ? " pts" : " 分");
      submit.disabled = !chosen.length || chosen.length > 30;
    };
    for (const [id, row] of rows) {
      const checkbox = row.querySelector("[data-select-question]");
      checkbox.addEventListener("change", () => {
        if (checkbox.checked) chosen.push(id);
        else if (chosen.includes(id)) chosen.splice(chosen.indexOf(id), 1);
        refresh();
      });
    }
    const filter = () => {
      const term = search.value.trim().toLowerCase();
      let visible = 0;
      for (const row of rows.values()) {
        row.hidden = !(row.dataset.search.toLowerCase().includes(term)
          && (!section.value || row.dataset.section === section.value)
          && (!relation.value || row.dataset.relation === relation.value)
          && (!unused?.checked || row.dataset.used === "0"));
        if (!row.hidden) visible++;
      }
      form.querySelector("[data-bank-empty]").hidden = Boolean(visible) || !rows.size;
    };
    search.addEventListener("input", filter);
    section.addEventListener("change", filter);
    relation.addEventListener("change", filter);
    unused?.addEventListener("change", filter);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      submit.disabled = true;
      error.hidden = true;
      try {
        const response = await fetch(form.action, {
          method: "POST", headers: {"Accept": "application/json"}, body: new FormData(form)
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || "试卷保存失败");
        location.assign(result.url);
      } catch (failure) {
        error.textContent = failure instanceof SyntaxError ? "试卷保存失败，请重试。" : failure.message;
        error.hidden = false;
        refresh();
      }
    });
    refresh();
  }

  function revealScore() {
    const details = document.getElementById(location.hash.slice(1));
    if (details?.tagName === "DETAILS") details.open = true;
  }
  revealScore();
  window.addEventListener("hashchange", revealScore);

  const chart = document.querySelector("[data-course-trend], [data-course-pairs]");
  if (!chart) return;
  const paired = chart.hasAttribute("data-course-pairs");
  const data = JSON.parse(document.querySelector(paired ? "[data-pairs-data]" : "[data-trend-data]").textContent);
  const ctx = chart.getContext("2d");
  let points = [];
  function draw() {
    const width = chart.clientWidth;
    const height = chart.clientHeight;
    const dpi = window.devicePixelRatio || 1;
    chart.width = width * dpi;
    chart.height = height * dpi;
    ctx.scale(dpi, dpi);
    const margin = {top: 12, left: 51, right: 26, bottom: 47};
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    if (plotWidth <= 0 || plotHeight <= 0) return;
    const x = fraction => margin.left + fraction * plotWidth;
    const y = fraction => margin.top + (1 - fraction) * plotHeight;
    const style = getComputedStyle(chart);
    const ink = style.getPropertyValue("--ink").trim() || "#202735";
    const blue = style.getPropertyValue("--accent").trim() || "#2449B2";
    const plum = style.getPropertyValue("--plum").trim() || "#74506F";
    const line = style.getPropertyValue("--line").trim() || "#d4d6d8";
    function stroke(x1, y1, x2, y2, color) {
      ctx.strokeStyle = color;
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    }
    ctx.font = "12px system-ui";
    ctx.fillStyle = ink;
    for (const value of [0, .25, .5, .75, 1]) {
      stroke(x(0), y(value), x(1), y(value), line);
      ctx.fillText(value * 100 + "%", 2, y(value) + 4);
      if (paired) ctx.fillText(value * 100 + "%", x(value) - 12, y(0) + 19);
    }
    if (paired) stroke(x(0), y(0), x(1), y(1), line);
    const spread = index => data.length < 2 ? .5 : index / (data.length - 1);
    let previous = null;
    points = [];
    data.forEach((record, index) => {
      const h = x(paired ? record.x : spread(index));
      if (!paired && (index === data.length - 1 || index % Math.max(1, Math.ceil(data.length / (plotWidth / 80))) === 0)) {
        ctx.fillStyle = ink;
        ctx.fillText(record.day.slice(5), h - 17, y(0) + 20);
      }
      if (!paired && record.rate == null) {
        previous = null;
        return;
      }
      const v = y(paired ? record.y : record.rate);
      if (!paired && previous) stroke(previous[0], previous[1], h, v, blue);
      const kind = paired ? "pair" : record.kind;
      ctx.fillStyle = ["quiz", "midterm", "final", "other"].includes(kind) ? plum : blue;
      if (kind === "quiz") ctx.fillRect(h - 4, v - 4, 8, 8);
      else if (kind === "midterm" || kind === "final") {
        ctx.beginPath();
        ctx.moveTo(h, v - 5);
        ctx.lineTo(h + 5, kind === "midterm" ? v + 4 : v);
        if (kind === "final") ctx.lineTo(h, v + 5);
        ctx.lineTo(h - 5, kind === "midterm" ? v + 4 : v);
        ctx.closePath();
        ctx.fill();
      } else {
        ctx.beginPath();
        ctx.arc(h, v, 4.5, 0, Math.PI * 2);
        if (kind === "other") {
          ctx.strokeStyle = plum;
          ctx.stroke();
        } else ctx.fill();
      }
      points.push({h, v, record});
      previous = [h, v];
    });
    if (paired) {
      ctx.fillStyle = ink;
      ctx.textAlign = "center";
      ctx.fillText(english ? "Parent question score (%)" : "父题内容得分率", width / 2, height - 4);
    }
  }
  const hit = event => points.find(({h, v}) => Math.hypot(h - event.offsetX, v - event.offsetY) < 10);
  chart.addEventListener("mousemove", event => {
    const point = hit(event);
    chart.title = point ? point.record.label : "";
    chart.style.cursor = point ? "pointer" : "";
  });
  chart.addEventListener("click", event => {
    const point = hit(event);
    if (point && paired) location.assign(point.record.url);
    else if (point) location.hash = point.record.id;
  });
  new ResizeObserver(draw).observe(chart);
})();
