/* Position Tutor references beside the editable text without changing its DOM. */
(function () {
  'use strict';
  window.createWorkReferences = function (editor, layer, serialize, blockText, renderMath, english) {
    var refs = new Map();
    var request = 0;
    var active = null;
    var desktop = window.matchMedia('(min-width: 1000px)');
    var word = /[A-Za-z0-9_]/;

    function button(number, kind) {
      var node = document.createElement('button');
      node.type = 'button';
      node.className = 'wk-reference-number ' + kind;
      node.textContent = String(number).padStart(2, '0');
      return node;
    }

    function focus(node) {
      node.focus({preventScroll: true});
      node.scrollIntoView({block: 'nearest', inline: 'nearest', behavior: 'instant'});
    }

    function select(ref) {
      if (active) {
        active.card.classList.remove('is-active');
        active.badge.classList.remove('is-active');
      }
      active = ref;
      ref.card.classList.add('is-active');
      ref.badge.classList.add('is-active');
    }

    function attach(wrap, citation) {
      var number = citation.round;
      var note = button(number, 'wk-reference-jump');
      note.setAttribute('aria-label', english ? 'Find excerpt ' + number : '定位引用 ' + number);
      var badge = button(number, 'wk-reference-marker');
      badge.setAttribute('aria-label', english ? 'Open Tutor note ' + number : '查看助教旁注 ' + number);
      badge.hidden = true;
      note.disabled = true;
      var card = document.createElement('div');
      card.className = 'wk-reference-card';
      var heading = document.createElement('div');
      heading.className = 'wk-reference-heading';
      heading.append(note);
      const original = document.createElement('button');
      original.type = 'button';
      original.className = 'wk-original';
      original.textContent = english ? 'Excerpt' : '原文';
      original.setAttribute('aria-expanded', 'false');
      heading.append(original);
      var quote = document.createElement('blockquote');
      quote.textContent = citation.quote.replace(/⟦([^⟧]*)⟧/g, function (_, tex) {
        return '\\(' + tex + '\\)';
      });
      quote.hidden = true;
      original.onclick = function () {
        quote.hidden = !quote.hidden;
        original.setAttribute('aria-expanded', String(!quote.hidden));
        if (!quote.hidden) renderMath(quote);
      };
      card.append(heading, quote);
      var message = wrap.querySelector('.msg');
      message.prepend(card);
      wrap.classList.add('wk-has-reference');
      var ref = {citation: citation, note: note, badge: badge, card: card};
      refs.set(citation.message_id, ref);
      layer.appendChild(badge);
      badge.addEventListener('click', function () {
        select(ref);
        focus(note);
      });
      note.addEventListener('click', function () {
        if (badge.hidden) return;
        select(ref);
        focus(badge);
      });
      schedule();
    }

    function locate(citation, text) {
      if (!citation.unique) return -1;
      var quote = citation.quote;
      var start = text.indexOf(quote);
      if (start < 0 || text.indexOf(quote, start + 1) >= 0) return -1;
      var end = start + quote.length;
      var before = citation.before;
      var after = citation.after;
      var oldLeft = before.slice(-1);
      var oldRight = after.charAt(0);
      if ((!word.test(oldLeft) && word.test(quote.charAt(0)) && word.test(text.charAt(start - 1))) ||
          (!word.test(oldRight) && word.test(quote.slice(-1)) && word.test(text.charAt(end)))) return -1;
      var leftFits = before.trim() ? text.slice(Math.max(0, start - before.length), start) === before : start === 0;
      var rightFits = after.trim() ? text.slice(end, end + after.length) === after : end === text.length;
      return leftFits || rightFits ? start : -1;
    }

    function editorIndex() {
      var nodes = new WeakMap();
      var blocks = serialize(editor, nodes).blocks;
      var text = '';
      var tokens = [];
      blocks.forEach(function (block, i) {
        if (i) text += '\n';
        var parts = block.t === 'math' ? [block] : block.kids;
        parts.forEach(function (part) {
          var math = part.t === 'math';
          var raw = math ? blockText(part) : part.s;
          tokens.push({node: nodes.get(part), math: math, start: text.length, end: text.length + raw.length});
          text += raw;
        });
      });
      return {text: text, tokens: tokens};
    }

    function boxes(tokens, start, end) {
      var rects = [];
      var range = document.createRange();
      tokens.forEach(function (part) {
        var left = Math.max(start, part.start);
        var right = Math.min(end, part.end);
        if (left >= right) return;
        if (part.math) {
          rects.push(part.node.getBoundingClientRect());
        } else {
          range.setStart(part.node, left - part.start);
          range.setEnd(part.node, right - part.start);
          rects.push.apply(rects, range.getClientRects());
        }
      });
      return rects.filter(function (r) { return r.width > 1 && r.height > 1; });
    }

    function intersects(list, box) {
      return list.some(function (r) {
        return r.left < box.right && r.right > box.left && r.top < box.bottom && r.bottom > box.top;
      });
    }

    function place(first, editorBox, occupied, badges) {
      var width = 19, height = 14;
      var options = [[first.left - 1, first.top - height - 2]];
      // Very tall equations can use the reserved left margin if the line above is occupied.
      for (var i = 0; i < 8; i++) options.push([editorBox.left + 3, first.top - 4 + i * (height + 3)]);
      return options.map(function (xy) {
        var left = Math.min(xy[0], editorBox.right - width - 3), top = xy[1];
        return {left: left, top: top, right: left + width, bottom: top + height};
      }).find(function (box) {
        return box.top >= editorBox.top && box.bottom <= editorBox.bottom &&
          !intersects(occupied, box) && !intersects(badges, box);
      });
    }

    function draw() {
      request = 0;
      layer.querySelectorAll('.wk-reference-trace').forEach(function (node) { node.remove(); });
      if (!refs.size) return;
      var show = desktop.matches;
      var index = show ? editorIndex() : null;
      var editorBox = editor.getBoundingClientRect();
      var layerBox = layer.getBoundingClientRect();
      var occupied = show ? boxes(index.tokens, 0, index.text.length) : [];
      var badges = [];
      refs.forEach(function (ref) {
        var start = show ? locate(ref.citation, index.text) : -1;
        var rects = start < 0 ? [] : boxes(index.tokens, start, start + ref.citation.quote.length);
        var slot = rects.length ? place(rects[0], editorBox, occupied, badges) : null;
        ref.badge.hidden = !slot;
        ref.note.disabled = !slot;
        ref.note.title = slot ? '' : (english ? 'Excerpt no longer has a clear location' : '当前草稿中无法定位这段引用');
        if (!slot) return;
        badges.push(slot);
        ref.badge.style.left = (slot.left - layerBox.left) + 'px';
        ref.badge.style.top = (slot.top - layerBox.top) + 'px';
        rects.forEach(function (r) {
          var right = Math.min(r.right, editorBox.right);
          if (right <= r.left) return;
          var trace = document.createElement('span');
          trace.className = 'wk-reference-trace';
          trace.style.left = (r.left - layerBox.left) + 'px';
          trace.style.top = (r.top - layerBox.top) + 'px';
          trace.style.width = (right - r.left) + 'px';
          trace.style.height = r.height + 'px';
          layer.appendChild(trace);
        });
      });
    }

    function schedule() {
      if (!request && refs.size) request = requestAnimationFrame(draw);
    }

    new ResizeObserver(schedule).observe(editor);
    desktop.addEventListener('change', schedule);
    if (document.fonts) document.fonts.ready.then(schedule);
    return {attach: attach, refresh: schedule};
  };
})();
