(() => {
  "use strict";

  const tr = (en, zh) => document.documentElement.lang.startsWith("zh") ? zh : en;
  const fallback = {
    instructions: "", arithmetic: "deduct_once", consequential: "carry_forward",
    alternatives: "verify", proof: "key_steps", tolerance: 1e-6, partial: "by_criterion",
  };
  const rules = [
    ["arithmetic", ["Arithmetic errors", "算术错误"], {
      deduct_once: ["Deduct once for each arithmetic error", "每处算术错误扣分一次"],
      strict: ["Grade arithmetic strictly", "严格核对计算结果"],
      method_credit: ["Preserve valid method credit", "保留正确方法的得分"],
    }],
    ["consequential", ["Consequential errors", "连带错误"], {
      carry_forward: ["Carry forward a consistent result", "沿用自洽的前一步结果"],
      each_step: ["Assess each affected step", "逐步检查受影响的步骤"],
    }],
    ["alternatives", ["Alternative methods", "等价方法"], {
      verify: ["Verify equivalent methods individually", "逐一核验等价方法"],
      listed_only: ["Accept listed alternative methods", "认可已列明的替代方法"],
      specified_only: ["Require the specified method", "按指定方法评分"],
    }],
    ["proof", ["Proof completeness", "证明完整性"], {
      key_steps: ["Require key steps and conditions", "写出关键步骤和成立条件"],
      all_steps: ["Require all steps", "写出完整推导步骤"],
    }],
    ["tolerance", ["Numerical tolerance", "数值误差容限"], null],
    ["partial", ["Partial credit", "部分得分"], {
      by_criterion: ["Follow each criterion's partial-credit rule", "按各采分点的部分得分条件评分"],
      no_partial: ["Award full credit or zero", "按满分或零分两档评分"],
    }],
  ];
  const roles = [
    ["recognition", ["Recognition model", "识别模型"]],
    ["grading", ["Grading model", "批改模型"]],
    ["verification", ["Verification model", "独立核验模型"]],
  ];
  let openDrawer = null;

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text != null) element.textContent = text;
    return element;
  }

  function button(text, className = "") {
    const element = node("button", `pgp-button${className ? ` ${className}` : ""}`, text);
    element.type = "button";
    return element;
  }

  function inputLabel(label, input) {
    const wrapper = node("label", "pgp-label");
    wrapper.append(node("span", "", label), input);
    return wrapper;
  }

  function details(label, className, build) {
    const section = node("details", className);
    section.append(node("summary", "", label));
    section.addEventListener("toggle", () => {
      if (section.open && section.children.length === 1) section.append(build());
    });
    return section;
  }

  function ruleCaption(value, captions) {
    return captions?.[value] ? tr(...captions[value]) : String(value ?? "");
  }

  function renderPolicy(section, policy) {
    const list = node("dl", "pgp-rule-list");
    for (const [field, label, captions] of rules) {
      const row = node("div");
      row.append(node("dt", "", tr(...label)), node("dd", "", ruleCaption(policy[field], captions)));
      list.append(row);
    }
    section.replaceChildren(list);
    if (policy.instructions?.trim()) {
      section.append(node("h4", "", tr("Additional instructions", "补充评分说明")),
        node("p", "pgp-text", policy.instructions));
    }
  }

  function rulePriority() {
    const panel = node("section", "pgp-priority");
    panel.append(node("h3", "", tr("Rule priority", "评分规则优先级")));
    const list = node("ol");
    for (const description of [
      tr("Question requirements and teacher-confirmed question rules", "题目要求及教师确认的单题规则"),
      tr("Teacher-confirmed scoring criteria", "教师确认的逐题采分点"),
      tr("Exam-wide grading policy", "整场考试通用评分规则"),
      tr("System grading safeguards", "系统通用批改约束"),
    ]) list.append(node("li", "", description));
    panel.append(list, node("p", "pgp-muted", tr(
      "Score limits, source evidence, and student data isolation apply to every version.",
      "每个版本均须遵守分值上限、原卷证据和学生数据隔离要求。",
    )));
    return panel;
  }

  function historyQuestion(question) {
    const panel = node("section", "pgp-history-question");
    const fields = [
      ["prompt", tr("Question text", "题面")],
      ["reference", tr("Reference answer", "参考答案")],
      ["special", tr("Special scoring instructions", "特殊评分要求")],
    ];
    for (const [key, label] of fields) {
      if (question[key]) panel.append(node("h4", "", label), node("p", "pgp-text", question[key]));
    }
    if (question.criteria?.length) {
      panel.append(details(tr("Scoring criteria", "采分点"), "pgp-history-rubric", () => {
        const rubric = node("div");
        for (const criterion of question.criteria) {
          const item = node("section", "pgp-history-criterion");
          item.append(node("h4", "", tr(`${criterion.id} · ${criterion.points} pts`, `${criterion.id} · ${criterion.points} 分`)));
          for (const [key, label] of [
            ["reference", tr("Answer evidence", "答案依据")],
            ["full", tr("Full credit", "满分条件")],
            ["partial", tr("Partial credit", "部分得分")],
            ["zero", tr("Zero credit", "不得分")],
            ["alternatives", tr("Equivalent methods", "等价方法")],
            ["depends_on", tr("Depends on", "依赖的采分点")],
          ]) {
            const raw = criterion[key];
            const value = Array.isArray(raw) ? raw.join(", ") : raw;
            if (value) item.append(node("h5", "", label), node("p", "pgp-text", value));
          }
          rubric.append(item);
        }
        window.proseEditor?.mathIn(rubric);
        return rubric;
      }));
    }
    window.proseEditor?.mathIn(panel);
    return panel;
  }

  function historyQuestions(questions) {
    return details(tr(`Questions (${questions.length})`, `试题（${questions.length}）`), "pgp-history-questions", () => {
      const section = node("div", "pgp-history-question-select");
      const select = node("select");
      for (const [index, question] of questions.entries()) {
        const label = question.label || question.id;
        const option = node("option", "", tr(`Question ${label} · ${question.points} pts`, `第 ${label} 题 · ${question.points} 分`));
        option.value = index;
        select.append(option);
      }
      const content = node("div");
      const refresh = () => content.replaceChildren(historyQuestion(questions[Number(select.value)]));
      select.addEventListener("change", refresh);
      section.append(inputLabel(tr("Select question", "选择题目"), select), content);
      refresh();
      return section;
    });
  }

  function versionDate(value) {
    const date = new Date(Number(value) * 1000);
    if (!value || !Number.isFinite(date.getTime())) return "";
    return new Intl.DateTimeFormat(document.documentElement.lang || undefined, {
      dateStyle: "medium", timeStyle: "short",
    }).format(date);
  }

  function open({policy = {}, versions = [], onSave, onRestore, onModels, models = {}, provider = "",
    dirty = false, confirm = message => Promise.resolve(window.confirm(message)), fail = () => {},
    disabled = false, defaults = {}, options = {}, questionCount = 0, copyCount = 0} = {}) {
    if (openDrawer?.open) return openDrawer;
    const trigger = document.activeElement;
    const effectiveDefaults = {...fallback, ...defaults};
    const initialPolicy = {...effectiveDefaults, ...policy};
    let savedModels = Object.fromEntries(roles.map(([role]) => [role, String(models[role] ?? "")]));
    let savedProvider = models.provider || "";
    let busy = false;
    let askingToClose = false;

    const dialog = node("dialog", "pgp-dialog");
    const header = node("header", "pgp-header");
    const title = node("h2", "", tr("Grading policy", "评分规则"));
    title.id = "pgp-title";
    title.tabIndex = -1;
    dialog.setAttribute("aria-labelledby", title.id);
    const close = button(tr("Close", "关闭"));
    header.append(title, close);
    const body = node("div", "pgp-body");
    const footer = node("footer", "pgp-footer");
    const feedback = node("p", "pgp-feedback");
    feedback.setAttribute("role", "status");
    const save = button(tr("Save policy version", "保存评分版本"), "pgp-primary");
    save.type = "submit";
    save.setAttribute("form", "pgp-policy-form");
    footer.append(feedback, save);
    dialog.append(header, body, footer);

    const policyForm = node("form", "pgp-form");
    policyForm.id = "pgp-policy-form";
    const policyFields = node("fieldset", "pgp-fields");
    const instructions = node("textarea");
    instructions.rows = 4;
    instructions.maxLength = 8000;
    instructions.value = initialPolicy.instructions || "";
    policyFields.append(inputLabel(tr("Exam-wide instructions", "整场考试评分说明"), instructions));
    const grid = node("div", "pgp-grid");
    const ruleInputs = {};
    for (const [field, label, captions] of rules) {
      const control = node(captions ? "select" : "input");
      if (captions) {
        for (const value of options[field] || Object.keys(captions)) {
          const option = node("option", "", ruleCaption(value, captions));
          option.value = value;
          control.append(option);
        }
      } else {
        control.type = "number";
        control.step = "any";
        control.min = "0";
        control.max = "1";
        control.required = true;
      }
      control.value = initialPolicy[field];
      ruleInputs[field] = control;
      grid.append(inputLabel(tr(...label), control));
    }
    const reason = node("textarea");
    reason.rows = 2;
    reason.maxLength = 1500;
    policyFields.append(grid, inputLabel(tr("Reason for this change (optional)", "变更原因（可选）"), reason));
    policyForm.append(policyFields);
    if (disabled) body.append(node("p", "pgp-hint", tr(
      "Save the exam questions before editing the grading policy.", "保存试题后即可编辑评分规则。",
    )));
    body.append(policyForm);

    const preview = node("section", "pgp-preview");
    preview.append(node("h3", "", tr("Changes in this version", "本次变更")));
    const changes = node("div", "pgp-changes");
    preview.append(changes);
    const fullPolicy = node("details", "pgp-complete");
    fullPolicy.append(node("summary", "", tr("Preview the full policy", "核对完整评分规则")));
    const previewContent = node("div");
    fullPolicy.append(previewContent);
    body.append(preview, fullPolicy, rulePriority());

    const modelSection = node("details", "pgp-models");
    modelSection.append(node("summary", "", tr("Models and provider", "模型与服务商")));
    const modelForm = node("form", "pgp-form");
    const modelFields = node("fieldset", "pgp-fields");
    const providerNote = node("p", "pgp-muted");
    const modelMessage = node("p", "pgp-feedback");
    modelMessage.setAttribute("role", "status");
    const modelSave = button(tr("Save models", "保存模型"));
    modelSave.type = "submit";
    const modelInputs = {};
    modelFields.append(providerNote);
    for (const [role, label] of roles) {
      const input = node("input");
      input.type = "text";
      input.required = true;
      input.maxLength = 128;
      input.spellcheck = false;
      input.autocomplete = "off";
      input.value = savedModels[role];
      modelInputs[role] = input;
      modelFields.append(inputLabel(tr(...label), input));
    }
    const modelActions = node("div", "pgp-model-actions");
    modelActions.append(modelSave, modelMessage);
    modelFields.append(modelActions);
    modelForm.append(modelFields);
    modelSection.append(modelForm);
    if (onModels) body.append(modelSection);

    function readPolicy() {
      return {instructions: instructions.value, ...Object.fromEntries(rules.map(([field]) => [field,
        field === "tolerance" ? ruleInputs[field].valueAsNumber : ruleInputs[field].value,
      ]))};
    }

    function readModels() {
      return Object.fromEntries(roles.map(([role]) => [role, modelInputs[role].value.trim()]));
    }

    function policyEdited() {
      return Object.entries(readPolicy()).some(([key, value]) => value !== initialPolicy[key]);
    }

    function modelsEdited() {
      if (!onModels) return false;
      const next = readModels();
      return roles.some(([role]) => next[role] !== savedModels[role]);
    }

    function refreshPreview() {
      const values = readPolicy();
      if (Number.isNaN(values.tolerance)) values.tolerance = "";
      preview.hidden = !policyEdited();
      changes.replaceChildren();
      if (!preview.hidden) {
        if (values.instructions.trim() !== initialPolicy.instructions.trim()) {
          changes.append(node("p", "", tr("Exam-wide instructions edited", "整场考试评分说明已修改")));
        }
        for (const [field, label, captions] of rules) {
          if (values[field] === initialPolicy[field]) continue;
          changes.append(node("p", "", tr(...label)+" · "+ruleCaption(initialPolicy[field],captions)
            +" → "+ruleCaption(values[field],captions)));
        }
        if (copyCount) changes.append(node("p", "pgp-scope", tr(
          `Applies to all ${questionCount} questions across ${copyCount} copies. Review the scope before regrading.`,
          `通用规则覆盖 ${copyCount} 份试卷的全部 ${questionCount} 题。保存后可查看重批范围。`)));
      }
      if (fullPolicy.open) {
        renderPolicy(previewContent, values);
        window.proseEditor?.mathIn(previewContent);
      }
    }
    fullPolicy.addEventListener("toggle", refreshPreview);

    function refreshProvider() {
      const current = provider || savedProvider || tr("No provider configured", "尚未配置服务商");
      const changed = savedProvider && provider && savedProvider !== provider;
      providerNote.textContent = changed
        ? tr(`Saved provider ${savedProvider}. Current provider ${provider}.`, `原服务商 ${savedProvider}，当前服务商 ${provider}。`)
        : tr(`Provider ${current}`, `服务商 ${current}`);
      providerNote.classList.toggle("pgp-hint", Boolean(changed));
    }

    function setBusy(value) {
      busy = value;
      dialog.setAttribute("aria-busy", String(value));
      close.disabled = value;
      save.disabled = value || disabled || !onSave;
      policyFields.disabled = value || disabled;
      modelFields.disabled = value || !onModels;
      for (const restore of body.querySelectorAll("[data-pgp-restore]")) restore.disabled = value || disabled;
    }

    async function operation(work, message, status = feedback) {
      if (busy || askingToClose) return;
      setBusy(true);
      status.textContent = message;
      try {
        await work();
      } catch (error) {
        status.textContent = tr("Could not complete the change. Review the error and try again.", "操作未完成，请查看错误后重试。");
        fail(error);
      } finally {
        if (status.textContent === message) status.textContent = "";
        setBusy(false);
      }
    }

    async function closeDrawer() {
      if (busy || askingToClose) return;
      const edits = policyEdited() || reason.value.trim() || modelsEdited();
      if (!edits) { dialog.close(); return; }
      askingToClose = true;
      try {
        if (await confirm(tr("Discard unsaved changes in this panel?", "放弃此面板中未保存的更改？"))) dialog.close();
      } catch (error) {
        fail(error);
      } finally {
        askingToClose = false;
      }
    }

    function versionPanel(item) {
      const section = node("div", "pgp-version-body");
      const questions = item.questions || [];
      const labels = new Map(questions.map(row => [row.id, row.label || row.id]));
      if (item.reason) section.append(node("p", "pgp-text pgp-version-reason", item.reason));
      if (item.impact?.length) {
        const affected = item.impact.map(id => labels.get(id) || id).join(", ");
        section.append(node("p", "pgp-muted", tr(`Affected questions ${affected}`, `受影响题目 ${affected}`)));
      }
      const policySnapshot = node("div");
      renderPolicy(policySnapshot, {...effectiveDefaults, ...item.policy});
      section.append(policySnapshot);
      window.proseEditor?.mathIn(policySnapshot);
      if (questions.length) section.append(historyQuestions(questions));
      if (onRestore) {
        const restore = button(tr("Restore as a new version", "恢复为新版本"));
        restore.dataset.pgpRestore = "";
        restore.disabled = disabled || busy;
        restore.addEventListener("click", () => operation(async () => {
          const message = dirty
            ? tr(`Restore version ${item.version} as a new version? Unsaved question edits will be replaced.`,
              `将版本 ${item.version} 恢复为新版本？未保存的试题更改会被替换。`)
            : tr(`Restore version ${item.version} as a new version?`, `将版本 ${item.version} 恢复为新版本？`);
          const unsaved = policyEdited() || modelsEdited() ? tr(
            ' Unsaved policy and model edits in this panel will be discarded.', ' 此面板中未保存的规则及模型更改将被放弃。',
          ) : '';
          if (!await confirm(message + unsaved)) return;
          const result = await onRestore(item.version, reason.value.trim());
          if (result !== false) dialog.close();
        }, tr("Restoring version…", "正在恢复版本…")));
        section.append(restore);
      }
      return section;
    }

    const history = details(tr(`Version history (${versions.length})`, `版本历史（${versions.length}）`), "pgp-history", () => {
      const list = node("div", "pgp-versions");
      for (const item of [...versions].sort((a, b) => Number(b.version) - Number(a.version))) {
        const revision = tr(`Version ${item.version}`, `版本 ${item.version}`);
        const state = item.confirmed ? tr("Confirmed", "已确认") : tr("Draft", "草稿");
        const label = [revision, state, versionDate(item.created)].filter(Boolean).join(" · ");
        list.append(details(label, "pgp-version", () => versionPanel(item)));
      }
      if (!versions.length) list.append(node("p", "pgp-muted", tr("No saved versions yet.", "暂无已保存的版本。")));
      return list;
    });
    body.append(history);

    policyForm.addEventListener("input", refreshPreview);
    policyForm.addEventListener("submit", event => {
      event.preventDefault();
      if (disabled || !onSave) return;
      const values = readPolicy();
      const explanation = reason.value.trim();
      operation(async () => {
        if (modelsEdited() && !await confirm(tr(
          'Save this policy version and discard unsaved model changes?', '保存此评分版本并放弃未保存的模型更改？',
        ))) return;
        if (await onSave(values, explanation) !== false) dialog.close();
      }, tr("Saving policy…", "正在保存规则…"));
    });
    modelForm.addEventListener("submit", event => {
      event.preventDefault();
      if (!onModels) return;
      const next = readModels();
      operation(async () => {
        if (savedProvider && provider && savedProvider !== provider && !await confirm(tr(
          `Use ${provider} for recognition, grading, and verification on this exam?`,
          `使用 ${provider} 处理本场考试的识别、批改和独立核验？`,
        ))) return;
        if (await onModels(next) === false) return;
        savedModels = next;
        savedProvider = provider || savedProvider;
        refreshProvider();
        modelMessage.textContent = tr("Models saved.", "模型已保存。");
      }, tr("Saving models…", "正在保存模型…"), modelMessage);
    });
    close.addEventListener("click", closeDrawer);
    dialog.addEventListener("cancel", event => { event.preventDefault(); closeDrawer(); });
    dialog.addEventListener("close", () => {
      dialog.remove();
      if (openDrawer === dialog) openDrawer = null;
      if (trigger?.isConnected) trigger.focus({preventScroll: true});
    });

    refreshPreview();
    refreshProvider();
    setBusy(false);
    document.body.append(dialog);
    openDrawer = dialog;
    dialog.showModal();
    title.focus({preventScroll: true});
    return dialog;
  }

  window.paperPolicy = {open};
})();
