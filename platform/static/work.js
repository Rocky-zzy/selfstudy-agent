/* 作答页：编辑器 + 锚点 + 助教 + 提交（公式走 MathLive / KaTeX，本地文件，不依赖 CDN） */
(function () {
  'use strict';
  var root = document.getElementById('work');
  if (!root) return;
  var ASSIGNMENT = root.dataset.assignment, QID = root.dataset.qid;
  var WORK_LANG = (root.dataset.lang || 'en').toLowerCase();
  var ASK_LIMIT = parseInt(root.dataset.askLimit || '15', 10) || 15;
  var ASK_WARN_AT = parseInt(root.dataset.askWarn || '10', 10) || 10;
  var SPEC = [];
  try { SPEC = JSON.parse(root.dataset.anchors || '[]'); } catch (e) { SPEC = []; }
  var UI = {};
  try { UI = JSON.parse(root.dataset.ui || '{}') || {}; } catch (e) { UI = {}; }
  var CHECKS = [];
  try { CHECKS = JSON.parse(root.dataset.checks || '[]') || []; } catch (e) { CHECKS = []; }

  var editor = document.getElementById('editor');
  var anchorList = document.getElementById('anchorList');
  var chat = document.getElementById('chat');
  var askInput = document.getElementById('askInput');
  var saveState = document.getElementById('saveState');
  var resultBox = document.getElementById('result');
  var pop = document.getElementById('fxpop');
  var mf = document.getElementById('fxfield');
  var toolbar = document.getElementById('toolbar');
  var btnAsk = document.getElementById('btnAsk');
  var btnAskSelection = document.getElementById('askSelection');
  var askQuote = document.getElementById('askQuote');
  var askQuoteText = document.getElementById('askQuoteText');
  var btnSubmit = document.getElementById('btnSubmit');
  var askCount = document.getElementById('askCount');
  var askWarning = document.getElementById('askWarning');
  var checkBox = document.getElementById('checks');
  var checkList = document.getElementById('checkList');
  var referenceLayer = document.getElementById('referenceLayer');
  var references = referenceLayer && window.createWorkReferences(
    editor, referenceLayer, serialize, blockText, renderMathIn, document.documentElement.lang === 'en');
  var english = document.documentElement.lang === 'en';
  var startFeedback = window.createWorkFeedback(english ? 'en' : 'zh', renderMathIn);

  /* 本题的界面配置（questions.ui）：空对象 = 完全按现在这副样子 */
  function applyUI() {
    if (UI.hint) {
      var h = document.getElementById('qHint');
      if (h) { h.textContent = UI.hint; h.hidden = false; }
    }
    var groups = UI.tools;
    if (Array.isArray(groups) && groups.length) {
      Array.prototype.forEach.call(document.querySelectorAll('[data-group]'), function (el) {
        if (groups.indexOf(el.getAttribute('data-group')) < 0) el.style.display = 'none';
      });
    }
  }
  applyUI();

  var state = { attempt: null, locked: false, dirty: false, editing: null, asked: 0, dispositions: {},
                asking: false, excerpt: null, lastSeenReply: null, pendingSeen: null,
                seenWrite: Promise.resolve(), editVersion: 0 };
  var pendingScript = null;   // 'sub' / 'sup'：下一个字符直接变成上下标

  function api(path, body, signal) {
    body = body || {};
    if (WORK_LANG === 'zh') body.lang = 'zh';
    return fetch(window.mathUrl(path), {
      method: 'POST',
      signal: signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (r) {
      return r.json().then(function (j) { j.__status = r.status; return j; });
    });
  }
  function setState(t, cls) {
    var copy = document.getElementById('draftStatus');
    if (copy) copy.textContent = t;
    document.getElementById('retrySave').hidden = cls !== 'bad' || !state.dirty;
    saveState.textContent = t;
    saveState.className = 'state' + (cls ? ' ' + cls : '');
  }

  /* ---------------- 公式渲染 ---------------- */
  function katexHtml(tex, display) {
    try {
      if (window.katex) {
        return katex.renderToString(tex || '', {
          throwOnError: false, displayMode: !!display, strict: false, trust: false
        });
      }
    } catch (e) { /* fall through */ }
    try { return renderMath(tex || ''); } catch (e2) { return '<span class="m-err"></span>'; }
  }

  function fxNode(tex, display, legacySrc) {
    var n = document.createElement(display ? 'div' : 'span');
    n.className = display ? 'fx-block' : 'fx';
    n.setAttribute('contenteditable', 'false');
    if (tex !== null && tex !== undefined) {
      n.dataset.tex = tex;
      n.innerHTML = katexHtml(tex, display);
    } else {
      n.dataset.src = legacySrc || '';
      n.innerHTML = renderMath(legacySrc || '');
    }
    n.addEventListener('click', function (ev) {
      var selection = window.getSelection();
      if (selection && !selection.isCollapsed && selection.containsNode(n, true)) return;
      ev.preventDefault();
      ev.stopPropagation();
      openFx(n);
    });
    return n;
  }

  /* ---------------- 序列化 ---------------- */
  function serialize(source, nodes) {
    var blocks = [], cur = [];
    function flush() { if (cur.length) { blocks.push({ t: 'p', kids: cur }); cur = []; } }
    function add(where, part, node) {
      where.push(part);
      if (nodes) nodes.set(part, node);
    }
    function walk(node) {
      for (var i = 0; i < node.childNodes.length; i++) {
        var n = node.childNodes[i];
        if (n.nodeType === 3) {
          if (n.textContent) add(cur, { t: 'text', s: n.textContent }, n);
        } else if (n.nodeType === 1) {
          if (n.classList && n.classList.contains('fx')) {
            var inline = n.dataset.tex !== undefined ? { t: 'math', tex: n.dataset.tex }
                                                     : { t: 'math', src: n.dataset.src || '' };
            add(cur, inline, n);
          } else if (n.classList && n.classList.contains('fx-block')) {
            flush();
            var b = (n.dataset.tex !== undefined) ? { t: 'math', tex: n.dataset.tex }
                                                  : { t: 'math', src: n.dataset.src || '' };
            b.display = true;
            add(blocks, b, n);
          } else if (n.tagName === 'BR') {
            flush();
          } else if (n.tagName === 'DIV' || n.tagName === 'P') {
            flush(); walk(n); flush();
          } else {
            walk(n);
          }
        }
      }
    }
    walk(source || editor);
    flush();
    return { v: 1, blocks: blocks };
  }

  function blockText(b) {
    if (b.t === 'math') return '⟦' + (b.tex !== undefined ? b.tex : (b.src || '')) + '⟧';
    return (b.kids || []).map(function (k) {
      return k.t === 'math' ? '⟦' + (k.tex !== undefined ? k.tex : (k.src || '')) + '⟧' : k.s;
    }).join('');
  }

  function plainText() {
    return serializedText(editor);
  }

  function serializedText(source) {
    return serialize(source).blocks.map(blockText).join('\n');
  }

  function draftPayload() {
    var blocks = serialize();
    return { blocks: blocks, text: blocks.blocks.map(blockText).join('\n'),
             anchors: collectAnchors(), after_reply_id: state.lastSeenReply };
  }

  var writeTail = Promise.resolve(), saveTimer, pendingSave, pendingVersion;
  // This tool only reads the answer. It has its own explicit save action.
  var selfCheck = window.createTutorCheck && window.createTutorCheck({
    english: english, state: state, api: api, checks: CHECKS, chat: chat,
    review: review, selectedExcerpt: selectedExcerpt, askInput: askInput, math: setSafeMath,
    canAsk: function () { return !state.locked && !state.asking && state.asked < ASK_LIMIT; }
  });
  function writeDraft(action, payload) {
    var path = '/api/attempts/' + state.attempt.id + '/' + action;
    var request = Promise.all([writeTail, state.seenWrite]).then(function () { return api(path, payload); });
    // Tutor can take several seconds. Keep saving edits made while waiting.
    if (action !== 'ask') writeTail = request.catch(function () {});
    return request;
  }

  function parseBlocks(blocks) {
    // 契约：API 给对象。历史草稿可能仍是 JSON 字符串，这里兼容，不把正文清空。
    if (typeof blocks === 'string') {
      try { blocks = JSON.parse(blocks); } catch (e) { return null; }
    }
    if (!blocks || typeof blocks !== 'object' || !Array.isArray(blocks.blocks)) return null;
    return blocks;
  }

  function deserialize(blocks) {
    editor.innerHTML = '';
    blocks = parseBlocks(blocks);
    if (!blocks) return;
    blocks.blocks.forEach(function (b) {
      if (b.t === 'math') {
        editor.appendChild(b.tex !== undefined ? fxNode(b.tex, true) : fxNode(null, true, b.src));
        return;
      }
      var p = document.createElement('div');
      (b.kids || []).forEach(function (k) {
        if (k.t === 'math') {
          p.appendChild(k.tex !== undefined ? fxNode(k.tex, false) : fxNode(null, false, k.src));
        } else {
          p.appendChild(document.createTextNode(k.s || ''));
        }
      });
      editor.appendChild(p);
    });
  }

  /* ---------------- 公式浮层 ---------------- */
  function openFx(node) {
    if (!state.attempt || state.locked || state.submitting) return;
    state.editing = node || null;
    var tex = node && node.dataset.tex !== undefined ? node.dataset.tex : '';
    if (mf) { mf.value = tex; }
    var r = toolbar.getBoundingClientRect();
    pop.hidden = false;
    var left = Math.min(r.left + 12, window.innerWidth - 470);
    pop.style.left = Math.max(12, left) + 'px';
    pop.style.top = (r.bottom + 8) + 'px';
    setTimeout(function () { if (mf) { try { mf.focus(); } catch (e) {} } }, 30);
  }
  function closeFx() {
    pop.hidden = true;
    state.editing = null;
    disarmScript();
  }

  function armScript(kind) {
    pendingScript = kind;
    var btns = pop.querySelectorAll('button[data-script]');
    for (var i = 0; i < btns.length; i++) {
      btns[i].classList.toggle('on', btns[i].dataset.script === kind);
    }
  }

  function disarmScript() {
    pendingScript = null;
    var btns = pop.querySelectorAll('button[data-script]');
    for (var i = 0; i < btns.length; i++) btns[i].classList.remove('on');
  }

  function insertNodeAtCaret(node) {
    var sel = window.getSelection();
    if (sel && sel.rangeCount) {
      var range = sel.getRangeAt(0);
      if (editor.contains(range.commonAncestorContainer)) {
        range.deleteContents();
        range.insertNode(node);
        range.setStartAfter(node);
        range.collapse(true);
        sel.removeAllRanges();
        sel.addRange(range);
        return;
      }
    }
    editor.appendChild(node);
    var r2 = document.createRange();
    r2.selectNodeContents(editor);
    r2.collapse(false);
    if (sel) { sel.removeAllRanges(); sel.addRange(r2); }
  }

  function commitFx() {
    var tex = (mf && mf.value ? mf.value : '').trim();
    if (!tex) { closeFx(); return; }
    if (state.editing) {
      state.editing.dataset.tex = tex;
      delete state.editing.dataset.src;
      state.editing.innerHTML = katexHtml(tex, false);
    } else {
      insertNodeAtCaret(fxNode(tex, false));
    }
    closeFx();
    markDirty();
    editor.focus();
  }

  /* ---------------- 锚点 ---------------- */
  function rawValue(val) {
    if (val && typeof val === 'object' && val.invalid) return String(val.raw == null ? '' : val.raw);
    return val;
  }

  function displayNumber(v) {
    if (typeof v === 'number' && isFinite(v)) {
      // 输入框只显示 4 位小数；原值放在 data-exact，提交/保存仍用精确值。
      return String(Number(v.toFixed(4)));
    }
    return v;
  }

  function mkInput(val) {
    var i = document.createElement('input');
    i.type = 'text';
    // 分数、根式和负号都需要完整键盘，不用纯数字键盘。
    i.inputMode = 'text';
    i.autocomplete = 'off';
    var rv = rawValue(val);
    if (typeof val === 'number' && isFinite(val)) {
      i.dataset.exact = String(val);
      i.value = displayNumber(val);
    } else {
      i.value = (rv === undefined || rv === null) ? '' : rv;
    }
    return i;
  }

  // If a displayed list is wider than the statement, reflow only independent formulas.
  // Never alter editor nodes, draft TeX or a single matrix.
  function fitStatement() {
    var area = root.querySelector('.wk-statement');
    if (!area || !window.katex) return;
    var wide = false;
    area.querySelectorAll('.katex-display').forEach(function (box) {
      box.removeAttribute('tabindex');
      box.removeAttribute('title');
      var src = box.querySelector('annotation[encoding="application/x-tex"]');
      if (!src || box.scrollWidth <= box.clientWidth + 1) return;
      var parts = src.textContent.split(/,\s*\\q?quad\b\s*/);
      if (parts.length > 1 && parts.every(function (s) { return s.trim(); })) {
        var host = document.createElement('span');
        try {
          window.katex.render('\\begin{gathered}' + parts.join(',\\\\') + '\\end{gathered}', host,
            { displayMode:true, throwOnError:true, trust:false });
          var stacked = host.firstElementChild;
          if (stacked) {
            box.replaceWith(stacked);
            box = stacked;
          }
        } catch (_) { /* Retain the original typesetting and scroll it horizontally. */ }
      }
      if (box.scrollWidth > box.clientWidth + 1) {
        wide = true;
        box.tabIndex = 0;
        box.title = english ? 'Scroll sideways to see the full formula' : '横向滚动查看完整公式';
      }
    });
    var note = area.querySelector('.formula-note');
    if (note) note.hidden = !wide;
  }
  window.addEventListener('load', fitStatement);
  window.addEventListener('resize', fitStatement);

  function componentLabel(spec, i) {
    var name = spec.labels && spec.labels[i];
    if (WORK_LANG === 'en' && name) {
      if (name === '原维数') return 'Original dimension';
      if (name === '新维数') return 'New dimension';
    }
    return name || '';
  }

  // Names follow the current row order when a student inserts or removes a vector.
  function nameInputs(box, spec) {
    var fields = box.querySelectorAll('input, textarea');
    var base = spec.label || spec.key;
    fields.forEach(function (field, i) {
      var part = '';
      if (spec.type === 'matrix' || spec.type === 'vectors') {
        var width = spec.type === 'matrix' ? (spec.cols || 2) : spec.dim;
        var row = Math.floor(i / width) + 1;
        var col = i % width + 1;
        if (!english) {
          part = spec.type === 'matrix' ? '第' + row + '行第' + col + '列' : '向量' + row + '，分量' + col;
        } else {
          part = (spec.type === 'matrix' ? 'row ' + row + ', column ' : 'vector ' + row + ', component ') + col;
        }
      } else if (fields.length > 1) {
        part = componentLabel(spec, i) || (!english ? '分量' : 'component ') + (i + 1);
      }
      field.setAttribute('aria-label', part ? base + ' · ' + part : base);
    });
  }

  function renderAnchors(values) {
    values = values || {};
    anchorList.innerHTML = '';
    SPEC.forEach(function (spec) {
      var box = document.createElement('div');
      box.className = 'anchor';
      box.dataset.key = spec.key;

      var lab = document.createElement('div');
      lab.className = 'anchor-label';
      var hint = spec.hint || '';
      if (spec.type === 'vectors') {
        hint = hint.replace(/one basis vector per column/ig, 'one basis vector per row')
          .replace(/每列一个基向量/g, '每行一个基向量');
      }
      lab.innerHTML = '<span>' + escHtml(spec.label) + '</span><em>' + escHtml(hint) + '</em>';
      box.appendChild(lab);

      var v = values[spec.key];
      if (spec.type === 'text') {
        var ta = document.createElement('textarea');
        ta.value = rawValue(v) || '';
        ta.maxLength = spec.maxlen || 400;
        box.appendChild(ta);
      } else if (spec.type === 'number') {
        box.appendChild(mkInput(v));
      } else if (spec.type === 'numbers' || spec.type === 'ints') {
        var row = document.createElement('div');
        row.className = 'fieldrow';
        for (var i = 0; i < spec.count; i++) {
          var wrap = document.createElement('span');
          wrap.textContent = componentLabel(spec, i) ? componentLabel(spec, i) + ' = ' : '';
          wrap.style.fontSize = '13px';
          row.appendChild(wrap);
          row.appendChild(mkInput(v && v[i]));
        }
        box.appendChild(row);
      } else if (spec.type === 'vector') {
        var r = document.createElement('div');
        r.className = 'vrow';
        for (var j = 0; j < spec.dim; j++) r.appendChild(mkInput(v && v[j]));
        box.appendChild(r);
      } else if (spec.type === 'matrix') {
        var g = document.createElement('div');
        g.className = 'mgrid';
        g.style.gridTemplateColumns = 'repeat(' + spec.cols + ',minmax(0,1fr))';
        for (var rr = 0; rr < spec.rows; rr++) {
          for (var cc = 0; cc < spec.cols; cc++) {
            g.appendChild(mkInput(v && v[rr] ? v[rr][cc] : ''));
          }
        }
        box.appendChild(g);
      } else if (spec.type === 'vectors') {
        var list = document.createElement('div');
        list.className = 'vlist';
        box.appendChild(list);
        var addBtn = document.createElement('button');
        addBtn.className = 'linkbtn';
        addBtn.textContent = '＋ 再加一个向量';
        var n0 = v && v.length ? v.length : spec.min;
        function addRow(val) {
          var row = document.createElement('div');
          row.className = 'vrow';
          var idx = document.createElement('span');
          idx.className = 'idx';
          idx.textContent = 'v' + (list.children.length + 1);
          row.appendChild(idx);
          for (var k = 0; k < spec.dim; k++) row.appendChild(mkInput(val && val[k]));
          var del = document.createElement('button');
          del.className = 'linkbtn';
          del.textContent = '删除';
          del.onclick = function () {
            var next = row.nextElementSibling || row.previousElementSibling;
            row.remove();
            refreshRows();
            (next ? next.querySelector('input') : addBtn).focus();
            markDirty();
          };
          row.appendChild(del);
          list.appendChild(row);
        }
        function refreshRows() {
          list.querySelectorAll('.vrow').forEach(function (el, i) {
            el.querySelector('.idx').textContent = 'v' + (i + 1);
            el.querySelector('button').setAttribute('aria-label',
              (!english ? '删除向量 ' : 'Delete vector ') + (i + 1));
          });
          addBtn.disabled = list.children.length >= (spec.max || 4);
          nameInputs(list, spec);
        }
        for (var m = 0; m < Math.max(n0, 1); m++) addRow(v && v[m]);
        refreshRows();
        addBtn.onclick = function () {
          if (list.children.length >= (spec.max || 4)) return;
          addRow(null);
          refreshRows();
          list.lastElementChild.querySelector('input').focus();
          markDirty();
        };
        box.appendChild(addBtn);
      }
      if (spec.type !== 'vectors') nameInputs(box, spec);
      anchorList.appendChild(box);
    });
  }

  function numOf(s) {
    s = (s || '').toString().trim();
    if (!s) return null;
    if (!window.MathNumber) return null;
    var r = window.MathNumber.parse(s);
    return r.ok ? r.value : null;
  }

  /* 数值输入：保留原文；格式错误时标红并在字段区显示短提示。
     返回数字表示可用，返回 {invalid:true, raw:...} 表示不能提交。 */
  function fieldErrorBox(el) {
    var host = el.closest('.anchor') || el.closest('.check-field');
    if (!host) return null;
    var tip = host.querySelector('.field-error');
    if (!tip) {
      tip = document.createElement('span');
      tip.className = 'field-error';
      host.appendChild(tip);
    }
    return tip;
  }

  function clearNumericError(el) {
    if (!el || !el.classList) return;
    el.classList.remove('num-invalid');
    el.removeAttribute('title');
    var host = el.closest('.anchor') || el.closest('.check-field');
    if (!host) return;
    if (!host.querySelector('.num-invalid')) {
      var tip = host.querySelector('.field-error');
      if (tip) { tip.textContent = ''; tip.hidden = true; }
    }
  }

  function showNumericError(el, msg) {
    el.classList.add('num-invalid');
    el.setAttribute('title', msg);
    var tip = fieldErrorBox(el);
    if (tip) { tip.textContent = msg; tip.hidden = false; }
  }

  function numericValue(el) {
    var raw = (el && el.value ? el.value : '').toString().trim();
    if (!raw) { clearNumericError(el); return null; }
    if (el && el.dataset && el.dataset.exact !== undefined) {
      var exact = Number(el.dataset.exact);
      if (isFinite(exact)) { clearNumericError(el); return exact; }
    }
    var api = window.MathNumber;
    var r = api ? api.parse(raw) : { ok: false, error: '数值解析器未加载' };
    if (!r.ok) {
      showNumericError(el, r.error || '数值格式无效');
      return { invalid: true, raw: raw };
    }
    clearNumericError(el);
    return r.value;
  }

  function firstInvalidNumeric(hosts) {
    var list = hosts && hosts.length ? hosts : [anchorList, checkList];
    for (var i = 0; i < list.length; i++) {
      if (list[i]) {
        var el = list[i].querySelector('.num-invalid');
        if (el) return el;
      }
    }
    return null;
  }

  function numericInputsOK(hosts) {
    var el = firstInvalidNumeric(hosts);
    if (!el) return true;
    setState('数值格式有误：请按标红提示修改后再继续');
    el.focus();
    return false;
  }

  [anchorList, checkList].forEach(function (host) {
    if (!host) return;
    host.addEventListener('input', function (ev) {
      if (ev.target && ev.target.tagName === 'INPUT') {
        // 用户改过就以输入框里的文本为准；没改则仍用 data-exact 的精确值。
        delete ev.target.dataset.exact;
        clearNumericError(ev.target);
      }
    });
  });

  function collectAnchors() {
    var out = {};
    SPEC.forEach(function (spec) {
      var box = anchorList.querySelector('[data-key="' + spec.key + '"]');
      if (!box) return;
      if (spec.type === 'text') {
        out[spec.key] = (box.querySelector('textarea').value || '').trim();
      } else if (spec.type === 'number') {
        out[spec.key] = numericValue(box.querySelector('input'));
      } else if (spec.type === 'numbers' || spec.type === 'ints' || spec.type === 'vector') {
        out[spec.key] = Array.prototype.map.call(box.querySelectorAll('input'), numericValue);
      } else if (spec.type === 'matrix') {
        var vals = Array.prototype.map.call(box.querySelectorAll('input'), numericValue);
        var rows = [];
        for (var r = 0; r < spec.rows; r++) rows.push(vals.slice(r * spec.cols, (r + 1) * spec.cols));
        out[spec.key] = rows;
      } else if (spec.type === 'vectors') {
        out[spec.key] = Array.prototype.map.call(box.querySelectorAll('.vrow'), function (row) {
          return Array.prototype.map.call(row.querySelectorAll('input'), numericValue);
        });
      }
    });
    return out;
  }

  /* ---------------- 三步校验 ---------------- */
  function checkField(inp) {
    var box = document.createElement('div');
    box.className = 'check-field';
    box.dataset.key = inp.key;
    box.dataset.type = inp.type || 'number';
    var lab = document.createElement('span');
    lab.className = 'ck-label';
    lab.textContent = inp.label || inp.key;
    box.appendChild(lab);
    if (inp.type === 'vector') {
      var r = document.createElement('div');
      r.className = 'vrow';
      for (var i = 0; i < (inp.dim || 3); i++) r.appendChild(mkInput(''));
      box.appendChild(r);
    } else if (inp.type === 'matrix') {
      var g = document.createElement('div');
      g.className = 'mgrid';
      g.style.gridTemplateColumns = 'repeat(' + (inp.cols || 2) + ',minmax(0,1fr))';
      for (var rr = 0; rr < (inp.rows || 2); rr++) {
        for (var cc = 0; cc < (inp.cols || 2); cc++) g.appendChild(mkInput(''));
      }
      box.appendChild(g);
    } else if (inp.type === 'text') {
      var ta = document.createElement('textarea');
      ta.maxLength = inp.maxlen || 200;
      box.appendChild(ta);
    } else if (inp.type === 'numbers' || inp.type === 'ints') {
      var n = inp.count || 2;
      var crow = document.createElement('span');
      crow.className = 'ckrow';
      for (var k = 0; k < n; k++) {
        if (inp.labels && inp.labels[k]) {
          var lb = document.createElement('em');
          lb.textContent = componentLabel(inp, k);
          crow.appendChild(lb);
        }
        crow.appendChild(mkInput(''));
      }
      box.appendChild(crow);
    } else {
      box.appendChild(mkInput(''));
    }
    nameInputs(box, inp);
    return box;
  }

  function collectCheck(box, conf) {
    var out = {};
    (conf.inputs || []).forEach(function (inp) {
      var f = box.querySelector('.check-field[data-key="' + inp.key + '"]');
      if (!f) return;
      if (inp.type === 'text') {
        out[inp.key] = (f.querySelector('textarea').value || '').trim();
      } else if (inp.type === 'matrix') {
        var vals = Array.prototype.map.call(f.querySelectorAll('input'), numericValue);
        var rows = [];
        for (var r = 0; r < (inp.rows || 2); r++) rows.push(vals.slice(r * (inp.cols || 2), (r + 1) * (inp.cols || 2)));
        out[inp.key] = rows;
      } else if (inp.type === 'vector' || inp.type === 'numbers' || inp.type === 'ints') {
        out[inp.key] = Array.prototype.map.call(f.querySelectorAll('input'), numericValue);
      } else {
        out[inp.key] = numericValue(f.querySelector('input'));
      }
    });
    return out;
  }

  function markRun(box, result, runs) {
    var st = box.querySelector('.check-state');
    box.dataset.ran = '1';
    var ok = result.ok;
    var cls = ok === true ? 'ok' : (ok === false ? 'bad' : 'ask');
    var ic = ok === true ? '✓' : (ok === false ? '✗' : '?');
    st.className = 'check-state ' + cls;
    setSafeMath(st, ic + ' ' + (result.detail || '') + (runs ? '（已试 ' + runs + ' 次）' : ''));
    if (ok !== null && ok !== undefined) box.classList.add('checked');
  }

  function runCheck(conf, box) {
    if (!state.attempt) { setState('还没开始作答，刷新页面重试'); return; }
    if (state.locked) return;
    // Parse this check's inputs and the current anchors before deciding; errors in
    // other, unused check cards must not block this run.
    var anchors = collectAnchors();
    var inputs = collectCheck(box, conf);
    if (!numericInputsOK([anchorList, box])) return;
    if (state.dirty) save('auto');
    var btn = box.querySelector('.check-row button');
    btn.disabled = true;
    api('/api/attempts/' + state.attempt.id + '/check/' + conf.id,
        { inputs: inputs, anchors: anchors })
      .then(function (res) {
        btn.disabled = state.locked;
        if (!res.ok) {
          var st = box.querySelector('.check-state');
          st.className = 'check-state bad';
          st.textContent = res.error || '校验失败';
          return;
        }
        markRun(box, res.result, res.runs);
        if (selfCheck) selfCheck.register(conf.id, res.run_id, res.result);
      })
      .catch(function () {
        btn.disabled = state.locked;
        var st2 = box.querySelector('.check-state');
        st2.className = 'check-state bad';
        st2.textContent = '网络错误，再点一次';
      });
  }

  function renderChecks(summary) {
    if (!checkBox || !checkList) return;
    if (!CHECKS.length) { checkBox.hidden = true; return; }
    checkBox.hidden = false;
    checkList.innerHTML = '';
    CHECKS.forEach(function (conf) {
      var box = document.createElement('div');
      box.className = 'check';
      box.dataset.cid = conf.id;
      var head = document.createElement('div');
      head.className = 'check-head';
      var kindText = ({
        substitute: "代入验证", cross_path: "两条路对照", property: "性质核对",
        precondition: "前提检查", counterexample: "反例"
      })[conf.kind] || "";
      head.innerHTML = '<b>' + escHtml(conf.title || conf.id) + '</b>' +
        (kindText ? '<span class="ck-kind">' + kindText + '</span>' : '');
      box.appendChild(head);
      if (conf.prompt) {
        var p = document.createElement('p');
        p.className = 'check-prompt';
        setSafeMath(p, conf.prompt);
        box.appendChild(p);
      }
      (conf.inputs || []).forEach(function (inp) { box.appendChild(checkField(inp)); });
      var row = document.createElement('div');
      row.className = 'check-row';
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = '验证';
      var st = document.createElement('span');
      st.className = 'check-state';
      row.appendChild(btn);
      row.appendChild(st);
      box.appendChild(row);
      btn.onclick = function () { runCheck(conf, box); };
      checkList.appendChild(box);
      var s = summary && summary[conf.id];
      if (s) markRun(box, { ok: s.ok, detail: s.detail }, s.n);
    });
  }

  /* ---------------- 保存 / 提交 ---------------- */
  function markDirty() {
    if (!state.attempt || state.locked || state.submitting) return;
    if (!document.getElementById('confirmBar').hidden) cancelSubmit();
    clearTimeout(saveTimer);
    saveTimer = setTimeout(function () { if (state.dirty) save('auto'); }, 1100);
    state.dirty = true;
    state.editVersion++;
    setState('未保存');
    if (references) references.refresh();
  }

  function save(kind) {
    if (!state.attempt || state.locked || state.submitting || !state.dirty) return Promise.resolve();
    clearTimeout(saveTimer);
    if (pendingSave && pendingVersion === state.editVersion) return pendingSave;
    pendingVersion = state.editVersion;
    setState('保存中…');
    var version = state.editVersion;
    pendingSave = writeDraft('save', Object.assign(draftPayload(), { kind: kind || 'auto' })).then(function (res) {
      if (version !== state.editVersion || state.submitting) return;
      if (!res.ok) throw new Error('save');
      state.dirty = false;
      var t = new Date();
      var hh = ('0' + t.getHours()).slice(-2), mm = ('0' + t.getMinutes()).slice(-2);
      setState('已保存 ' + hh + ':' + mm, 'saved');
    }).catch(function () {
      if (version === state.editVersion && !state.submitting) {
        setState(english ? 'Save failed. Keep this tab open and retry.' : '保存失败，请保留页面并重试', 'bad');
      }
    }).finally(function () { if (version === pendingVersion) pendingSave = null; });
    return pendingSave;
  }

  function renderVerdict(res) {
    var html = '<h3>' + (state.locked ? (english ? 'Answer submitted' : '已提交作答') :
      (english ? 'Submitted. You can revise and resubmit.' : '已提交，可修改后再次提交')) + '</h3>';
    if (res.missing && res.missing.length) {
      html += '<p style="font-size:13px;color:var(--warn);margin:0 0 10px">缺项：' +
        escHtml(res.missing.join('、')) + '</p>';
    }
    if (res.checks_total && res.checks_ran < res.checks_total) {
      html += '<p style="font-size:13px;color:var(--warn);margin:0 0 10px">' +
        '验证只跑了 ' + res.checks_ran + '/' + res.checks_total + ' 条，没跑的那几条记 0 分。</p>';
    }
    var items = res.verdict || {};
    var keys = Object.keys(items);
    if (keys.length) {
      html += '<ul class="verdict">';
      keys.forEach(function (k) {
        var it = items[k];
        var cls = it.ok === true ? 'ok' : (it.ok === false ? 'bad' : 'ask');
        var ic = it.ok === true ? '✓' : (it.ok === false ? '✗' : '?');
        var lab = '';
        SPEC.forEach(function (s) { if (s.key === k) lab = s.label; });
        html += '<li><span class="ic ' + cls + '">' + ic + '</span><span><b>' + escHtml(lab || k) +
          '</b>：' + escHtml(it.display_detail || it.detail || '') + '</span></li>';
      });
      html += '</ul>';
    }
    html += '<div class="sol"><h4>标准解答</h4>' +
      '<p class="sol-scroll-hint">' + (english ? 'Scroll sideways to see long equations.' : '公式较长时，可在公式区域左右滑动查看完整内容。') + '</p>' +
      (res.solution_html || '') + '</div>';
    resultBox.innerHTML = html;
    window.showAssignmentProgress(resultBox, res.progress);
    resultBox.hidden = false;
    renderMathIn(resultBox);     // 标准解答里的 LaTeX 要排版
  }

  function submit() {
    if (!state.attempt) { setState('还没开始作答，刷新页面重试'); return; }
    if (state.locked) { setState('本题已经提交过了'); return; }
    // Only anchors are submitted; parse them now so an invalid number cannot slip
    // through. Errors in unused check cards are irrelevant here and must not block.
    collectAnchors();
    if (!numericInputsOK([anchorList])) return;
    if (state.dirty) save('auto');
    var bar = document.getElementById('confirmBar');
    var warnings = [];
    if (!serializedText().trim()) warnings.push(english ? 'No written answer' : '正文为空');
    var incomplete = Array.from(anchorList.querySelectorAll('.anchor')).filter(function (box) {
      var spec = SPEC.find(function (item) { return item.key === box.dataset.key; });
      if (spec && spec.type === 'vectors' && box.querySelectorAll('.vrow').length < spec.min) return true;
      var fields = Array.from(box.querySelectorAll('input,textarea'));
      return !fields.length || fields.some(function (field) { return !field.value.trim(); });
    }).length;
    if (incomplete) warnings.push((english ? 'Incomplete answers: ' : '未填完整的结论数 ') + incomplete);
    var unrun = checkList.querySelectorAll('.check:not([data-ran])').length;
    if (unrun) warnings.push((english ? 'Checks not run: ' : '未运行的验证数 ') + unrun);
    if (selfCheck && selfCheck.unsaved()) warnings.push(english ?
      'Unsaved check notes will stay out of the submission' : '未保存的核对笔记不会随作业提交');
    document.getElementById('submissionSummary').textContent = warnings.join(' · ');
    bar.hidden = false;
    btnSubmit.disabled = true;
    document.getElementById('btnCancel').focus({preventScroll:true});
    bar.scrollIntoView({block:'nearest'});
    setState('请确认下面的提示');
  }

  function cancelSubmit() {
    var bar = document.getElementById('confirmBar');
    bar.hidden = true;
    btnSubmit.disabled = false;
    setState('还没提交');
  }

  function doSubmit() {
    var bar = document.getElementById('confirmBar');
    // A deliberate save must finish before the immutable submission. Scratch
    // calculations and notes the student has not chosen to save stay private.
    if (selfCheck && selfCheck.saving()) {
      root.inert = true;
      setState(english ? 'Finishing your check note…' : '正在保存核对笔记…');
      selfCheck.settle().then(function (ok) {
        root.inert = false;
        if (ok) doSubmit();
        else {
          var message = english ? 'Check note not saved. Go back to retry or confirm again to submit without it.' :
            '核对笔记保存失败。可返回重试，或再次确认，仅提交作答。';
          document.getElementById('submissionSummary').textContent = message;
          setState(message, 'bad');
        }
      });
      return;
    }
    // Collect and parse the exact payload to be sent, then check only those inputs.
    var anchors = collectAnchors();
    if (!numericInputsOK([anchorList])) {
      bar.hidden = true;
      btnSubmit.disabled = false;
      return;
    }
    bar.hidden = true;
    state.submitting = true;
    clearTimeout(saveTimer);
    root.inert = true;
    setState('提交中…');
    writeDraft('submit', Object.assign(draftPayload(), { anchors: anchors })).then(function (res) {
      if (!res.ok) {
        setState('提交失败：' + (res.error || '未知原因') + '（稿子仍在，可以重试）');
        btnSubmit.disabled = false;
        return;
      }
      state.locked = !!res.locked;
      state.dirty = false;
      if (state.locked) lock();
      else btnSubmit.disabled = false;
      renderVerdict(res);
      startFeedback(state.attempt.id);
      var t = new Date();
      var stamp = ('0' + t.getHours()).slice(-2) + ':' + ('0' + t.getMinutes()).slice(-2);
      setState('已提交 ' + stamp + (state.locked ? '' : '（测试期可以接着改，再交一次会覆盖）'), 'saved');
      const column = resultBox.closest('.wk-answer');
      if (column.scrollHeight > column.clientHeight) {
        column.scrollTop += resultBox.getBoundingClientRect().top - column.getBoundingClientRect().top
          - toolbar.offsetHeight - 8;
      } else resultBox.scrollIntoView({block:'start'});
    }).catch(function () {
      setState('提交失败：网络断了（稿子仍在，可以重试）');
      btnSubmit.disabled = false;
    }).finally(function () {
      root.inert = false;
      state.submitting = false;
      if (state.dirty) save('auto');
    });
  }

  function lock() {
    state.locked = true;
    quick.hidden = true;
    if (selfCheck) selfCheck.lock();
    editor.setAttribute('contenteditable', 'false');
    toolbar.style.display = 'none';
    const title = document.getElementById('draftTitle');
    if (title) {
      const jump = document.createElement('a');
      jump.href = '#result';
      jump.className = 'link';
      jump.textContent = english ? 'View result ↓' : '查看提交结果 ↓';
      jump.addEventListener('click', function (event) {
        event.preventDefault();
        const column = resultBox.closest('.wk-answer');
        if (column.scrollHeight > column.clientHeight) {
          column.scrollTop += resultBox.getBoundingClientRect().top - column.getBoundingClientRect().top;
        } else resultBox.scrollIntoView({block:'start'});
      });
      title.replaceChildren(english ? 'Submitted answer · ' : '已提交作答 · ', jump);
    }
    root.classList.add('is-submitted');
    root.querySelectorAll('#anchorList input, #anchorList textarea, #checkList input, #checkList textarea')
      .forEach(function (el) { el.readOnly = true; });
    root.querySelectorAll('#anchorList button, #checkList button').forEach(function (el) { el.disabled = true; });
    btnSubmit.hidden = true;
    btnSubmit.disabled = true;
    btnAsk.disabled = true;
    if (askInput) askInput.disabled = true;
    setState('已提交');
  }

  /* ---------------- 助教 ---------------- */
  function dispRow(mid) {
    var row = document.createElement('div');
    row.className = 'disp';
    row.dataset.mid = mid;
    row.innerHTML =
      '<button data-act="helpful">有帮助</button>' +
      '<button data-act="not_helpful">没帮助</button>';
    row.addEventListener('click', function (e) {
      var b = e.target.closest('button[data-act]');
      if (!b) return;
      setDisp(mid, b.dataset.act, row);
    });
    return row;
  }

  function setDisp(mid, action, row) {
    api('/api/attempts/' + state.attempt.id + '/dispositions',
        { message_id: mid, action: action }).then(function (res) {
      if (!res.ok) return;
      state.dispositions[mid] = action;
      var btns = row.querySelectorAll('button[data-act]');
      for (var i = 0; i < btns.length; i++) btns[i].classList.toggle('on', btns[i].dataset.act === action);
      row.classList.add('done');
    });
  }

  function renderMathIn(el) {
    if (!window.renderMathInElement) return;
    try {
      renderMathInElement(el, {
        delimiters: [
          { left: '$$', right: '$$', display: true },
          { left: '$', right: '$', display: false },
          { left: '\\(', right: '\\)', display: false },
          { left: '\\[', right: '\\]', display: true }
        ],
        throwOnError: false,
        ignoredTags: ['script', 'noscript', 'style', 'textarea', 'pre', 'code']
      });
    } catch (e) {}
  }

  // 先把不可信内容放进 textContent，再让 KaTeX 只处理文本里的 $...$；
  // 这样既渲染数学，也不会把用户/模型内容当 HTML 执行。
  function setSafeMath(el, text) {
    if (!el) return;
    el.textContent = String(text == null ? '' : text);
    renderMathIn(el);
  }

  function isErrText(t) {
    return String(t || '').indexOf('这次没连上模型') === 0;
  }

  // 助教回复里会有 **粗体** 和 `代码`，但数学片段不能动：先按数学切开，只对普通文字做行内格式
  var MATH_SPLIT = /(\$\$[\s\S]+?\$\$|\$[^$\n]+?\$|\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\])/g;

  function escHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>]/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c];
    });
  }

  function fmtMsg(t) {
    return String(t || "").split(MATH_SPLIT).map(function (part) {
      if (!part) return "";
      if (/^(\$\$|\$|\\\(|\\\[)/.test(part)) return escHtml(part);
      return escHtml(part)
        .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
        .replace(/`([^`\n]+)`/g, "<code>$1</code>");
    }).join("");
  }

  function bubble(role, text, mid, isErr, reference) {
    var wrap = document.createElement('div');
    wrap.className = 'msg-wrap ' + role;
    if (isErr) wrap.classList.add('is-error');
    var d = document.createElement('div');
    d.className = 'msg ' + role;
    d.innerHTML = fmtMsg(text);
    renderMathIn(d);
    wrap.appendChild(d);
    if (role === 'ai' && mid && !isErr) wrap.appendChild(dispRow(mid));
    chat.appendChild(wrap);
    if (references && reference) references.attach(wrap, reference);
    if (selfCheck && role === 'ai' && mid && !isErr) selfCheck.attach(wrap, mid, text, reference);
    chat.scrollTop = chat.scrollHeight;
    return wrap;
  }

  function renderAskState() {
    refreshSelection();
    if (askCount) {
      askCount.textContent = '已问 ' + state.asked + ' / ' + ASK_LIMIT + ' 轮';
    }
    var left = Math.max(0, ASK_LIMIT - state.asked);
    if (askWarning) {
      if (state.asked >= ASK_LIMIT) {
        askWarning.textContent = '本题问答已达上限（' + ASK_LIMIT +
          ' 轮），不能再问了。请基于已有提示完成作答。';
        askWarning.className = 'wk-ask-warning limit';
        askWarning.hidden = false;
      } else if (state.asked >= ASK_WARN_AT) {
        askWarning.textContent = '本题问答上限 ' + ASK_LIMIT + ' 轮，这是第 ' +
          state.asked + ' 轮，还剩 ' + left + ' 轮。请把问题集中在当前题目上。';
        askWarning.className = 'wk-ask-warning';
        askWarning.hidden = false;
      } else {
        askWarning.hidden = true;
      }
    }
    if (state.asked >= ASK_LIMIT) {
      if (askInput) askInput.disabled = true;
      btnAsk.disabled = true;
    } else if (!state.locked) {
      if (askInput) askInput.disabled = false;
      btnAsk.disabled = state.asking;
    }
  }

  function renderChat(msgs, disps, tracked) {
    chat.innerHTML = '';
    state.dispositions = disps || {};
    state.asked = 0;
    var byReply = new Map((tracked || []).map(function (item) { return [item.message_id, item]; }));
    (msgs || []).forEach(function (m) {
      var role = m.role === 'user' ? 'user' : 'ai';
      var wrap = bubble(role, m.content, role === 'ai' ? m.id : null,
                        isErrText(m.content) || m.model === 'stub' || String(m.model || '').indexOf('(error)') >= 0,
                        byReply.get(m.id));
      if (m.role === 'user') state.asked++;
      if (role === 'ai' && m.id && state.dispositions[m.id]) {
        var row = wrap.querySelector('.disp');
        if (row) {
          var btns = row.querySelectorAll('button[data-act]');
          for (var i = 0; i < btns.length; i++) {
            btns[i].classList.toggle('on', btns[i].dataset.act === state.dispositions[m.id]);
          }
          row.classList.add('done');
        }
      }
    });
    renderAskState();
  }

  function selectionInEditor() {
    var sel = window.getSelection();
    if (!sel || !sel.rangeCount || sel.isCollapsed) return null;
    var range = sel.getRangeAt(0).cloneRange();
    if (!editor.contains(range.commonAncestorContainer)) return null;
    function formula(node) {
      var el = node.nodeType === 1 ? node : node.parentElement;
      return el && el.closest('.fx, .fx-block');
    }
    var first = formula(range.startContainer), last = formula(range.endContainer);
    if (first) range.setStartBefore(first);
    if (last) range.setEndAfter(last);
    return range;
  }

  function selectedExcerpt() {
    var range = selectionInEditor();
    if (!range) return null;
    var prefix = range.cloneRange();
    prefix.setStart(editor, 0);
    prefix.setEnd(range.startContainer, range.startOffset);
    var quote = serializedText(range.cloneContents()).trim();
    if (!quote || Array.from(quote).length > 1000) return null;
    var text = plainText();
    var start = serializedText(prefix.cloneContents()).length;
    // A selection at a paragraph boundary can start after a serialized newline.
    while (/\s/u.test(text.charAt(start))) start++;
    if (text.slice(start, start + quote.length) !== quote) return null;
    return { quote: quote, offset: start };
  }

  var quick = document.getElementById('quickAsk'), picked = null;
  var reviewQuote = document.getElementById('reviewQuote');
  var intro = document.getElementById('tutorIntro');
  function firstVisit() {
    try {
      intro.hidden = !!state.asked || !!localStorage.getItem('tutor:intro:v12');
      if (!state.locked) localStorage.setItem('tutor:intro:v12', '1');
    } catch (_) { intro.hidden = !!state.asked; }
  }

  function review(mid, number, message) {
    if (mid && (state.excerpt || askInput.value || state.reviewId)) return false;
    state.reviewId = mid;
    if (!mid && askInput.value === state.reviewText) askInput.value = '';
    state.reviewText = message;
    reviewQuote.hidden = !mid;
    if (mid) {
      reviewQuote.querySelector('span').textContent = (english ? 'About reply ' : '针对回复 ') + number;
      askInput.value = message;
    }
    askInput.focus();
    return true;
  }

  function refreshSelection() {
    if (quick.contains(document.activeElement) && !state.asking && !state.locked) return;
    const range = selectionInEditor();
    picked = range && !state.reviewId && state.attempt && !state.locked && !state.asking &&
      state.asked < ASK_LIMIT && selectedExcerpt();
    btnAskSelection.disabled = !picked;
    quick.hidden = !picked;
    if (!picked) return;
    const rects = range.getClientRects();
    const box = rects[rects.length - 1] || range.getBoundingClientRect();
    const bounds = editor.getBoundingClientRect();
    const top = Math.max(bounds.top, toolbar.getBoundingClientRect().bottom);
    if (box.bottom < top || box.top > Math.min(bounds.bottom, innerHeight)) {
      quick.hidden = true;
      return;
    }
    const left = box.right + 10;
    const side = left + quick.offsetWidth < bounds.right;
    quick.style.left = Math.max(6, Math.min(innerWidth - quick.offsetWidth - 8,
      side ? left : Math.min(box.left, bounds.right - quick.offsetWidth - 6))) + 'px';
    const below = box.bottom + 7;
    quick.style.top = Math.max(4, side ? box.top - 3 : below + quick.offsetHeight < innerHeight ?
      below : box.top - quick.offsetHeight - 7) + 'px';
  }

  function quickQuestion(hint) {
    if (!picked || state.asking || state.locked || state.asked >= ASK_LIMIT) return;
    const selection = picked;
    quick.hidden = true;
    window.getSelection().removeAllRanges();
    if (selfCheck) selfCheck.back();
    const action = hint ? (english ? 'Give a hint' : '给个提示') : (english ? 'Check this step' : '核对这步');
    ask({message: action, excerpt: selection});
    editor.focus({preventScroll:true});
  }

  function bindQuick() {
    quick.addEventListener('mousedown', ev => ev.preventDefault());
    document.getElementById('quickCheck').onclick = () => quickQuestion(false);
    document.getElementById('quickHint').onclick = () => quickQuestion(true);
    document.getElementById('clearReview').onclick = () => review(null);
    document.addEventListener('keydown', ev => {
      if (ev.key === 'Escape' && !quick.hidden) {
        quick.hidden = true;
        window.getSelection().removeAllRanges();
        editor.focus({preventScroll:true});
      } else if (ev.altKey && ev.key.toLowerCase() === 'q' && !quick.hidden) {
        ev.preventDefault();
        quick.firstElementChild.focus();
      }
    });
    quick.addEventListener('focusout', () => requestAnimationFrame(refreshSelection));
    const move = () => { if (picked) refreshSelection(); };
    window.addEventListener('resize', move);
    document.addEventListener('scroll', move, true);
  }

  function setExcerpt(excerpt) {
    state.excerpt = excerpt;
    askQuote.hidden = !excerpt;
    askQuoteText.textContent = excerpt ? excerpt.quote.replace(/⟦([^⟧]*)⟧/g, function (_, tex) {
      return '\\(' + tex + '\\)';
    }) : '';
    if (excerpt) renderMathIn(askQuoteText);
  }

  function deliverReply() {
    if (!state.pendingSeen || document.hidden) return;
    var pending = state.pendingSeen;
    state.pendingSeen = null;
    chat.scrollTop = chat.scrollHeight;
    var payload = Object.assign(draftPayload(), { message_id: pending });
    state.lastSeenReply = pending;
    var url = '/api/attempts/' + state.attempt.id + '/tutor-seen';
    state.seenWrite = api(url, payload).then(function (res) {
      if (!res.ok && res.__status >= 500) throw new Error('Could not record displayed Tutor reply');
    }).catch(function () {
      navigator.sendBeacon(window.mathUrl(url), new Blob([JSON.stringify(payload)], { type: 'application/json' }));
    });
  }

  function ask(shortcut) {
    if (!state.attempt || state.locked || state.asking) return;
    if (state.asked >= ASK_LIMIT) { renderAskState(); return; }
    var msg = shortcut ? shortcut.message : askInput.value.trim();
    if (!msg) return;
    var payload = draftPayload();
    if (state.reviewId) payload.review_reply_id = state.reviewId;
    var excerpt = shortcut ? shortcut.excerpt : state.excerpt;
    if (excerpt) {
      var start = excerpt.offset;
      if (payload.text.slice(start, start + excerpt.quote.length) !== excerpt.quote) {
        start = payload.text.indexOf(excerpt.quote);
        if (start < 0 || payload.text.indexOf(excerpt.quote, start + 1) >= 0) {
          if (!shortcut) setExcerpt(null);
          bubble('sys', english ? 'The excerpt changed. Select it again or send without an excerpt.'
                                           : '引用的原文已变动。请重新选中，或直接发送整题提问。');
          return;
        }
      }
      payload.scope = { quote: excerpt.quote, index: Array.from(payload.text.slice(0, start)).length };
    }
    state.asking = true;
    intro.hidden = true;
    reviewQuote.hidden = true;
    if (!shortcut) askInput.value = '';
    btnAsk.disabled = true;
    var userBubble = bubble('user', msg);
    var thinking = bubble('ai', '…');
    refreshSelection();
    writeDraft('ask', Object.assign(payload, { message: msg })).then(function (res) {
      state.asking = false;
      thinking.remove();
      if (!res.ok) {
        if (userBubble) userBubble.remove();
        reviewQuote.hidden = !state.reviewId;
        if (res.limit_reached) {
          state.asked = (typeof res.asked === 'number') ? res.asked : ASK_LIMIT;
        }
        renderAskState();
        bubble('sys', res.error || (!english ? '助教暂时无法回复，请重试。' : 'Tutor could not reply. Try again.'));
        if (!shortcut && !res.limit_reached && !askInput.value) askInput.value = msg;
      } else {
        state.asked = (typeof res.asked === 'number') ? res.asked : state.asked + 1;
        var failed = isErrText(res.reply) || !!res.stub;
        bubble('ai', res.reply, res.message_id, failed, res.reference);
        if (!shortcut) setExcerpt(null);
        state.reviewId = null;
        if (!failed) {
          state.pendingSeen = res.message_id;
          deliverReply();
        }
        renderAskState();
      }
      if (!state.locked && state.asked < ASK_LIMIT) btnAsk.disabled = false;
      if (document.activeElement === btnAsk && !askInput.disabled) askInput.focus({preventScroll:true});
    }).catch(function () {
      state.asking = false;
      thinking.remove();
      if (userBubble) userBubble.remove();
      renderAskState();
      reviewQuote.hidden = !state.reviewId;
      if (!shortcut && askInput && !askInput.value) askInput.value = msg;
      bubble('sys', english ? 'Could not reach Tutor. Check the connection and try again.' : '未能连接助教，请检查网络后重试。');
    });
  }

  /* ---------------- 事件 ---------------- */
  function bind() {
    bindQuick();
    document.addEventListener('selectionchange', refreshSelection);
    btnAskSelection.addEventListener('mousedown', function (event) { event.preventDefault(); });
    btnAskSelection.addEventListener('click', function () {
      var excerpt = selectedExcerpt();
      if (!excerpt) return;
      setExcerpt(excerpt);
      askInput.focus();
    });
    document.getElementById('clearAskQuote').addEventListener('click', function () { setExcerpt(null); });
    toolbar.addEventListener('click', function (e) {
      var b = e.target.closest('button');
      if (!b) return;
      if (b.dataset.act === 'fx') { openFx(null); return; }
      if (b.dataset.fx) { insertNodeAtCaret(fxNode(b.dataset.fx, false)); markDirty(); return; }
      if (b.dataset.ins) { insertText(b.dataset.ins); return; }
    });
    document.getElementById('fxok').onclick = commitFx;
    document.getElementById('fxcancel').onclick = closeFx;
    pop.addEventListener('click', function (e) {
      var b = e.target.closest('button');
      if (!b) return;
      if (b.dataset.script) {
        e.preventDefault();
        armScript(b.dataset.script);
        try { mf.focus(); } catch (err0) {}
        return;
      }
      if (!b.dataset.tex) return;
      e.preventDefault();
      disarmScript();
      if (mf && mf.insert) {
        try { mf.insert(b.dataset.tex); } catch (err) { mf.value = (mf.value || '') + b.dataset.tex; }
      }
      try { mf.focus(); } catch (err2) {}
    });
    if (mf) {
      mf.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') { e.preventDefault(); closeFx(); return; }
        if (!pendingScript) return;
        if (e.ctrlKey || e.metaKey || e.altKey) return;
        if (!e.key || e.key.length !== 1) {
          if (e.key === 'Backspace' || e.key === 'Enter') disarmScript();
          return;
        }
        e.preventDefault();
        var kind = pendingScript;
        disarmScript();
        var ch = e.key;
        if ('{}\\^_'.indexOf(ch) >= 0) ch = '\\' + ch;
        var tex = (kind === 'sub' ? '_' : '^') + '{' + ch + '}';
        try {
          mf.insert(tex);
          mf.executeCommand('moveAfterParent');
        } catch (err3) {
          mf.value = (mf.value || '') + tex;
        }
      });
    }
    editor.addEventListener('input', markDirty);
    // 锚点/校验里填了东西也要进"未保存"状态，失焦就存一次
    if (anchorList) {
      anchorList.addEventListener('input', markDirty);
      anchorList.addEventListener('focusout', function () {
        if (state.dirty && !state.locked) save('auto');
      });
    }
    editor.addEventListener('paste', function (e) {
      e.preventDefault();
      var t = (e.clipboardData || window.clipboardData).getData('text/plain');
      document.execCommand('insertText', false, t);
    });
    editor.addEventListener('copy', function (e) {
      var r = selectionInEditor();
      if (!r) return;
      var tmp = document.createElement('div');
      tmp.appendChild(r.cloneContents());
      var txt = fragText(tmp);
      if (e.clipboardData) {
        e.clipboardData.setData('text/plain', txt);
        e.preventDefault();
      }
    });
    document.getElementById('retrySave').onclick = function () { save('manual'); };
    btnSubmit.onclick = submit;
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !document.getElementById('confirmBar').hidden) {
        cancelSubmit();
        btnSubmit.focus();
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        if (state.dirty) save('manual');
      }
    });
    document.getElementById('btnConfirm').onclick = doSubmit;
    document.getElementById('btnCancel').onclick = cancelSubmit;
    btnAsk.onclick = function () { ask(); };
    editor.addEventListener('blur', function () { if (state.dirty && !state.locked) save('auto'); });
    askInput.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); ask(); }
    });
    document.addEventListener('click', function (e) {
      if (pop.hidden) return;
      if (pop.contains(e.target)) return;
      if (toolbar.contains(e.target)) return;
      if (e.target.classList && e.target.classList.contains('fx')) return;
      closeFx();
    });
    window.addEventListener('online', function () { if (state.dirty) save('auto'); });
    setInterval(function () { if (state.dirty) save('auto'); }, 90000);
    // 切到别的标签页 / 最小化时立刻存一次（比 beforeunload 可靠）
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'hidden' && state.dirty) save('auto');
      if (document.visibilityState === 'visible') deliverReply();
    });
    // 点开助教之前也存一次：保证 before_ai 快照看到的是最新稿
    askInput.addEventListener('focus', function () { if (state.dirty) save('auto'); });
    window.addEventListener('beforeunload', function (event) {
      if (state.submitting || (selfCheck && selfCheck.saving()) ||
          (state.dirty && (pendingSave || saveState.classList.contains('bad')))) {
        event.preventDefault();
        event.returnValue = true;
        return;
      }
      if (state.dirty && state.attempt && !state.submitting) {
        var payload = JSON.stringify(Object.assign(draftPayload(), { kind: 'auto' }));
        navigator.sendBeacon(window.mathUrl('/api/attempts/' + state.attempt.id + '/save'),
          new Blob([payload], { type: 'application/json' }));
      }
    });
  }

  function fragText(node) {
    var out = '';
    (function walk(n) {
      for (var i = 0; i < n.childNodes.length; i++) {
        var c = n.childNodes[i];
        if (c.nodeType === 3) { out += c.textContent; }
        else if (c.nodeType === 1) {
          if (c.classList && c.classList.contains('fx')) out += '$' + (c.dataset.tex || '') + '$';
          else if (c.classList && c.classList.contains('fx-block')) out += '\n$$' + (c.dataset.tex || '') + '$$\n';
          else if (c.tagName === 'BR') out += '\n';
          else if (c.tagName === 'DIV' || c.tagName === 'P') { walk(c); out += '\n'; }
          else { walk(c); }
        }
      }
    })(node);
    return out;
  }

  function insertText(t) {
    editor.focus();
    document.execCommand('insertText', false, t);
    markDirty();
  }

  /* ---------------- 静默与节奏 ---------------- */
  var idle = { last: Date.now(), paused: false, pausedAt: 0, edits: 0 };

  function touch() { if (!idle.paused) idle.last = Date.now(); }

  function pauseForIdle() {
    if (idle.paused || !state.attempt || state.locked) return;
    var idleSec = Math.round((Date.now() - idle.last) / 1000);
    idle.paused = true;
    idle.pausedAt = Date.now();
    save('auto').then(function () {
      api('/api/attempts/' + state.attempt.id + '/event',
          { type: 'IDLE_LOCK', payload: { idle_s: idleSec } });
    });
    var el = document.createElement('div');
    el.id = 'idle';
    el.innerHTML = '<div class="card"><h2>先歇一会儿？</h2>' +
      '<p>' + (english ? 'Resume to continue writing. Check the save status before leaving.' :
        '恢复后可以继续作答。离开前请确认草稿已保存。') + '</p>' +
      '<button id="idleResume">继续做题</button></div>';
    document.body.appendChild(el);
    document.getElementById('idleResume').onclick = resumeFromIdle;
  }

  function resumeFromIdle() {
    var el = document.getElementById('idle');
    if (el) el.remove();
    var pausedSec = Math.round((Date.now() - idle.pausedAt) / 1000);
    idle.paused = false;
    idle.last = Date.now();
    if (state.attempt) {
      api('/api/attempts/' + state.attempt.id + '/event',
          { type: 'RESUME', payload: { paused_s: pausedSec } });
    }
    try { editor.focus(); } catch (e) {}
  }

  function startRhythm() {
    ['keydown', 'mousedown', 'touchstart', 'scroll'].forEach(function (ev) {
      document.addEventListener(ev, touch, true);
    });
    document.addEventListener('input', function (ev) {
      if (!ev.target.closest || !ev.target.closest('.tc-panel')) idle.edits++;
      touch();
    }, true);
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) touch();
    });
    setInterval(function () {
      if (idle.paused || !state.attempt || state.locked || document.hidden) return;
      if (Date.now() - idle.last > 180000) pauseForIdle();
    }, 10000);
    setInterval(function () {
      if (idle.paused || !state.attempt || state.locked || idle.edits === 0) return;
      api('/api/attempts/' + state.attempt.id + '/event',
          { type: 'ACTIVITY', payload: { edits: idle.edits, chars: plainText().length } });
      idle.edits = 0;
    }, 60000);
  }

  /* ---------------- 启动 ---------------- */
  function boot() {
    api('/api/attempt', { assignment_id: ASSIGNMENT, question_id: QID }).then(function (res) {
      root.inert = false;
      if (res.need_login || res.need_student) { showGate(); return; }
      if (!res.ok) { setState('加载失败：' + (res.error || '')); return; }
      state.attempt = res.attempt;
      state.lastSeenReply = res.last_seen_reply || null;
      state.locked = !!res.attempt.locked;
      var newerDraft = res.submission && !state.locked && res.draft &&
        ['auto','manual'].includes(res.draft.kind) && res.draft.ts >= res.submission.ts;
      if (res.submission && !newerDraft) {
        deserialize(res.submission.blocks);
        renderAnchors(res.submission.anchors);
        renderVerdict({ verdict: res.submission.verdict, missing: res.submission.missing,
                        solution_html: res.solution_html || '', progress: res.progress });
        startFeedback(state.attempt.id);
      } else {
        if (res.draft) deserialize(res.draft.blocks);
        renderAnchors((res.draft && res.draft.anchors) || {});
        // 恢复后按原文重新识别无效数值：显示原来的 raw，并标红说明，绝不当成 0。
        collectAnchors();
      }
      renderChecks(res.checks || {});
      if (selfCheck) selfCheck.restore(res.tutor_notes || {}, res.checks || {});
      renderChat(res.messages || [], res.dispositions || {}, res.tutor_references);
      firstVisit();
      if (res.pending_reply) {
        state.pendingSeen = res.pending_reply;
        deliverReply();
      }
      if (res.attempt.locked) lock();
      else {
        editor.contentEditable = 'true';
        btnSubmit.disabled = false;
        setState(newerDraft ? (english ? 'New draft restored. Submit again to update.' : '已恢复新草稿，需再次提交才会更新')
          : (res.draft ? (english ? 'Draft restored' : '草稿已恢复') : '已就绪'));
      }
      root.inert = false;
    }).catch(function () {
      root.inert = false;
      setState(english ? 'Could not load. Refresh to retry.' : '读取失败，请刷新重试', 'bad');
    });
  }

  function showGate() {
    var gate = document.createElement('div');
    gate.id = 'gate';
    gate.innerHTML = '<div class="card"><h2>登录已过期</h2>' +
      '<p>请重新登录后继续；已保存的作答不会丢失。</p>' +
      '<a class="btn primary" id="gateLogin">去登录</a></div>';
    document.body.appendChild(gate);
    var link = gate.querySelector('#gateLogin');
    link.href = window.mathUrl('/login') + '?next=' + encodeURIComponent(location.pathname + location.search);
    link.focus();
  }

  root.inert = true;
  bind();
  boot();
  startRhythm();
  if (location.hash === '#fx') setTimeout(function () { openFx(null); }, 800);
  if (location.hash === '#idle') setTimeout(pauseForIdle, 1500);
  if (location.hash === '#confirm') setTimeout(submit, 1200);
})();
