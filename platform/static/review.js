/* 错题与复盘：收藏、笔记、草稿恢复、订正提交与状态轮询。
   所有状态文案来自模板 data-label，英文界面不会出现写死中文。 */
(function () {
  'use strict';
  var root = document.getElementById('reviewDetail');
  if (!root) return;
  var AID = root.dataset.aid;
  var BASE = window.mathUrl('/api/student/review/' + encodeURIComponent(AID));
  var LABELS = {
    saved: root.dataset.labelSaved,
    saving: root.dataset.labelSaving,
    failed: root.dataset.labelFailed,
    bookmarked: root.dataset.labelBookmarked,
    bookmark: root.dataset.labelBookmark,
    note_saved: root.dataset.labelNote_saved,
    note_too_long: root.dataset.labelNote_too_long,
    invalid: root.dataset.labelInvalid,
    submitting: root.dataset.labelSubmitting,
    pending: root.dataset.labelPending,
    passed: root.dataset.labelPassed,
    needs_fix: root.dataset.labelNeeds_fix,
    needs_review: root.dataset.labelNeeds_review,
    check_failed: root.dataset.labelCheck_failed,
    stale: root.dataset.labelStale,
    toomany: root.dataset.labelToomany,
    error: root.dataset.labelError
  };
  var BASE_REV = root.dataset.revision;
  var BASE_HASH = root.dataset.baseToken;

  function setText(el, text, cls) {
    if (!el) return;
    el.textContent = text || '';
    el.className = 'rv-state' + (cls ? ' ' + cls : '');
  }

  function post(url, body) {
    return fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().then(function (j) { j.__status = r.status; return j; });
    });
  }

  /* ---------------- 数值解析（复用 numparse.js） ---------------- */
  function num(raw) {
    if (raw === undefined || raw === null || String(raw).trim() === '') return { ok: false, empty: true };
    if (window.MathNumber && window.MathNumber.parse) {
      var r = window.MathNumber.parse(String(raw));
      if (r.ok) return { ok: true, value: r.value };
      return { ok: false, error: r.error || 'invalid' };
    }
    var v = Number(raw);
    return isFinite(v) ? { ok: true, value: v } : { ok: false, error: 'invalid' };
  }

  function parseOne(raw, shape) {
    if (shape === 'text') return { ok: true, value: String(raw == null ? '' : raw) };
    if (shape === 'number') return num(raw);
    // 只按逗号分隔，保留“1 / sqrt(2)”这类单格内部的空格。
    var parts = String(raw == null ? '' : raw).split(/[,，]/)
      .map(function (x) { return x.trim(); }).filter(function (x) { return x !== ''; });
    if (!parts.length) return { ok: false, empty: true };
    var vals = [];
    for (var i = 0; i < parts.length; i++) {
      var r = num(parts[i]);
      if (!r.ok) return { ok: false, error: r.error || 'invalid' };
      if (shape === 'ints' && !Number.isInteger(r.value)) return { ok: false, error: 'integer required' };
      vals.push(r.value);
    }
    return { ok: true, value: shape === 'number' ? vals[0] : vals };
  }

  function parseMany(raw, shape, dim) {
    // data-dim 来自 DOM 属性，是字符串；入口统一成非负整数，避免 '3' !== 3。
    dim = parseInt(dim, 10);
    if (!isFinite(dim) || dim <= 0) dim = 0;
    var text = String(raw == null ? '' : raw);
    var lines = text.split(/\r?\n/).map(function (x) { return x.trim(); }).filter(function (x) { return x !== ''; });
    if (!lines.length) return { ok: false, empty: true };
    var out = [];
    for (var i = 0; i < lines.length; i++) {
      var parts = lines[i].split(/[,，]/)
        .map(function (x) { return x.trim(); }).filter(function (x) { return x !== ''; });
      if (dim && parts.length !== dim) return { ok: false, error: 'dimension mismatch' };
      var row = [];
      for (var j = 0; j < parts.length; j++) {
        var r = num(parts[j]);
        if (!r.ok) return { ok: false, error: r.error || 'invalid' };
        row.push(r.value);
      }
      if (dim && row.length !== dim) return { ok: false, error: 'dimension mismatch' };
      out.push(row);
    }
    return { ok: true, value: shape === 'matrix' ? out : out };
  }

  function markInvalid(el, bad) {
    if (!el) return;
    el.classList.toggle('is-invalid', !!bad);
  }

  function collectRaw() {
    var anchors = {};
    document.querySelectorAll('[data-anchor]').forEach(function (el) {
      anchors[el.getAttribute('data-anchor')] = el.value;
    });
    var checks = {};
    document.querySelectorAll('[data-check]').forEach(function (el) {
      var cid = el.getAttribute('data-check');
      var key = el.getAttribute('data-check-key');
      if (!checks[cid]) checks[cid] = {};
      checks[cid][key] = el.value;
    });
    return { anchors: anchors, checks: checks, reason: reasonEl ? reasonEl.value : '' };
  }

  function collectParsed() {
    var raw = collectRaw();
    var anchors = {};
    var checks = {};
    var errors = [];
    document.querySelectorAll('[data-anchor]').forEach(function (el) {
      var key = el.getAttribute('data-anchor');
      var shape = el.getAttribute('data-shape') || 'text';
      var text = raw.anchors[key];
      if (shape !== 'text' && String(text == null ? '' : text).trim() === '') { markInvalid(el, false); return; }
      var r;
      if (shape === 'vectors' || shape === 'matrix') {
        r = parseMany(text, shape, el.getAttribute('data-dim'));
      } else {
        r = parseOne(text, shape);
      }
      if (!r.ok) {
        if (!r.empty) { errors.push(key); markInvalid(el, true); }
        return;
      }
      markInvalid(el, false);
      anchors[key] = r.value;
    });
    document.querySelectorAll('[data-check]').forEach(function (el) {
      var cid = el.getAttribute('data-check');
      var key = el.getAttribute('data-check-key');
      var shape = el.getAttribute('data-shape') || 'text';
      var text = raw.checks[cid] ? raw.checks[cid][key] : '';
      if (shape !== 'text' && String(text == null ? '' : text).trim() === '') { markInvalid(el, false); return; }
      var r = (shape === 'vectors' || shape === 'matrix')
        ? parseMany(text, shape, el.getAttribute('data-dim'))
        : parseOne(text, shape);
      if (!r.ok) {
        if (!r.empty) { errors.push(cid); markInvalid(el, true); }
        return;
      }
      markInvalid(el, false);
      if (!checks[cid]) checks[cid] = {};
      checks[cid][key] = r.value;
    });
    // 只保留至少有一个输入的 check，避免把空卡片当成“补做”。
    Object.keys(checks).forEach(function (cid) {
      var any = Object.keys(checks[cid]).some(function (k) {
        var v = checks[cid][k];
        return !(v === '' || v === null || v === undefined
                 || (Array.isArray(v) && !v.length));
      });
      if (!any) delete checks[cid];
    });
    return { ok: !errors.length, anchors: anchors, checks: checks, reason: raw.reason, errors: errors };
  }

  /* ---------------- 收藏 / 笔记 ---------------- */
  var btnBookmark = document.getElementById('btnBookmark');
  var bookmarkText = document.getElementById('bookmarkText');
  var isBookmarked = btnBookmark && btnBookmark.classList.contains('is-on');
  if (btnBookmark) {
    btnBookmark.addEventListener('click', function () {
      var next = !isBookmarked;
      btnBookmark.disabled = true;
      post(BASE + '/bookmark', { bookmark: next }).then(function (res) {
        if (!res.ok) throw res;
        isBookmarked = !!res.bookmark;
        btnBookmark.classList.toggle('is-on', isBookmarked);
        bookmarkText.textContent = (isBookmarked ? '★ ' : '☆ ') +
          (isBookmarked ? LABELS.bookmarked : LABELS.bookmark);
      }).catch(function () {
        setText(document.getElementById('noteState'), LABELS.failed);
      }).then(function () { btnBookmark.disabled = false; });
    });
  }

  var noteEl = document.getElementById('reviewNote');
  var btnNote = document.getElementById('btnNote');
  var noteState = document.getElementById('noteState');
  if (btnNote) {
    btnNote.addEventListener('click', function () {
      var note = noteEl ? noteEl.value : '';
      if (note.length > 1000) { setText(noteState, LABELS.note_too_long); return; }
      setText(noteState, LABELS.saving);
      post(BASE + '/note', { note: note }).then(function (res) {
        if (!res.ok) throw res;
        setText(noteState, LABELS.note_saved, 'saved');
      }).catch(function () { setText(noteState, LABELS.failed); });
    });
  }

  /* ---------------- 草稿：本地输入原样存服务端，刷新恢复 ---------------- */
  var form = document.getElementById('correctionForm');
  var reasonEl = document.getElementById('correctionReason');
  var stateEl = document.getElementById('correctionState');
  var draftState = document.getElementById('draftState');
  var viewResult = document.getElementById('btnViewResult');
  var draftTimer = null;
  var draftDirty = false;
  var draftVersion = 0;
  var draftInFlight = 0;
  var draftChain = Promise.resolve(true);

  function clearDraftTimer() {
    if (draftTimer) { clearTimeout(draftTimer); draftTimer = null; }
  }

  function saveDraft(quiet) {
    if (!form) return Promise.resolve(true);
    clearDraftTimer();              // 立即保存时取消 pending debounce，避免双发。
    var version = draftVersion;
    var raw = collectRaw();
    draftInFlight += 1;
    var job = draftChain.catch(function () { return false; }).then(function () {
      return post(BASE + '/draft', raw).then(function (res) {
        draftInFlight = Math.max(0, draftInFlight - 1);
        if (res.ok) {
          var current = version === draftVersion;
          if (current) draftDirty = false;
          if (!quiet && current) setText(draftState, LABELS.saved, 'saved');
          return true;
        }
        if (!quiet && version === draftVersion) setText(draftState, LABELS.failed);
        return false;
      }, function () {
        draftInFlight = Math.max(0, draftInFlight - 1);
        if (!quiet) setText(stateEl, LABELS.failed);
        return false;
      });
    });
    draftChain = job.then(function (v) { return v; }, function () { return false; });
    return job;
  }

  // 保存一次，若等待期间输入又变了，再保存最新一版；提交/查看结果只认最新成功。
  function saveLatest(quiet, attempt) {
    attempt = attempt || 0;
    return saveDraft(quiet).then(function (saved) {
      if (!saved) return false;
      if (!draftDirty) return true;
      if (attempt >= 2) return false;
      return saveLatest(quiet, attempt + 1);
    });
  }

  function scheduleDraft() {
    if (!form) return;
    draftVersion += 1;
    draftDirty = true;
    setText(draftState, LABELS.saving);
    clearDraftTimer();
    draftTimer = setTimeout(function () { saveDraft(false); }, 1200);
  }

  if (form) {
    form.addEventListener('input', scheduleDraft);
    form.addEventListener('change', scheduleDraft);
    window.addEventListener('pagehide', function () {
      clearDraftTimer();
      // 有旧保存还在飞时不再发 beacon：旧请求可能后落库并覆盖新稿。
      if (draftDirty && draftInFlight === 0 && navigator.sendBeacon) {
        var raw = collectRaw();
        navigator.sendBeacon(BASE + '/draft',
          new Blob([JSON.stringify(raw)], { type: 'application/json' }));
      }
    });
  }

  /* ---------------- 订正提交与单 timer 轮询 ---------------- */
  var pollTimer = null;
  var pollDelay = 2000;
  var pollCount = 0;
  var pollFinished = false;
  var pollCorrectionId = null;
  var pollGen = 0;

  function stopPoll() {
    pollFinished = true;
    pollGen += 1;
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
  }

  function startPoll(cid) {
    stopPoll();
    if (viewResult) viewResult.hidden = true;
    pollCorrectionId = cid;
    pollFinished = false;
    pollDelay = 2000;
    pollCount = 0;
    setText(stateEl, LABELS.pending);
    schedulePoll();
  }

  function schedulePoll() {
    if (pollFinished || !pollCorrectionId) return;
    if (document.hidden) return;
    if (pollTimer) clearTimeout(pollTimer);
    pollTimer = setTimeout(poll, pollDelay);
  }

  function terminal(status) {
    return status === 'passed' || status === 'needs_fix' || status === 'needs_review'
      || status === 'failed' || status === 'stale';
  }

  function poll() {
    pollTimer = null;
    if (pollFinished || !pollCorrectionId) return;
    pollCount += 1;
    if (pollCount > 60) {
      setText(stateEl, LABELS.toomany);
      stopPoll();
      return;
    }
    var gen = pollGen;
    var cid = pollCorrectionId;
    fetch(BASE + '/corrections/' + encodeURIComponent(cid))
      .then(function (r) { return r.json(); })
      .then(function (res) {
        if (gen !== pollGen) return;   // 新一轮提交后忽略旧 inflight 响应
        if (!res.ok) { setText(stateEl, LABELS.error); stopPoll(); return; }
        if (res.status === 'pending' || res.status === 'running') {
          setText(stateEl, LABELS.pending);
          pollDelay = Math.min(5000, pollDelay + 1000);
          schedulePoll();
          return;
        }
        if (terminal(res.status)) {
          stopPoll();
          var doneText = res.status === 'failed' ? LABELS.check_failed
            : (LABELS[res.status] || LABELS.needs_review);
          setText(stateEl, doneText, res.status === 'passed' ? 'saved' : '');
          // 不自动重载；学生继续编辑时不覆盖新稿。明确给出“查看结果”。
          if (viewResult) { viewResult.hidden = false; viewResult.disabled = false; }
          return;
        }
        setText(stateEl, LABELS.pending);
        schedulePoll();
      }).catch(function () {
        if (gen !== pollGen) return;
        setText(stateEl, LABELS.error);
        pollDelay = Math.min(5000, pollDelay + 1000);
        schedulePoll();
      });
  }

  document.addEventListener('visibilitychange', function () {
    if (document.hidden) {
      if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    } else if (!pollFinished) {
      schedulePoll();
    }
  });
  window.addEventListener('pagehide', function () {
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    pollFinished = true;
    pollGen += 1;
  });

  if (viewResult) {
    viewResult.addEventListener('click', function () {
      viewResult.disabled = true;
      saveLatest(true).then(function (saved) {
        if (saved) location.reload();
        else { viewResult.disabled = false; setText(stateEl, LABELS.failed); }
      });
    });
  }

  var initialId = root.dataset.currentId || '';
  var initialStatus = root.dataset.currentStatus || '';
  if (form && initialId && (initialStatus === 'pending' || initialStatus === 'running')) {
    startPoll(initialId);
  }

  if (form) {
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var btn = document.getElementById('btnCorrection');
      if (btn) btn.disabled = true;   // 保存/发送 POST 期间挡住重复点击
      if (viewResult) viewResult.hidden = true;
      stopPoll();                     // 新提交重置旧 timer/inflight
      saveLatest(true).then(function (saved) {
        if (!saved) {
          if (btn) btn.disabled = false;
          setText(stateEl, LABELS.failed);
          return;
        }
        var parsed = collectParsed();   // 保存等待期间的编辑也进入本次提交
        if (!parsed.ok) {
          if (btn) btn.disabled = false;
          setText(stateEl, LABELS.invalid);
          var bad = document.querySelector('.is-invalid');
          if (bad) bad.focus();
          return;
        }
        setText(stateEl, LABELS.submitting);
        post(BASE + '/corrections', {
          base_revision_id: BASE_REV,
          assessment_hash: BASE_HASH,
          anchors: parsed.anchors,
          checks: parsed.checks,
          reason: parsed.reason
        }).then(function (res) {
          if (res.__status === 202 && res.ok) {
            startPoll(res.correction_id);
            return;
          }
          if (res.__status === 409) {
            saveDraft(true);
            setText(stateEl, LABELS.stale);
            return;
          }
          var msg = res.error || LABELS.error;
          if (res.missing && res.missing.length) msg += ' ' + res.missing.join(', ');
          if (res.errors && res.errors.length) msg += ' ' + res.errors.join('; ');
          setText(stateEl, msg);
        }).catch(function () {
          setText(stateEl, LABELS.error);
        }).then(function () {
          if (btn) btn.disabled = false;
        });
      });
    });
  }

  var quickCheck = document.querySelector('.study-check');
  if (quickCheck) {
    quickCheck.addEventListener('change', function (event) {
      var result = quickCheck.querySelector('[role="status"] p');
      var label = result.querySelector('b');
      label.textContent = event.target.dataset.right === '1' ? label.dataset.right : label.dataset.retry;
      result.hidden = false;
    });
  }

  if (typeof window !== 'undefined' && window.__REVIEW_TEST__) {
    window.__reviewParseForTest = { parseOne: parseOne, parseMany: parseMany };
  }
})();

