(() => {
  "use strict";

  const tr = (en, zh) => document.documentElement.lang.startsWith("zh") ? zh : en;
  const recentViews = new Map();

  function node(tag, className = "", value = "") {
    const element = document.createElement(tag);
    if (className) element.className = className;
    element.textContent = value;
    return element;
  }

  function button(label, handler, className = "") {
    const element = node("button", `btn ${className}`.trim(), label);
    element.type = "button";
    element.addEventListener("click", handler);
    return element;
  }

  function label(text, input) {
    const wrapper = node("label", "pgt-label");
    wrapper.append(node("span", "", text), input);
    return wrapper;
  }

  function section(title) {
    const element = node("section", "pgt-card");
    element.append(node("h3", "", title));
    return element;
  }

  function disclosure(title, build, className = "") {
    const element = node("details", `pgt-disclosure ${className}`.trim());
    element.append(node("summary", "", title));
    element.addEventListener("toggle", () => {
      if (element.open && element.children.length === 1) element.append(build());
    });
    return element;
  }

  function table(headers, rows) {
    const scroll = node("div", "pgt-table-scroll");
    const element = node("table", "pgt-table");
    const header = element.createTHead().insertRow();
    for (const title of headers) {
      const cell = node("th", "", title);
      cell.scope = "col";
      header.append(cell);
    }
    const body = element.createTBody();
    for (const values of rows) {
      const row = body.insertRow();
      values.forEach((value, index) => {
        const cell = node(index ? "td" : "th");
        if (!index) cell.scope = "row";
        cell.append(value);
        row.append(cell);
      });
    }
    scroll.append(element);
    return scroll;
  }

  const number = value => !Number.isFinite(value) ? "—" : new Intl.NumberFormat(document.documentElement.lang || "en", {
    maximumFractionDigits: 4,
  }).format(value);
  const mark = (value, maximum) => !Number.isFinite(value) ? tr("Unscored", "未评") :
    Number.isFinite(maximum) ? `${number(value)} / ${number(maximum)}` : number(value);
  const versionName = version => tr(`Policy v${version}`,`评分规则 v${version}`);
  const average = values => values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
  const difference = (after, before) => after == null || before == null ? null : Math.round((after - before) * 1e4) / 1e4;
  const signed = value => value > 0 ? `+${number(value)}` : number(value);
  const modeName = mode => mode === "trial" ? tr("Trial", "试批") : tr("Formal", "正式批改");
  const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`;

  function batchName(batch) {
    const date = new Date(batch.created * 1000).toLocaleString(document.documentElement.lang || "en", {
      month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
    });
    const size = tr(plural(batch.count, "copy", "copies"), `${batch.count} 份`);
    return `${modeName(batch.mode)} · ${versionName(batch.version)} · ${date} · ${size}`;
  }

  function selectOption(value, text) {
    const option = node("option", "", text);
    option.value = value;
    return option;
  }

  function batchSelect(batches, prompt) {
    const select = node("select");
    if (prompt) select.append(selectOption("", prompt));
    for (const batch of batches) select.append(selectOption(batch.id, batchName(batch)));
    return select;
  }

  function versionChanges(before, after) {
    const affected = new Set();
    if (!before?.questions || !after?.questions) return affected;
    const older = new Map(before.questions.map(q => [q.id, q]));
    const global = JSON.stringify(before.policy) !== JSON.stringify(after.policy);
    for (const q of after.questions) {
      if (global || JSON.stringify(older.get(q.id)) !== JSON.stringify(q)) affected.add(q.id);
    }
    return affected;
  }

  const flagLabels = {
    alternative: ["Alternative methods", "不同解法"],
    recognition: ["Recognition issues", "识别异常"],
    disagreement: ["Grading disagreements", "评分分歧"],
    numeric_disagreement: ["Numerical disagreements", "数值核验分歧"],
    arithmetic: ["Arithmetic errors", "算术错误"],
    consequential: ["Consequential errors", "连带错误"],
    invalid_evidence: ["Invalid scoring evidence", "评分证据无效"],
    reference: ["Reference concerns", "参考答案疑点"],
    logic: ["Logical concerns", "逻辑疑点"],
    math_uncertain: ["Uncertain mathematical verification", "数学核验存疑"],
    instruction: ["Instruction conflicts", "评分要求冲突"],
    diagram: ["Diagrams to review", "图形待复核"],
    blank: ["Blank answers", "空白作答"],
    verified: ["Independently checked", "已独立核验"],
    policy_adjustment: ["Verified follow-through credit","已验算的连带步骤分"],
    check_partial: ["Partial credit conflict","部分给分冲突"],
    check_trivial_solution: ["Check the zero solution claim","平凡解表述待核"],
    check_omission: ["Check missing steps","步骤缺失待核"],
  };

  function reportIndex(report) {
    const entries = new Map();
    for (const item of report.details) {
      if (!entries.has(item.sheet_id)) entries.set(item.sheet_id, new Map());
      entries.get(item.sheet_id).set(item.qid, item);
    }
    return entries;
  }

  function reportMetrics(container, entries) {
    const summary = node("dl", "pgt-metrics");
    for (const [caption, value] of entries) {
      const metric = node("div");
      metric.append(node("dt", "", caption), node("dd", "", value));
      summary.append(metric);
    }
    container.append(summary);
  }

  function renderStatistics(report, questions, maximum) {
    const result = node("div", "pgt-statistics");
    const counts = new Map();
    let scored = 0;
    for (const item of report.details) {
      if (!counts.has(item.qid)) counts.set(item.qid, {scored: 0, total: 0});
      const count = counts.get(item.qid);
      count.total++;
      if (item.score != null) {
        scored++;
        count.scored++;
      }
    }
    const denominator = report.details.length;
    reportMetrics(result, [
      [tr("Mean total", "平均总分"), mark(report.mean, maximum)],
      [tr("Copies fully scored", "整卷已评"), `${report.complete} / ${report.copies}`],
      [tr("Answers unscored", "题目未评"), `${denominator - scored} / ${denominator}`],
      [tr("Mean arithmetic deduction / scored answer", "每份已评作答平均算术扣分"), number(report.arithmetic_loss)],
      [tr("Manual adjustment records", "人工调分记录"), String(report.adjustments)],
    ]);
    result.append(node("p", "pgt-note", tr(
      "Scores use the batch’s initial grading results. Mean totals and distribution use fully scored copies. Manual adjustment records are counted separately.",
      "得分统计使用该批次的初评结果。总分均值和分布仅统计整卷已评的样本，人工调分单独计数。",
    )));
    if (report.bands.length) {
      const plot = node("div", "pgt-bands");
      for (const [index, count] of report.bands.entries()) {
        const left = index * 20;
        const right = left + 20;
        const bar = node("progress");
        bar.max = report.complete || 1;
        bar.value = count;
        const bandLabel = index < 4 ? `${left}–<${right}%` : `${left}–${right}%`;
        bar.setAttribute("aria-label", bandLabel);
        const row = node("div", "pgt-band");
        row.append(node("span", "", bandLabel), bar, node("span", "", `${count} / ${report.complete}`));
        plot.append(row);
      }
      const distribution = node("section", "pgt-distribution");
      distribution.append(node("h4", "", tr("Total score distribution", "总分分布")), plot);
      result.append(distribution);
    }
    if (counts.size) {
      result.append(node("h4", "", tr("Question results", "各题得分")), table([
        tr("Question", "题号"), tr("Mean", "平均分"), tr("Scored answers", "已评作答"), tr("Unscored", "未评"),
      ], [...counts].map(([qid, count]) => [questions.get(qid)?.label || qid,
        mark(report.questions[qid], questions.get(qid)?.points), `${count.scored} / ${count.total}`,
        String(count.total - count.scored)])));
    }
    if (report.criteria.length) {
      result.append(disclosure(tr("Criterion results", "各采分点得分"), () => table([
        tr("Question", "题号"), tr("Criterion", "采分点"), tr("Mean", "平均分"), tr("Scored answers", "已评作答"),
      ], report.criteria.map(item => {
        const question = questions.get(item.qid);
        const criterion = question?.criteria?.find(c => c.id === item.id);
        return [question?.label || item.qid, item.id, mark(item.mean, criterion?.points),
          `${item.count} / ${counts.get(item.qid)?.total ?? 0}`];
      }))));
    }
    result.append(disclosure(tr("Deductions and review flags", "扣分与复核标记"), () => {
      const breakdown = node("div", "pgt-breakdown");
      const deductions = report.deductions.map(([reason, n]) => [reason || tr("Reason unavailable", "暂无原因"), String(n)]);
      const flags = Object.entries(report.flags).map(([flag, n]) => [
        Object.hasOwn(flagLabels, flag) ? tr(...flagLabels[flag]) : flag, `${n} / ${denominator}`,
      ]);
      breakdown.append(
        deductions.length ? table([tr("Frequent deduction reason", "高频扣分原因"), tr("Occurrences", "次数")], deductions)
          : node("p", "pgt-note", tr("No deductions recorded.", "暂无扣分记录。")),
        flags.length ? table([tr("Review flags", "复核标记"), tr("Answers", "作答")], flags)
          : node("p", "pgt-note", tr("No review flags recorded.", "暂无复核标记。")),
      );
      return breakdown;
    }));
    return result;
  }

  function compareReports(before, after, ctx, info) {
    const result = node("div", "pgt-comparison");
    const older = reportIndex(before);
    const newer = reportIndex(after);
    const shared = [...newer.keys()].filter(id => older.has(id));
    const paired = shared.filter(id => Object.hasOwn(before.totals, id) && Object.hasOwn(after.totals, id));
    const pairedSet = new Set(paired);
    const changed = paired.filter(id => difference(after.totals[id], before.totals[id]) !== 0);
    const sameSample = shared.length === older.size && shared.length === newer.size;
    result.append(node("p", "pgt-note", tr(
      `${shared.length} shared copies out of ${older.size} before and ${newer.size} after. ${paired.length} have total scores in both batches.`,
      `前批 ${older.size} 份，后批 ${newer.size} 份，共有 ${shared.length} 份相同样卷。其中 ${paired.length} 份在两批均有总分。`,
    )));
    if (!sameSample) result.append(node("p", "pgt-note", tr(
      "Sample membership differs. The paired comparison uses shared copies.",
      "样卷成员不同，配对比较使用两批共同的样卷。",
    )));
    const max = ctx.a.total;
    const beforeMean = average(paired.map(id => before.totals[id]));
    const afterMean = average(paired.map(id => after.totals[id]));
    reportMetrics(result, [
      [tr("Mean before", "调整前平均分"), mark(beforeMean, max)],
      [tr("Mean after", "调整后平均分"), mark(afterMean, max)],
      [tr("Mean change", "平均分差"), signed(difference(afterMean, beforeMean))],
      [tr("Changed totals / paired totals", "总分有变化 / 可配对总分"), `${changed.length} / ${paired.length}`],
    ]);
    const previousVersion = info.versions.get(before.version);
    const currentVersion = info.versions.get(after.version);
    const affected = versionChanges(previousVersion, currentVersion);
    const previousQuestions = info.questions(before.version);
    const currentQuestions = info.questions(after.version);
    const beforeLabel = `${tr("Before", "调整前")} · ${versionName(before.version)}`;
    const afterLabel = `${tr("After", "调整后")} · ${versionName(after.version)}`;
    const questionName = qid => currentQuestions.get(qid)?.label || previousQuestions.get(qid)?.label || qid;
    if (before.version !== after.version) {
      const notes = node("div", "pgt-version-note");
      notes.append(node("p", "pgt-version", `${versionName(before.version)} → ${versionName(after.version)}`));
      if (previousVersion?.reason) notes.append(node("p", "pgt-note", `${versionName(before.version)} · ${previousVersion.reason}`));
      if (currentVersion?.reason) notes.append(node("p", "pgt-note", `${versionName(after.version)} · ${currentVersion.reason}`));
      if (affected.size) notes.append(node("p", "pgt-note", tr(
        `Questions affected by rule changes: ${[...affected].map(questionName).join(", ")}`,
        `规则变更涉及题目：${[...affected].map(questionName).join("、")}`,
      )));
      notes.append(button(tr("View policy history", "查看规则历史"), () => ctx.openPolicy(), "ghost"));
      result.append(notes);
    }
    if (!shared.length) return result;

    const byQuestion = new Map();
    for (const id of shared) {
      for (const [qid, past] of older.get(id)) {
        const current = newer.get(id).get(qid);
        if (!current) continue;
        if (!byQuestion.has(qid)) byQuestion.set(qid, {pairs: [], total: 0});
        const stats = byQuestion.get(qid);
        stats.total++;
        if (past.score != null && current.score != null) stats.pairs.push([past.score, current.score]);
      }
    }
    if (byQuestion.size) {
      result.append(node("h4", "", tr("Question score comparison", "各题分数对照")), table([
        tr("Question", "题号"), beforeLabel, afterLabel, tr("Mean change", "均分差"),
        tr("Paired scores", "可配对作答"),
      ], [...byQuestion].map(([qid, {pairs, total}]) => {
        const olderMean = average(pairs.map(pair => pair[0]));
        const newerMean = average(pairs.map(pair => pair[1]));
        return [questionName(qid), mark(olderMean, previousQuestions.get(qid)?.points),
          mark(newerMean, currentQuestions.get(qid)?.points), signed(difference(newerMean, olderMean)), `${pairs.length} / ${total}`];
      })));
    }

    function answerEvidence(id, qid, item, questions, caption) {
      const panel = node("div", "pgt-evidence");
      panel.append(node("p", "pgt-version", caption), node("p", "", mark(item?.score, questions.get(qid)?.points)));
      if (item?.reasons?.length) {
        const list = node("ul");
        for (const reason of item.reasons.filter(Boolean)) list.append(node("li", "", reason));
        if (list.childElementCount) panel.append(list);
      }
      if (item?.run_id) panel.append(button(tr("View original evidence", "查看原卷依据"),
        () => ctx.openAnswer(id, qid, item.run_id), "ghost"));
      return panel;
    }

    const absChange = id => Math.abs(difference(after.totals[id], before.totals[id]) ?? -1);
    const copyRows = [...shared].sort((a, b) => Number(pairedSet.has(b)) - Number(pairedSet.has(a)) || absChange(b) - absChange(a));
    result.append(disclosure(tr(`Copy scores and original evidence (${shared.length})`, `样卷分数与原卷依据（${shared.length} 份）`), () => table([
      tr("Copy", "样卷"), beforeLabel, afterLabel, tr("Change", "分差"),
    ], copyRows.map(id => {
      const details = disclosure(info.copyName(id), () => {
        const content = node("div");
        const qids = new Set([...older.get(id).keys(), ...newer.get(id).keys()]);
        const compareQuestion = [...qids].sort((a, b) => {
          const magnitude = qid => Math.abs(difference(newer.get(id).get(qid)?.score, older.get(id).get(qid)?.score) ?? 0);
          return magnitude(b) - magnitude(a);
        });
        for (const qid of compareQuestion) {
          const past = older.get(id).get(qid);
          const current = newer.get(id).get(qid);
          const delta = difference(current?.score, past?.score);
          const comparison = node("div", "pgt-question-change");
          comparison.append(node("h5", "", `${questionName(qid)} · ${signed(delta)}`));
          if (past && current && past.answer_id !== current.answer_id) comparison.append(node("p", "pgt-note", tr(
            "Transcription changed between batches.", "两批使用的转写版本不同。",
          )));
          const sides = node("div", "pgt-evidence-pair");
          sides.append(answerEvidence(id, qid, past, previousQuestions, beforeLabel),
            answerEvidence(id, qid, current, currentQuestions, afterLabel));
          comparison.append(sides);
          content.append(comparison);
        }
        return content;
      }, "pgt-copy-details");
      return [details, mark(before.totals[id], max), mark(after.totals[id], max),
        signed(difference(after.totals[id], before.totals[id]))];
    }))));
    return result;
  }

  function mount(root, ctx) {
    const {a, v, batches, sheets, roster} = ctx;
    const history = new Map((ctx.versions || []).map(version => [version.version, version]));
    history.set(v.version, v);
    const sheetMap = new Map(sheets.map(sheet => [sheet.id, sheet]));
    const rosterMap = new Map(roster.map(student => [student.student_id, student]));
    const info = {
      versions: history,
      questions: version => new Map((history.get(version)?.questions || v.questions).map(q => [q.id, q])),
      copyName(id) {
        const sheet = sheetMap.get(id);
        if (!sheet) return tr(`Historical copy ${id}`, `历史样卷 ${id}`);
        const student = rosterMap.get(sheet.student_id);
        if (sheet.confirmed && student) return [student.number, student.name].filter(Boolean).join(" · ");
        return tr(`Copy ${sheet.ordinal} · Identity pending`, `样卷 ${sheet.ordinal} · 身份待确认`);
      },
    };
    const byId = new Map(batches.map(batch => [batch.id, batch]));
    const last = recentViews.get(a.id) || {};
    const formalBatches = batches.filter(batch => batch.mode === "formal");
    const formal = formalBatches.find(batch => batch.count === sheets.length &&
      batch.size === batch.count * info.questions(batch.version).size) || formalBatches[0];
    const trials = batches.filter(batch => batch.mode === "trial");
    const currentTrial = trials.find(batch => batch.version === v.version);
    const previousTrial = trials.find(batch => batch.version < v.version);
    const panel = node("div", "pgt-workspace");
    if (ctx.model_configured === false && v.questions.some(q => !q.tf_cell)) {
      panel.append(node("p", "pgt-warning", tr(
        "AI grading is not configured. Local T/F marking and existing results are still available.",
        "尚未配置 AI 判分。仍可在本地批改判断表，或查看已有评分。")));
    }
    if (last.notice) {
      const notice = node("p", "pgt-live", last.notice);
      notice.setAttribute("role", "status");
      panel.append(notice);
      delete last.notice;
    }
    const controls = node("div", "pgt-control-grid");
    const trial = section(tr("Trial grading", "试批"));
    const unified = section(formal ? tr("Unified regrade", "统一重批") : tr("Formal grading", "正式批改"));
    controls.append(trial, unified);
    panel.append(controls);
    const eligible = Boolean(v.confirmed && sheets.length && v.questions.length);
    let busy = false;

    const method = node("select");
    method.id = "pgt-trial-method";
    method.append(selectOption("auto", tr("Automatic sample", "自动抽取")),
      selectOption("manual", tr("Choose copies", "手动选择")));
    if (trials.length) method.append(selectOption("repeat", tr("Reuse a trial sample", "沿用试批样卷")));
    const field = node("div", "pgt-field");
    const selection=node("div","pgt-selection");
    selection.append(label(tr("Sampling", "抽取方式"), method), field);
    trial.append(selection);
    const count = node("input");
    const defaultCount = Math.min(10, sheets.length || 10);
    count.type = "number";
    count.id = "pgt-trial-count";
    count.value = defaultCount;
    count.min = 1;
    count.max = Math.min(2000, sheets.length || 10);
    count.required = true;
    const repeat = batchSelect(trials);
    repeat.id = "pgt-repeat-batch";
    repeat.value = previousTrial?.id || trials[0]?.id || "";
    const manuallyPicked = new Set();
    const manualCount = node("p", "pgt-note");
    const manual = node("div");
    const choices = node("div", "pgt-copy-list");
    manual.append(manualCount, choices);
    for (const sheet of sheets) {
      const check = node("input");
      check.type = "checkbox";
      check.name = `pgt-trial-copy-${sheet.id}`;
      const findName = info.copyName(sheet.id);
      const wrapper = node("label", "pgt-copy-option");
      wrapper.append(check, node("span", "", findName));
      choices.append(wrapper);
      check.addEventListener("change", () => {
        if (check.checked) manuallyPicked.add(sheet.id);
        else manuallyPicked.delete(sheet.id);
        sync();
      });
    }
    const availability = !v.confirmed ? tr("Confirm the grading policy and rubric first.", "请先确认评分规则和评分表。")
      : tr("Recognize copies before starting a grading batch.", "请先完成样卷识别。");
    const trialRun = button(tr("Start trial", "开始试批"), async () => {
      const data = {mode: "trial", count: Number(count.value)};
      if (method.value === "manual") data.sheet_ids = [...manuallyPicked];
      if (method.value === "repeat") data.repeat = repeat.value;
      await run(data);
    }, "primary");
    const trialActions=node("div","pgt-actions");
    trialActions.append(trialRun,node("p", "pgt-note", eligible ? tr("Trial marks are separate.", "试批不计入正式成绩。") : availability));
    trial.append(trialActions);

    const baselineVersion = formal ? history.get(formal.version) : null;
    const impact = formal ? baselineVersion?.questions ? versionChanges(baselineVersion, v) : new Set(v.impact || [])
      : new Set(v.questions.map(q => q.id));
    const questions = info.questions(v.version);
    const impacted = [...impact].map(qid => questions.get(qid)?.label || qid);
    let recognition = 0;
    let identity = 0;
    for (const sheet of sheets) {
      if (!sheet.confirmed || sheet.unassigned) identity++;
      for (const q of v.questions) {
        if (!["ready", "blank"].includes(sheet.answers?.[q.id]?.status)) recognition++;
      }
    }
    const scope = tr(`${plural(sheets.length, "copy", "copies")} × ${plural(questions.size, "question", "questions")}`,
      `${sheets.length} 份试卷 × ${questions.size} 道题`);
    const versionText = formal && formal.version !== v.version ? `${versionName(formal.version)} → ${versionName(v.version)}` : versionName(v.version);
    const summary=node("div","pgt-actions");
    summary.append(node("span", "pgt-scope", scope),node("span", "pgt-version", versionText));
    unified.append(summary);
    if (formal) {
      unified.append(node("p", "pgt-note", impacted.length ? tr(
        `Policy changes affect ${impacted.join(", ")}. Other results are reused where eligible.`,
        `规则变更涉及 ${impacted.join("、")}。其他作答符合条件时沿用已有结果。`,
      ) : tr("Same policy. Only changed answers need regrading.","规则未变，仅重算有更新的作答。")));
      unified.append(node("p", "pgt-note", tr("Earlier marks remain in history. Review any conflicts before confirming.",
        "原评分保留在历史中，确认前请核对分歧。")));
    }
    const checks = [];
    if (recognition) checks.push(tr(`${plural(recognition, "answer needs", "answers need")} recognition checks.`, `${recognition} 份作答待校对。`));
    if (identity) checks.push(tr(`${plural(identity, "copy needs", "copies need")} identity or region checks.`, `${identity} 份卷面待确认身份或分题。`));
    if (checks.length) unified.append(node("p", "pgt-warning", checks.join(" ")));
    if (!eligible) unified.append(node("p", "pgt-note", availability));
    const formalActions = node("div", "pgt-actions");
    const formalRun = button(formal ? tr("Confirm unified regrade", "确认统一重批") : tr("Confirm formal grading", "确认正式批改"), async () => {
      const impactMessage = formal && impacted.length ? tr(` Questions with rule changes: ${impacted.join(", ")}.`,
        ` 规则变更涉及 ${impacted.join("、")}。`) : "";
      await run({mode: "formal", confirmed: true}, tr(
        `Run formal grading under ${versionName(v.version)} for ${scope}?${impactMessage}`,
        `按 ${versionName(v.version)} 正式批改 ${scope}？${impactMessage}`,
      ));
    }, "primary");
    formalActions.append(formalRun);
    if (formal && currentTrial) formalActions.append(button(tr("Preview score changes", "预览分差"), () => {
      focusReport(currentTrial.id, previousTrial?.id || formal.id);
    }, "ghost"));
    if (formal && !currentTrial && impacted.length) unified.append(node("p", "pgt-note", tr("Run a trial on the current policy to preview score changes.",
      "使用当前规则试批后可预览分差。")));
    unified.append(formalActions);

    const reports = section(tr("Batch results", "批次结果"));
    const main = batchSelect(batches);
    const compare = batchSelect(batches, tr("Choose an earlier batch", "选择对照批次"));
    const reportsBody = node("div", "pgt-report-body");
    const reportActions = node("div", "pgt-actions");
    const openBatch = button(tr("Open batch for review", "打开批次复核"), () => {
      const batch = byId.get(main.value);
      if (batch) ctx.reviewBatch(batch.id, batch.mode);
    });
    const refresh = button(tr("Refresh batch results", "刷新批次结果"), () => ctx.refresh(), "ghost");
    reportActions.append(openBatch, refresh);
    if (batches.length) {
      main.id = "pgt-reported-batch";
      compare.id = "pgt-baseline-batch";
      main.value = byId.has(last.batch) ? last.batch : batches[0].id;
      compare.value = byId.has(last.compare) ? last.compare : "";
      const selectors = node("div", "pgt-report-selectors");
      selectors.append(label(tr("Reported batch", "结果批次"), main), label(tr("Compare against", "对照批次"), compare));
      reports.append(selectors, reportActions, reportsBody);
      for (const select of [main, compare]) select.addEventListener("change", showReport);
      showReport();
    } else {
      reports.append(node("p", "pgt-note", tr("Results appear here after starting a grading batch.", "开始批改后，批次结果会显示在这里。")));
    }
    panel.append(reports);
    root.replaceChildren(panel);
    method.addEventListener("change", showMethod);
    count.addEventListener("input", sync);
    repeat.addEventListener("change", sync);
    showMethod();

    function showMethod() {
      let input = label(tr("Copies", "样卷数量"), count);
      selection.classList.toggle("pgt-auto",method.value==="auto");
      if (method.value === "manual") input = manual;
      if (method.value === "repeat") input = label(tr("Trial sample to reuse", "沿用试批样本"), repeat);
      field.replaceChildren(input);
      sync();
    }

    function sync() {
      const isManual = method.value === "manual";
      const isRepeat = method.value === "repeat";
      const valid = isManual ? Boolean(manuallyPicked.size) : isRepeat ? Boolean(repeat.value) : count.checkValidity();
      trialRun.disabled = busy || !eligible || !valid;
      formalRun.disabled = busy || !eligible;
      manualCount.textContent = tr(`${manuallyPicked.size} / ${sheets.length} selected`, `已选择 ${manuallyPicked.size} / ${sheets.length} 份`);
      ctx.dirty(isManual ? Boolean(manuallyPicked.size) : isRepeat || Number(count.value) !== defaultCount);
    }

    async function run(data, confirmation) {
      if (busy) return;
      busy = true;
      let submitted = false;
      sync();
      try {
        if (confirmation && !await ctx.confirm(confirmation)) return;
        const response = await ctx.act("batch", data);
        if (!response?.batch_id) return;
        submitted = true;
        const base = data.repeat || (data.mode === "formal" ? formal?.id : "");
        const notice = response.reused ? tr("Opened the existing batch.", "已打开已有批次。") : tr(
          `Batch started. ${response.queued || 0} queued, ${response.cached || 0} reused, ${response.blocked || 0} awaiting recognition.`,
          `已开始批改。排队 ${response.queued || 0} 题，沿用 ${response.cached || 0} 题，待识别校对 ${response.blocked || 0} 题。`,
        );
        recentViews.set(a.id, {batch: response.batch_id, compare: base === response.batch_id ? "" : base, notice});
        // Start a new formal run at its first answer, even if transcription ended on the last question.
        if (data.mode === "formal" && !response.reused) {
          Object.assign(ctx.controls, {sid: "", qid: null, filter: "all"});
        }
        ctx.dirty(false);
        await ctx.refresh();
      } catch (error) {
        ctx.fail(error);
      } finally {
        busy = false;
        if (panel.isConnected) {
          if (submitted) {
            method.value = "auto";
            count.value = defaultCount;
            manuallyPicked.clear();
            for (const check of choices.querySelectorAll("input")) check.checked = false;
            showMethod();
          } else sync();
        }
      }
    }

    function focusReport(batchId, compareId) {
      main.value = batchId;
      compare.value = compareId;
      showReport();
      main.focus();
    }

    async function showReport() {
      const batchId = main.value;
      if (compare.value === batchId) compare.value = "";
      const compareId = compare.value;
      for (const option of compare.options) option.disabled = option.value === batchId;
      recentViews.set(a.id, {batch: batchId, compare: compareId});
      const token = node("p", "pgt-note", tr("Loading batch results…", "正在读取批次结果…"));
      token.setAttribute("role", "status");
      reportsBody.replaceChildren(token);
      try {
        const [report, base] = await Promise.all([ctx.get(`report/${batchId}`), compareId ? ctx.get(`report/${compareId}`) : null]);
        if (reportsBody.firstChild !== token) return;
        const batch = byId.get(batchId);
        const output = document.createDocumentFragment();
        output.append(node("p", "pgt-version", tr(
          `${batch.done} / ${batch.size} answer results ready · ${versionName(report.version)}`,
          `${batch.done} / ${batch.size} 题已有批改结果 · ${versionName(report.version)}`,
        )));
        if (base) {
          output.append(compareReports(base, report, ctx, info),
            disclosure(tr("Reported batch statistics", "结果批次统计"), () => renderStatistics(report, info.questions(report.version), a.total)),
            disclosure(tr("Comparison batch statistics", "对照批次统计"), () => renderStatistics(base, info.questions(base.version), a.total)));
        } else {
          output.append(renderStatistics(report, info.questions(report.version), a.total));
        }
        reportsBody.replaceChildren(output);
      } catch (error) {
        if (reportsBody.firstChild === token) {
          token.textContent = tr("Batch results could not be loaded.", "批次结果读取失败。");
          ctx.fail(error);
        }
      }
    }
  }

  window.paperTrial = {mount};
})();
