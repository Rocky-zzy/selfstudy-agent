/* 受限数值解析：十进制/科学计数、括号、四则、sqrt(非负数)。
   不执行任意代码，不使用 eval/Function。无效输入返回 {ok:false,error}。 */
(function (root) {
  'use strict';

  var MAX_LEN = 200;
  var MAX_DEPTH = 32;
  var NUMBER_RE = /^(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?/;

  function fail(error) { return { ok: false, error: error }; }

  function parse(src) {
    if (typeof src !== 'string') return fail('数值格式无效');
    var text = src.trim();
    if (!text) return fail('没有填数');
    if (text.length > MAX_LEN) return fail('表达式太长或嵌套太深');

    var pos = 0;
    var depth = 0;

    function error(msg) { throw { numError: msg }; }
    function skip() {
      while (pos < text.length && /\s/.test(text.charAt(pos))) pos++;
    }
    function peek() { return text.charAt(pos); }

    function expr() {
      var v = term();
      for (;;) {
        skip();
        var c = peek();
        if (c !== '+' && c !== '-') return v;
        pos++;
        var rhs = term();
        v = c === '+' ? v + rhs : v - rhs;
        if (!isFinite(v)) error('结果不是有限数');
      }
    }

    function term() {
      var v = unary();
      for (;;) {
        skip();
        var c = peek();
        if (c !== '*' && c !== '/') return v;
        pos++;
        var rhs = unary();
        if (c === '/') {
          if (rhs === 0) error('除数不能为 0');
          v = v / rhs;
        } else {
          v = v * rhs;
        }
        if (!isFinite(v)) error('结果不是有限数');
      }
    }

    function unary() {
      skip();
      var c = peek();
      if (c === '+') { pos++; return unary(); }
      if (c === '-') { pos++; return -unary(); }
      return primary();
    }

    function primary() {
      skip();
      if (pos >= text.length) error('数值格式无效');
      if (depth >= MAX_DEPTH) error('表达式太长或嵌套太深');
      var c = peek();
      if (c === '(') {
        depth++; pos++;
        var v = expr();
        skip();
        if (peek() !== ')') error('括号不匹配');
        pos++; depth--;
        return v;
      }
      if (c === 's' && text.slice(pos, pos + 4) === 'sqrt') {
        pos += 4;
        skip();
        if (peek() !== '(') error('sqrt 后要接括号');
        depth++; pos++;
        var a = expr();
        skip();
        if (peek() !== ')') error('括号不匹配');
        pos++; depth--;
        if (a < 0) error('sqrt 内不能为负');
        return Math.sqrt(a);
      }
      // 兼容 LaTeX 写法 \sqrt{2} 与 Unicode 根号 √2 / √(2)
      if (c === '√' || (c === '\\' && text.slice(pos, pos + 5) === '\\sqrt')) {
        pos += (c === '√') ? 1 : 5;
        skip();
        var av;
        if (peek() === '{') {
          depth++; pos++;
          av = expr();
          skip();
          if (peek() !== '}') error('根号花括号不匹配');
          pos++; depth--;
        } else if (peek() === '(') {
          depth++; pos++;
          av = expr();
          skip();
          if (peek() !== ')') error('括号不匹配');
          pos++; depth--;
        } else {
          av = primary();
        }
        if (av < 0) error('sqrt 内不能为负');
        return Math.sqrt(av);
      }
      // 兼容 \frac{1}{3}
      if (c === '\\' && text.slice(pos, pos + 5) === '\\frac') {
        pos += 5;
        skip();
        if (peek() !== '{') error('frac 后要接两个花括号');
        depth++; pos++;
        var num = expr();
        skip();
        if (peek() !== '}') error('frac 分子花括号不匹配');
        pos++; depth--;
        skip();
        if (peek() !== '{') error('frac 后要接两个花括号');
        depth++; pos++;
        var den = expr();
        skip();
        if (peek() !== '}') error('frac 分母花括号不匹配');
        pos++; depth--;
        if (den === 0) error('除数不能为 0');
        return num / den;
      }
      var m = text.slice(pos).match(NUMBER_RE);
      if (!m) error('数值格式无效');
      pos += m[0].length;
      var n = Number(m[0]);
      if (!isFinite(n)) error('结果不是有限数');
      return n;
    }

    try {
      var value = expr();
      skip();
      if (pos !== text.length) return fail('数值格式无效');
      if (!isFinite(value)) return fail('结果不是有限数');
      return { ok: true, value: value };
    } catch (e) {
      if (e && e.numError) return fail(e.numError);
      return fail('数值格式无效');
    }
  }

  root.MathNumber = { parse: parse, maxLen: MAX_LEN, maxDepth: MAX_DEPTH };
  if (typeof module !== 'undefined' && module.exports) module.exports = root.MathNumber;
})(typeof window !== 'undefined' ? window : globalThis);
