# -*- coding: utf-8 -*-
"""极简 markdown 渲染（不引第三方库）：标题 / 有序无序列表 / 表格 / 代码块 / 粗体 / 行内代码 / 链接 / 引用。"""
from __future__ import annotations

import html
import re

BT = chr(96)

# 数学片段先"冻结"再处理：$...$ / $$...$$ 原样输出，交给浏览器端的 KaTeX。
MATH_RE = re.compile(r"\$\$(.+?)\$\$|\$(.+?)\$", re.S)


def _inline(t: str) -> str:
    keep: list[str] = []

    def _hold(m):
        keep.append(m.group(0))
        return "\x00%d\x00" % (len(keep) - 1)

    t = MATH_RE.sub(_hold, t)
    t = html.escape(t)
    t = re.sub(BT + "([^" + BT + "]+)" + BT, r"<code>\1</code>", t)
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


def render(text: str) -> str:
    out: list[str] = []
    in_code = in_ul = in_ol = in_quote = in_table = False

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

        if line.startswith(BT * 3):
            close_lists()
            out.append("</pre>" if in_code else "<pre>")
            in_code = not in_code
            continue
        if in_code:
            out.append(html.escape(raw))
            continue

        if not line.strip():
            close_lists()
            if in_quote:
                out.append("</blockquote>")
                in_quote = False
            if in_table:
                out.append("</div>")
                in_table = False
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
            if "---" in line:
                continue
            if not in_table:
                out.append('<div class="md-table">')
                in_table = True
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            out.append('<div class="md-row">' + "".join("<span>" + _inline(c) + "</span>" for c in cells) + "</div>")
            continue

        if in_table:
            out.append("</div>")
            in_table = False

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
        is_formula = (not re.search(r"[\u4e00-\u9fff]", line)
                      and len(line) < 170
                      and ("=" in line or line.lstrip().startswith(("[[", "[", "(")))) 
        cls = ' class="formula"' if is_formula else ""
        out.append("<p" + cls + ">" + _inline(line) + "</p>")

    close_lists()
    if in_quote:
        out.append("</blockquote>")
    if in_table:
        out.append("</div>")
    if in_code:
        out.append("</pre>")
    return "\n".join(out)
