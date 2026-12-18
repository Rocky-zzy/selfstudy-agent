# -*- coding: utf-8 -*-
"""极简 markdown 渲染（不引第三方库）：标题 / 有序无序列表 / 表格 / 代码块 / 粗体 / 行内代码 / 链接 / 引用。"""
from __future__ import annotations

import html
import re

BT = chr(96)

# 在 Markdown 处理上下标、强调和表格之前保护 TeX。
MATH = (r"(?<!\\)(?:\$\$(?!\$).+?(?<!\\)\$\$(?!\$)|\\\[.+?(?<!\\)\\\]"
        r"|\\\(.+?(?<!\\)\\\)|\$(?!\$).+?(?<!\\)\$(?!\$))")
INLINE_SPAN = re.compile(r"\x60[^\x60\n]+\x60|" + MATH, re.S)
BLOCK_SPAN = re.compile(r"^ *\x60{3}[^\n]*\n.*?(?:^ *\x60{3}[^\n]*(?=\n|$)|\Z)|" + INLINE_SPAN.pattern,
                        re.M | re.S)


def _inline(t: str) -> str:
    keep: list[str] = []

    def _hold(m):
        span = m.group(0)
        keep.append('<code>' + html.escape(span[1:-1]) + '</code>' if span.startswith(BT) else html.escape(span))
        return "\x00%d\x00" % (len(keep) - 1)

    t = INLINE_SPAN.sub(_hold, t)
    t = html.escape(t)
    # 下标 / 上标：e_A / x_0 / B^{T}
    t = re.sub(r"_\{([^}]+)\}", r"<sub>\1</sub>", t)
    t = re.sub(r"_([A-Za-z0-9α-ωΑ-Ω])", r"<sub>\1</sub>", t)
    t = re.sub(r"\^\{([^}]+)\}", r"<sup>\1</sup>", t)
    t = re.sub(r"\^([A-Za-z0-9])", r"<sup>\1</sup>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", t)
    t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', t)
    for i, s in enumerate(keep):
        t = t.replace("\x00%d\x00" % i, s)
    return t


def _flatten_math(t: str) -> str:
    """Markdown 按行解析，含换行的公式须保留在同一文本节点。"""
    return BLOCK_SPAN.sub(
        lambda m: m[0] if m[0].lstrip().startswith(BT) else re.sub(r"\s*\n\s*", " ", m[0]), t)


def _split_row(line: str) -> list[str]:
    """按 | 切表格单元格，但不切 $...$ / \\(...\\) 里的 |（如 |x|）。"""
    s = (line or "").strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    cells, buf = [], []
    spans = {m.start(): m.end() for m in INLINE_SPAN.finditer(s)}
    i = 0
    while i < len(s):
        end = spans.get(i)
        if end is not None:
            buf.append(s[i:end])
            i = end
            continue
        ch = s[i]
        if ch == "\\" and i + 1 < len(s):
            buf.append(ch); buf.append(s[i + 1]); i += 2; continue
        if ch == "|":
            cells.append("".join(buf).strip()); buf = []; i += 1; continue
        buf.append(ch); i += 1
    cells.append("".join(buf).strip())
    return cells


def _is_table_sep(line: str) -> bool:
    core = (line or "").strip().strip("|").strip()
    if not core or "|" not in core:
        return False
    for c in core.split("|"):
        c = c.strip()
        if not c or c.strip(":") and not all(ch == "-" for ch in c.strip(":")):
            return False
        if c.strip(":") == "":
            return False
    return True


def render(text: str, *, draft_prose: bool = False) -> str:
    text = _flatten_math(text or "")
    out: list[str] = []
    in_code = in_ul = in_ol = in_quote = in_table = False
    table_rows: list[list[str]] = []
    table_head = False

    def flush_table() -> None:
        nonlocal in_table, table_rows, table_head
        if not in_table:
            return
        out.append('<div class="md-table"><table>')
        if table_rows:
            if table_head:
                out.append('<thead><tr>' + "".join("<th>" + c + "</th>" for c in table_rows[0]) + '</tr></thead>')
                body = table_rows[1:]
                if body:
                    out.append('<tbody>' + "".join(
                        "<tr>" + "".join("<td>" + c + "</td>" for c in row) + "</tr>" for row in body
                    ) + '</tbody>')
            else:
                out.append('<tbody>' + "".join(
                    "<tr>" + "".join("<td>" + c + "</td>" for c in row) + "</tr>" for row in table_rows
                ) + '</tbody>')
        out.append('</table></div>')
        in_table = False
        table_rows = []
        table_head = False

    def close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    for raw in (text or "").splitlines():
        line = raw.rstrip()

        if line.lstrip().startswith(BT * 3):
            close_lists()
            out.append("</pre>" if in_code else "<pre>")
            in_code = not in_code
            continue
        if in_code:
            out.append(html.escape(raw))
            continue
        if draft_prose:
            line = line.lstrip()

        if not line.strip():
            close_lists()
            if in_quote:
                out.append("</blockquote>")
                in_quote = False
            flush_table()
            continue

        m = re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            close_lists()
            if in_quote:
                out.append("</blockquote>")
                in_quote = False
            lvl = len(m.group(1)) + 1
            out.append("<h%d>%s</h%d>" % (lvl, _inline(m.group(2)), lvl))
            continue

        if line.startswith(">"):
            close_lists()
            if not in_quote:
                out.append("<blockquote>")
                in_quote = True
            out.append("<p>" + _inline(line.lstrip("> ").strip()) + "</p>")
            continue

        if line.strip().startswith("|") and line.strip().endswith("|"):
            close_lists()
            if _is_table_sep(line):
                if in_table:
                    table_head = True
                continue
            if not in_table:
                in_table = True
                table_rows = []
                table_head = False
            table_rows.append([_inline(c) for c in _split_row(line)])
            continue

        flush_table()

        if line.lstrip().startswith(("- ", "* ")):
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append("<li>" + _inline(line.lstrip()[2:]) + "</li>")
            continue

        mo = re.match(r"^\s*(\d+)\.\s+(.*)", line)
        if mo:
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            out.append("<li>" + _inline(mo.group(2)) + "</li>")
            continue

        if line.startswith("    "):
            close_lists()
            out.append('<pre class="block">' + html.escape(line[4:]) + "</pre>")
            continue

        close_lists()
        # 纯公式行（无中文、含等号或矩阵括号）单独成块，避免和正文混在一起
        is_formula = (not draft_prose
                      and not re.search(r"[\u4e00-\u9fff]", line)
                      and len(line) < 170
                      and ("=" in line or line.lstrip().startswith(("[[", "[", "(")))) 
        cls = ' class="formula"' if is_formula else ""
        out.append("<p" + cls + ">" + _inline(line) + "</p>")

    close_lists()
    if in_quote:
        out.append("</blockquote>")
    flush_table()
    if in_code:
        out.append("</pre>")
    return "\n".join(out)
