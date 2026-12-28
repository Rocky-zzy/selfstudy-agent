(() => {
  'use strict';

  const PAGE_SIZE = 20;
  const text = (en, zh) => document.documentElement.lang.startsWith('zh') ? zh : en;
  const pageLabel = page => text(`PDF page ${page}`, `PDF 第 ${page} 页`);
  const copyLabel = ordinal => text(`Copy ${ordinal}`, `第 ${ordinal} 份`);

  function el(tag, className, value) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (value !== undefined) element.textContent = value;
    return element;
  }

  function button(value, handler, className = '') {
    const result = el('button', `pgs-button ${className}`.trim(), value);
    result.type = 'button';
    if (handler) result.addEventListener('click', handler);
    return result;
  }

  function field(label, input) {
    const result = el('label', 'pgs-field');
    result.append(el('span', '', label), input);
    return result;
  }

  function issueName(code) {
    const known = {
      missing_pages: ['Missing pages', '缺页'], duplicate_pages: ['Duplicate pages', '重页'],
      out_of_order: ['Pages out of order', '页序异常'], identity_conflict: ['Conflicting student numbers', '学号冲突'],
      no_anchor: ['Copy boundary not found', '未找到分卷依据'], uncertain_split: ['Check page grouping', '分卷待核'],
      unidentified_student: ['Student not identified', '身份未识别'], unknown_identity: ['Number absent from roster', '学号未匹配名单'],
      extra_pages: ['Extra pages', '多页'], page_number_conflict: ['Conflicting page numbers', '页码冲突'],
      page_total_conflict: ['Conflicting page counts', '总页数冲突'], manual_split: ['Manually grouped', '手工分卷'],
      check_page: ['Check flagged pages', '扫描页待核'], check_handwriting: ['Check handwriting', '字迹待核'],
      relink_required: ['Relink evidence', '需重新关联证据'], missing_region: ['Answer region not found', '未找到作答区域'],
      unassigned_region: ['Unassigned writing', '未归属作答'], unreadable: ['Unclear scan', '扫描不清晰'],
      no_regions: ['No regions found', '未找到内容区域'], region_unlocated: ['Region location unclear', '区域定位不清'],
      numeric_readings_differ: ['Numeric readings differ', '数值识别结果不一致'],
      numeric_reading_failed: ['Second numeric reading failed', '数值二次识别失败'],
      formula_disagreement: ['Different coefficient readings', '系数识别不一致'],
      formula_uncertain: ['Unclear formula', '公式字迹不清'],
      ink_unresolved: ['Uncertain edits', '涂改内容待核实'],
      ink_check_failed: ['Could not verify edits', '未能核实涂改内容'],
      blank_page: ['Blank page', '空白页'],
      no_visible_ink: ['No visible ink', '未见笔迹'],
      table_runtime_missing: ['Local table reader unavailable', '本地读表组件不可用'],
      table_not_found: ['Check table position and lines', '请检查判断表的页码和框线'],
      uncertain_table_cell: ['Check T/F cell', '请核对判断格'],
      check_numeric_lines: ['Verify inconsistent equations against the scan', '请对照原卷核实不一致的等式'],
      check_coefficient_signs: ['Check coefficient signs', '请核对系数正负号'],
      manual_page: ['Read this page manually', '此页需人工校对'],
      inferred_boundary: ['Boundary inferred from page count. Check adjacent copies.', '按页数推断的边界，请核对相邻试卷。'],
      uncertain: ['Uncertain transcription', '转写待核'], empty_transcription: ['Transcription empty', '转写为空'],
    }[code];
    return Array.isArray(known) ? text(...known) : String(code).replaceAll('_', ' ');
  }

  function parseGroups(value, total, rotations) {
    const groups = [];
    const seen = new Set();
    for (const line of value.split(/\r?\n/)) {
      const tokens = line.trim().split(/[,，\s]+/).filter(Boolean);
      if (!tokens.length) continue;
      const pages = [];
      for (const token of tokens) {
        const page = Number(token);
        if (!/^\d+$/.test(token) || page < 1 || page > total) {
          return { error: text(`Use PDF page numbers from 1 to ${total}.`, `使用 1 到 ${total} 之间的 PDF 页码。`) };
        }
        if (seen.has(page)) return { error: text(`PDF page ${page} appears more than once.`, `PDF 第 ${page} 页重复出现。`) };
        seen.add(page);
        pages.push(page);
      }
      groups.push({ pages, rotations: Object.fromEntries(pages.map(page => [page, rotations.get(page) || 0])) });
    }
    if (seen.size !== total) {
      const missing = Array.from({ length: total }, (_, i) => i + 1).filter(page => !seen.has(page));
      const example = missing.slice(0, 8).join(', ') + (missing.length > 8 ? '…' : '');
      return { error: text(`Assign every page. Missing: ${example}`, `请分配全部页面。未分配：${example}`) };
    }
    return { groups };
  }

  function mount(root, ctx) {
    const { a, files, sheets, roster, questions } = ctx;
    const tables=[...new Set(questions.filter(q=>q.tf_cell).map(q=>q.tf_cell.page))];
    const localOnly=tables.length&&questions.every(q=>q.tf_cell);
    const manualOnly=ctx.model_configured===false && !localOnly;
    const surface = el('div', 'pgs-scans');
    const fileLabels = new Map(files.map((file, index) => [file.id, text(`Scan ${index + 1}`, `扫描件 ${index + 1}`)]));
    const students = new Map(roster.map(student => [student.student_id, student]));
    const matched = new Map(sheets.filter(sheet => sheet.confirmed).map(sheet => [sheet.student_id, sheet.id]));
    const questionLabels = new Map(questions.map(question => [question.id, question.label]));
    function recordFor(sheet) {
      const student = students.get(sheet.student_id);
      const pageIssues = sheet.pages.filter(page => page.issues?.length);
      const answerIssues = Object.entries(sheet.answers || {}).filter(([qid, answer]) =>
        qid && (answer.status === 'review' || answer.issues?.some(code => code !== 'blank')));
      const identityIssues = ['unidentified_student', 'unknown_identity', 'identity_conflict'];
      const scanIssues = (sheet.issues || []).filter(code => !identityIssues.includes(code) || !sheet.confirmed);
      return {
        sheet, student, pageIssues, answerIssues, scanIssues,
        search: [copyLabel(sheet.ordinal), sheet.ordinal, sheet.detected, student?.number, student?.name, student?.class_code]
          .filter(value => value !== undefined && value !== null).join(' ').toLowerCase(),
      };
    }
    const records = sheets.map(recordFor);
    const uploadForm = el('form', 'pgs-panel pgs-upload');
    const limits = root.closest('#pg-app')?.dataset || {};
    const maxBytes = Number(limits.scanBytes);
    const maxPages = Number(limits.scanPages);
    const fileInput = el('input', 'pgs-file');
    fileInput.type = 'file';
    fileInput.accept = '.pdf,application/pdf';
    fileInput.required = true;
    const expected = el('input', 'pgs-expected');
    expected.type = 'number';
    expected.min = '0';
    if (maxPages) expected.max = String(maxPages);
    expected.step = '1';
    expected.value = localOnly?String(Math.max(...tables)):'0';
    expected.required = true;
    const manual = el('input');
    manual.type = 'checkbox';
    manual.checked = manualOnly;
    const manualLabel = el('label', 'pgs-check');
    manualLabel.append(manual, el('span', '', text('Local grouping and manual transcription, no model', '本地分卷、手动转写，不调用模型')));
    const pilot = el('input');
    pilot.type = 'checkbox';
    const pilotLabel = el('label', 'pgs-check');
    pilotLabel.append(pilot, el('span','',text('Check the first copy before processing the class (fixed page count)',
        '先校对首份试卷，再识别全班（须填写每份页数）')));
    const provider = el('p', 'pgs-note');
    const uploadButton = button(text('Upload PDF', '上传 PDF'), null, 'pgs-primary');
    uploadButton.type = 'submit';
    const uploadBar = el('div', 'pgs-upload-bar');
    uploadBar.append(field(text('Scan PDF', '扫描 PDF'), fileInput),
      field(text('Pages per copy (0 = auto)', '每份页数（0 为自动）'), expected), uploadButton);
    uploadForm.append(el('h3', 'pgs-heading', text('Upload class scans', '上传全班扫描卷')), uploadBar, pilotLabel, manualLabel, provider);
    if(maxBytes&&maxPages)uploadForm.append(el('p','pgs-note',text(
      `Per PDF · ${maxPages.toLocaleString('en-US')} pages, ${maxBytes/1024**3} GiB maximum. Split larger files between students.`,
      `每个 PDF 最多 ${maxPages.toLocaleString('zh-CN')} 页、${maxBytes/1024**3} GiB。超出时请在两份试卷之间拆分。`)));
    surface.append(uploadForm);

    let busy = '';
    const state = ctx.controls || {};
    let activeId = state.scanId || sheets.find(s => !s.confirmed)?.id;
    let pageIndex = Math.max(0, Math.floor(sheets.findIndex(s => s.id === activeId) / PAGE_SIZE));
    let groupDirty = false;
    const identityDrafts = new Map();
    let lastDirty;
    let syncIdentity = () => {};
    let syncRegroup = () => {};

    function dirty() {
      const value = Boolean(fileInput.files.length || groupDirty || [...identityDrafts.values()].some(draft => draft.dirty));
      if (lastDirty === value) return;
      lastDirty = value;
      ctx.dirty(value);
    }

    function updateUpload() {
      fileInput.disabled = expected.disabled = Boolean(busy);
      manual.disabled = Boolean(busy) || manualOnly;
      pilot.disabled = Boolean(busy) || manual.checked;
      if(manual.checked)pilot.checked=false;
      expected.min = !manual.checked&&tables.length?String(Math.max(...tables)):pilot.checked?'1':'0';
      uploadButton.disabled = Boolean(busy) || !questions.length;
      uploadButton.textContent = busy === 'upload' ? text('Uploading…', '正在上传…') : text('Upload PDF', '上传 PDF');
      const configured = [a.models?.provider, a.models?.recognition].filter(Boolean).join(' · ');
      if (!questions.length) {
        provider.textContent = text('Save the question list before uploading scans.', '上传扫描卷前请先保存题目清单。');
      } else if (manualOnly) {
        provider.textContent = text('AI is not configured. Group scans locally and enter answers by hand. For local T/F reading, use a separate T/F assessment.',
          '尚未配置 AI。可在本地分卷并手动转写。要自动读取判断表，请将判断表单独建为一场考试。');
      } else if (manual.checked) {
        provider.textContent = text('Set a page count for fixed groups. With 0, match the first page header locally. Check each group and enter answers by hand.',
          '已知每份页数时按固定页数分卷。填 0 时在本地比对首页版式。请核对分卷，手动关联作答并转写。');
      } else if (localOnly) {
        provider.textContent = text("Local T/F sheets only. Confirm the column order and each student’s identity. No model requests.",
          "判断表仅在本机读取和评分。请逐份确认身份，先核对首份卷的列序。");
      } else {
        provider.textContent = configured
          ? text(`Recognition sends page images, including visible identifiers, to ${configured}. Upload only approved scans.`,
                 `识别将把页面图像（含可见身份信息）发给 ${configured}。请仅上传获准处理的扫描件。`)
          : text('Recognition provider or model has not been selected.', '尚未选择识别服务商或模型。');
        if(tables.length)provider.textContent+=text(
          ` Enter the fixed page count including the cover. Page(s) ${tables.join(", ")} use local T/F reading only.`,
          ` 请填写含封面的每份固定页数。第 ${tables.join("、")} 页只在本机读取判断表。`);
      }
    }

    function setBusy(value) {
      busy = value;
      updateUpload();
      syncIdentity();
      syncRegroup();
    }

    fileInput.addEventListener('change', dirty);
    fileInput.addEventListener('change', ()=>{
      fileInput.setCustomValidity(maxBytes&&fileInput.files[0]?.size>maxBytes?
        text('This scan is too large. Split it between students before uploading.','文件过大，请在两份试卷之间拆分后再上传。'):'');
    });
    manual.addEventListener('change', updateUpload);
    pilot.addEventListener('change', updateUpload);
    uploadForm.addEventListener('submit', async event => {
      event.preventDefault();
      const file = fileInput.files[0];
      if (uploadButton.disabled || !file || !uploadForm.reportValidity()) return;
      if (identityDrafts.size && !await ctx.confirm(text('Discard unsaved roster matches?', '放弃未保存的身份匹配？'))) return;
      setBusy('upload');
      try {
        await ctx.upload(file, expected.valueAsNumber, manual.checked, pilot.checked);
        identityDrafts.clear();
        state.scanId = '';
        fileInput.value = '';
        dirty();
        await ctx.refresh();
      } catch (error) {
        ctx.fail(error);
      } finally {
        setBusy('');
      }
    });

    const filePanel = el('section', 'pgs-panel');
    async function updateScan(file, action, warning) {
      if (busy || !await ctx.confirm(warning) || !await ctx.leave()) return;
      setBusy(action);
      try {
        await ctx.act(action, {file_id:file.id, generation:file.generation, confirmed:true});
        await ctx.refresh();
      } catch (error) { lastDirty = null; dirty(); ctx.fail(error); }
      finally { setBusy(''); }
    }
    filePanel.append(el('h3', 'pgs-heading', text('Scans', '扫描件')));
    if (!files.length) filePanel.append(el('p', 'pgs-note', text('No scans uploaded.', '尚未上传扫描件。')));
    for (const file of files) {
      const row = el('div', 'pgs-file-row');
      const fileInfo = el('div', 'pgs-file-info');
      const total = text(`${file.pages} pages`, `${file.pages} 页`);
      let state = total;
      if (file.expected) state += text(` · ${file.expected} per copy`, ` · 每份 ${file.expected} 页`);
      fileInfo.append(el('strong', '', fileLabels.get(file.id)), el('span', 'pgs-note', state));
      row.append(fileInfo);
      if (file.state === 'scanning') {
        const progress = el('progress');
        progress.max = file.pages;
        progress.value = file.completed || 0;
        const progressText = text(`Recognizing ${progress.value} of ${file.pages} pages`, `识别进度 ${progress.value} / ${file.pages} 页`);
        progress.setAttribute('aria-label', progressText);
        const state = el('div', 'pgs-progress');
        state.append(el('span', 'pgs-note', progressText), progress);
        row.append(state);
        if (ctx.progress?.failures.some(f=>['page','layout'].includes(f.kind) && f.file_id===file.id)) {
          row.append(button(text('Review failed pages manually','失败页改为人工校对'), ()=>
            updateScan(file, 'manual_pages', text(
              'Retry from Tasks, or continue with manual transcription for the failed pages? Affected answers must be checked before grading.',
              '可以在任务面板中重试。确认改为人工校对失败页？关联题目须核对后才能评分。'))));
        }
      } else if (file.state === 'template') {
        const first = sheets.find(s=>s.file_id===file.id);
        fileInfo.append(el('span','pgs-note',text('First copy ready. Check each question area before continuing.',
          '首卷已就绪。校对各题区域后可继续识别。')));
        if (first && questions.length) row.append(button(text('Check first copy','校对首卷'),
          ()=>ctx.openAnswer(first.id,questions[0].id)));
        row.append(button(text('Recognize remaining pages','继续识别其余页'),()=>
          updateScan(file,'continue_scan',text('Use the saved layout hints to recognize the remaining pages?',
            '用已保存的版式提示继续识别其余页？')), 'pgs-primary'));
      } else {
        row.append(button(text('Edit page groups', '调整页面归属'), () => openRegroup(file)));
      }
      filePanel.append(row);
    }
    if (sheets.length && files.length && files.every(file => file.state === 'ready')) {
      surface.classList.add('pgs-ready');
      const sources = el('details', 'pgs-sources');
      const count = files.reduce((n, f) => n+f.pages, 0);
      const summary = el('summary', '', text(
        `Scans · ${files.length} ${files.length===1?'file':'files'}, ${count} pages · Upload or edit groups`,
        `扫描件 · ${files.length} 个文件，共 ${count} 页　上传或调整分卷`));
      const panels = el('div','pgs-file-panels');
      panels.append(uploadForm, filePanel);
      sources.append(summary,panels);
      surface.append(sources);
    } else surface.append(filePanel);

    const copies = el('section', 'pgs-panel pgs-copies');
    const copiesHeading = el('h3', 'pgs-heading', text('Student copies', '学生试卷'));
    const pending = el('span','pgs-note');
    const filter = el('select');
    for (const [value, label] of [
      ['all', text('All copies', '全部试卷')], ['identity', text('Identity to confirm', '身份待确认')],
      ['scan', text('Page or grouping issues', '页面或分卷异常')],
      ['recognition', text('Recognition to review', '识别待核对')],
      ['unassigned', text('Unassigned writing', '未归属作答')],
    ]) filter.append(new Option(label, value));
    const search = el('input');
    search.type = 'search';
    search.placeholder = text('Copy, number or name', '卷号、学号或姓名');
    const filters = el('div', 'pgs-filters');
    filters.append(field(text('Filter', '筛选'), filter), field(text('Search copies', '搜索试卷'), search));
    const results = el('p', 'pgs-note');
    results.setAttribute('aria-live', 'polite');
    const columns = el('div', 'pgs-copy-columns');
    const listPane = el('div', 'pgs-list-pane');
    const list = el('ul', 'pgs-copy-list');
    const pagination = el('div', 'pgs-pagination');
    const previous = button(text('Previous', '上一组'), () => { pageIndex -= 1; renderCopies(); });
    const next = button(text('Next', '下一组'), () => { pageIndex += 1; renderCopies(); });
    pagination.append(previous, next);
    listPane.append(list, pagination);
    const detail = el('div', 'pgs-detail');
    const listTitle = el('div','pgs-list-title');
    listTitle.append(copiesHeading,pending);
    listPane.prepend(listTitle, filters, results);
    columns.append(listPane, detail);
    copies.append(columns);
    if (sheets.length) surface.append(copies);

    function openOriginal(sheet, firstPage) {
      const pages = sheet.pages.slice().sort((left, right) => left.position - right.position).map(page => ({
        page: page.page, url: ctx.pageUrl(sheet.file_id, page.page), label: pageLabel(page.page),
      }));
      window.paperViewer.open({ pages, page: firstPage ?? pages[0]?.page, title: copyLabel(sheet.ordinal) });
    }

    function renderDetail(record) {
      detail.replaceChildren();
      syncIdentity = () => {};
      if (!record) return;
      const { sheet, student, pageIssues, answerIssues, scanIssues } = record;
      const title = el('div', 'pgs-detail-title');
      const titleText = el('div');
      titleText.append(el('h4', 'pgs-heading', copyLabel(sheet.ordinal)),
        el('p', 'pgs-note', [fileLabels.get(sheet.file_id), text(`${sheet.pages.length} pages`, `${sheet.pages.length} 页`)].join(' · ')));
      const original = button(text('View original', '查看原卷'), () => openOriginal(sheet));
      original.disabled = !sheet.pages.length;
      title.append(titleText, original);
      detail.append(title);
      if (!sheet.confirmed && sheet.pages.length) {
        const preview = button('', () => openOriginal(sheet), 'pgs-header-preview');
        const img = el('img');
        img.alt = text('First-page header · open full scan','首页顶部 · 点击查看整页');
        img.referrerPolicy = 'no-referrer';
        img.src = ctx.pageUrl(sheet.file_id,sheet.pages[0].page)+'?'+new URLSearchParams({
          sheet:sheet.id,preview:'0,0,1,0.25',
        });
        img.onerror=()=>{img.alt=text('Preview unavailable. Open the original to check the ID.','预览失败，请打开原卷核对学号。');};
        preview.append(img);
        detail.append(preview);
      }

      if (scanIssues.length || pageIssues.length) {
        const flags = el('div', 'pgs-flags');
        if (scanIssues.length) flags.append(el('p', 'pgs-issue', scanIssues.map(issueName).join(' · ')));
        for (const page of pageIssues) {
          const line = el('div', 'pgs-page-issue');
          line.append(button(pageLabel(page.page), () => openOriginal(sheet, page.page), 'pgs-link'),
            el('span', 'pgs-note', page.issues.map(issueName).join(' · ')));
          flags.append(line);
        }
        detail.append(flags);
      }

      const match = el('form', 'pgs-match');
      const draft = identityDrafts.get(sheet.id) || { studentId: sheet.student_id || '', checked: false, dirty: false };
      const choose = el('select');
      choose.required = true;
      choose.append(new Option(text('Select student', '选择学生'), ''));
      for (const entry of roster) {
        if (entry.absent && entry.student_id !== sheet.student_id) continue;
        const option = new Option([entry.number, entry.name, entry.class_code].filter(Boolean).join(' · '), entry.student_id);
        option.disabled = Boolean(entry.absent || (matched.has(entry.student_id) && matched.get(entry.student_id) !== sheet.id));
        choose.append(option);
      }
      choose.value = draft.studentId;
      const checked = el('input');
      checked.type = 'checkbox';
      checked.checked = draft.checked;
      const checkLabel = el('label', 'pgs-check');
      checkLabel.append(checked, el('span', '', (scanIssues.length || pageIssues.length)
        ? text('I checked the flagged pages, page order and student identity.', '我已核对异常页、页序和学生身份。')
        : text('I checked the identity against the original scan.', '我已对照原卷核对身份。')));
      const confirm = button(text('Confirm identity', '确认身份'), null, 'pgs-primary');
      confirm.type = 'submit';
      const detected = sheet.detected ? text(`Detected number: ${sheet.detected}`, `识别到的学号：${sheet.detected}`)
        : text('No student number detected.', '未识别到学号。');
      const decision = el('div','pgs-match-actions');
      decision.append(checkLabel,confirm);
      match.append(el('p', 'pgs-note', detected), field(text('Roster match', '名单对应'), choose), decision);
      if (sheet.confirmed && student) {
        match.prepend(el('p', 'pgs-confirmed', text(`Confirmed: ${student.name}`, `已确认：${student.name}`)));
        const unlink=button(text('Unmatch this copy','解除本卷身份匹配'),async()=>{
          if (busy) return;
          if (ctx.publication?.count) {
            ctx.fail(new Error(text('Withdraw published totals before changing identities.',
              '请先在成绩页撤回已发布的总分，再变更身份。')));
            return;
          }
          if(!await ctx.confirm(text('Unmatch this student? Keep all transcriptions. Earlier marks stay in history and the newly matched copy needs grading again.',
             '解除本卷身份匹配？保留全部转写。原评分留在历史中，重新匹配后须重新批改。'))||!await ctx.leave())return;
          setBusy('unmatch');
          try{
            const result=await ctx.act('unmatch',{sheet_id:sheet.id,previous_student_id:sheet.student_id,confirmed:true});
            state.scanId=result.sheet_id;
            await ctx.refresh();
          }catch(error){lastDirty=null;dirty();ctx.fail(error);}
          finally{setBusy('');}
        },'pgs-link');
        match.append(unlink);
      }
      syncIdentity = () => {
        const unchanged = sheet.confirmed && choose.value === sheet.student_id;
        const invalid = !choose.value || choose.selectedOptions[0]?.disabled;
        choose.disabled = checked.disabled = Boolean(busy);
        checkLabel.hidden = Boolean(unchanged);
        confirm.hidden = Boolean(unchanged);
        confirm.disabled = Boolean(busy || invalid || !checked.checked);
      };
      function rememberIdentity() {
        draft.studentId = choose.value;
        draft.checked = checked.checked;
        draft.dirty = draft.checked || draft.studentId !== (sheet.student_id || '');
        if (draft.dirty) identityDrafts.set(sheet.id, draft);
        else identityDrafts.delete(sheet.id);
        dirty();
        syncIdentity();
      }
      choose.addEventListener('change', () => { checked.checked = false; rememberIdentity(); });
      checked.addEventListener('change', rememberIdentity);
      match.addEventListener('keydown',e=>{
        if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing&&!e.repeat){
          e.preventDefault();
          if(!confirm.disabled&&!confirm.hidden)confirm.click();
        }
      });
      match.addEventListener('submit', async event => {
        event.preventDefault();
        if (confirm.disabled || confirm.hidden) return;
        if ((fileInput.files.length || identityDrafts.size > 1) && !await ctx.confirm(text(
          'Save this match and discard other unsaved changes on this tab?', '保存此身份匹配并放弃本页其余未保存的改动？'))) return;
        const studentId = choose.value;
        setBusy('identity');
        try {
          const saved = await ctx.act('identity', {
            sheet_id: sheet.id, student_id: studentId, previous_student_id: sheet.student_id,
            previous_confirmed: Boolean(sheet.confirmed), checked: true, with_identity: !ctx.progress?.active,
          });
          if (!surface.isConnected) return;
          identityDrafts.clear();
          fileInput.value = '';
          const i = sheets.indexOf(sheet);
          dirty();
          if (saved?.identity?.id===sheet.id && saved.epoch===a.epoch+1 && ctx.current?.()) {
            if(matched.get(sheet.student_id)===sheet.id)matched.delete(sheet.student_id);
            Object.assign(sheet,saved.identity);
            a.epoch=saved.epoch;
            matched.set(sheet.student_id,sheet.id);
            records[i]=recordFor(sheet);
            let scope=matchingCopies();
            if(!scope.length&&filter.value==='identity'){
              filter.value='all';
              scope=matchingCopies();
            }
            const upcoming=scope.find(r=>r.sheet.ordinal>sheet.ordinal&&!r.sheet.confirmed)
              ||scope.find(r=>!r.sheet.confirmed)||scope.find(r=>r.sheet.id===sheet.id)||scope[0];
            activeId=upcoming?.sheet.id;
            pageIndex=Math.max(0,Math.floor(scope.indexOf(upcoming)/PAGE_SIZE));
            renderCopies();
            syncCurrent();
            return;
          }
          state.scanId = [...sheets.slice(i+1),...sheets.slice(0,i)].find(s=>!s.confirmed)?.id || sheet.id;
          await ctx.refresh();
        } catch (error) {
          ctx.fail(error);
        } finally {
          setBusy('');
        }
      });
      syncIdentity();
      detail.append(match);

      if (answerIssues.length || sheet.unassigned) {
        const review = el('div', 'pgs-review');
        review.append(el('h5', 'pgs-heading', text('Recognition to review', '识别待核对')));
        for (const [qid, answer] of answerIssues) {
          const entry = el('div', 'pgs-answer-issue');
          entry.append(button(questionLabels.get(qid) || qid, () => ctx.openAnswer(sheet.id, qid), 'pgs-link'));
          if (answer.issues?.length) entry.append(el('span', 'pgs-note', answer.issues.map(issueName).join(' · ')));
          review.append(entry);
        }
        if (sheet.unassigned) review.append(button(
          text(`Unassigned writing (${sheet.unassigned})`, `未归属作答片段（${sheet.unassigned}）`),
          () => ctx.openAnswer(sheet.id, ''), 'pgs-link'));
        detail.append(review);
      }
    }

    function matchingCopies() {
      const values = search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      return records.filter(record => {
        const { sheet, scanIssues, pageIssues, answerIssues } = record;
        const filters = {
          all: true, identity: !sheet.confirmed, scan: scanIssues.length || pageIssues.length,
          recognition: answerIssues.length, unassigned: sheet.unassigned,
        };
        return filters[filter.value] && values.every(value => record.search.includes(value));
      });
    }
    function syncCurrent(){
      const current=list.querySelector('[aria-current]');
      if(!current)return;
      const row=current.getBoundingClientRect(),box=list.getBoundingClientRect();
      if(row.bottom>box.bottom||row.top<box.top)list.scrollTop+=row.top-box.top+(row.height-box.height)/2;
    }
    function renderCopies() {
      const remaining=sheets.filter(s=>!s.confirmed).length;
      pending.textContent=remaining?text(`${remaining} of ${sheets.length} IDs to check`,`待核身份 ${remaining} / ${sheets.length}`)
        :text('All IDs confirmed','身份已全部确认');
      const filtered=matchingCopies();
      pageIndex = Math.min(Math.max(pageIndex, 0), Math.max(0, Math.ceil(filtered.length / PAGE_SIZE) - 1));
      const start = pageIndex * PAGE_SIZE;
      const shown = filtered.slice(start, start + PAGE_SIZE);
      const active = shown.find(record => record.sheet.id === activeId) || shown[0];
      activeId = active?.sheet.id;
      if (activeId) state.scanId = activeId;
      list.replaceChildren();
      for (const record of shown) {
        const item = el('li');
        const { sheet, student } = record;
        const entry = button(copyLabel(sheet.ordinal), () => {
          state.scanId = activeId = sheet.id;
          for (const current of list.querySelectorAll('[aria-current]')) current.removeAttribute('aria-current');
          entry.setAttribute('aria-current', 'true');
          renderDetail(record);
        }, 'pgs-copy-button');
        if (sheet.id === activeId) entry.setAttribute('aria-current', 'true');
        const number = student?.number || sheet.detected;
        if (number) entry.append(el('span', 'pgs-copy-id', number));
        if (!sheet.confirmed) entry.append(el('span', 'pgs-copy-status', text('Unconfirmed', '未确认')));
        item.append(entry);
        list.append(item);
      }
      results.textContent = shown.length
        ? text(`${start + 1}–${start + shown.length} of ${filtered.length} copies`, `第 ${start + 1}–${start + shown.length} 份，共 ${filtered.length} 份`)
        : text('No matching copies.', '没有符合条件的试卷。');
      previous.disabled = pageIndex === 0;
      next.disabled = start + PAGE_SIZE >= filtered.length;
      pagination.hidden = filtered.length <= PAGE_SIZE;
      renderDetail(active);
      syncCurrent();
    }

    function openRegroup(file) {
      if (busy || file.state !== 'ready') return;
      const currentSheets = sheets.filter(sheet => sheet.file_id === file.id);
      if(ctx.publication?.count && currentSheets.some(s=>s.confirmed)){
        ctx.fail(new Error(text('Withdraw published totals before changing page assignments.',
          '请先在成绩页撤回已发布的总分，再调整页面归属。')));
        return;
      }
      const initial = currentSheets.map(sheet => sheet.pages.slice().sort((a, b) => a.position - b.position));
      const oldAngles = new Map(initial.flat().map(page => [page.page, page.rotation]));
      const rotations = new Map(oldAngles);
      const missing = Array.from({ length: file.pages }, (_, i) => i + 1).filter(page => !oldAngles.has(page));
      const original = initial.map(pages => pages.map(page => page.page).join(', ')).concat(
        missing.length ? [missing.join(', ')] : []
      ).join('\n');
      const modal = el('dialog', 'pgs-dialog');
      const owner = document.activeElement;
      const head = el('header', 'pgs-dialog-head');
      const title = el('h3', 'pgs-heading', text(`Edit page groups · ${fileLabels.get(file.id)}`, `调整页面归属 · ${fileLabels.get(file.id)}`));
      title.id = 'pgs-regroup-title';
      modal.setAttribute('aria-labelledby', title.id);
      const closeControl = button(text('Close', '关闭'), askClose);
      head.append(title, closeControl);
      const main = el('div', 'pgs-regroup-layout');
      const left = el('div', 'pgs-regroup-form');
      const source = el('textarea', 'pgs-groups');
      source.value = original;
      source.spellcheck = false;
      source.setAttribute('aria-describedby', 'pgs-regroup-hint');
      const instructions = el('p', 'pgs-note', text('One copy per line. List its PDF pages in order, separated by commas or spaces.', '每行一份试卷，按其中的顺序填写 PDF 页码，以逗号或空格分隔。'));
      instructions.id = 'pgs-regroup-hint';
      const validation = el('p', 'pgs-note');
      validation.setAttribute('role', 'status');
      const warning = el('p', 'pgs-warning', text(
        'Unchanged copies at the same position retain corrections. Check identities and evidence for changed copies.',
        '原位置、页面和方向都未变的试卷保留校对结果。变动的试卷需重新确认身份和作答证据。'));
      const save = button(text('Save page groups', '保存分卷'), saveGroups, 'pgs-primary');
      left.append(field(text('PDF pages by copy', '各份试卷的 PDF 页码'), source), instructions, validation, warning, save);
      const right = el('div', 'pgs-preview');
      const toolbar = el('div', 'pgs-preview-tools');
      const jump = el('input');
      jump.type = 'number';
      jump.min = '1';
      jump.max = String(file.pages);
      jump.step = '1';
      const back = button('←', () => showPage(page - 1));
      back.setAttribute('aria-label', text('Previous PDF page', '上一页 PDF'));
      const forward = button('→', () => showPage(page + 1));
      forward.setAttribute('aria-label', text('Next PDF page', '下一页 PDF'));
      const leftTurn = button('↶', () => turn(-90));
      leftTurn.setAttribute('aria-label', text('Rotate page left', '向左旋转页面'));
      const rightTurn = button('↷', () => turn(90));
      rightTurn.setAttribute('aria-label', text('Rotate page right', '向右旋转页面'));
      const angle = el('span', 'pgs-angle');
      toolbar.append(back, field(text('PDF page', 'PDF 页码'), jump), forward, leftTurn, rightTurn, angle);
      const imageFrame = el('div', 'pgs-preview-frame');
      const imageStatus = el('p', 'pgs-note');
      imageStatus.setAttribute('role', 'status');
      imageFrame.append(imageStatus);
      right.append(toolbar, imageFrame);
      main.append(left, right);
      modal.append(head, main);

      let page = 1;
      let image;
      let changed = false;
      let closed = false;
      let askingToClose = false;
      let parsed;
      const observer = new ResizeObserver(positionImage);

      function positionImage() {
        if (!image?.naturalWidth) return;
        const rotation = ((rotations.get(page) || 0) - (oldAngles.get(page) || 0) + 360) % 360;
        const quarterTurn = rotation % 180 !== 0;
        const maxWidth = (quarterTurn ? imageFrame.clientHeight : imageFrame.clientWidth) - 20;
        const maxHeight = (quarterTurn ? imageFrame.clientWidth : imageFrame.clientHeight) - 20;
        image.style.width = `${Math.max(1, Math.min(maxWidth, maxHeight * image.naturalWidth / image.naturalHeight))}px`;
        image.style.transform = `translate(-50%, -50%) rotate(${rotation}deg)`;
      }

      function forgetImage() {
        if (!image) return;
        image.removeAttribute('src');
        image.remove();
        image = null;
      }

      function showPage(number) {
        if (!Number.isInteger(number) || number < 1 || number > file.pages) {
          jump.value = String(page);
          return;
        }
        page = number;
        jump.value = String(page);
        back.disabled = page === 1;
        forward.disabled = page === file.pages;
        angle.textContent = `${rotations.get(page) || 0}°`;
        forgetImage();
        imageStatus.hidden = false;
        imageStatus.textContent = text('Loading scan…', '正在载入扫描页…');
        const bitmap = new Image();
        bitmap.alt = pageLabel(page);
        bitmap.hidden = true;
        bitmap.referrerPolicy = 'no-referrer';
        bitmap.addEventListener('load', () => {
          if (bitmap !== image) return;
          imageStatus.hidden = true;
          bitmap.hidden = false;
          positionImage();
        }, { once: true });
        bitmap.addEventListener('error', () => {
          if (bitmap !== image) return;
          imageStatus.textContent = text('Unable to load this scan.', '无法载入该扫描页。');
        }, { once: true });
        image = bitmap;
        imageFrame.append(bitmap);
        bitmap.src = ctx.pageUrl(file.id, page);
      }

      function validate() {
        parsed = parseGroups(source.value, file.pages, rotations);
        changed = source.value.trim() !== original.trim() || [...rotations].some(
          ([number, value]) => value !== (oldAngles.get(number) || 0));
        groupDirty = changed;
        dirty();
        validation.textContent = parsed.error || text(
          `${parsed.groups.length} copies · ${file.pages} pages assigned`, `${parsed.groups.length} 份 · ${file.pages} 页已分配`);
        validation.classList.toggle('pgs-issue', Boolean(parsed.error));
        syncRegroup();
      }

      function turn(change) {
        rotations.set(page, ((rotations.get(page) || 0) + change + 360) % 360);
        angle.textContent = `${rotations.get(page)}°`;
        positionImage();
        validate();
      }

      function dispose() {
        if (closed) return;
        closed = true;
        syncRegroup = () => {};
        groupDirty = false;
        observer.disconnect();
        forgetImage();
        modal.close();
        modal.remove();
        dirty();
        if (owner?.isConnected) owner.focus({ preventScroll: true });
      }

      async function askClose() {
        if (busy === 'regroup' || askingToClose) return;
        if (!changed) { dispose(); return; }
        askingToClose = true;
        try {
          if (await ctx.confirm(text('Discard the unsaved page groups?', '放弃未保存的分卷调整？'))) dispose();
        } catch (error) {
          ctx.fail(error);
        } finally {
          askingToClose = false;
        }
      }

      async function saveGroups() {
        if (save.disabled || askingToClose) return;
        setBusy('regroup');
        const groups = parsed.groups;
        try {
          const proceed = await ctx.confirm(text(
            `Save ${groups.length} groups? Changed copies require new checks. Previous evidence stays in history.`,
            `保存为 ${groups.length} 份试卷？有变动的卷子需重新校对，旧证据会保留在历史中。`));
          if (!proceed) return;
          if ((identityDrafts.size || fileInput.files.length) && !await ctx.confirm(text(
            'Discard other unsaved changes on this tab?', '放弃本页其余未保存的改动？'))) return;
          await ctx.act('regroup', { file_id: file.id, generation: file.generation, groups });
          identityDrafts.clear();
          fileInput.value='';
          state.scanId='';
          dispose();
          await ctx.refresh();
        } catch (error) {
          ctx.fail(error);
        } finally {
          setBusy('');
        }
      }

      syncRegroup = () => {
        source.disabled = leftTurn.disabled = rightTurn.disabled = Boolean(busy);
        closeControl.disabled = busy === 'regroup';
        save.disabled = Boolean(busy || !changed || parsed?.error);
      };
      source.addEventListener('input', validate);
      jump.addEventListener('change', () => showPage(jump.valueAsNumber));
      modal.addEventListener('cancel', event => { event.preventDefault(); askClose(); });
      modal.addEventListener('close', dispose);
      document.body.append(modal);
      modal.showModal();
      observer.observe(imageFrame);
      showPage(1);
      validate();
    }

    filter.addEventListener('change', () => { pageIndex = 0; renderCopies(); });
    search.addEventListener('input', () => { pageIndex = 0; renderCopies(); });
    root.replaceChildren(surface);
    updateUpload();
    renderCopies();
    dirty();
  }

  window.paperScans = { mount };
})();
