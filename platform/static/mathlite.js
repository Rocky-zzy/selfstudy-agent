/* math-lite：把"按数学写法敲的字"渲染成 HTML。不依赖任何外部库。
   支持：数字/字母/希腊字母、+ - * / = < > <= >= | ( ) { } [ ]、^ _、sqrt()、
   span{}/ker()/rank()/dim()/det()、[[1,2],[3,4]] 矩阵、1/3 分式。 */
(function (root) {
  'use strict';
  var GREEK = {
    alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', varepsilon: 'ε',
    lambda: 'λ', mu: 'μ', pi: 'π', rho: 'ρ', sigma: 'σ', tau: 'τ', phi: 'φ',
    omega: 'ω', theta: 'θ', Delta: 'Δ', Sigma: 'Σ', Omega: 'Ω'
  };
  var FUNCS = { sqrt: '√', span: 'span', ker: 'ker', rank: 'rank', dim: 'dim', det: 'det', tr: 'tr', norm: '‖' };

  function tokenize(s) {
    var out = [], i = 0;
    while (i < s.length) {
      var c = s[i];
      if (/\s/.test(c)) { i++; continue; }
      if (/[0-9]/.test(c)) {
        var j = i; while (j < s.length && /[0-9.]/.test(s[j])) j++;
        out.push({ t: 'num', v: s.slice(i, j) }); i = j; continue;
      }
      if (/[A-Za-z]/.test(c)) {
        var k = i; while (k < s.length && /[A-Za-z]/.test(s[k])) k++;
        out.push({ t: 'id', v: s.slice(i, k) }); i = k; continue;
      }
      if (c === '<' || c === '>' || c === '!' || c === '=' || c === '≤' || c === '≥') {
        if (s[i + 1] === '=') { out.push({ t: 'op', v: c + '=' }); i += 2; continue; }
        out.push({ t: 'op', v: c }); i++; continue;
      }
      if ('+-*/,'.indexOf(c) >= 0) { out.push({ t: 'op', v: c }); i++; continue; }
      if ('()[]{}^_|'.indexOf(c) >= 0) { out.push({ t: c }); i++; continue; }
      out.push({ t: 'op', v: c }); i++;
    }
    return out;
  }

  function Parser(tokens) { this.t = tokens; this.i = 0; }
  Parser.prototype.peek = function () { return this.t[this.i]; };
  Parser.prototype.next = function () { return this.t[this.i++]; };
  Parser.prototype.eat = function (kind, v) {
    var x = this.t[this.i];
    if (!x || x.t !== kind || (v !== undefined && x.v !== v)) return null;
    this.i++; return x;
  };

  Parser.prototype.row = function (stop, commaBreak) {
    var items = [];
    while (this.i < this.t.length) {
      var x = this.t[this.i];
      if (commaBreak && x.t === 'op' && x.v === ',') break;
      if (x.t === 'op' && ['+', '-', '=', '<', '>', '<=', '>=', '!='].indexOf(x.v) >= 0) {
        items.push({ k: 'op', v: x.v }); this.i++; continue;
      }
      if (stop && x.t === stop) break;
      if (x.t === 'op' && (x.v === ')' || x.v === ']' || x.v === '}')) break;
      var term = this.term();
      if (!term) { this.i++; continue; }
      items.push(term);
    }
    return { k: 'row', items: items };
  };

  Parser.prototype.term = function () {
    var a = this.factor();
    if (!a) return null;
    while (this.i < this.t.length) {
      var x = this.t[this.i];
      if (x.t === 'op' && x.v === '/') { this.i++; var b = this.factor(); a = { k: 'frac', a: a, b: b || { k: 'empty' } }; continue; }
      if (x.t === 'op' && x.v === '*') { this.i++; continue; }
      if (x.t === 'num' || x.t === 'id' || x.t === '(' || x.t === '[' || x.t === '{') {
        var c = this.factor();
        if (!c) break;
        a = { k: 'row', items: [a, { k: 'mul' }, c] };
        continue;
      }
      break;
    }
    return a;
  };

  Parser.prototype.factor = function () {
    var base = this.atom();
    if (!base) return null;
    while (this.i < this.t.length) {
      var x = this.t[this.i];
      if (x.t === '^' || x.t === '_') {
        this.i++;
        var sc = this.script();
        if (!sc) break;
        base = { k: x.t === '^' ? 'sup' : 'sub', base: base, exp: sc };
        continue;
      }
      break;
    }
    return base;
  };

  Parser.prototype.script = function () {
    var sign = null, p = this.peek();
    if (p && p.t === 'op' && (p.v === '-' || p.v === '+')) { sign = this.next().v; }
    var node;
    if (this.peek() && this.peek().t === '{') {
      this.next(); node = this.row('}'); this.eat('}');
    } else {
      node = this.atom();
    }
    if (!node) return null;
    if (sign) return { k: 'row', items: [{ k: 'op', v: sign }, node] };
    return node;
  };

  Parser.prototype.atom = function () {
    var x = this.peek();
    if (!x) return null;
    if (x.t === 'num') { this.i++; return { k: 'num', v: x.v }; }
    if (x.t === 'id') { this.i++; return this.ident(x.v); }
    if (x.t === '(') { this.i++; var r = this.row(')'); this.eat(')'); return { k: 'group', body: r }; }
    if (x.t === '{') { this.i++; var r2 = this.row('}'); this.eat('}'); return { k: 'group', body: r2 }; }
    if (x.t === '[') { return this.bracket(); }
    if (x.t === '|') {
      this.i++; var r3 = this.row('|'); this.eat('|');
      return { k: 'abs', body: r3 };
    }
    return null;
  };

  Parser.prototype.ident = function (name) {
    var low = name;
    if (GREEK[low]) return { k: 'greek', v: GREEK[low] };
    if (FUNCS[low]) {
      if (low === 'span' && this.peek() && this.peek().t === '{') {
        this.next(); var r = this.row('}'); this.eat('}');
        return { k: 'fnbrace', name: 'span', body: r };
      }
      if (this.peek() && this.peek().t === '(') {
        this.next(); var a = this.row(')'); this.eat(')');
        if (low === 'sqrt') return { k: 'sqrt', body: a };
        if (low === 'norm') return { k: 'abs', body: a, norm: true };
        return { k: 'fn', name: low, body: a };
      }
      return { k: 'text', v: low };
    }
    if (name.length === 1) return { k: 'var', v: name };
    return { k: 'seq', parts: name.split('').map(function (ch) {
      return GREEK[ch] ? { k: 'greek', v: GREEK[ch] } : { k: 'var', v: ch };
    }) };
  };

  Parser.prototype.bracket = function () {
    this.i++; // [
    if (this.peek() && this.peek().t === '[') {
      var rows = [];
      while (this.i < this.t.length) {
        if (!(this.peek() && this.peek().t === '[')) break;
        this.i++;
        var cells = [];
        while (this.i < this.t.length && this.peek().t !== ']') {
          var cell = this.row(']', true);
          cells.push(cell);
          if (this.peek() && this.peek().t === 'op' && this.peek().v === ',') this.i++;
          else break;
        }
        this.eat(']');
        rows.push(cells);
        if (this.peek() && this.peek().t === 'op' && this.peek().v === ',') this.i++;
        else break;
      }
      this.eat(']');
      return { k: 'matrix', rows: rows };
    }
    var body = this.row(']');
    this.eat(']');
    return { k: 'group', body: body };
  };

  function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  function opSp(v) { return v === ',' ? ', ' : (v === '=' ? ' = ' : (v.length > 1 ? ' ' + v + ' ' : v)); }

  function render(n) {
    if (!n) return '';
    switch (n.k) {
      case 'row': return n.items.map(render).join('');
      case 'num': return '<span class="m-num">' + esc(n.v) + '</span>';
      case 'var': return '<i class="m-var">' + esc(n.v) + '</i>';
      case 'greek': return '<i class="m-var">' + esc(n.v) + '</i>';
      case 'text': return '<span class="m-fn">' + esc(n.v) + '</span>';
      case 'op': return '<span class="m-op">' + esc(opSp(n.v)) + '</span>';
      case 'mul': return '<span class="m-op"> </span>';
      case 'seq': return n.parts.map(render).join('<span class="m-op"> </span>');
      case 'group': return '<span class="m-group">' + render(n.body) + '</span>';
      case 'fn': return '<span class="m-fn">' + esc(n.name) + '</span>' + render(n.body);
      case 'fnbrace': return '<span class="m-fn">' + esc(n.name) + '</span>' + render(n.body);
      case 'frac': return '<span class="m-frac"><span class="m-num-i">' + render(n.a) +
        '</span><span class="m-den">' + render(n.b) + '</span></span>';
      case 'sup': return '<span class="m-script">' + render(n.base) + '<sup>' + render(n.exp) + '</sup></span>';
      case 'sub': return '<span class="m-script">' + render(n.base) + '<sub>' + render(n.exp) + '</sub></span>';
      case 'sqrt': return '<span class="m-sqrt">√<span class="m-sqrt-b">' + render(n.body) + '</span></span>';
      case 'abs': return '<span class="m-abs">' + (n.norm ? '‖' : '|') + render(n.body) + (n.norm ? '‖' : '|') + '</span>';
      case 'matrix': {
        var h = '<span class="m-matrix"><table>';
        for (var r = 0; r < n.rows.length; r++) {
          h += '<tr>';
          for (var c = 0; c < n.rows[r].length; c++) h += '<td>' + render(n.rows[r][c]) + '</td>';
          h += '</tr>';
        }
        return h + '</table></span>';
      }
      default: return '';
    }
  }

  function renderMath(src) {
    try {
      var p = new Parser(tokenize(String(src || '')));
      return render(p.row());
    } catch (e) {
      return '<span class="m-err">' + esc(src) + '</span>';
    }
  }

  root.renderMath = renderMath;
  root.mathTokens = tokenize;
})(typeof window !== 'undefined' ? window : globalThis);
