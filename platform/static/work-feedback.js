// Keep grading status polling independent from the editor and submission data.
window.createWorkFeedback = function (WORK_LANG, renderMathIn) {
  var feedbackBox = document.getElementById('feedback');
  var attemptId;
  var feedbackState = { timer: null, delay: 2000, count: 0, done: true,
                        revision: '', started: false, status: '' };

  /* ---------------- 批改反馈（AI 异步完成即可看到，不改原稿/不替代标准解答） ---------------- */
  function fbLabel(name, fallback) {
    if (!feedbackBox) return fallback || '';
    return feedbackBox.dataset[name] || fallback || '';
  }

  function stopFeedbackPoll() {
    feedbackState.done = true;
    if (feedbackState.timer) {
      clearTimeout(feedbackState.timer);
      feedbackState.timer = null;
    }
  }

  function scheduleFeedbackPoll() {
    if (feedbackState.done || !feedbackState.started || document.hidden) return;
    if (feedbackState.timer) clearTimeout(feedbackState.timer);
    feedbackState.timer = setTimeout(loadFeedback, feedbackState.delay);
  }

  function renderFeedback(fb) {
    if (!feedbackBox || !fb || !fb.ok) return;
    var statusMap = {
      needs_fix: fbLabel('labelNeeds_fix', '待订正'),
      verify: fbLabel('labelVerify', '待补验证'),
      needs_review: fbLabel('labelNeeds_review', '待复核'),
      passed: fbLabel('labelPassed', '已通过'),
      pending: fbLabel('labelPending', '核验中')
    };
    var aiMap = {
      completed: fbLabel('labelAi_completed', 'AI 初评完成'),
      pending: fbLabel('labelAi_pending', 'AI 初评中'),
      running: fbLabel('labelAi_pending', 'AI 初评中'),
      failed: fbLabel('labelAi_failed', 'AI 初评失败'),
      needs_review: fbLabel('labelAi_needs_review', 'AI 初评待复核'),
      '': fbLabel('labelAi_none', 'AI 初评未开始')
    };
    var statusText = statusMap[fb.status] || fbLabel('labelNeeds_review', '待复核');
    var aiText = aiMap[fb.ai_status || ''] || '';
    var title = document.getElementById('fbTitle');
    var statusEl = document.getElementById('fbStatus');
    var scoreEl = document.getElementById('fbScore');
    var issuesEl = document.getElementById('fbIssues');
    var unknownEl = document.getElementById('fbUnknown');
    var nextEl = document.getElementById('fbNext');
    nextEl.textContent = fb.next_check || '';
    nextEl.hidden = !fb.next_check;
    var linkEl = document.getElementById('fbLink');
    title.textContent = fbLabel('labelTitle', '批改反馈');
    statusEl.textContent = statusText + (aiText ? ' · ' + aiText : '');
    statusEl.className = 'wk-fb-status is-' + (fb.status || 'needs_review');
    var s = fb.score || {};
    if (s.complete && s.known != null) {
      scoreEl.textContent = fbLabel('labelTotal', '总分') + ' ' + s.known + ' / ' + s.possible;
    } else {
      scoreEl.textContent = fbLabel('labelMath_score', '数学部分已知分 / 满分') + ' ' +
        (s.math_known == null ? '—' : s.math_known) + ' / ' +
        (s.math_possible == null ? '—' : s.math_possible) + ' · ' +
        fbLabel('labelTotal_pending', '总分待批完，不是最终成绩');
    }
    issuesEl.innerHTML = '';
    var issues = (fb.issues || []).slice(0, 3);
    issues.forEach(function (it) {
      var li = document.createElement('li');
      var srcMap = { machine: fbLabel('labelMachine', '机器'),
                     teacher: fbLabel('labelTeacher', '教师'),
                     ai: fbLabel('labelAi', 'AI 初评') };
      var src = document.createElement('span');
      src.className = 'wk-fb-source';
      src.textContent = srcMap[it.source] || srcMap.ai;
      li.appendChild(src);
      var b = document.createElement('b');
      b.textContent = it.label || it.id || '';
      li.appendChild(b);
      if (it.reason) li.appendChild(document.createTextNode('：' + it.reason));
      issuesEl.appendChild(li);
    });
    var unknownN = (fb.unknowns || []).length;
    unknownEl.hidden = !unknownN;
    unknownEl.textContent = unknownN ? (unknownN + ' ' + fbLabel('labelUnknowns', '项待复核')) : '';
    if (linkEl) {
      linkEl.textContent = fbLabel('labelReview', '查看复盘') + ' →';
      linkEl.href = window.mathUrl('/student/review/' + encodeURIComponent(fb.attempt_id || attemptId)) +
        (WORK_LANG === 'zh' ? '?lang=zh' : '');
    }
    feedbackBox.hidden = false;
    renderMathIn(feedbackBox);
  }

  function loadFeedback() {
    if (!feedbackBox || !attemptId) return;
    fetch(window.mathUrl('/api/attempts/' + encodeURIComponent(attemptId) + '/feedback') +
          (WORK_LANG === 'zh' ? '?lang=zh' : ''))
      .then(function (r) { return r.json(); })
      .then(function (fb) {
        if (!fb || !fb.ok) { stopFeedbackPoll(); return; }
        // 版本变化：只刷新到最新一次，停掉旧版本的轮询。
        if (feedbackState.revision && fb.revision_id &&
            fb.revision_id !== feedbackState.revision) {
          renderFeedback(fb);
          stopFeedbackPoll();
          return;
        }
        feedbackState.revision = fb.revision_id || '';
        feedbackState.status = fb.status || '';
        renderFeedback(fb);
        feedbackState.count += 1;
        var ai = fb.ai_status || '';
        var waiting = fb.status !== 'passed' && (ai === '' || ai === 'pending' || ai === 'running');
        if (!waiting || feedbackState.count >= 30) {
          stopFeedbackPoll();
          return;
        }
        feedbackState.delay = Math.min(5000, feedbackState.delay + 1000);
        scheduleFeedbackPoll();
      }).catch(function () {
        stopFeedbackPoll();
      });
  }

  function startFeedback(id) {
    attemptId = id;
    if (!feedbackBox) return;
    stopFeedbackPoll();
    feedbackState.done = false;
    feedbackState.started = true;
    feedbackState.delay = 2000;
    feedbackState.count = 0;
    feedbackState.revision = '';
    loadFeedback();
  }

  document.addEventListener('visibilitychange', function () {
    if (document.hidden) {
      if (feedbackState.timer) { clearTimeout(feedbackState.timer); feedbackState.timer = null; }
    } else if (!feedbackState.done && feedbackState.started) {
      scheduleFeedbackPoll();
    }
  });
  window.addEventListener('pagehide', function () {
    if (feedbackState.timer) { clearTimeout(feedbackState.timer); feedbackState.timer = null; }
    feedbackState.done = true;
  });

  return startFeedback;
};
