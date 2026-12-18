(function () {
  var IS_EN = document.documentElement.lang === "en";
  function q(sel, root) { return root.querySelector(sel); }
  function qa(sel, root) { return Array.from(root.querySelectorAll(sel)); }
  function escapeHtml(value) {
    var element = document.createElement("span");
    element.textContent = value == null ? "" : value;
    return element.innerHTML.replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function mathIn(el) {
    if (!el || !window.renderMathInElement) return;
    renderMathInElement(el, {
      delimiters: [
        { left: "$$", right: "$$", display: true },
        { left: "$", right: "$", display: false },
        { left: "\\(", right: "\\)", display: false },
        { left: "\\[", right: "\\]", display: true }
      ],
      throwOnError: false,
      ignoredTags: ["script", "noscript", "style", "textarea", "pre", "code"]
    });
  }

    function textRows(s, min, max) {
      var n = String(s || "").split("\n").length + 1;
      return Math.max(min || 3, Math.min(max || 12, n));
    }

    var draftSpans = /^ *\x60{3}[^\n]*\n[\s\S]*?(?:^ *\x60{3}[^\n]*(?=\n|$)|(?![\s\S]))|\x60[^\x60\n]+\x60|(?<!\\)(?:\$\$(?!\$)[\s\S]+?(?<!\\)\$\$(?!\$)|\\\[[\s\S]+?(?<!\\)\\\]|\\\([\s\S]+?(?<!\\)\\\)|\$(?!\$)[\s\S]+?(?<!\\)\$(?!\$))/gm;
    var taskStart = /^(?:produce|write|submit|determine|decide|verify|compute|explain|your task\b|请|任务|要求)/i;
    var conditionStart = /^(?:treat|let|given|assume|use the following|设|已知|给定|假设)/i;

    function sectionsFor(text, kind) {
      var raw = String(text || "").replace(/\r\n?/g, "\n");
      // Keep offsets while hiding punctuation and blank lines inside equations or code.
      var masked = raw.replace(draftSpans, function (span) { return "_".repeat(span.length); });
      var blocks = [], start = 0;
      var boundaries = /\n[ \t]*\n+|\n(?=[ \t]*#{1,4}[ \t])/g;
      function addBlock(end) {
        var source = raw.slice(start, end);
        if (!source.trim()) return;
        var visible = masked.slice(start, end);
        if (/^\s*(?:[#>|\x60]|[-*]\s|\d+\.\s)/.test(source) || /^\s*_+\s*$/.test(visible)) {
          blocks.push(source.trim());
          return;
        }
        var cursor = 0;
        var sentences = /[.!?](?=\s+[A-Z])|[。！？]/g;
        for (var stop of visible.matchAll(sentences)) {
          var next = stop.index + stop[0].length;
          var rest = source.slice(next).trimStart();
          if (!rest) break;
          var statementBoundary = kind === "statement" && (taskStart.test(rest) || conditionStart.test(rest));
          var size = /[\u3400-\u9fff]/.test(source) ? 115 : (kind === "solution" ? 330 : 230);
          if (statementBoundary || (next - cursor >= size && rest.length >= size / 4)) {
            blocks.push(source.slice(cursor, next).trim());
            cursor = next;
          }
        }
        blocks.push(source.slice(cursor).trim());
      }
      for (var match of masked.matchAll(boundaries)) {
        addBlock(match.index);
        start = match.index + match[0].length;
      }
      addBlock(raw.length);
      return (blocks.length ? blocks : [""]).map(function (block, i) {
        var label = IS_EN ? "Paragraph " + (i + 1) : "第 " + (i + 1) + " 段";
        if (kind === "solution") label = IS_EN ? "Step " + (i + 1) : "步骤 " + (i + 1);
        else if (taskStart.test(block)) label = IS_EN ? "Task" : "任务";
        else if (conditionStart.test(block) || /^\||^\\\[|^\$\$/.test(block)) label = IS_EN ? "Data and conditions" : "数据与条件";
        else if (i === 0 && blocks.length > 1) label = IS_EN ? "Background" : "背景";
        return { label: label, text: block };
      });
    }

    function previewField(label, value, attrs, rows) {
      return "<div class='section-field preview-field'>" +
        "<div class='preview-field-head'><span>" + escapeHtml(label) + "</span>" +
        "<button type='button' class='preview-edit' data-preview-edit aria-expanded='false'>" +
          (IS_EN ? "Edit" : "编辑") + "</button></div>" +
        "<div class='field-preview md' data-preview>" + escapeHtml(value) + "</div>" +
        "<textarea aria-label='" + escapeHtml(label) + "' " + attrs + " rows='" + rows + "' hidden>" +
          escapeHtml(value) + "</textarea></div>";
    }

    function draftSection(kind, title, text) {
      return "<section class='draft-text-section'><h3>" + escapeHtml(title) + "</h3><div class='section-editor'>" +
        sectionsFor(text, kind).map(function (sec) {
          return previewField(sec.label, sec.text, "data-draft-text='" + kind + "'", textRows(sec.text, 3, 10));
        }).join("") + "</div></section>";
    }

    function renderPreviews(fields) {
      // The preview API accepts at most 20 fragments per request.
      for (var i = 0; i < fields.length; i += 20) {
        var batch = fields.slice(i, i + 20).map(function (item) {
          return { item: item, value: item.input.value, version: ++item.version };
        });
        renderBatch(batch);
      }
    }

    function renderBatch(batch) {
      fetch(window.mathUrl("/api/gen/render"), {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({texts: batch.map(function (entry) { return entry.value; })})})
        .then(function (response) { if (!response.ok) throw new Error(response.status); return response.json(); })
        .then(function (res) {
          batch.forEach(function (entry, index) {
            var item = entry.item;
            if (item.version !== entry.version || !item.preview.isConnected || item.input.value !== entry.value) return;
            item.preview.innerHTML = res.htmls[index];
            mathIn(item.preview);
          });
        }).catch(function () {
          batch.forEach(function (entry) {
            if (entry.item.version === entry.version && entry.item.input.value === entry.value) {
              entry.item.preview.textContent = entry.value;
            }
          });
        });
    }

    function previewFields(root) {
      var fields = qa(".preview-field", root).map(function (field) {
        var pre = q("[data-preview]", field), ta = q("textarea", field), button = q("[data-preview-edit]", field);
        var item = { preview: pre, input: ta, version: 0 }, original;
        function toggle(editing, focus) {
          if (editing) original = ta.value;
          pre.hidden = editing;
          ta.hidden = !editing;
          button.textContent = editing ? (IS_EN ? "Done" : "完成") : (IS_EN ? "Edit" : "编辑");
          button.setAttribute("aria-label", button.textContent + " " + ta.getAttribute("aria-label"));
          button.setAttribute("aria-expanded", String(editing));
          if (focus) (editing ? ta : button).focus();
          if (!editing) renderPreviews([item]);
        }
        button.setAttribute("aria-label", button.textContent + " " + ta.getAttribute("aria-label"));
        button.addEventListener("click", function () { toggle(ta.hidden, true); });
        pre.addEventListener("dblclick", function () { toggle(true, true); });
        field.addEventListener("focusout", function (ev) {
          if (!ta.hidden && !field.contains(ev.relatedTarget)) toggle(false, false);
        });
        field.addEventListener("keydown", function (ev) {
          if (ev.key !== "Escape" || ta.hidden) return;
          ev.preventDefault();
          ta.value = original;
          toggle(false, true);
        });
        return item;
      });
      renderPreviews(fields);
    }

  window.proseEditor = {mathIn, sectionsFor, previewField, previewFields, draftSection, textRows};
})();
