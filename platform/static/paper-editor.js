(() => {
  "use strict";

  const tr = (en, zh) => document.documentElement.lang.startsWith("zh") ? zh : en;
  const questionFields = ["prompt", "reference", "special"];
  const criterionFields = ["reference", "full", "partial", "zero", "alternatives"];
  const pointText = value => String(Math.round(value * 10000) / 10000);
  const pointSum = rows => Number(pointText(rows.reduce((sum, row) => sum + row.points, 0)));
  const combine = (first, second) => [first, second].filter(text => text.trim()).join("\n\n");
  const unique = rows => [...new Set(rows)];
  const amount = value => Number.isFinite(Number(value)) ? Number(value) : 0;

  function element(tag, css, text) {
    const node = document.createElement(tag);
    if (css) node.className = css;
    if (text != null) node.textContent = text;
    return node;
  }

  function button(label, handler, css = "") {
    const control = element("button", `pge-button${css ? ` ${css}` : ""}`, label);
    control.type = "button";
    control.addEventListener("click", handler);
    return control;
  }

  function rubricRow(row) {
    return Object.fromEntries([
      ["id", row.id], ["points", amount(row.points)], ["depends_on", [...(row.depends_on || [])]],
      ...criterionFields.map(key => [key, String(row[key] ?? "")]),
    ]);
  }

  function questionRow(row) {
    const key=row.reference;
    const criteria=row.tf_cell?[{id:"TF",points:row.points,reference:key,full:"Matches the T/F key",
      partial:"No partial marks",zero:"Different answer",alternatives:"",depends_on:[]}]:row.criteria;
    return Object.fromEntries([
      ["id", row.id], ["label", String(row.label ?? "")], ["points", amount(row.points)],
      ["criteria", (criteria || []).map(rubricRow)],
      ...(row.tf_cell?[["tf_cell",{...row.tf_cell}]]:[]),
      ...questionFields.map(key => [key, String(row[key] ?? "")]),
    ]);
  }

  function textParts(source, kind) {
    const text = source.replace(/\r\n?/g, "\n");
    let end = 0;
    return window.proseEditor.sectionsFor(text, kind).map(part => {
      const start = Math.max(end, text.indexOf(part.text, end));
      const gap = text.slice(end, start);
      end = start + part.text.length;
      return {...part, start, end, gap};
    });
  }

  function prose(label, row, key, kind, changed) {
    const field = element("section", "pge-prose");
    const editor = element("div", "section-editor");
    const initial = row[key].replace(/\r\n?/g, "\n");
    const parts = textParts(initial, kind);
    if (parts.length > 1) field.append(element("h4", "", label));
    else field.setAttribute("aria-label", label);
    field.append(editor);
    editor.innerHTML = parts.map(part => window.proseEditor.previewField(
      parts.length === 1 ? label : part.label, part.text, "", window.proseEditor.textRows(part.text, 3, 10),
    )).join("");
    const inputs = [...editor.querySelectorAll("textarea")];
    const tail = initial.slice(parts.at(-1).end);
    if (parts.length === 1) editor.classList.add("pge-prose-single");
    for (const input of inputs) {
      input.closest(".preview-field").querySelector("[data-preview]").dataset.empty = tr("Empty", "未填写");
    }
    function sync() {
      const next = parts.map((part, index) => part.gap + inputs[index].value).join("") + tail;
      if (row[key] === next) return;
      row[key] = next;
      changed();
    }
    window.proseEditor.previewFields(editor);
    editor.addEventListener("input", sync);
    editor.addEventListener("keydown", event => {
      if (event.key === "Escape" && event.target.matches("textarea")) sync();
    });
    return field;
  }

  function inputField(label, row, key, changed, css = "") {
    const field = element("label", `pge-field ${css}`);
    const input = element("input");
    input.value = row[key];
    if (key === "points") {
      input.type = "number";
      input.min = "0";
      input.max = "100000";
      input.step = "0.0001";
      input.inputMode = "decimal";
    } else {
      input.type = "text";
      input.maxLength = 128;
    }
    input.addEventListener("input", () => {
      const next = key === "points" ? amount(input.value) : input.value;
      if (next === row[key]) return;
      row[key] = next;
      changed();
    });
    field.append(element("span", "", label), input);
    return field;
  }

  function questionWarnings(question, questions) {
    const warnings = [];
    const {criteria} = question;
    const normalized = text => text.toLocaleLowerCase().replace(/\s/g, "");
    if (!question.label.trim()) warnings.push(tr("Enter a question number.", "请填写题号。"));
    else if (questions.some(row => row !== question && normalized(row.label) === normalized(question.label))) {
      warnings.push(tr("This question number is used twice.", "题号重复。"));
    }
    if (!question.prompt.trim()) warnings.push(tr("Add the question text.", "请填写题面。"));
    if (!question.reference.trim()) warnings.push(tr("Add the reference answer.", "请填写参考答案。"));
    if (question.points <= 0 || question.points > 100000 || Number(pointText(question.points)) !== question.points) {
      warnings.push(tr("Enter valid question points.", "请填写有效题目分值。"));
    }
    if (!criteria.length) {
      warnings.push(tr("Add scoring criteria.", "请填写采分点。"));
      return warnings;
    }
    const sum = pointSum(criteria);
    if (sum !== question.points) warnings.push(tr(
      `Criteria add up to ${sum} of ${question.points} points.`, `采分点合计 ${sum} 分，题目满分 ${question.points} 分。`,
    ));
    const completed = new Set();
    const fullConditions = new Set();
    for (const row of criteria) {
      const conditions = [row.full, row.partial, row.zero].map(normalized).filter(Boolean);
      if (row.points <= 0 || Number(pointText(row.points)) !== row.points || !row.reference.trim()
          || conditions.length < 3) {
        warnings.push(tr(`${row.id} needs points, answer evidence and all three scoring conditions.`,
          `${row.id} 需要填写分值、答案依据及三档得分条件。`));
      }
      if (conditions.length !== new Set(conditions).size) {
        warnings.push(tr(`${row.id} contains identical scoring conditions.`, `${row.id} 的得分条件重复。`));
      }
      if (row.full.trim()) {
        const full = normalized(row.full);
        if (fullConditions.has(full)) warnings.push(tr(`Check for duplicate credit at ${row.id}.`, `请核对 ${row.id} 是否重复计分。`));
        fullConditions.add(full);
      }
    }
    while (completed.size < criteria.length) {
      const previous = completed.size;
      for (const row of criteria) {
        if (row.depends_on.every(id => completed.has(id))) completed.add(row.id);
      }
      if (completed.size === previous) {
        warnings.push(tr("Check missing or circular criterion dependencies.", "请核对缺失或循环的采分点依赖。"));
        break;
      }
    }
    return warnings;
  }

  function mount(root, {questions = [], total = 0, onChange = () => {}, onSuggest} = {}) {
    const rows = questions.map(questionRow);
    const knownQuestionIds = new Set(rows.map(row => row.id));
    const knownCriterionIds = new Map(rows.map(row => [row.id, new Set(row.criteria.map(item => item.id))]));
    let active = rows[0]?.id;
    let openCriterion = "";
    let splitOpen = false;
    let maxPoints = amount(total);
    const summary = element("p", "pge-total");
    const nav = element("div", "pge-nav");
    const panel = element("div", "pge-panel");
    const status = element("ul", "pge-warnings");
    status.setAttribute("aria-live", "polite");
    const choose = element("select");
    choose.setAttribute("aria-label", tr("Select question", "选择题目"));
    choose.addEventListener("change", () => focus(choose.value, false));
    const add = button(tr("Add question", "新增题目"), addQuestion);
    nav.append(choose, add);
    root.classList.add("pge-editor");
    root.replaceChildren(nav, summary, panel);

    function nextQuestionId() {
      let id;
      do {
        const random = window.crypto.getRandomValues(new Uint32Array(2));
        id = "Q" + Array.from(random, value => value.toString(36)).join("_");
      } while (knownQuestionIds.has(id));
      knownQuestionIds.add(id);
      return id;
    }

    function nextCriterionId(question) {
      if (!knownCriterionIds.has(question.id)) knownCriterionIds.set(question.id, new Set());
      const existing = knownCriterionIds.get(question.id);
      for (const row of question.criteria) existing.add(row.id);
      let index = 1;
      while (existing.has(`S${index}`)) index++;
      const id = `S${index}`;
      existing.add(id);
      return id;
    }

    function makeQuestion(label) {
      return questionRow({id: nextQuestionId(), label});
    }

    function refresh() {
      const sum = pointSum(rows);
      const selected = rows.find(row => row.id === active);
      const totalText = maxPoints > 0 ? `${sum} / ${maxPoints}` : String(sum);
      const reviewed = rows.filter(row => questionWarnings(row, rows).length).length;
      const reviewText = reviewed ? tr(` · ${reviewed} need review`, ` · ${reviewed} 题待核对`) : "";
      summary.textContent = tr(`Question points ${totalText}`, `题目分值 ${totalText}`) + reviewText;
      summary.classList.toggle("pge-attention", Boolean(reviewed || (maxPoints > 0 && sum !== maxPoints)));
      const warnings = selected ? questionWarnings(selected, rows) : [];
      const previous = [...status.children].map(node => node.textContent);
      if (warnings.join("\n") !== previous.join("\n")) {
        status.replaceChildren(...warnings.map(text => element("li", "", text)));
      }
      status.hidden = !warnings.length;
      const suggestion = panel.querySelector("[data-pge-suggest]");
      if (suggestion && selected) {
        suggestion.disabled = !selected.reference.trim() || selected.points <= 0 || suggestion.dataset.pending === "1";
      }
      const criterionTotal = panel.querySelector(".pge-criteria-total");
      if (criterionTotal && selected) {
        const scored = `${pointSum(selected.criteria)} / ${selected.points}`;
        criterionTotal.textContent = tr(`Criterion points ${scored}`, `采分点分值 ${scored}`);
      }
      for (const [index, question] of rows.entries()) {
        if (choose.options[index]) choose.options[index].textContent = optionText(question);
      }
    }

    function optionText(question) {
      return tr(`Question ${question.label || "—"} · ${question.points} pts`, `第 ${question.label || "—"} 题 · ${question.points} 分`);
    }

    function changed() {
      refresh();
      onChange();
    }

    function focus(id, moveFocus = true) {
      if (!rows.some(row => row.id === id)) return;
      if (active !== id) {
        active = id;
        openCriterion = "";
        splitOpen = false;
        render();
      }
      if (moveFocus) panel.querySelector(".pge-label input")?.focus({preventScroll: true});
    }

    function structureChanged() {
      render();
      onChange();
    }

    function addQuestion() {
      if (rows.length >= 250) return;
      const labels = new Set(rows.map(row => row.label.trim()));
      let label = rows.length + 1;
      while (labels.has(String(label))) label++;
      const next = makeQuestion(String(label));
      rows.push(next);
      active = next.id;
      openCriterion = "";
      splitOpen = false;
      structureChanged();
      focus(active);
    }

    function addCriterion(question, position = question.criteria.length) {
      if (question.criteria.length >= 100) return;
      const next = rubricRow({id: nextCriterionId(question)});
      question.criteria.splice(position, 0, next);
      openCriterion = next.id;
      structureChanged();
      panel.querySelector(".pge-criterion[open] input")?.focus({preventScroll: true});
    }

    function mergeQuestion(question, next, index) {
      if (question.criteria.length + next.criteria.length > 100) return;
      const ids = new Map();
      const moved = [];
      for (const criterion of next.criteria) {
        const copy = rubricRow(criterion);
        copy.id = nextCriterionId(question);
        ids.set(criterion.id, copy.id);
        moved.push(copy);
      }
      for (const criterion of moved) criterion.depends_on = criterion.depends_on.map(id => ids.get(id) || id);
      question.criteria.push(...moved);
      question.points = pointSum([question, next]);
      for (const field of questionFields) question[field] = combine(question[field], next[field]);
      rows.splice(index + 1, 1);
      structureChanged();
      focus(question.id);
    }

    function mergeCriterion(question, row, next, index) {
      row.points = pointSum([row, next]);
      for (const field of criterionFields) row[field] = combine(row[field], next[field]);
      row.depends_on = unique([...row.depends_on, ...next.depends_on]);
      question.criteria.splice(index + 1, 1);
      for (const criterion of question.criteria) {
        criterion.depends_on = unique(criterion.depends_on.map(id => id === next.id ? row.id : id))
          .filter(id => id !== criterion.id);
      }
      openCriterion = row.id;
      structureChanged();
    }

    function renderSplit(question, index) {
      const form = element("div", "pge-split");
      const label = element("label", "pge-field");
      const boundary = element("select");
      const parts = textParts(question.prompt, "statement");
      const original = question.prompt;
      const blank = element("option", "", tr("Empty subquestion", "新增空白小问"));
      blank.value = "";
      boundary.append(blank);
      for (const part of parts.slice(1)) {
        const snippet = part.text.replace(/\s+/g, " ").slice(0, 55);
        const option = element("option", "", `${part.label} · ${snippet}`);
        option.value = String(part.start);
        boundary.append(option);
      }
      const split = button(tr("Create subquestion", "拆出小问"), () => {
        if (boundary.value && original !== question.prompt) {
          const revised = renderSplit(question, index);
          form.replaceWith(revised);
          revised.querySelector("select").focus();
          return;
        }
        const labels = new Set(rows.map(row => row.label));
        const base = question.label.trim() || String(index + 1);
        let part = 0;
        let nextLabel;
        do {
          nextLabel = `${base.slice(0, 122)}(${part < 26 ? String.fromCharCode(97 + part) : part + 1})`;
          part++;
        } while (labels.has(nextLabel));
        const next = makeQuestion(nextLabel);
        if (boundary.value) {
          const raw = question.prompt.replace(/\r\n?/g, "\n");
          next.prompt = raw.slice(Number(boundary.value)).trim();
          question.prompt = raw.slice(0, Number(boundary.value)).trimEnd();
        }
        rows.splice(index + 1, 0, next);
        active = next.id;
        openCriterion = "";
        splitOpen = false;
        structureChanged();
        focus(next.id);
      });
      label.append(element("span", "", tr("New subquestion starts at", "新小问的起点")), boundary);
      const note = element("small", "", tr("Review the answer and allocate points for both parts.", "请分别核对两个小问的答案与分值。"));
      form.append(label, split, note);
      return form;
    }

    function renderCriteria(question) {
      const card = element("section", "pge-rubric");
      const header = element("div", "pge-rubric-head");
      const actions = element("div", "pge-actions");
      const title = element("div");
      title.append(element("h3", "", tr("Scoring criteria", "采分点")), element("p", "pge-criteria-total"));
      header.append(title, actions);
      card.append(header);
      if (onSuggest) {
        const feedback = element("p", "pge-suggest-feedback");
        feedback.setAttribute("role", "status");
        const suggest = button(tr("Suggest criteria with AI", "AI 建议采分点"), async () => {
          suggest.dataset.pending = "1";
          refresh();
          feedback.textContent = tr("Generating scoring criteria…", "正在生成采分点…");
          try {
            await onSuggest(question.id, questionRow(question));
            feedback.textContent = "";
          } catch {
            feedback.textContent = tr("Could not generate criteria. Try again.", "采分点生成失败，请重试。");
          } finally {
            suggest.dataset.pending = "";
            refresh();
          }
        });
        suggest.dataset.pgeSuggest = "";
        actions.append(suggest);
        card.append(feedback);
      }
      const addRow = button(tr("Add criterion", "新增采分点"), () => addCriterion(question));
      addRow.disabled = question.criteria.length >= 100;
      actions.append(addRow);
      const list = element("div", "pge-criteria");
      for (const [index, row] of question.criteria.entries()) list.append(renderCriterion(question, row, index));
      card.append(list);
      return card;
    }

    function renderCriterion(question, row, index) {
      const card = element("details", "pge-criterion");
      const label = element("summary");
      const name = element("strong", "", row.id);
      const title = element("span", "pge-criterion-title");
      const points = element("span", "pge-criterion-points");
      label.append(name, title, points);
      card.append(label);
      function refreshCard() {
        title.textContent = row.full.trim().replace(/\s+/g, " ");
        points.textContent = tr(`${pointText(row.points)} pts`, `${pointText(row.points)} 分`);
      }
      refreshCard();
      const renderBody = () => {
        if (card.children.length > 1) return;
        const body = element("div", "pge-criterion-body");
        card.append(body);
        const controls = element("div", "pge-actions pge-criterion-actions");
        const changeRow = () => { refreshCard(); changed(); };
        const split = button(tr("Split criterion", "拆分采分点"), () => addCriterion(question, index + 1));
        split.disabled = question.criteria.length >= 100;
        controls.append(inputField(tr("Points", "分值"), row, "points", changeRow), split);
        const next = question.criteria[index + 1];
        if (next) controls.append(button(tr("Merge with next", "合并下一项"), () => mergeCriterion(question, row, next, index)));
        controls.append(button(tr("Remove criterion", "删除采分点"), () => {
          for (const criterion of question.criteria) criterion.depends_on = criterion.depends_on.filter(id => id !== row.id);
          question.criteria.splice(index, 1);
          openCriterion = question.criteria[Math.min(index, question.criteria.length - 1)]?.id || "";
          structureChanged();
          panel.querySelector(".pge-criterion[open] summary")?.focus({preventScroll: true});
        }, "pge-remove"));
        body.append(controls);
        const fields = [
          ["reference", tr("Reference answer evidence", "标准答案依据")],
          ["full", tr("Full credit", "满分条件")],
          ["partial", tr("Partial credit", "部分得分条件")],
          ["zero", tr("Zero credit", "不得分条件")],
          ["alternatives", tr("Accepted alternative methods", "可接受的等价方法")],
        ];
        for (const [key, title] of fields) body.append(prose(title, row, key, "solution", changeRow));
        const dependencies = question.criteria.filter(other => other !== row).map(other => ({id: other.id, name: other.id}));
        for (const id of row.depends_on) {
          if (!dependencies.some(other => other.id === id)) {
            dependencies.push({id, name: tr(`${id} (invalid)`, `${id}（无效）`)});
          }
        }
        if (dependencies.length) {
          const fieldset = element("fieldset", "pge-dependencies");
          fieldset.append(element("legend", "", tr("Depends on", "依赖的采分点")));
          for (const other of dependencies) {
            const choice = element("label");
            const input = element("input");
            input.type = "checkbox";
            input.checked = row.depends_on.includes(other.id);
            input.addEventListener("change", () => {
              row.depends_on = input.checked ? unique([...row.depends_on, other.id])
                : row.depends_on.filter(id => id !== other.id);
              changed();
            });
            choice.append(input, element("span", "", other.name));
            fieldset.append(choice);
          }
          body.append(fieldset);
        }
      };
      card.addEventListener("toggle", () => {
        if (card.open) {
          openCriterion = row.id;
          renderBody();
        } else if (openCriterion === row.id && card.isConnected) {
          openCriterion = "";
        }
      });
      if (openCriterion === row.id) {
        card.open = true;
        renderBody();
      }
      return card;
    }

    function render() {
      const options = rows.map(question => {
        const option = element("option", "", optionText(question));
        option.value = question.id;
        return option;
      });
      choose.replaceChildren(...options);
      choose.disabled = !options.length;
      choose.hidden = !options.length;
      choose.value = active || "";
      add.disabled = rows.length >= 250;
      panel.replaceChildren();
      const index = rows.findIndex(row => row.id === active);
      if (index < 0) {
        panel.append(element("p", "pge-empty", tr("Import or add a question to start.", "导入或新增题目后开始编辑。")));
        refresh();
        return;
      }

      const question = rows[index];
      const header = element("div", "pge-question-head");
      const fields = element("div", "pge-question-fields");
      if(question.tf_cell){
        const {page,column,count}=question.tf_cell;
        const key=element("label","pge-field",tr("Correct answer","标准答案"));
        const select=element("select");
        for(const symbol of ["T","F"]) select.add(new Option(symbol,symbol));
        select.value=question.reference;
        select.onchange=()=>{
          question.reference=select.value;
          question.criteria[0].reference=select.value;
          table.querySelector('[aria-pressed="true"]').textContent=column+" · "+select.value;
          changed();
        };
        key.append(select);
        fields.append(inputField(tr("Question number","题号"),question,"label",changed,"pge-label"),
          inputField(tr("Points","分值"),question,"points",()=>{
            question.criteria[0].points=question.points;
            changed();
          }),key);
        header.append(fields);
        const answers=rows.filter(q=>q.tf_cell?.page===page).sort((a,b)=>a.tf_cell.column-b.tf_cell.column);
        const table=element("div","pg-actions pge-table-key");
        for(const q of answers){
          const cell=button(q.tf_cell.column+" · "+q.reference,()=>focus(q.id));
          cell.setAttribute("aria-pressed",String(q===question));
          table.append(cell);
        }
        panel.append(header,status,
          element("p","pg-muted",tr(`Local T/F table · PDF page ${page}, column ${column} of ${count}. Exact matches earn full marks. Check differences and unclear cells.`,
            `本地判断表 · 每份卷第 ${page} 页，第 ${column} / ${count} 格。与标准答案相符得满分，答错或字迹不清须核对。`)),
          table,prose(tr("Question text","题面"),question,"prompt","statement",changed));
        refresh();
        return;
      }
      fields.append(inputField(tr("Question number", "题号"), question, "label", changed, "pge-label"),
        inputField(tr("Points", "分值"), question, "points", changed));
      const actions = element("div", "pge-actions");
      const splitArea = element("div", "pge-split-area");
      const split = button(tr("Split question", "拆分题目"), () => {
        splitOpen = !splitOpen;
        split.setAttribute("aria-expanded", String(splitOpen));
        if (splitOpen) {
          splitArea.replaceChildren(renderSplit(question, index));
          splitArea.querySelector("select").focus();
        } else splitArea.replaceChildren();
      });
      split.disabled = rows.length >= 250;
      split.setAttribute("aria-expanded", String(splitOpen));
      actions.append(split);
      const next = rows[index + 1];
      if (next && !next.tf_cell) {
        const merge = button(tr("Merge with next", "合并下一题"), () => mergeQuestion(question, next, index));
        merge.disabled = question.criteria.length + next.criteria.length > 100;
        actions.append(merge);
      }
      header.append(fields, actions);
      if (splitOpen) splitArea.append(renderSplit(question, index));
      panel.append(header, splitArea, status,
        prose(tr("Question text", "题面"), question, "prompt", "statement", changed),
        prose(tr("Reference answer", "参考答案"), question, "reference", "solution", changed),
        prose(tr("Special scoring instructions", "特殊评分要求"), question, "special", "delivery", changed),
        renderCriteria(question));
      refresh();
    }

    render();
    return {
      read: () => rows.map(questionRow),
      focus,
      setTotal(value) { maxPoints = amount(value); refresh(); },
      replaceCriteria(id, criteria) {
        const question = rows.find(row => row.id === id);
        if (!question || !Array.isArray(criteria)) return;
        const next = criteria.map(rubricRow);
        if (JSON.stringify(question.criteria) === JSON.stringify(next)) return;
        question.criteria = next;
        if (active === id) {
          openCriterion = next[0]?.id || "";
          structureChanged();
        } else changed();
      },
    };
  }

  window.paperEditor = {mount};
})();
