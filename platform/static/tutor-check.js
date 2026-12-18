/* Optional, independent checks of one Tutor reply. Scratch work stays in this
   tab. A student has to choose evidence and explicitly save a judgment. */
(function () {
  'use strict';

  window.createTutorCheck = function (ctx) {
    const {state, chat, askInput} = ctx;
    const tr = (zh, en) => ctx.english ? en : zh;
    const labels = {
      supports: tr('支持这一步', 'Supports this step'),
      conflicts: tr('有出入', 'Found a discrepancy'),
      unsure: tr('还存疑', 'Still unsure')
    };
    const runs = new Map(), panels = [], pending = new Set();
    let notes = {};
    function add(parent, tag, klass, text) {
      const el = document.createElement(tag);
      if (klass) el.className = klass;
      if (text != null) el.textContent = text;
      parent.appendChild(el);
      return el;
    }

    function button(parent, text, fn, klass) {
      const el = add(parent, 'button', klass, text);
      el.type = 'button';
      el.addEventListener('click', fn);
      return el;
    }

    // Match the student's selected step as well as the reply.
    // Students vary one condition. No model, grading key, or auto-judgment.
    function experiment(text) {
      if (/B\s*B\s*(?:ᵀ|\^\s*\{?\s*(?:T|\\top|\\mathsf\{T\}))|投影矩阵|projection matrix/i.test(text)) return {
        title: tr('把基向量拉长，投影会变吗？', 'Does rescaling change the projection?'),
        prompt: tr('同一个平面，B 的两列为 (t,0,0) 与 (0,1,0)，x=(1,1,1)。先猜，再改 t。',
          'Same plane. B has columns (t,0,0) and (0,1,0). Take x=(1,1,1). Predict, then change t.'),
        key: 't', values: [1, 2, 0.5],
        result: t => 'B=[(' + t + ',0,0)ᵀ, (0,1,0)ᵀ], x=(1,1,1)ᵀ.\n‖b₁‖=' + t +
          ', BᵀB=diag(' + (t*t) + ',1).\np=BBᵀx=(' + (t*t) + ',1,0)ᵀ, b₁ᵀ(x−p)=' + (t*(1-t*t)),
        compare: tr('残差和第一列仍正交吗？回看原话对列向量的要求。',
          'Is the residual orthogonal to the first column? Check what the reply assumed about the columns.')
      };
      if (/秩.{0,4}(零度|零化度)|核的?维数|零空间.{0,6}维|rank.nullity|nullity|dimension of (the )?(kernel|null space)/i.test(text)) return {
        title: tr('秩变了，核会怎么变？', 'What if the rank changes?'),
        prompt: tr('试一个从二维到二维的映射 T(x,y)=(x,ty)。改变 t，哪些方向会被映到零？',
          'Try T(x,y)=(x,ty) in two dimensions. As t changes, which directions map to zero?'),
        key: 't', values: [0, 1, 2],
        result: t => 'T(x,y)=(x,' + t + '·y). T(1,0)=(1,0), T(0,1)=(0,' + t + ')',
        compare: tr('用两个基向量的像，分别算出秩和核的维数。', 'Use the images to work out the rank and nullity.')
      };
      if (/步长|learning rate|step size/i.test(text)) return {
        title: tr('增大步长，损失还会降吗？', 'Can a larger step raise the loss?'),
        prompt: tr('只改步长。对 f(x)=x² 从 x=1 走一步，损失一定下降吗？',
          'Change the step size for f(x)=x² starting at x=1. Must the loss decrease?'),
        key: 'α', values: [0.25, 1, 1.5],
        result: a => 'f(x)=x², f(1)=1. x′=1−2×' + a + '=' + (1-2*a) + ', f(x′)=' + (1-2*a)**2,
        compare: tr('区分方向和步长。这个例子满足原话中的限制吗？',
          'Distinguish direction from step size. Does this example meet the stated conditions?')
      };
      if (/交叉熵|cross.entropy/i.test(text)) return {
        title: tr('只看一项能比较交叉熵吗？', 'Is one term enough?'),
        prompt: tr('固定 p=(0.5,0.5)，令 q=(t,1−t)。只看第一项能判断交叉熵吗？',
          'Fix p=(0.5,0.5), q=(t,1−t). Is the first term enough to compare cross-entropies?'),
        key: 't', values: [0.5, 0.75, 0.9],
        result: t => 'p=(½,½), q=(' + t + ',' + (1-t).toFixed(2) + '). H(p,q)≈' +
          (-0.5*Math.log2(t)).toFixed(4) + ' + ' + (-0.5*Math.log2(1-t)).toFixed(4) + ' bits',
        compare: tr('两项各自怎样变？原话里 p 的第二项也是非零的吗？',
          'What happens to each term? Does the original p also have a nonzero second entry?')
      };
      if (/海森|Hessian|全局凸|globally convex/i.test(text)) return {
        title: tr('换个点，曲率会变吗？', 'What happens at another point?'),
        prompt: tr('试 f(x)=x³+x。先看 x=1，再换点计算二阶导数。',
          'Try f(x)=x³+x. Start at x=1, then check the second derivative elsewhere.'),
        key: 'x', values: [1, 0, -1],
        result: x => 'f(x)=x³+x. x=' + x + ', f″(x)=6x=' + (6*x),
        compare: tr('原话需要在哪些点检查这个条件？', 'At which points must the stated condition hold?')
      };
      if (/正定|positive[- ](?:semi[- ]?)?definite|\bPSD\b/i.test(text)) return {
        title: tr('换个方向，符号会变吗？', 'Does the direction matter?'),
        prompt: tr('试 A=diag(1,t)。比较 u=(1,0) 与 v=(0,1) 两个方向。',
          'Try A=diag(1,t). Compare u=(1,0) and v=(0,1).'),
        key: 't', values: [1, 0, -1],
        result: t => 'A=diag(1,' + t + '), u=(1,0)ᵀ, v=(0,1)ᵀ. uᵀAu=1, vᵀAv=' + t,
        compare: tr('回看原话，要求严格大于零吗？只看一个方向够吗？',
          'Does the claim require strict positivity? Is checking one direction enough?')
      };
      if (/范数|\bnorms?\b|绝对齐次|absolute homogeneity/i.test(text)) return {
        title: tr('把输入翻倍，分数也翻倍吗？', 'Double the input. Double the score?'),
        prompt: tr('用 s(x)=x² 和 n(x)=|x| 给同一个数打分。改变倍数 k。',
          'Compare two scores, s(x)=x² and n(x)=|x|. Vary the scale k.'),
        key: 'k', values: [1, 2, -2],
        result: k => 'x=1, k=' + k + '. s(kx)=(kx)²=' + (k*k) + ', n(kx)=|kx|=' + Math.abs(k),
        compare: tr('哪一个符合绝对齐次性？这一条性质能否说明所有条件？',
          'Which obeys absolute homogeneity? Would that alone check every requirement?')
      };
      return null;
    }

    function cue(text) {
      if (/不相关|零协方差|uncorrelated|independent random|联合概率|joint probability/i.test(text) ||
          (/独立|independen/i.test(text) && /概率|随机|协方差|covariance|probabilit/i.test(text)))
        return tr('对照原话和定义。它要检查联合表中的每一格，还是只比较一个加权和？',
          'Compare the claim with the definition. Do you need to check each joint probability, or just a weighted sum?');
      if (/推出|逆命题|implies|converse/i.test(text))
        return tr('写出推理的起点和结论。把箭头反过来，还能用同一条定理吗？',
          'Write the assumption and conclusion. Does the theorem apply in reverse?');
      if (/凸|convex/i.test(text))
        return tr('它说的是一个点还是整个区域？换个点或方向再试一次。',
          'Is the claim local or global? Try another point or direction.');
      if (/矩阵|matrix|乘法|维度|dimension|gradient|梯度|转置|transpose/i.test(text))
        return tr('先标出每一项的形状。如果行数和列数不同，运算还成立吗？',
          'Label the shape of each term. Does the operation still work if the dimensions differ?');
      if (/内积|inner product/i.test(text))
        return tr('从定义选一条必须满足的性质。换个向量，能找到例外吗？',
          'Pick one required property from the definition. Can you find a vector that breaks it?');
      return tr('挑一句你要用的结论。它用了哪个条件？试一个满足条件的特例，和预期一致吗？',
        'Pick a claim you plan to use. What does it assume? Test a case that meets the assumptions.');
    }

    function scratch(parent, text, trial, use, query) {
      const test = add(parent, 'div', 'tc-test');
      add(test, 'div', 'tc-prompt', trial ? trial.prompt : cue(text));
      if (trial) {
        const row = add(test, 'div', 'tc-row');
        const result = add(test, 'div', 'tc-result');
        result.setAttribute('aria-live', 'polite');
        const compare = add(test, 'div', 'tc-hint');
        trial.values.forEach(value => {
          const pick = button(row, trial.key + ' = ' + value, () => {
            for (const b of row.children) b.setAttribute('aria-pressed', String(b === pick));
            result.textContent = trial.result(value);
            compare.textContent = trial.compare;
            cite.hidden = false;
            send.hidden = false;
          });
        });
        const send = button(test,tr('带着结果追问','Ask with result'),()=>
          query(tr('〔平台小实验〕', '[Platform example] ') + result.textContent),'tc-query');
        send.hidden=true;
        const cite = button(test, tr('记入笔记', 'Add to note'), () =>
          use(tr('〔平台小实验〕', '[Platform example] ') + result.textContent), 'tc-link');
        cite.hidden = true;
      }
      const pad = add(parent, 'details', 'tc-pad');
      add(pad, 'summary', '', tr('随手验算', 'Quick calculation'));
      const row = add(pad, 'div', 'tc-row');
      const expr = add(row, 'input');
      expr.setAttribute('aria-label', tr('验算式，支持四则、括号与平方根', 'Arithmetic, parentheses and square roots'));
      expr.placeholder = '1/3 + 2/3 − sqrt(1)';
      expr.maxLength = 200;
      const answer = add(pad, 'div', 'tc-result');
      answer.setAttribute('role', 'status');
      function compute() {
        const value = window.MathNumber.parse(expr.value.replace(/−/g, '-').replace(/×/g, '*').replace(/÷/g, '/'));
        answer.textContent = value.ok ? expr.value.trim() + ' ≈ ' + Number(value.value.toPrecision(12)) :
          tr('请检查算式，支持 + − × ÷、括号和 sqrt。', 'Check the expression. Use + − × ÷, parentheses and sqrt.');
        cite.hidden = !value.ok;
      }
      button(row, tr('计算', 'Calculate'), compute);
      const cite = button(pad, tr('引用计算结果', 'Use result'), () =>
        use(tr('〔随手验算〕', '[Calculator] ') + answer.textContent), 'tc-link');
      cite.hidden = true;
      expr.oninput = () => { answer.textContent = ''; cite.hidden = true; };
      expr.onkeydown = ev => { if (ev.key === 'Enter' && !ev.isComposing) { ev.preventDefault(); compute(); } };
    }

    function runLabel(run) {
      const conf = ctx.checks.find(c => c.id === run.check_id);
      const status = run.ok == null ? tr('待复核', 'Pending') :
        run.ok ? tr('通过', 'Passed') : tr('未通过', 'Not passed');
      return (conf && conf.title || run.check_id) + ' · ' + status + ' ' + (run.detail || '');
    }

    const desk = document.getElementById('checkDesk');
    let active = null, scroll = 0, latest = null, opened = null;
    function dismiss() {
      if (opened) {
        opened.menu.hidden = true;
        opened.more.setAttribute('aria-expanded', 'false');
        opened = null;
      }
    }
    function back() {
      if (!active) return;
      desk.hidden = true;
      desk.replaceChildren();
      chat.hidden = false;
      chat.parentElement.classList.remove('checking');
      chat.scrollTop = scroll;
      const origin = active;
      active = null;
      origin.focus({preventScroll:true});
    }
    document.addEventListener('pointerdown', e => {
      if (opened && !opened.menu.contains(e.target) && !opened.more.contains(e.target)) dismiss();
    });
    document.addEventListener('keydown', e => {
      if (e.key !== 'Escape') return;
      if (opened) { opened.more.focus(); dismiss(); }
      else if (active) back();
    });

    function attach(wrap, mid, text, reference) {
      let saved = notes[mid], dirty = false, saving = false;
      const trial = experiment(text + '\n' + (reference ? reference.quote : ''));
      const row = wrap.querySelector('.disp');
      const number = reference ? reference.round : chat.querySelectorAll('.msg-wrap.user').length;
      const num = String(number).padStart(2, '0');
      const top = wrap.querySelector('.wk-reference-heading') || add(wrap, 'div', 'tc-heading');
      if (!top.closest('.wk-reference-card')) wrap.prepend(top);
      const prev = wrap.previousElementSibling;
      const question = prev && prev.classList.contains('user') && prev.querySelector('.msg');
      if (question && /^(核对这步|给个提示|Check this step|Give a hint)$/.test(question.textContent) && reference) {
        const title = add(top,'span','tc-subject',question.textContent);
        const original = top.querySelector('.wk-original');
        if (original) top.insertBefore(title,original);
        question.parentElement.hidden = true;
      }
      if (!top.querySelector('.wk-reference-jump')) {
        add(top, 'span', 'tc-num', tr('助教 ', 'Tutor ') + num);
        if (reference) {
          const original = button(top,tr('原文','Excerpt'),()=>{
            quote.hidden = !quote.hidden;
            original.setAttribute('aria-expanded', String(!quote.hidden));
          },'wk-original');
          const quote = add(wrap,'div','tc-original');
          top.after(quote);
          ctx.math(quote,reference.quote.replace(/⟦([^⟧]*)⟧/g,'\\($1\\)'));
          quote.hidden=true;
        }
      }
      const flag = add(top,'span','tc-flag');
      const more = button(top,'···',()=>{
        if (opened && opened.menu===menu) { dismiss(); return; }
        dismiss();
        opened={menu,more};
        more.setAttribute('aria-expanded','true');
        menu.hidden=false;
        menu.scrollIntoView({block:'nearest'});
      },'tc-more');
      more.setAttribute('aria-label',tr('回复操作 ','Reply options ')+num);
      more.setAttribute('aria-expanded','false');
      const menu = add(wrap,'div','tc-menu');
      menu.hidden = true;
      row.before(menu);
      const status=add(wrap,'div','tc-status');
      status.setAttribute('role','status');
      const markKey='tutor:flag:'+state.attempt.id+':'+mid;
      let flagged=false;
      try {flagged=localStorage.getItem(markKey)==='1';} catch (_) {}
      const mark=button(menu,'',()=>{
        flagged=!flagged;
        try { if(flagged) localStorage.setItem(markKey,'1'); else localStorage.removeItem(markKey); }
        catch (_) {status.textContent=tr('仅在本页保留','Kept in this tab only');}
        syncFlag();
      });
      function syncFlag(){
        flag.textContent=flagged?tr('存疑','Unsure'):'';
        mark.textContent=flagged?tr('取消存疑','Unmark'):tr('标为存疑 · 仅本机','Mark unsure · this device');
      }
      syncFlag();
      function follow(message) {
        status.textContent='';
        if(!ctx.canAsk()) {
          status.textContent=tr('当前无法再问，可自行验算。','Tutor unavailable. You can still check on your own.');
          return false;
        }
        if(!ctx.review(mid,num,message)) {
          status.textContent=tr('请先处理提问框已有的内容或引用。','Finish the current question or excerpt first.');
          return false;
        }
        return true;
      }
      const explain=button(menu,tr('请说明依据','Explain why'),()=>follow(tr('请说明第 '+num+' 轮的依据。','Explain the reasoning in reply '+num+'.')));
      const retry=button(menu,tr('重新核对这步','Recheck this step'),()=>follow(tr('请重新核对第 '+num+' 轮的判断。','Please recheck your judgment in reply '+num+'.')));
      const toggle=button(menu,'',()=>show(toggle),'tc-toggle');
      const bookmark=button(top,tr('笔记','Note'),()=>show(bookmark),'wk-original');
      top.insertBefore(bookmark,more);
      menu.append(row);
      menu.addEventListener('click', e=>{
        if(e.target.closest('button')) dismiss();
      });
      const panel=document.createElement('div');
      panel.className='tc-panel';
      let shortcut;
      if(trial && !state.locked) {
        if(latest) latest.hidden=true;
        shortcut=button(wrap,tr('换组数试试 ↗','Try an example ↗'),()=>show(shortcut),'tc-light');
        shortcut.title=trial.title;
        latest=shortcut;
      }
      function label(){
        bookmark.hidden=!saved;
        toggle.textContent=dirty?tr('核对笔记 · 未保存','Check · unsaved'):
          saved?tr('我的核对 · ','My check · ')+labels[saved.judgment]:tr('自行验算','Check this step');
      }
      function show(origin) {
        dismiss();
        scroll=chat.scrollTop;
        active=origin===toggle?more:origin;
        desk.replaceChildren();
        const exit=button(desk,tr('← 回到对话','← Back to chat'),back,'tc-back');
        add(desk,'b','tc-title',trial?trial.title:tr('核对第 '+num+' 轮','Check reply '+num));
        if(!panel.childElementCount)render();
        desk.append(panel);
        chat.hidden=true;
        chat.parentElement.classList.add('checking');
        desk.hidden=false;
        desk.scrollTop=0;
        exit.focus({preventScroll:true});
      }
      function close(){label();if(panel.isConnected)back();}
      label();

      let refreshRuns=()=>{};
      function lock(){
        if(panel.isConnected)back();
        dirty=false;
        label();
        explain.hidden=retry.hidden=true;
        toggle.hidden=!saved;
        if(shortcut)shortcut.hidden=true;
        panel.replaceChildren();
        refreshRuns=()=>{};
      }
      if(state.locked) lock();
      panels.push({refresh:()=>refreshRuns(),unsaved:()=>dirty&&!saving,lock});

      function render() {
        panel.replaceChildren();
        refreshRuns = () => {};
        if (state.locked) {
          if (saved) {
            add(panel, 'b', '', labels[saved.judgment]);
            const basis = add(panel, 'div', 'tc-result');
            ctx.math(basis, saved.reason.replace(/⟦([^⟧]*)⟧/g, '\\($1\\)'));
            if (saved.run) ctx.math(add(panel, 'div', 'tc-hint'), runLabel(saved.run));
          }
          return;
        }
        const tool = add(panel, 'div');
        add(tool, 'div', 'tc-hint', tr('自己试，不占问答次数。特例不能证明一般结论。',
          'No Tutor turn used. One example cannot prove a general claim.'));
        const journal = add(panel, 'details', 'tc-journal');
        add(journal, 'summary', '', tr('核对笔记（可选）', 'Check note (optional)'));
        journal.open = !!saved;
        const controls = add(journal, 'fieldset', 'tc-fields');
        const line = add(controls, 'div', 'tc-row');
        const select = add(line, 'select');
        select.setAttribute('aria-label', tr('我的判断', 'My judgment'));
        select.add(new Option(tr('我的判断…', 'My judgment…'), ''));
        Object.keys(labels).forEach(key => select.add(new Option(labels[key], key)));
        select.value = saved ? saved.judgment : '';
        const reason = add(controls, 'textarea');
        reason.rows = 2;
        reason.maxLength = 600;
        reason.placeholder = tr('依据或疑点，也可以引用草稿选段', 'Your evidence or doubt. You can quote your draft.');
        reason.setAttribute('aria-label', reason.placeholder);
        reason.value = saved ? saved.reason : '';
        const citations = add(controls, 'div', 'tc-row');
        const links = add(controls, 'div', 'tc-runs');
        const actions = add(controls, 'div', 'tc-row');
        const tip = add(controls, 'div', 'tc-hint');
        const status = add(panel, 'div', 'tc-status');
        status.setAttribute('role', 'status');
        function report(msg) {
          status.textContent = msg;
          if (msg && status.isConnected) status.scrollIntoView({block:'nearest'});
        }
        let linked = saved && saved.run;
        function changed() {
          dirty = (select.value !== (saved ? saved.judgment : '') ||
            reason.value.trim() !== (saved ? saved.reason : '') ||
            (linked ? linked.id : null) !== (saved && saved.run ? saved.run.id : null));
          label();
          tip.textContent = saved && !dirty ?
            tr('已保存，教师可见。再次保存会保留修改历史。', 'Saved. Teachers see the saved note. Revisions are kept.') :
            tr('自愿保存，教师可见，保留修改历史。不自动加分。', 'Optional. Teachers see saved notes. Revisions are kept. No automatic credit.');
          report('');
        }
        select.onchange = changed;
        reason.oninput = changed;
        changed();
        function append(value) {
          journal.open = true;
          const next = [reason.value.trim(), value].filter(Boolean).join('\n');
          if (next.length > reason.maxLength) {
            report(tr('请缩短至 600 字符以内，原内容已保留。', 'Use up to 600 characters. Your text is unchanged.'));
            return;
          }
          reason.value = next;
          reason.focus();
          reason.setSelectionRange(next.length, next.length);
          changed();
        }
        function query(data) {
          if (!ctx.canAsk()) { report(tr('当前无法再问，仍可验算。','Tutor unavailable. You can still calculate.')); return; }
          if (askInput.value || state.excerpt || state.reviewId) {
            report(tr('提问框已有内容或引用，请先处理。','Finish the existing question or excerpt first.'));
            return;
          }
          const message = tr('关于第 '+num+' 轮','About reply '+num) +
            (data ? '\n' + data : '') + tr('\n这能检验你的判断吗？','\nDoes this test your claim?');
          if (Array.from(message).length>2000) { report(tr('请缩短引用。','Shorten the excerpt.')); return; }
          back();
          follow(message);
        }
        scratch(tool, text, trial, append, query);
        const quote = button(citations, tr('引用草稿选段', 'Quote selection'), () => {
          const source = ctx.selectedExcerpt();
          if (!source) report(tr('先在推导草稿中选中一小段文字或公式。', 'Select a short passage or formula in your draft first.'));
          else append(tr('〔我的草稿〕', '[My draft] ') + source.quote);
        }, 'tc-link');
        quote.addEventListener('mousedown', e => e.preventDefault());
        if (ctx.checks.length) {
          button(citations, tr('去验证卡', 'Go to checks'), () => {
            const field = document.querySelector('#checkList input, #checkList textarea, #checkList button');
            if (field) {
              field.focus({preventScroll:true});
              field.closest('.check').scrollIntoView({block:'center'});
            }
          }, 'tc-link');
        }

        refreshRuns = () => {
          links.replaceChildren();
          if (linked) {
            ctx.math(add(links, 'div', 'tc-result'), runLabel(linked));
            button(links, tr('取消引用', 'Unlink result'), () => { linked = null; refreshRuns(); changed(); }, 'tc-link');
          } else if (runs.size) {
            const list = add(links, 'details');
            add(list, 'summary', '', tr('引用本题验证结果', 'Cite a check result'));
            for (const item of runs.values()) {
              const b = button(list, '', () => { linked = item; refreshRuns(); changed(); }, 'tc-link');
              ctx.math(b, runLabel(item));
            }
          }
        };
        refreshRuns();
        function ready() {
          if (!linked && !reason.value.trim()) {
            report(tr('请写下依据或疑点，或引用一次验证结果。', 'Add a reason, a doubt or a check result.'));
            reason.focus();
            return false;
          }
          return true;
        }
        button(actions, tr('保存核对', 'Save check'), async () => {
          if (state.locked || state.submitting || !ready()) return;
          if (!select.value) {
            report(tr('请选择你的判断，也可以选「还存疑」。', 'Choose your judgment. “Still unsure” is fine.'));
            select.focus();
            return;
          }
          controls.disabled = true;
          tool.inert = true;
          saving = true;
          report(tr('保存中…', 'Saving…'));
          let request;
          try {
            // A slow optional save must not leave submission waiting indefinitely.
            const timeout = window.AbortSignal && AbortSignal.timeout ? AbortSignal.timeout(10000) : undefined;
            request = ctx.api('/api/attempts/' + state.attempt.id + '/tutor-note', {
              message_id: mid, judgment: select.value, reason: reason.value.trim(),
              run_id: linked ? linked.id : null, version: saved ? saved.version : ''
            }, timeout);
            pending.add(request);
            const res = await request;
            if (res.ok) {
              saved = res.note;
              changed();
              close();
              if (!state.locked) more.focus({preventScroll:true});
              else { toggle.hidden = false; render(); }
              report('');
            } else if (res.error === 'conflict') {
              report(tr('另一页已修改。请复制当前文字后刷新。', 'Changed in another tab. Copy your text before refreshing.'));
            } else if (res.error === 'locked') {
              report(tr('已提交，无法再保存。', 'Already submitted. This check is read-only.'));
            } else throw new Error();
          } catch (e) {
            report(tr('未保存，内容仍在。请检查连接和登录状态后重试。', 'Not saved. Your text is here. Check your connection and session, then retry.'));
          } finally {
            pending.delete(request);
            saving = false;
            controls.disabled = false;
            tool.inert = false;
          }
        }, 'tc-save');
        button(actions, tr('带着依据追问', 'Draft follow-up'), () => {
          const evidence = [labels[select.value], reason.value.trim(), linked && runLabel(linked)].filter(Boolean).join('\n');
          query(evidence);
        });

      }
    }

    function register(cid, id, result) {
      if (!id || !result) return;
      runs.set(cid, {id, check_id: cid, ok: result.ok, detail: result.detail});
      panels.forEach(p => p.refresh());
    }
    return {
      attach, register, back,
      unsaved: () => panels.some(p => p.unsaved()),
      saving: () => pending.size > 0,
      settle: () => Promise.allSettled(Array.from(pending)).then(results =>
        results.every(item => item.status === 'fulfilled' && item.value.ok)),
      restore(data, summary) {
        notes = data;
        panels.length = 0;
        runs.clear();
        Object.entries(summary).forEach(([cid, r]) => register(cid, r.run_id, r));
      },
      lock() { panels.forEach(p => p.lock()); }
    };
  };
})();
