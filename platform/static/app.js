// Math for AI · 题目库前端交互
(function () {
  function q(sel, root) { return (root || document).querySelector(sel); }
  function qa(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

  function askConfirm(message, opts) {
    if (typeof window.uiConfirm === "function") return window.uiConfirm(message, opts);
    return Promise.resolve(window.confirm ? window.confirm(message) : false);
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

  // ---------- AI 出题（分步：题面 → 锚点 → 校验 → 入库） ----------
  var form = q("#gen-form");
  if (form) {
    var treeEl = q("#gen-tree");
    var tree = treeEl ? JSON.parse(treeEl.textContent) : [];
    var themesEl = q("#gen-themes");
    var themes = themesEl ? JSON.parse(themesEl.textContent) : [];
    var chapterSel = q("#gen-chapter");
    var nodeBox = q("#gen-nodes");
    var modeRadios = qa("input[name=mode]", form);
    var singleBox = q("#mode-single");
    var compBox = q("#mode-composite");
    var themeSel = q("#gen-theme");
    var themeNodeBox = q("#gen-theme-nodes");
    var themeGoal = q("#gen-theme-goal");
    var themeHooks = q("#gen-theme-hooks");
    var recommendations = q("#gen-recommendations");
    var selectionNote = q("#gen-selection-note");
    var graphLinks = JSON.parse(q("#gen-links").textContent);
    var actionSel = q("#gen-action");
    var hint = q("#gen-hint");
    var errBox = q("#gen-error");
    var stepDraft = q("#step-draft");
    var stepAnchors = q("#step-anchors");
    var stepChecks = q("#step-checks");
    var stepFollowup = q("#step-followup");
    var state = { id: null, edits: 0 };
    var IS_EN = document.documentElement.lang === "en";
    var STAGE_TEXT = IS_EN ? { A: "statement", B: "anchors", C: "checks" }
                           : { A: "题面", B: "锚点", C: "校验" };
    var MODE_TEXT = IS_EN ? { single: "single-lecture", composite: "synthesis" }
                          : { single: "单讲", composite: "综合" };

    function mode() {
      var hit = modeRadios.filter(function (r) { return r.checked; })[0];
      return hit ? hit.value : "single";
    }

    function renderNodes() {
      var ch = tree.filter(function (c) { return c.code === chapterSel.value; })[0];
      var nodes = ch ? ch.nodes : [];
      nodeBox.innerHTML = nodes.map(function (n) {
        var short = String(n.title || n.id).replace(/\s*[（(][^）)]*[）)]/g, "").trim();
        return "<label class='pick-item' title='" + escapeHtml(n.title) + "'>" +
          "<input type='checkbox' name='nodes' value='" + escapeHtml(n.id) + "'>" +
          escapeHtml(short) + "</label>";
      }).join("");
    }
    chapterSel.addEventListener("change", renderNodes);
    renderNodes();

    function renderTheme() {
      recommendations.hidden = true;
      recommendations.innerHTML = "";
      if (themeSel.value === "custom") {
        if (themeGoal) themeGoal.textContent = IS_EN
          ? "Select a connected group with at least one cross-lecture link."
          : "选出相连的一组节点，其中至少有一条跨讲关系。";
        if (themeHooks) { themeHooks.hidden = true; themeHooks.innerHTML = ""; }
        themeNodeBox.innerHTML = tree.map(function (c) {
          if (!c.nodes || !c.nodes.length) return "";
          return "<div class='theme-node-group'><div class='theme-node-lecture'>" +
            escapeHtml(c.code + " · " + (c.cn || "")) + "</div>" +
            c.nodes.map(function (n) {
              return "<label class='pick-item wide' title='" + escapeHtml(n.title) + "'>" +
                "<input type='checkbox' name='theme-nodes' value='" +
                escapeHtml(c.code + ":" + n.id) + "'>" +
                escapeHtml(n.title) + "</label>";
            }).join("") + "</div>";
        }).join("");
        updateSelection();
        return;
      }
      var t = themes.filter(function (x) { return x.id === themeSel.value; })[0];
      if (!t) { themeNodeBox.innerHTML = ""; return; }
      if (themeGoal) themeGoal.textContent = t.goal || "";
      if (themeHooks) {
        themeHooks.innerHTML = "<summary>这条主线可以怎么出题</summary><ul>" +
          (t.hooks || []).map(function (h) { return "<li>" + escapeHtml(h) + "</li>"; }).join("") +
          "</ul>";
        themeHooks.hidden = !(t.hooks || []).length;
      }
      themeNodeBox.innerHTML = (t.nodes || []).map(function (n) {
        return "<label class='pick-item wide' title='" + escapeHtml(n.title) + "'>" +
          "<input type='checkbox' name='theme-nodes' value='" + escapeHtml(n.lecture + ":" + n.id) + "'>" +
          "<span class='muted small'>[" + escapeHtml(n.lec_cn) + "]</span> " +
          escapeHtml(n.title) + "</label>";
      }).join("");
      (t.recommendations || []).forEach(function (rec) {
        var keys = rec.nodes.map(function (pair) { return pair.join(":"); });
        var titles = rec.nodes.map(function (pair) {
          var node = t.nodes.find(function (n) { return n.lecture === pair[0] && n.id === pair[1]; });
          return node ? pair[0] + " · " + node.title : pair.join(":");
        });
        var card = document.createElement("div");
        card.className = "gen-recommendation";
        card.innerHTML = "<strong>" + escapeHtml(titles.join(" × ")) + "</strong><p class='small muted'>" +
          escapeHtml(rec.bridge) + "</p><button type='button' class='btn small'>" +
          (IS_EN ? "Use recommended combination" : "使用推荐组合") + "</button>";
        q("button", card).addEventListener("click", function () {
          qa("input[name=theme-nodes]", themeNodeBox).forEach(function (el) {
            el.checked = keys.indexOf(el.value) >= 0;
          });
          actionSel.value = rec.action;
          var intent = q("textarea[name=intent]", form);
          if (!intent.value.trim() || intent.value === intent.dataset.recommended) {
            intent.value = rec.intent;
            intent.dataset.recommended = rec.intent;
          }
          updateSelection();
        });
        recommendations.appendChild(card);
        recommendations.hidden = false;
      });
      updateSelection();
    }

    function selectionProblem(nodes) {
      if (nodes.length < 2 || nodes.length > 4)
        return IS_EN ? "Select 2–4 concepts." : "请选择 2–4 个知识点。";
      var links = graphLinks.filter(function (edge) {
        return nodes.includes(edge[0]) && nodes.includes(edge[1]);
      });
      if (!links.some(function (edge) { return edge[0].slice(0, 3) !== edge[1].slice(0, 3); }))
        return IS_EN ? "Select concepts with a direct link across lectures." : "请选择至少含一条跨讲关系的知识点组合。";
      var reached = new Set([nodes[0]]);
      nodes.slice(1).forEach(function () {
        links.forEach(function (edge) {
          if (reached.has(edge[0]) || reached.has(edge[1])) edge.forEach(function (k) { reached.add(k); });
        });
      });
      if (reached.size !== nodes.length)
        return IS_EN ? "Connect all selected concepts through course links." : "请调整选点，让所选知识点连成一组。";
      return "";
    }

    function updateSelection() {
      var controls = qa("input[name=theme-nodes]", themeNodeBox);
      var chosen = new Set(controls.filter(function (el) { return el.checked; }).map(function (el) { return el.value; }));
      var neighbors = new Set();
      graphLinks.forEach(function (edge) {
        if (chosen.has(edge[0])) neighbors.add(edge[1]);
        if (chosen.has(edge[1])) neighbors.add(edge[0]);
      });
      controls.forEach(function (el) {
        el.closest("label").classList.toggle("connectable", chosen.size < 4 && !el.checked && neighbors.has(el.value));
      });
      selectionNote.textContent = !chosen.size ? "" : (selectionProblem(Array.from(chosen)) ||
        (IS_EN ? "Connected selection." : "所选知识点已连成一组。")) +
        (chosen.size < 4 && controls.some(function (el) { return !el.checked && neighbors.has(el.value); })
          ? (IS_EN ? " Outlined concepts link to your selection." : " 描边项与当前选点相连。") : "");
    }

    themeSel.addEventListener("change", renderTheme);
    themeNodeBox.addEventListener("change", updateSelection);
    renderTheme();

    function syncMode() {
      var comp = mode() === "composite";
      if (singleBox) singleBox.hidden = comp;
      if (compBox) compBox.hidden = !comp;
    }
    modeRadios.forEach(function (r) { r.addEventListener("change", syncMode); });
    syncMode();

    var preselectEl = q("#gen-preselect");
    var preselect = preselectEl ? JSON.parse(preselectEl.textContent || '""') : "";
    if (preselect === "MIX") {
      modeRadios.forEach(function (r) { r.checked = r.value === "composite"; });
      syncMode();
    } else if (preselect) {
      var hit = Array.prototype.some.call(chapterSel.options, function (o) { return o.value === preselect; });
      if (hit) { chapterSel.value = preselect; renderNodes(); }
    }

    function postJSON(url, body) {
      return fetch(url, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {})
      }).then(function (r) {
        return r.json().then(function (j) { return [r, j]; });
      }).then(function (pair) {
        if (!pair[0].ok) throw new Error(pair[1].error || "请求失败");
        return pair[1];
      });
    }

    function api(path, body) {
      return postJSON(window.mathUrl(path), body);
    }

    var progressStages = {
      prepare: ["Preparing request", "准备出题"], draft: ["Writing the question and solution", "生成题面和解答"],
      review: ["Checking the draft", "复核题面和解答"], revise: ["Revising after review", "根据复核修改"],
      anchors: ["Designing answer fields", "设计锚点"], checks: ["Designing verification checks", "设计校验"],
      rubric: ["Preparing the scoring guide", "生成评分依据"], options: ["Exploring Follow-up approaches", "设计子题候选方案"],
      followup: ["Writing the paper question", "生成纸面子题"], paper_check: ["Checking the paper draft", "核对子题草稿"],
      save: ["Saving draft", "保存草稿"]
    };
    var streaming = false;
    async function generateWithProgress(url, body) {
      if (streaming) throw new Error(IS_EN ? "A generation request is already running." : "已有一项生成正在进行。");
      streaming = true;
      var panel = q("#gen-progress"), progressBar = q("#gen-progress-bar");
      var stage = q("#gen-progress-stage"), elapsed = q("#gen-elapsed");
      var start = performance.now();
      function reportTime() {
        var seconds = Math.floor((performance.now() - start) / 1000);
        elapsed.textContent = (IS_EN ? "Elapsed " : "已用时 ") +
          Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
      }
      reportTime();
      progressBar.value = 0;
      stage.textContent = progressStages.prepare[IS_EN ? 0 : 1];
      panel.hidden = false;
      var timer = setInterval(reportTime, 1000);
      try {
        if (!window.ReadableStream || !window.TextDecoder) return await postJSON(url, body);
        var response = await fetch(url, {
          method: "POST", headers: {"Content-Type": "application/json", "Accept": "application/x-ndjson"},
          body: JSON.stringify(body || {})
        });
        if (!(response.headers.get("content-type") || "").includes("application/x-ndjson")) {
          var data = await response.json();
          if (!response.ok) throw new Error(data.error || "请求失败");
          return data;
        }
        var reader = response.body.getReader(), decoder = new TextDecoder(), pending = "";
        while (true) {
          var chunk = await reader.read();
          pending += decoder.decode(chunk.value, {stream: !chunk.done});
          var lines = pending.split("\n");
          pending = lines.pop();
          for (var line of lines) {
            if (!line.trim()) continue;
            var event = JSON.parse(line);
            if (event.event === "progress") {
              progressBar.value = Math.max(progressBar.value, Math.min(99, event.percent));
              var labels = progressStages[event.stage];
              if (labels) stage.textContent = labels[IS_EN ? 0 : 1];
            } else if (event.event === "result") {
              if (event.status >= 400) throw new Error(event.data.error || "请求失败");
              progressBar.value = 100;
              return event.data;
            }
          }
          if (chunk.done) throw new Error(IS_EN ? "The connection ended. Check your drafts before retrying."
            : "连接提前结束。重试前可以先看看草稿是否已保存。");
        }
      } finally {
        clearInterval(timer);
        panel.hidden = true;
        streaming = false;
      }
    }

    function getJSON(path) {
      return fetch(window.mathUrl(path)).then(function (r) {
        return r.json().then(function (j) { j.__status = r.status; return j; });
      }).then(function (j) {
        if (j.__status >= 400) throw new Error(j.error || "请求失败");
        return j;
      });
    }

    function run(btn, wait, req, ok) {
      var old = btn ? btn.textContent : "";
      if (btn) { btn.disabled = true; btn.textContent = wait; }
      if (errBox) errBox.hidden = true;
      if (hint) hint.textContent = wait;
      req.then(function (j) {
        if (btn) { btn.disabled = false; btn.textContent = old; }
        ok(j);
      }).catch(function (e) {
        if (btn) { btn.disabled = false; btn.textContent = old; }
        if (errBox) { errBox.textContent = e.message; errBox.hidden = false; }
        else alert(e.message);
        if (hint) hint.textContent = "出错了，看右边的红字。";
      });
    }

    function gates(issues, okText) {
      if (!issues || !issues.length) {
        return "<p class='gate-ok'>" + escapeHtml(okText || "这一步的检查都过了") + "</p>";
      }
      return "<div class='gate-bad'><b>" + issues.length + " 条要处理</b><ul>" +
        issues.map(function (x) { return "<li>" + escapeHtml(x) + "</li>"; }).join("") + "</ul></div>";
    }

    function refreshStepGates(root, issues) {
      if (!root) return;
      var old = q(".gate-ok, .gate-bad", root);
      if (!old) return;
      var tmp = document.createElement("div");
      tmp.innerHTML = gates(issues || [], IS_EN ? "Automated checks passed" : "机器检查通过");
      var next = tmp.firstElementChild;
      if (next) old.replaceWith(next);
    }

    function head(n, text) {
      return "<div class='step-head'><span class='step-no'>" + n + "</span><h2>" +
        escapeHtml(text) + "</h2></div>";
    }

    function setEmptyLayout(on) {
      var layout = q(".gen-layout");
      if (layout) layout.classList.toggle("gen-empty", !!on);
    }

    function updateStatus(step, issues) {
      var box = q("#gen-status");
      if (!box) return;
      if (!step) { box.hidden = true; return; }
      var names = { draft: "A", anchors: "B", checks: "C", saved: "D" };
      var n = (issues || []).length;
      box.hidden = false;
      var stepEl = q("#gen-status-step");
      var issueEl = q("#gen-status-issues");
      if (stepEl) {
        stepEl.textContent = step === "saved"
          ? (IS_EN ? "Current step: saved to bank" : "当前步骤：已入库")
          : (IS_EN ? "Current step " : "当前步骤 ") +
            (names[step] || step) + " · " + (STAGE_TEXT[names[step]] || step);
      }
      if (issueEl) {
        if (step === "saved" && !n) {
          issueEl.textContent = IS_EN ? "Saved to the question bank as a draft."
                                      : "已保存进题库，状态为 draft。";
          issueEl.className = "";
        } else if (n) {
          issueEl.textContent = IS_EN ? ("Whole draft: " + n + " issue(s) to fix.")
                                      : ("整题还有 " + n + " 条要处理。");
          issueEl.className = "bad";
        } else {
          issueEl.textContent = IS_EN ? "Automated checks passed."
                                      : "机器检查通过。";
          issueEl.className = "";
        }
      }
    }

    function textRows(s, min, max) {
      var n = String(s || "").split("\n").length + 1;
      return Math.max(min || 3, Math.min(max || 12, n));
    }

    function parseTwoText(raw) {
      var s = String(raw || "").replace(/^\s+|\s+$/g, "");
      var i = s.indexOf("\n");
      if (i < 0) return [s, ""];
      return [s.slice(0, i).replace(/^\s+|\s+$/g, ""), s.slice(i + 1).replace(/^\s+|\s+$/g, "")];
    }

    function sectionsFor(text) {
      var blocks = String(text || "").split(/\n\s*\n+/).map(function (s) {
        return s.replace(/^\s+|\s+$/g, "");
      }).filter(Boolean);
      if (!blocks.length) return [{ label: "Statement", text: "" }];
      return blocks.map(function (b, i) {
        var label = "Additional context";
        if (/\|.*\|/m.test(b) || /\$\$/.test(b) || /\\begin\{/.test(b) || /\[\[/.test(b)) {
          label = "Data / conditions";
        } else if (/(determine|decide|verify|compute|find|give|write|submit|audit|judge|explain|your task)/i.test(b)) {
          label = "Task";
        } else if (i === 0) {
          label = "Background";
        }
        return { label: label, text: b };
      });
    }

    function previewField(label, value, attrs, rows) {
      return "<label class='section-field preview-field'>" +
        "<span>" + escapeHtml(label) + "</span>" +
        "<div class='field-preview md' data-preview>" + escapeHtml(value) + "</div>" +
        "<textarea " + attrs + " rows='" + rows + "' hidden>" + escapeHtml(value) + "</textarea>" +
        "<span class='edit-tip'>Double-click to edit</span></label>";
    }

    function sectionField(sec, i) {
      return previewField(sec.label, sec.text, "data-section='" + i + "'",
        textRows(sec.text, 3, 10));
    }

    function startFieldEdit(field) {
      var pre = q("[data-preview]", field);
      var ta = q("textarea", field);
      if (!pre || !ta) return;
      ta.setAttribute("data-orig", ta.value);
      pre.hidden = true;
      ta.hidden = false;
      ta.focus();
    }

    function endFieldEdit(field) {
      var pre = q("[data-preview]", field);
      var ta = q("textarea", field);
      if (!pre || !ta || ta.hidden) return;
      ta.hidden = true;
      pre.hidden = false;
      api("/api/gen/render", { texts: [ta.value] }).then(function (res) {
        if (res.htmls && typeof res.htmls[0] === "string") {
          pre.innerHTML = res.htmls[0];
          mathIn(pre);
        }
      }).catch(function () {
        pre.textContent = ta.value;
      });
    }

    function previewFields(root) {
      var fields = qa(".preview-field", root);
      if (!fields.length) return;
      var texts = [];
      fields.forEach(function (f) {
        var pre = q("[data-preview]", f);
        var ta = q("textarea", f);
        if (!pre || !ta) return;
        texts.push(ta.value || "");
        pre.addEventListener("dblclick", function () { startFieldEdit(f); });
        ta.addEventListener("blur", function () { endFieldEdit(f); });
        ta.addEventListener("keydown", function (ev) {
          if (ev.key === "Escape") {
            ta.value = ta.getAttribute("data-orig") || "";
            endFieldEdit(f);
          }
        });
      });
      api("/api/gen/render", { texts: texts }).then(function (res) {
        var htmls = res.htmls || [];
        var i = 0;
        fields.forEach(function (f) {
          var pre = q("[data-preview]", f);
          if (!pre) return;
          if (typeof htmls[i] === "string") {
            pre.innerHTML = htmls[i];
            mathIn(pre);
          }
          i += 1;
        });
      }).catch(function () { /* leave the escaped raw text; editing still works */ });
    }

    function alignmentHtml(q, j) {
      var al = q.alignment || [];
      if (!Array.isArray(al)) al = [];
      var items = al.map(function (x) {
        if (typeof x === "string") x = { choice: x, where: "", how: "" };
        return "<li><b>" + escapeHtml(x.choice || "") + "</b>" +
          (x.where ? " <span class='ali-where'>“" + escapeHtml(x.where) + "”</span>" : "") +
          (x.how ? " <span class='ali-how'>" + escapeHtml(x.how) + "</span>" : "") + "</li>";
      }).join("");
      if (items) {
        return "<div class='alignment'><b>How this question reflects your choices</b>" +
          "<ul>" + items + "</ul></div>";
      }
      var chosen = [];
      qa("input[name=rules]:checked", form).forEach(function (el) {
        var lab = el.closest("label");
        if (lab) chosen.push(lab.textContent.trim());
      });
      qa("input[name=judgment]:checked", form).forEach(function (el) {
        var lab = el.closest("label");
        if (lab) chosen.push(lab.textContent.trim());
      });
      qa("input[name=cognitive]:checked", form).forEach(function (el) {
        var lab = el.closest("label");
        if (lab) chosen.push(lab.textContent.trim());
      });
      if (actionSel.value) chosen.push(actionSel.selectedOptions[0].textContent.trim());
      return "<div class='alignment'><b>How this question reflects your choices</b>" +
        "<p class='muted small'>This draft has no model-written explanation yet. " +
        (chosen.length ? "Selected: " + chosen.map(escapeHtml).join("；") : "No extra choices selected.") +
        " Regenerate the statement to get a line-by-line explanation.</p></div>";
    }

    function briefHtml(q) {
      var b = q.brief || {};
      var rows = [];
      if (b.scenario) rows.push("<div><b>Scenario</b><span>" + escapeHtml(b.scenario) + "</span></div>");
      if (b.deliverable) rows.push("<div><b>Deliverable</b><span>" + escapeHtml(b.deliverable) + "</span></div>");
      if ((b.points || []).length) rows.push("<div><b>Key points</b><span>" + b.points.map(escapeHtml).join("; ") + "</span></div>");
      if ((b.forbidden || []).length) rows.push("<div><b>Avoid</b><span>" + b.forbidden.map(escapeHtml).join("; ") + "</span></div>");
      if ((b.risks || []).length) rows.push("<div><b>Risks</b><span>" + b.risks.map(escapeHtml).join("; ") + "</span></div>");
      if (!rows.length) return "";
      return "<details class='brief-box'><summary>Design brief (model's reading)</summary><div class='brief-grid'>" +
        rows.join("") + "</div></details>";
    }

    function incompleteReviewText(mode) {
      if (mode === "composite") {
        return IS_EN ? "AI review incomplete. Cross-lecture integration is unassessed."
                     : "AI 复核未完成，跨讲整合尚未判定。";
      }
      return IS_EN ? "AI review incomplete." : "AI 复核未完成。";
    }

    function showDraft(j) {
      var oldId = state.id;
      state.id = j.id;
      state.last = j;
      var qq = j.question || {};
      if (oldId && oldId !== j.id) {
        stepAnchors.hidden = true;
        stepChecks.hidden = true;
        state.edits = 0;
      }
      var nClaims = (qq.solution_claims || []).length;
      var extra = "";
      if (j.mode === "composite") {
        var th = j.theme || {};
        var it = qq.integration || {};
        var uses = (it.uses || []).map(function (u) {
          return "<li><code>" + escapeHtml(u.node || "") + "</code> — " + escapeHtml(u.how || "") + "</li>";
        }).join("");
        extra = "<div class='bridge-block'><p class='muted small'>Synthesis · thread: " +
          escapeHtml(th.title || "") + "</p><p><b>Bridge:</b> " + escapeHtml(it.bridge || "—") + "</p>" +
          (uses ? "<ul class='muted small'>" + uses + "</ul>" : "") +
          "<p class='muted small'>If one node is removed: " + escapeHtml(it.remove_test || "—") + "</p></div>";
      }
      var secs = sectionsFor(qq.statement || "");
      var secHtml = secs.map(sectionField).join("");
      stepDraft.hidden = false;
      var empty = q("#step-empty");
      if (empty) empty.hidden = true;
      setEmptyLayout(false);
      var autoReview = j.auto_review || {};
      var incomplete = autoReview.status === "incomplete";
      var reviewNotice = incomplete
        ? "<p class='muted small' id='gen-review-incomplete' role='status'>" +
          escapeHtml((IS_EN ? "Initial " : "初次") + incompleteReviewText(j.mode) + " " +
            (IS_EN ? "Use AI review below to retry." : "可在下方点 AI 复核重试。")) + "</p>"
        : "";
      stepDraft.innerHTML = head(1, "Question statement") + extra + reviewNotice +
        "<p class='edit-note'>Double-click a rendered block to edit it; click elsewhere to render it again.</p>" +
        "<div class='edit-block'>" +
        "<label class='single-field'><span>Title</span><input id='edit-title' value='" +
        escapeHtml(qq.title || "") + "'></label>" +
        "<div class='section-editor'>" + secHtml + "</div>" +
        previewField("Standard solution", qq.solution || "", "id='edit-solution'",
          textRows(qq.solution || "", 6, 18)) +
        previewField("Deliverable", qq.delivery || "", "id='edit-delivery'", 3) +
        "</div>" +
        (autoReview.action_evidence ? "<p class='field-note'><strong>" +
          (IS_EN ? "Evidence in the response " : "复核确认的作答证据 ") +
          "</strong>" + escapeHtml(autoReview.action_evidence) + "</p>" : "") +
        alignmentHtml(qq, j) + briefHtml(qq) +
        gates(j.issues, IS_EN
          ? "Automated checks passed" + (nClaims ? " (" + nClaims + " numeric claims in the solution)" : "")
          : "机器检查通过" + (nClaims ? "（解答里 " + nClaims + " 个数值断言）" : "")) +
        "<div class='preview-actions'>" +
        "<button class='btn primary' id='go-anchors'></button>" +
        "<button class='btn ghost' id='redo-draft'>Regenerate statement</button></div>";
      var hasAnchors = ((state.last && state.last.anchors) || []).length > 0;
      q("#go-anchors").textContent = hasAnchors
        ? "Review regenerated anchors"
        : "Statement looks good, design anchors";
      q("#go-anchors").addEventListener("click", function () {
        if (hasAnchors) {
          showAnchors(state.last);
          return;
        }
        run(this, "Designing anchors…", generateWithProgress(window.mathUrl("/api/gen/draft/" + state.id + "/anchors"), {}), showAnchors);
      });
      q("#redo-draft").addEventListener("click", function () {
        stepAnchors.hidden = true;
        stepChecks.hidden = true;
        run(this, "Regenerating…", generateWithProgress(window.mathUrl("/api/gen/draft/" + state.id + "/restate"), {}), showDraft);
      });
      syncBar("draft");
      updateStatus("draft", j.issues || []);
      var gbtn = q("#gen-btn");
      if (gbtn) gbtn.textContent = "Regenerate with current choices";
      if (hint) hint.textContent = "Edit any box directly; one Save button is at the bottom. Then move to anchors.";
      previewFields(stepDraft);
      mathIn(stepDraft);
      stepDraft.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    function showAnchors(j) {
      state.last = j;
      var listA = j.anchors || [];
      var rows = listA.map(function (a, idx) {
        var key = a.key || ("k" + (idx + 1));
        var how = ((a.validator || {}).name === "manual") ? "Teacher review" : "Machine check";
        var text = (a.label || "") + (a.hint ? "\n\n" + a.hint : "");
        return "<div class='edit-item'><div class='edit-item-head'><b>Anchor " + (idx + 1) +
          "</b><span class='chip'>" + how + "</span><code>" + escapeHtml(key) + "</code></div>" +
          "<textarea data-anchor-key='" + escapeHtml(key) + "' rows='" + textRows(text, 3, 8) + "'>" +
          escapeHtml(text) + "</textarea></div>";
      }).join("");
      stepAnchors.hidden = false;
      stepChecks.hidden = true;
      stepAnchors.innerHTML = head(2, "Anchors: what the student must hand in") +
        "<p class='edit-note'>One box per anchor. First line = anchor name; following lines = what to fill. " +
        "Clear a box to remove it; keep at least one.</p>" +
        (rows ? "<div class='edit-list'>" + rows + "</div>" : "<p class='muted'>No anchors yet.</p>") +
        gates(j.step_issues || j.issues) +
        "<div class='preview-actions'><button class='btn primary' id='go-checks'></button></div>";
      var hasChecks = !!(state.last && Object.prototype.hasOwnProperty.call(state.last, "checks"));
      q("#go-checks").textContent = hasChecks
        ? "Review regenerated checks"
        : "Anchors look good, design checks";
      q("#go-checks").addEventListener("click", function () {
        if (hasChecks) {
          showChecks(state.last);
          return;
        }
        run(this, "Designing checks…", generateWithProgress(window.mathUrl("/api/gen/draft/" + state.id + "/checks"), {}), showChecks);
      });
      syncBar("anchors");
      updateStatus("anchors", j.issues || []);
      refreshStepGates(stepDraft, j.issues || []);
      mathIn(stepAnchors);
      stepAnchors.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    function showChecks(j) {
      state.last = j;
      var list = j.checks || [];
      var rows = list.map(function (c, idx) {
        var cid = c.id || ("c" + (idx + 1));
        var text = (c.title || "") + (c.prompt ? "\n\n" + c.prompt : "");
        return "<div class='edit-item'><div class='edit-item-head'><b>Check " + (idx + 1) +
          "</b><span class='chip'>" + escapeHtml(c.kind || "property") + "</span><code>" +
          escapeHtml(cid) + "</code></div>" +
          "<textarea data-check-id='" + escapeHtml(cid) + "' rows='" + textRows(text, 3, 8) + "'>" +
          escapeHtml(text) + "</textarea></div>";
      }).join("");
      stepChecks.hidden = false;
      stepChecks.innerHTML = head(3, "Checks (0–2)") +
        "<p class='edit-note'>One box per check. First line = check title; following lines = what to verify. " +
        "Clear a box to remove that check.</p>" +
        (rows ? "<div class='edit-list'>" + rows + "</div>" :
          "<p class='muted'>No checks for this question — that is allowed; the anchors still count.</p>") +
        gates(j.step_issues || j.issues) +
        "<div class='preview-actions'><button class='btn primary' id='go-save'>Save to question bank</button></div>";
      q("#go-save").addEventListener("click", function () {
        run(this, "Generating rubric and saving…", generateWithProgress(window.mathUrl("/api/gen/draft/" + state.id + "/save"), {}), showSaved);
      });
      syncBar("checks");
      updateStatus("checks", j.issues || []);
      refreshStepGates(stepDraft, j.issues || []);
      refreshStepGates(stepAnchors, j.issues || []);
      mathIn(stepChecks);
      stepChecks.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    function showSaved(j3) {
      if (!stepFollowup) return;
      stepFollowup.hidden = false;
      setEmptyLayout(false);
      updateStatus("saved", []);
      stepFollowup.innerHTML = head(4, "Follow-up (paper exam)") +
        "<div class='preview-actions'><a class='btn primary' href='" + window.mathUrl("/generate?parent=") +
        encodeURIComponent(j3.id) + "'>" + (IS_EN ? "Design a Follow-up" : "设计 Follow-up") +
        "</a><a class='btn ghost' href='" + escapeHtml(j3.url || "#") + "'>" +
        (IS_EN ? "Open saved question" : "打开已入库题目") + "</a></div>";
      stepFollowup.scrollIntoView({ behavior: "smooth", block: "start" });
      mathIn(stepFollowup);
    }

    var designer = q("#followup-designer");
    if (designer) {
      stepFollowup = q("#followup-preview");
      var suggest = q("#fu-suggest"), generate = q("#fu-generate");
      var options = q("#fu-options"), feedback = q("#fu-status");
      function field(name) { return q("[name='" + name + "']", designer); }
      function requestFollowup(url, body, done) {
        suggest.disabled = generate.disabled = true;
        feedback.textContent = IS_EN ? "Working…" : "处理中…";
        generateWithProgress(url, body).then(function (data) {
          done(data);
          feedback.textContent = "";
        }).catch(function (error) {
          feedback.textContent = error.message;
        }).finally(function () {
          suggest.disabled = generate.disabled = false;
        });
      }
      suggest.addEventListener("click", function () {
        requestFollowup(designer.dataset.options, {
          opinion: field("opinion").value, lang: field("lang").value
        }, function (data) {
          options.replaceChildren();
          (data.options || []).forEach(function (plan) {
            var card = document.createElement("div");
            card.className = "gen-recommendation";
            card.innerHTML = "<strong>" + (plan.relation === "similar" ? "Similar" : "Follow-up") +
              "</strong><p>" + escapeHtml(plan.relationship) + "</p><p>" + escapeHtml(plan.capability) +
              "</p><button class='btn' type='button'>" + (IS_EN ? "Use this approach" : "采用这一方案") + "</button>";
            q("button", card).addEventListener("click", function () {
              field("relation").value = plan.relation;
              field("relationship").value = plan.relationship;
              field("focus").value = plan.capability;
              field("relationship").focus();
            });
            options.appendChild(card);
          });
          options.hidden = !options.children.length;
        });
      });
      generate.addEventListener("click", function () {
        var body = {};
        ["lang", "relation", "relationship", "focus", "opinion"].forEach(function (name) {
          body[name] = field(name).value.trim();
        });
        if (!body.relationship && !body.focus && !body.opinion) {
          feedback.textContent = IS_EN ? "Choose an approach or describe what to assess." : "请选择候选方案，或填写出题要求。";
          return;
        }
        requestFollowup(designer.dataset.generate, body, showFollowup);
      });
    }

    function fuRubricRow(r) {
      return "<div class='edit-item fu-rub-row'><textarea data-fu-criterion rows='2'>" +
        escapeHtml((r && r.criterion) || "") + "</textarea>" +
        "<input type='number' min='0' step='0.5' data-fu-points value='" +
        escapeHtml(String(r && r.points != null ? r.points : "")) + "'>" +
        "<button type='button' class='btn ghost' data-fu-remove='1'>×</button></div>";
    }

    function collectFollowupBody() {
      return {
        title: (q("#fu-title") || {}).value || "",
        statement: ((q("[data-fu-field='statement'] textarea", stepFollowup) || {}).value || "").trim(),
        delivery: ((q("[data-fu-field='delivery'] textarea", stepFollowup) || {}).value || "").trim(),
        solution: ((q("[data-fu-field='solution'] textarea", stepFollowup) || {}).value || "").trim(),
        rubric: qa(".fu-rub-row", stepFollowup).map(function (row) {
          return {
            criterion: ((q("[data-fu-criterion]", row) || {}).value || "").trim(),
            points: Number((q("[data-fu-points]", row) || {}).value || 0)
          };
        }).filter(function (r) { return r.criterion; })
      };
    }

    function showFollowup(j, saved) {
      if (!stepFollowup) return;
      var f = j.followup || {};
      var rows = (f.rubric || []).map(fuRubricRow).join("");
      stepFollowup.hidden = false;
      stepFollowup.innerHTML = head(4, "Follow-up (paper exam)") +
        "<p class='edit-note'>" + (saved ? "已保存。" : "Follow-up 已生成并保存为 draft。") +
        " 父题 " + escapeHtml(f.parent_code || "") +
        "，独立 follow-up 库，无 AI 交互，学生看不到原题。双击渲染块可修改；改完保存。</p>" +
        "<div class='edit-block'>" +
        "<label class='single-field'><span>Title</span><input id='fu-title' value='" +
        escapeHtml(f.title || "") + "'></label>" +
        previewField("Question statement", f.statement || "", "data-fu-field='statement'",
          textRows(f.statement || "", 4, 14)) +
        previewField("Answer key", f.solution || "", "data-fu-field='solution'",
          textRows(f.solution || "", 5, 16)) +
        previewField("Delivery", f.delivery || "", "data-fu-field='delivery'", 3) +
        "</div>" +
        "<div class='edit-block'><span class='pick-title'>Rubric（3–5 条，合计 10 分）</span>" +
        "<div id='fu-rubric'>" + rows + "</div>" +
        "<button type='button' class='btn ghost' id='fu-add-rubric'>+ Add rubric row</button></div>" +
        "<div class='preview-actions'>" +
        "<button class='btn primary' id='fu-save'>Save edits</button>" +
        "<a class='btn ghost' href='" + escapeHtml(j.parent_url || "#") + "'>Open parent question</a>" +
        "<a class='btn ghost' href='" + window.mathUrl("/followups/") + escapeHtml(f.id || "") + "'>Open detail page</a>" +
        "</div><p class='muted small' id='fu-msg'></p>";
      previewFields(stepFollowup);
      var add = q("#fu-add-rubric");
      if (add) add.addEventListener("click", function () {
        var box = q("#fu-rubric");
        if (!box || qa(".fu-rub-row", box).length >= 5) return;
        box.insertAdjacentHTML("beforeend", fuRubricRow({ criterion: "", points: 2 }));
      });
      var rubricBox = q("#fu-rubric");
      if (rubricBox) rubricBox.addEventListener("click", function (ev) {
        var btn = ev.target.closest("[data-fu-remove]");
        if (!btn) return;
        var row = btn.closest(".fu-rub-row");
        if (row && qa(".fu-rub-row", rubricBox).length > 1) row.remove();
      });
      var save = q("#fu-save");
      if (save) save.addEventListener("click", function () {
        var body = collectFollowupBody();
        run(save, "Saving Follow-up…",
          api("/api/followups/" + encodeURIComponent(f.id) + "/edit", body),
          function (j2) { showFollowup(j2, true); });
      });
      stepFollowup.scrollIntoView({ behavior: "smooth", block: "start" });
      mathIn(stepFollowup);
    }

    function syncBar(step) {
      state.current = step;
      if (state.id) setDraftUrl(state.id);
      loadDraftList();
      var bar = q("#gen-ai-bar");
      if (!bar) return;
      bar.hidden = false;
      var sel = q("#gen-ai-target");
      if (sel) {
        Array.prototype.forEach.call(sel.options, function (o) {
          if (o.value === "anchors") o.disabled = stepAnchors.hidden;
          if (o.value === "checks") o.disabled = stepChecks.hidden;
        });
        sel.value = step;
      }
    }

    function collectBody() {
      var body = {};
      var title = q("#edit-title");
      if (title) {
        body.title = title.value;
        body.solution = (q("#edit-solution") || {}).value || "";
        body.delivery = (q("#edit-delivery") || {}).value || "";
        var secs = qa("[data-section]", stepDraft);
        if (secs.length) {
          body.statement = secs.map(function (x) { return x.value.replace(/^\s+|\s+$/g, ""); })
            .filter(Boolean).join("\n\n");
        }
      }
      var aanchors = qa("[data-anchor-key]", stepAnchors);
      if (!stepAnchors.hidden) {
        body.replace_anchors = true;
        body.anchors = aanchors.map(function (x) {
          var two = parseTwoText(x.value);
          return { key: x.getAttribute("data-anchor-key"), label: two[0], hint: two[1] };
        }).filter(function (a) { return a.label || a.hint; });
      }
      var cchecks = qa("[data-check-id]", stepChecks);
      if (!stepChecks.hidden) {
        body.replace_checks = true;
        body.checks = cchecks.map(function (x) {
          var two = parseTwoText(x.value);
          return { id: x.getAttribute("data-check-id"), title: two[0], prompt: two[1] };
        }).filter(function (c) { return c.title || c.prompt; });
      }
      return body;
    }

    function bindGenBar() {
      var bar = q("#gen-ai-bar");
      if (!bar) return;
      var target = q("#gen-ai-target");
      var instr = q("#gen-ai-instruction");
      var msg = q("#gen-bar-msg");
      var note = q("#gen-bar-note");
      var btnSave = q("#gen-save-edits");
      var btnRevise = q("#gen-ai-revise");
      var btnReview = q("#gen-ai-review");

      function refresh(j) {
        if (state.current === "anchors") showAnchors(j);
        else if (state.current === "checks") showChecks(j);
        else showDraft(j);
      }

      btnSave.addEventListener("click", function () {
        if (!state.id) return;
        var body = collectBody();
        if (!Object.keys(body).length) {
          if (msg) msg.textContent = "Nothing to save.";
          return;
        }
        run(btnSave, "Saving edits…", api("/api/gen/draft/" + state.id + "/edit", body), function (j2) {
          var issues = j2.issues || [];
          if (msg) msg.textContent = issues.length ? "Saved with " + issues.length + " issue(s)." : "Saved.";
          if (note) {
            note.hidden = !issues.length;
            if (issues.length) {
              note.innerHTML = "<b>Machine checks still need attention:</b><ul>" +
                issues.map(function (x) { return "<li>" + escapeHtml(x) + "</li>"; }).join("") + "</ul>";
            }
          }
          state.last = j2;
          refresh(j2);
        });
      });

      btnRevise.addEventListener("click", function () {
        if (!state.id) return;
        var instruction = (instr.value || "").replace(/^\s+|\s+$/g, "");
        if (!instruction) {
          if (msg) msg.textContent = IS_EN ? "Write one instruction first." : "先写一句要改什么。";
          instr.focus();
          return;
        }
        var which = target.value;
        var url = which === "anchors" ? "/revise-anchors"
          : which === "checks" ? "/revise-checks" : "/revise";
        run(btnRevise, "Asking the model…", api("/api/gen/draft/" + state.id + url, { instruction: instruction }), function (j2) {
          if (msg) msg.textContent = "Model revision applied.";
          if (which === "anchors") {
            showAnchors({ anchors: j2.anchors || [], issues: j2.issues || [] });
          } else if (which === "checks") {
            showChecks({ checks: j2.checks || [], issues: j2.issues || [] });
          } else {
            state.edits = (state.edits || 0) + 1;
            showDraft(j2);
          }
        });
      });

      btnReview.addEventListener("click", function () {
        if (!state.id) return;
        var did = state.id;
        var draft = state.last;
        if (msg) msg.textContent = "";
        if (note) note.hidden = true;
        run(btnReview, "Reviewing…", api("/api/gen/draft/" + did + "/review", {}), function (j2) {
          if (state.id !== did || state.last !== draft) return;
          var probs = j2.problems || [];
          var reviewed = j2.review_status === "completed";
          var notice = q("#gen-review-incomplete", stepDraft);
          if (notice && reviewed) notice.hidden = true;
          if (msg) msg.textContent = reviewed
            ? (probs.length
              ? (IS_EN ? probs.length + " review note(s)." : "发现 " + probs.length + " 条复核问题。")
              : (IS_EN ? "No hard mathematical problems found." : "未发现硬问题。"))
            : incompleteReviewText(j2.mode);
          if (note) {
            note.hidden = false;
            var html = !reviewed
              ? "<p>" + (IS_EN ? "Use AI review to retry." : "可再次点 AI 复核重试。") + "</p>"
              : probs.length ? "<b>" + (IS_EN ? "Issues found in AI review" : "AI 复核发现的问题") + "</b><ul>" +
              probs.map(function (x) { return "<li>" + escapeHtml(x) + "</li>"; }).join("") + "</ul>" :
              "";
            if (reviewed && j2.scenario_note) html += "<p class='muted small'>" + escapeHtml(j2.scenario_note) + "</p>";
            if (reviewed && j2.action_evidence) html += "<p class='muted small'>" +
              (IS_EN ? "Student evidence " : "作答证据 ") + escapeHtml(j2.action_evidence) + "</p>";
            if ((j2.issues || []).length) {
              html += "<p class='muted small'>" + (IS_EN
                ? j2.issues.length + " automated check issue(s). See the draft above."
                : "还有 " + j2.issues.length + " 项机器检查问题，见上方草稿。") + "</p>";
            }
            note.innerHTML = html;
            note.hidden = !html;
          }
        });
      });
    }

    bindGenBar();

    var TAG_EN = {
      "解释": "Explain", "方法": "Method", "过程": "Process", "结果": "Result",
      "理解": "Understand", "应用": "Apply", "分析": "Analyse",
      "评价": "Evaluate", "创造": "Create"
    };
    function tagValue(v) {
      return document.documentElement.lang === "en" ? (TAG_EN[v] || v) : v;
    }

    function readBrief() {
      var body = {
        mode: mode(),
        intent: (q("textarea[name=intent]", form) || {}).value || "",
        ref: (q("textarea[name=ref]", form) || {}).value || "",
        action: actionSel.value,
        rules: qa("input[name=rules]:checked", form).map(function (el) { return el.value; }),
        judgment: qa("input[name=judgment]:checked", form).map(function (el) { return tagValue(el.value); }).join(" + "),
        cognitive: qa("input[name=cognitive]:checked", form).map(function (el) { return tagValue(el.value); }).join(" + "),
        lang: (q("select[name=lang]", form) || {}).value || "zh"
      };
      if (body.mode === "composite") {
        body.theme = themeSel.value;
        body.nodes = qa("input[name=theme-nodes]:checked", form).map(function (el) { return el.value; });
      } else {
        body.chapter = chapterSel.value;
        body.nodes = qa("input[name=nodes]:checked", form).map(function (el) { return el.value; });
      }
      return body;
    }

    function briefProblem(body) {
      if (!(body.intent || "").trim() && !body.action)
        return IS_EN ? "Choose a task or enter your authoring instructions." : "请选择学生主要任务，或填写出题意图。";
      if (body.mode === "composite") {
        return selectionProblem(body.nodes);
      }
      if (!body.nodes.length) return "至少勾一个知识点";
      return "";
    }

    // ---------- 草稿暂存 / 续出 ----------
    function setDraftUrl(id) {
      try {
        var u = new URL(window.location.href);
        if (id) u.searchParams.set("draft", id);
        else u.searchParams.delete("draft");
        history.replaceState(null, "", u.pathname + (u.search || "") + (u.hash || ""));
      } catch (e) { /* 老浏览器不支持就算了 */ }
    }

    function fmtTs(ts) {
      if (!ts) return "";
      var d = new Date(ts * 1000);
      function p(n) { return (n < 10 ? "0" : "") + n; }
      return (d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
    }

    function setTagChecks(name, stored) {
      var parts = String(stored || "").split(/\s*\+\s*/).filter(Boolean);
      qa("input[name=" + name + "]", form).forEach(function (el) {
        var zh = el.value;
        var en = TAG_EN[zh] || zh;
        el.checked = parts.indexOf(zh) >= 0 || parts.indexOf(en) >= 0;
      });
    }

    function hydrateBrief(b) {
      b = b || {};
      var m = b.mode === "composite" ? "composite" : "single";
      modeRadios.forEach(function (r) { r.checked = r.value === m; });
      syncMode();
      var langSel = q("select[name=lang]", form);
      if (langSel && b.lang) langSel.value = (b.lang === "en") ? "en" : "zh";
      var intentEl = q("textarea[name=intent]", form);
      if (intentEl) {
        intentEl.value = b.intent || "";
        delete intentEl.dataset.recommended;
      }
      actionSel.value = b.action || "";
      var refEl = q("textarea[name=ref]", form);
      if (refEl) refEl.value = b.ref || "";
      qa("input[name=rules]", form).forEach(function (el) {
        el.checked = (b.rules || []).indexOf(el.value) >= 0;
      });
      setTagChecks("judgment", b.judgment);
      setTagChecks("cognitive", b.cognitive);
      q("#gen-advanced").open = Boolean(b.judgment || b.cognitive);
      if (m === "composite") {
        if (themeSel) { themeSel.value = b.theme || "custom"; renderTheme(); }
        var wanted = b.nodes || [];
        qa("input[name=theme-nodes]", form).forEach(function (el) {
          el.checked = wanted.indexOf(el.value) >= 0;
        });
        updateSelection();
      } else {
        if (chapterSel && b.chapter) { chapterSel.value = b.chapter; renderNodes(); }
        var ids = b.nodes || [];
        qa("input[name=nodes]", form).forEach(function (el) {
          el.checked = ids.indexOf(el.value) >= 0;
        });
      }
    }

    function applyResume(j) {
      if (!j || !j.id) return;
      state.id = j.id;
      state.edits = 0;
      hydrateBrief(j.brief || {});
      showDraft(j);
      if (j.stage === "B" || j.stage === "C") showAnchors(j);
      if (j.stage === "C") showChecks(j);
      setDraftUrl(j.id);
      loadDraftList();
      if (hint) hint.textContent = IS_EN
        ? "Draft resumed. Every step is saved on the server."
        : "已恢复草稿；每一步都会自动暂存到服务器。";
    }

    function doResumeDraft(id) {
      getJSON("/api/gen/draft/" + encodeURIComponent(id) + "/resume").then(applyResume).catch(function (e) {
        if (errBox) { errBox.textContent = e.message; errBox.hidden = false; }
        setDraftUrl(null);
        loadDraftList();
      });
    }

    function resumeDraft(id) {
      if (state.id && state.id !== id) {
        var msg = IS_EN ? "Switch drafts? Unsaved text edits in the current draft will be lost."
                        : "切换草稿？当前草稿里还没保存的文字修改会丢失。";
        askConfirm(msg).then(function (ok) {
          if (ok) doResumeDraft(id);
        });
        return;
      }
      doResumeDraft(id);
    }

    function loadDraftList() {
      var panel = q("#gen-drafts");
      var listBox = q("#gen-draft-list");
      if (!panel || !listBox) return;
      getJSON("/api/gen/drafts").then(function (j) {
        var drafts = j.drafts || [];
        if (!drafts.length) { panel.hidden = true; listBox.innerHTML = ""; return; }
        panel.hidden = false;
        listBox.innerHTML = drafts.map(function (d) {
          var title = d.title || (d.intent ? d.intent.slice(0, 56) : (IS_EN ? "Untitled draft" : "未命名草稿"));
          var meta = (MODE_TEXT[d.mode] || d.mode) + " · " + (d.chapter || "-") + " · " +
            (STAGE_TEXT[d.stage] || d.stage) + " · " + fmtTs(d.ts);
          return "<div class='gen-draft" + (state.id === d.id ? " current" : "") +
            "' data-draft-id='" + escapeHtml(d.id) + "'>" +
            "<h3>" + escapeHtml(title) + "</h3>" +
            "<p class='meta'>" + escapeHtml(meta) + "</p>" +
            "<div class='acts'>" +
            "<button class='btn' data-draft-act='resume'>" + (IS_EN ? "Continue" : "继续") + "</button>" +
            "<button class='btn ghost' data-draft-act='close'>" + (IS_EN ? "End" : "结束") + "</button>" +
            "</div></div>";
        }).join("");
      }).catch(function () { panel.hidden = true; });
    }

    function closeDraft(id) {
      var msg = IS_EN ? "End this draft? It will leave the resume list."
                      : "结束这份草稿？它会从「继续上次」列表里消失。";
      askConfirm(msg, {okText: IS_EN ? "End" : "结束", danger: true}).then(function (ok) {
        if (!ok) return;
        api("/api/gen/draft/" + encodeURIComponent(id) + "/close", {}).then(function () {
          if (state.id === id) { state.id = null; startNewDraft(); return; }
          loadDraftList();
        }).catch(function (e) {
          if (errBox) { errBox.textContent = e.message; errBox.hidden = false; }
        });
      });
    }

    function stashAndBack() {
      if (!state.id) return;
      var body = collectBody();
      function go() { window.location.href = window.mathUrl("/generate"); }
      if (!Object.keys(body).length) { go(); return; }
      run(q("#gen-stash"), IS_EN ? "Saving…" : "暂存中…",
        api("/api/gen/draft/" + state.id + "/edit", body), function () { go(); });
    }

    function closeCurrentDraft() {
      if (!state.id) return;
      var msg = IS_EN ? "End this draft? It stays on disk but leaves the resume list."
                      : "结束这一轮？草稿会留档，但不再出现在「继续上次」里。";
      askConfirm(msg, {okText: IS_EN ? "End" : "结束", danger: true}).then(function (ok) {
        if (!ok) return;
        run(q("#gen-close"), IS_EN ? "Closing…" : "结束中…",
          api("/api/gen/draft/" + state.id + "/close", {}), function () {
            state.id = null;
            setDraftUrl(null);
            window.location.href = window.mathUrl("/generate");
          });
      });
    }

    function resetNewDraft() {
      state.id = null;
      state.last = null;
      state.edits = 0;
      stepDraft.hidden = true;
      stepAnchors.hidden = true;
      stepChecks.hidden = true;
      if (stepFollowup) { stepFollowup.hidden = true; stepFollowup.innerHTML = ""; }
      var empty = q("#step-empty");
      if (empty) empty.hidden = false;
      setEmptyLayout(true);
      updateStatus(null);
      var bar = q("#gen-ai-bar");
      if (bar) bar.hidden = true;
      setDraftUrl(null);
      var gbtn = q("#gen-btn");
      if (gbtn) gbtn.textContent = IS_EN ? "Generate question" : "生成题目";
      if (hint) hint.textContent = IS_EN
        ? "Fill in the left form, then generate a new question."
        : "填好左边，生成一道新题。";
      loadDraftList();
      window.scrollTo({ top: 0, behavior: "smooth" });
    }

    function startNewDraft() {
      if (state.id) {
        var ask = IS_EN ? "Start a new draft? The current draft stays saved in the resume list, but unsaved text edits will be lost."
                        : "新开一轮？当前草稿仍会留在「继续上次」里，但还没保存的文字修改会丢失。";
        askConfirm(ask, {okText: IS_EN ? "Start" : "开始", danger: false}).then(function (ok) {
          if (ok) resetNewDraft();
        });
        return;
      }
      resetNewDraft();
    }

    var draftPanel = q("#gen-drafts");
    if (draftPanel) {
      draftPanel.addEventListener("click", function (ev) {
        if (!ev.target || !ev.target.closest) return;
        var btn = ev.target.closest("[data-draft-act]");
        if (!btn) return;
        var card = btn.closest("[data-draft-id]");
        if (!card) return;
        var id = card.getAttribute("data-draft-id");
        if (btn.getAttribute("data-draft-act") === "resume") resumeDraft(id);
        else closeDraft(id);
      });
    }
    var btnStash = q("#gen-stash");
    if (btnStash) btnStash.addEventListener("click", stashAndBack);
    var btnClose = q("#gen-close");
    if (btnClose) btnClose.addEventListener("click", closeCurrentDraft);
    var btnNew = q("#gen-new");
    if (btnNew) btnNew.addEventListener("click", startNewDraft);

    // 一次生成 = 一个草稿会话：没草稿时「开始生成」，有草稿时按表单里的新要求重出
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var body = readBrief();
      var bad = briefProblem(body);
      if (bad) { if (errBox) { errBox.textContent = bad; errBox.hidden = false; } return; }
      stepAnchors.hidden = true;
      stepChecks.hidden = true;
      var wait = IS_EN ? "Generating…" : "出题中…";
      if (state.id) {
        run(q("#gen-btn"), wait,
          generateWithProgress(window.mathUrl("/api/gen/draft/" + state.id + "/regenerate"), body), showDraft);
      } else {
        run(q("#gen-btn"), wait, generateWithProgress(window.mathUrl("/api/gen/draft"), body), showDraft);
      }
    });

    var initialDraft = "";
    try { initialDraft = new URLSearchParams(window.location.search).get("draft") || ""; } catch (e) {}
    loadDraftList();
    if (initialDraft) resumeDraft(initialDraft);
    else setEmptyLayout(true);
  }

  // ---------- 题目页操作 ----------
  qa("[data-action]").forEach(function (b) {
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

  function escapeHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }
})();
