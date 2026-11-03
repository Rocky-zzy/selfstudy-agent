# -*- coding: utf-8 -*-
"""把 ABC深入脑暴_20260928.md 忠实转成排版良好的中文 A4 PDF（ReportLab）。"""
import re
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                                HRFlowable, CondPageBreak)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

SRC = r"C:\Users\27059\Desktop\数据采集思路\自学Agent数据采集方案_V2_20260930.md"
OUT = r"C:\Users\27059\Desktop\数据采集思路\自学Agent数据采集方案_V2_20261007.pdf"

pdfmetrics.registerFont(TTFont("MSYH", r"C:\Windows\Fonts\msyh.ttc", subfontIndex=0))
pdfmetrics.registerFont(TTFont("MSYHBD", r"C:\Windows\Fonts\msyhbd.ttc", subfontIndex=0))
pdfmetrics.registerFont(TTFont("CONSOLAS", r"C:\Windows\Fonts\consola.ttf"))
pdfmetrics.registerFontFamily("MSYH", normal="MSYH", bold="MSYHBD", italic="MSYH", boldItalic="MSYHBD")

TEXT = colors.HexColor("#1F2937")
PRI = colors.HexColor("#0F5E68")
TINT = colors.HexColor("#EAF3F4")
MUT = colors.HexColor("#64748B")
GRID = colors.HexColor("#C9D6D9")

PAGE_W, PAGE_H = A4
MARG = 54
AVAIL = PAGE_W - 2 * MARG

S_TITLE = ParagraphStyle("t", fontName="MSYHBD", fontSize=19, leading=28, textColor=PRI, spaceAfter=4)
S_H2 = ParagraphStyle("h2", fontName="MSYHBD", fontSize=14, leading=21, textColor=PRI, spaceBefore=16, spaceAfter=7)
S_H3 = ParagraphStyle("h3", fontName="MSYHBD", fontSize=11.5, leading=17, textColor=TEXT, spaceBefore=11, spaceAfter=5)
S_BODY = ParagraphStyle("b", fontName="MSYH", fontSize=10.5, leading=17.5, textColor=TEXT,
                        alignment=TA_JUSTIFY, wordWrap="CJK", spaceAfter=6)
S_QUOTE = ParagraphStyle("q", parent=S_BODY, fontSize=9.8, leading=16.5, textColor=colors.HexColor("#33505C"),
                         backColor=TINT, borderPadding=(7, 10, 7, 10), borderColor=GRID, borderWidth=0.6,
                         spaceBefore=4, spaceAfter=4)
S_LI = ParagraphStyle("li", parent=S_BODY, leftIndent=16, firstLineIndent=0, spaceAfter=4)
S_CELL = ParagraphStyle("c", fontName="MSYH", fontSize=9.3, leading=14, textColor=TEXT, wordWrap="CJK")
S_CELL_HD = ParagraphStyle("ch", fontName="MSYHBD", fontSize=9.6, leading=14, textColor=PRI, wordWrap="CJK")
S_CODE = ParagraphStyle("code", fontName="MSYH", fontSize=8.8, leading=14.5,
                        textColor=colors.HexColor("#22424E"), wordWrap="CJK")

def inline(t: str) -> str:
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`([^`]+)`", r'<font face="CONSOLAS" color="#0B464D">\1</font>', t)
    t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 <font size=8.5 color='#64748B'>(\2)</font>", t)
    return t

def make_table(rows):
    header = rows[0]
    body = rows[1:]
    ncol = len(header)
    weights = []
    for c in range(ncol):
        w = max([len(re.sub(r"\*\*|`", "", r[c])) for r in rows if c < len(r)] + [4])
        weights.append(max(min(w, 42), 5))
    tot = sum(weights)
    widths = [max(AVAIL * w / tot, 52) for w in weights]
    k = AVAIL / sum(widths)
    widths = [w * k for w in widths]
    data = [[Paragraph(inline(c), S_CELL_HD) for c in header]]
    for r in body:
        r = r + [""] * (ncol - len(r))
        data.append([Paragraph(inline(c), S_CELL) for c in r[:ncol]])
    tb = Table(data, colWidths=widths, repeatRows=1, hAlign="CENTER")
    tb.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), TINT),
        ("GRID", (0, 0), (-1, -1), 0.5, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return tb

def make_code_block(code_lines):
    rows = []
    for ln in code_lines:
        t = ln.rstrip()
        t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        t = re.sub(r"  +", lambda m: "\u00A0" * len(m.group(0)), t)
        if not t.strip():
            t = "\u00A0"
        rows.append([Paragraph(t, S_CODE)])
    tb = Table(rows, colWidths=[AVAIL])
    tb.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F2F7F8")),
        ("BOX", (0, 0), (-1, -1), 0.5, GRID),
        ("LINEAFTER", (0, 0), (-1, -1), 0, GRID),
        ("TOPPADDING", (0, 0), (-1, -1), 0.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    return tb

def parse(lines):
    story, i, n = [], 0, len(lines)
    para_buf, quote_buf = [], []

    def flush_para():
        if para_buf:
            story.append(Paragraph(inline(" ".join(para_buf)), S_BODY))
            para_buf.clear()

    def flush_quote():
        if quote_buf:
            story.append(Paragraph("<br/>".join(inline(q) for q in quote_buf), S_QUOTE))
            story.append(Spacer(1, 6))
            quote_buf.clear()

    while i < n:
        ln = lines[i].rstrip("\n")
        s = ln.strip()
        if s.startswith("```"):
            flush_para(); flush_quote()
            i += 1
            code = []
            while i < n and not lines[i].strip().startswith("```"):
                code.append(lines[i].rstrip("\n").replace("\t", "    "))
                i += 1
            i += 1
            story.append(Spacer(1, 4))
            story.append(make_code_block(code))
            story.append(Spacer(1, 8))
            continue
        if s.startswith("|"):
            flush_para(); flush_quote()
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                story.append(Spacer(1, 3))
                story.append(make_table(rows))
                story.append(Spacer(1, 8))
            continue
        if s.startswith(">"):
            flush_para()
            quote_buf.append(s.lstrip("> ").strip())
            i += 1
            continue
        flush_quote()
        if s == "---" or s == "***":
            flush_para()
            story.append(Spacer(1, 4))
            story.append(HRFlowable(width="100%", thickness=0.6, color=GRID, spaceBefore=4, spaceAfter=8))
        elif s.startswith("### "):
            flush_para()
            story.append(CondPageBreak(100))
            story.append(Paragraph(inline(s[4:]), S_H3))
        elif s.startswith("## "):
            flush_para()
            story.append(CondPageBreak(150))
            story.append(Paragraph(inline(s[3:]), S_H2))
        elif s.startswith("# "):
            flush_para()
            story.append(Paragraph(inline(s[2:]), S_TITLE))
            story.append(HRFlowable(width="100%", thickness=1.1, color=PRI, spaceBefore=5, spaceAfter=10))
        elif re.match(r"^-\s+", s):
            flush_para()
            story.append(Paragraph("• " + inline(re.sub(r"^-\s+", "", s)), S_LI))
        elif re.match(r"^\d+\.\s+", s):
            flush_para()
            m = re.match(r"^(\d+)\.\s+(.*)$", s)
            story.append(Paragraph(f"<b>{m.group(1)}.</b> " + inline(m.group(2)), S_LI))
        elif s == "":
            flush_para()
        else:
            para_buf.append(s)
        i += 1
    flush_para(); flush_quote()
    return story

with open(SRC, encoding="utf-8") as f:
    lines = f.readlines()
story = parse(lines)

def footer(canv, doc):
    canv.saveState()
    canv.setFont("MSYH", 8.5)
    canv.setFillColor(MUT)
    canv.drawCentredString(PAGE_W / 2, 30, f"- {canv.getPageNumber()} -")
    canv.restoreState()

doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=MARG, rightMargin=MARG,
                        topMargin=56, bottomMargin=52,
                        title="自学 Agent 数据采集设计方案 V2", author="Z.ai",
                        subject="自学 Agent 数据采集设计 · 方案文档 V2.2", creator="Z.ai PDF Skill")
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print("PDF_DONE")
