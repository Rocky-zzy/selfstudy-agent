(() => {
  const chapters = document.querySelector('[data-library-chapters]');
  if (chapters) {
    const key = 'library:' + location.pathname + location.search;
    const groups = [...chapters.querySelectorAll('[data-library-chapter]')];
    let saved = null;
    try { saved = JSON.parse(sessionStorage.getItem(key)); } catch (_) {}
    if (saved) {
      groups.forEach(group => group.open = saved.open.includes(group.dataset.libraryChapter));
      requestAnimationFrame(() => window.scrollTo(0, saved.scroll));
    }
    const remember = () => {
      try {
        sessionStorage.setItem(key, JSON.stringify({
          open: groups.filter(group => group.open).map(group => group.dataset.libraryChapter),
          scroll: window.scrollY
        }));
      } catch (_) {}
    };
    chapters.addEventListener('click', event => { if (event.target.closest('a')) remember(); });
    window.addEventListener('pagehide', remember);
  }

  const editor = document.querySelector('[data-library-editor]');
  if (editor) bindEditor(editor);
  document.querySelector('[data-library-error]')?.focus();

  function bindEditor(editor) {
    const en = document.documentElement.lang === 'en';
    const ui = (english, chinese) => en ? english : chinese;
    const get = sel => editor.querySelector(sel);
    const field = name => editor.elements.namedItem(name);
    const type = get('[data-library-kind]');
    const changeNotice = get('[data-content-changed]');
    const status = get('[data-rubric-status]');
    const current = get('[data-rubric-current]');
    const panel = get('[data-rubric-edit-panel]');
    const editable = get('[data-rubric-edit-rows]');
    const proposal = get('[data-rubric-proposal]');
    const empty = get('[data-rubric-empty]');
    const editButton = get('[data-rubric-edit]');
    const confirm = field('rubric_confirmed');
    const initialRubric = field('rubric_json').value;
    const initialManual = field('manual_json').value;
    const core = ['title', 'statement', 'delivery', 'solution', 'points'];
    const initial = core.map(name => field(name)?.value);
    let suggested;
    let activeRows = JSON.parse(initialRubric);
    let rubricEdited = false;
    const sections = [...editor.querySelectorAll('[data-library-prose]')];

    function refresh() {
      editor.querySelectorAll('[data-library-fields]').forEach(group => {
        group.hidden = !group.dataset.libraryFields.split(' ').includes(type.value);
      });
    }

    function startProse(section) {
      const name = section.dataset.libraryProse;
      const input = field(name);
      const raw = input.value.replace(/\r\n?/g, '\n');
      const container = section.querySelector('.section-editor');
      const pieces = name === 'delivery' ? [{label: ui('Requirements', '要求'), text: raw}] :
        window.proseEditor.sectionsFor(raw, name);
      let offset = 0;
      const ranges = pieces.map(piece => {
        const start = raw.indexOf(piece.text, offset);
        const end = start + piece.text.length;
        const prefix = raw.slice(offset, start);
        offset = end;
        return {prefix, ...piece};
      });
      const suffix = raw.slice(offset);
      container.innerHTML = pieces.map(piece => window.proseEditor.previewField(
        piece.label, piece.text, '', window.proseEditor.textRows(piece.text, 3, 10))).join('');
      const inputs = [...container.querySelectorAll('textarea')];
      container.addEventListener('input', () => {
        input.value = ranges.map((range, i) => range.prefix + inputs[i].value).join('') + suffix;
        changed();
      });
      window.proseEditor.previewFields(container);
    }

    function changed() {
      if (core.some((name, index) => field(name)?.value !== initial[index])) {
        changeNotice.hidden = false;
        confirm.checked = false;
      }
    }

    function renderList(target, rows, manual = []) {
      target.replaceChildren();
      const list = document.createElement('ol');
      list.className = 'rubric-rows';
      function line(parent, key, value) {
        if (!value) return;
        const p = document.createElement('p');
        const bold = document.createElement('b');
        bold.textContent = key;
        p.append(bold, ' ' + value);
        parent.append(p);
      }
      rows.forEach(row => {
        const li = document.createElement('li');
        const head = document.createElement('div');
        head.className = 'rubric-row-head';
        const label = document.createElement('strong');
        const points = document.createElement('span');
        label.textContent = row.label || row.criterion;
        points.textContent = row.points + ui(' pts', ' 分');
        head.append(label, points);
        li.append(head);
        line(li, ui('Full credit', '完整得分'), row.correct);
        line(li, ui('Partial credit', '部分得分'), row.partial);
        list.append(li);
      });
      target.append(list);
      if (manual.length) {
        const anchors = document.createElement('div');
        manual.forEach(row => line(anchors, row.key, row.correct + ' ' + row.partial));
        target.append(anchors);
      }
      window.proseEditor.mathIn(target);
    }

    function countPoints(rows) {
      const max = type.value === 'interactive' ? editor.dataset.answerPoints :
        /^(follow_up|similar)$/.test(type.value) ? 10 : field('points')?.value;
      status.textContent = rows.reduce((sum, row) => sum + (Number(row.points) || 0), 0) +
        ' / ' + max + ui(' pts', ' 分');
    }

    function syncRows() {
      activeRows = [...editable.children].map(row => ({
        id: row.dataset.itemId,
        ...Object.fromEntries([...row.querySelectorAll('[data-rubric-key]')].map(input => [input.dataset.rubricKey, input.value]))
      }));
      rubricEdited = true;
      field('rubric_json').value = JSON.stringify(activeRows);
      empty.hidden = Boolean(activeRows.length);
      confirm.checked = false;
      countPoints(activeRows);
    }

    function addRow(row, focus) {
      const entry = get('[data-rubric-row]').content.firstElementChild.cloneNode(true);
      entry.dataset.itemId = row.id || ('r-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 7));
      for (const input of entry.querySelectorAll('[data-rubric-key]')) input.value = row[input.dataset.rubricKey] ?? '';
      entry.querySelector('[data-rubric-remove]').addEventListener('click', () => {
        entry.remove();
        syncRows();
        get('[data-rubric-add]').focus();
      });
      editable.append(entry);
      if (focus) entry.querySelector('input').focus();
    }

    function edit(open, focus) {
      panel.hidden = !open;
      editButton.setAttribute('aria-expanded', String(open));
      editButton.textContent = open ? ui('Done', '完成') : ui('Edit rubric', '编辑评分标准');
      if (open) {
        proposal.hidden = true;
        editable.replaceChildren();
        activeRows.forEach(row => addRow(row, false));
        if (focus) (editable.querySelector('input') || get('[data-rubric-add]')).focus();
      } else if (rubricEdited) {
        renderList(current, activeRows, JSON.parse(field('manual_json').value || '[]'));
      }
    }

    sections.forEach(startProse);
    refresh();
    const links = document.querySelector('.criterion-links');
    if (links) {
      const form = links.closest('form');
      const notice = links.querySelector('[data-links-note]');
      const rows = [...links.querySelectorAll('.criterion-link')];
      const controls = [...links.querySelectorAll('select')];
      const original = controls.map(field => field.value);
      const changedLinks = () => controls.some((field, i) => field.value !== original[i]);
      function showLinks() {
        const complete = rows.filter(row => [...row.querySelectorAll('select')].every(s => s.value));
        links.querySelector('[data-linked-count]').textContent = complete.length;
        notice.hidden = !changedLinks();
        notice.textContent = ui('Approve this version to save the new links.', '审核当前版本后，新关联才会生效。');
      }
      links.addEventListener('change', showLinks);
      showLinks();
      form.addEventListener('submit', event => {
        for (const row of rows) {
          const pair = [...row.querySelectorAll('select')];
          if (pair.filter(s => s.value).length !== 1) continue;
          event.preventDefault();
          links.open = true;
          notice.hidden = false;
          notice.textContent = ui('Choose both fields or leave both blank.', '请同时选择知识点和任务，或两项都留空。');
          pair.find(s => !s.value).focus();
          return;
        }
        if ((field('rubric_json').value !== initialRubric || core.some((name, i) => field(name)?.value !== initial[i]))
            && !window.confirm(ui('Approve the saved version and discard unsaved edits to the question?',
                                  '审核已保存的版本并放弃尚未保存的题目修改？'))) event.preventDefault();
      });
      editor.addEventListener('submit', event => {
        if (changedLinks() && !window.confirm(ui('Save the question without the unapproved links?',
                                                  '保存题目并放弃尚未审核的关联修改？'))) event.preventDefault();
      });
    }
    type.addEventListener('change', refresh);
    editor.addEventListener('input', event => {
      if (core.includes(event.target.name)) changed();
      if (event.target.closest('[data-rubric-edit-rows]')) syncRows();
    });
    editButton.addEventListener('click', () => edit(panel.hidden, true));
    get('[data-rubric-add]').addEventListener('click', () => {
      addRow({}, true);
      syncRows();
    });
    get('[data-rubric-dismiss]').addEventListener('click', () => {
      proposal.hidden = true;
      get('[data-rubric-suggest]').focus();
    });
    get('[data-rubric-accept]').addEventListener('click', () => {
      activeRows = suggested.rows;
      rubricEdited = true;
      field('rubric_json').value = JSON.stringify(activeRows);
      field('manual_json').value = JSON.stringify(suggested.manual);
      empty.hidden = true;
      proposal.hidden = true;
      confirm.checked = false;
      edit(false);
      countPoints(activeRows);
      editButton.focus();
    });
    get('[data-rubric-suggest]').addEventListener('click', async event => {
      const button = event.currentTarget;
      button.disabled = true;
      proposal.hidden = true;
      status.textContent = ui('Generating and checking…', '正在生成并复核…');
      const draft = Object.fromEntries(core.map(name => [name, field(name)?.value]));
      try {
        const response = await fetch(editor.dataset.suggest, {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({...draft, id: editor.dataset.question, kind: type.value})
        });
        suggested = await response.json();
        if (!response.ok) throw new Error(suggested.error || ui('Generation failed. Try again.', '生成失败，请重试。'));
        if (core.some(name => draft[name] !== field(name)?.value)) {
          throw new Error(ui('The question changed. Generate a new suggestion.', '题目已修改，请重新生成建议。'));
        }
        edit(false);
        get('[data-rubric-before]').hidden = !activeRows.length;
        renderList(get('[data-rubric-existing-rows]'), activeRows);
        renderList(get('[data-rubric-proposed-rows]'), suggested.rows, suggested.manual);
        proposal.hidden = false;
        status.textContent = ui('Suggestion ready for review.', '建议已生成，请核对。');
        get('[data-rubric-accept]').focus();
      } catch (error) {
        status.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    });
    editor.addEventListener('submit', event => {
      if (field('statement').value.trim()) return;
      event.preventDefault();
      changeNotice.textContent = ui('Enter the statement before saving.', '保存前请填写题面。');
      changeNotice.hidden = false;
      sections[0].querySelector('[data-preview-edit]').focus();
    });
    document.addEventListener('teacher-language:save-library', event => {
      event.detail.library = {
        linksOpen: links?.open,
        text: Object.fromEntries(sections.map(section => {
          const name = section.dataset.libraryProse;
          return [name, field(name).value];
        })),
        rubric: field('rubric_json').value !== initialRubric ? field('rubric_json').value : null,
        manual: field('manual_json').value !== initialManual ? field('manual_json').value : null,
        panel: !panel.hidden
      };
    });
    document.addEventListener('teacher-language:restore-library', event => {
      const state = event.detail;
      if (links && state.linksOpen) links.open = true;
      sections.forEach(section => {
        const input = field(section.dataset.libraryProse);
        if (input.value === state.text[input.name]) return;
        input.value = state.text[input.name];
        startProse(section);
      });
      changed();
      if (state.rubric) {
        rubricEdited = true;
        field('rubric_json').value = state.rubric;
        activeRows = JSON.parse(state.rubric);
        empty.hidden = Boolean(activeRows.length);
        countPoints(activeRows);
      }
      if (state.manual) field('manual_json').value = state.manual;
      edit(state.panel);
    });
  }

  const publish = document.querySelector('[data-publish-homework]');
  if (publish) {
    const en = document.documentElement.lang === 'en';
    const pick = publish.querySelector('[data-pick-search]');
    const choices = [...publish.querySelectorAll('[data-pick]')];
    const submit = publish.querySelector('[value=create]');
    const summary = publish.querySelector('[data-picked]');
    const selection = name => [...publish.querySelectorAll('input[name=' + name + ']:checked')];
    function update() {
      const query = pick?.value.trim().toLowerCase() || '';
      choices.forEach(row => row.hidden = !row.textContent.toLowerCase().includes(query));
      publish.querySelector('[data-no-picks]').hidden = !query || choices.some(row => !row.hidden);
      const count = selection('choices').length;
      const classes = selection('classes').map(el => el.value);
      const scope = classes.join(', ') || (en ? 'Select a class' : '请选择班级');
      summary.textContent = scope + ' · ' + (en ? 'Questions selected: ' : '已选题数 ') + count;
      submit.disabled = !classes.length || !count || count > 50;
    }
    publish.addEventListener('input', update);
    publish.addEventListener('change', update);
    window.addEventListener('pageshow', update);
    update();
    if (pick) pick.addEventListener('keydown', event => { if (event.key === 'Enter') event.preventDefault(); });
    for (const target of [publish, ...document.querySelectorAll('[data-toggle-homework]')]) {
      target.addEventListener('submit', async event => {
        event.preventDefault();
        const button = event.submitter || target.querySelector('button[name=action]');
        if (button.disabled) return;
        const note = target === publish ?
          (en ? 'Publish to students? ' : '确认向学生发布？') + publish.elements.namedItem('title').value +
          ' · ' + summary.textContent + ' · ' + selection('choices').map(el => el.closest('label').querySelector('b').textContent).join(', ') :
          button.textContent + ' · ' + target.dataset.toggleHomework + '?';
        if (await window.uiConfirm(note, {okText: button.textContent})) {
          const action = document.createElement('input');
          action.type = 'hidden';
          action.name = 'action';
          action.value = button.value;
          target.append(action);
          button.disabled = true;
          target.submit();
        }
      });
    }
  }

  const form = document.querySelector('[data-traditional-work]');
  if (!form) return;
  const fieldset = form.querySelector('[data-answer-fields]');
  const status = form.querySelector('[data-answer-status]');
  const choices = [...form.querySelectorAll('input[name=choice]')];
  const entries = [...form.querySelectorAll('input[name=entry]')];
  const text = form.querySelector('textarea[name=text]');
  const saveButton = form.querySelector('[data-save-answer]');
  const preview = form.querySelector('[data-answer-preview]');
  let id;
  let busy = false;

  async function post(url, payload) {
    const response = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || '本题暂不可访问，请刷新页面。');
    return result;
  }

  function answer() {
    if (choices.length) return {choices: choices.filter(input => input.checked).map(input => Number(input.value))};
    if (entries.length) return {entries: entries.map(input => input.value)};
    return {text: text.value};
  }

  function restore(record) {
    if (!record) return;
    const blocks = record.blocks || {};
    choices.forEach(input => { input.checked = (blocks.choices || []).includes(Number(input.value)); });
    entries.forEach((input, index) => { input.value = (blocks.entries || [])[index] || ''; });
    if (text) text.value = record.text || '';
  }

  const en = document.documentElement.lang === 'en';
  let version = 0, dirty = false, submitting = false, timer, pending = Promise.resolve();
  function submitted(result) {
    const grade = result.traditional_grade;
    dirty = false;
    fieldset.disabled = true;
    form.querySelector('.course-actions').hidden = true;
    status.textContent = grade ? (en ? 'Score ' : '本题得分 ') + grade.score + ' / ' + grade.possible
      : (en ? 'Submitted. This answer is now read-only.' : '本题已提交，作答已锁定。');
    window.showAssignmentProgress(status, result.progress);
  }

  function save() {
    clearTimeout(timer);
    if (!dirty || !id || submitting || busy) return;
    const saved = version;
    busy = true;
    status.textContent = en ? 'Saving…' : '正在保存…';
    pending = post(form.dataset.save.replace('ATTEMPT_ID', encodeURIComponent(id)), {traditional: answer()})
      .then(() => {
        if (saved !== version) return;
        dirty = false;
        if (!submitting) status.textContent = en ? 'Draft saved' : '草稿已保存';
      }).catch(() => {
        if (!submitting) status.textContent = en ? 'Save failed. Keep this tab open and retry.' : '保存失败，请保留页面并重试';
      }).finally(() => {
        busy = false;
        if (!submitting && saved !== version) save();
      });
  }
  fieldset.addEventListener('input', () => {
    version++;
    dirty = true;
    status.textContent = en ? 'Unsaved changes' : '未保存';
    clearTimeout(timer);
    timer = setTimeout(save, 850);
    if (preview) form.querySelector('[data-answer-preview-output]').replaceChildren();
  });
  window.addEventListener('online', save);
  document.addEventListener('visibilitychange', () => { if (document.hidden) save(); });
  window.addEventListener('beforeunload', event => {
    if (dirty || submitting) {
      event.preventDefault();
      event.returnValue = true;
    }
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!id || submitting || fieldset.disabled) return;
    const value = answer();
    if (!(value.choices?.length || value.entries?.some(v => v.trim()) || value.text?.trim())) {
      status.textContent = en ? 'Enter an answer first.' : '请先作答';
      (entries[0] || choices[0] || text).focus();
      return;
    }
    const missing = value.entries?.filter(v => !v.trim()).length;
    const note = missing ? (en ? 'Empty fields: ' : '未填空数 ') + missing + '. ' : '';
    if (!await window.uiConfirm(note + (en ? 'Submit this answer? You cannot edit it afterwards.' : '确定提交本题？提交后无法再修改。'),
        {okText: en ? 'Submit answer' : '确定提交'})) return;
    submitting = true;
    fieldset.disabled = true;
    status.textContent = en ? 'Submitting…' : '正在提交…';
    try {
      await pending;
      submitted(await post(form.dataset.submit.replace('ATTEMPT_ID', encodeURIComponent(id)), {traditional:value}));
    } catch (error) {
      status.textContent = en ? 'Submission failed. Keep this page open and retry.' : '提交失败，请保留页面并重试';
      fieldset.disabled = false;
    } finally { submitting = false; }
  });
  saveButton.addEventListener('click', save);
  if (preview) preview.addEventListener('click', async () => {
    try {
      const result = await post(form.dataset.render, {text: text.value});
      const output = form.querySelector('[data-answer-preview-output]');
      output.innerHTML = result.html;
      if (window.renderMathInElement) window.renderMathInElement(output, {
        delimiters: [{left: '$$', right: '$$', display: true}, {left: '$', right: '$', display: false}],
        throwOnError: false
      });
    } catch (error) {
      status.textContent = error.message;
    }
  });
  post(form.dataset.open, {question_id: form.dataset.question, assignment_id: form.dataset.assignment})
    .then(result => {
      id = result.attempt.id;
      restore(result.submission || result.draft);
      fieldset.disabled = Boolean(result.submission || result.attempt.locked);
      if (result.submission) submitted(result);
      else status.textContent = result.draft ? (en ? 'Draft restored' : '已恢复草稿') :
        (en ? 'Your draft saves automatically.' : '作答会自动保存。');
    })
    .catch(error => { status.textContent = error.message; });
})();
