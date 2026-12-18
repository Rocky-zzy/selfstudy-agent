"""Extract electronic worksheets into teacher-editable, source-linked drafts."""
import io
from pathlib import PurePath
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

import fitz

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
NUMBERED = re.compile(r"^[ \t]*(?:第\s*)?([0-9]{1,3})\s*(?:题[：:、. ]*|[.．、)）:：]\s+|[、）．:：])(?=\D)")
MAX_BYTES = 12_000_000


def _math(node):
    if node is None:
        return ""
    tag = node.tag.removeprefix(M)
    if tag == "t":
        return node.text or ""
    if tag == "f":
        return r"\frac{" + _math(node.find(M + "num")) + "}{" + _math(node.find(M + "den")) + "}"
    if tag in ("sSup", "sSub", "sSubSup"):
        base = _math(node.find(M + "e"))
        for name, operator in (("sub", "_"), ("sup", "^")):
            part = node.find(M + name)
            if part is not None:
                base += operator + "{" + _math(part) + "}"
        return base
    if tag == "rad":
        degree = _math(node.find(M + "deg"))
        return r"\sqrt" + ("[" + degree + "]" if degree else "") + "{" + _math(node.find(M + "e")) + "}"
    if tag == "m":
        rows = [" & ".join(_math(cell) for cell in row.findall(M + "e"))
                for row in node.findall(M + "mr")]
        return r"\begin{matrix}" + r" \\ ".join(rows) + r"\end{matrix}"
    if tag == "d":
        return r"\left(" + _math(node.find(M + "e")) + r"\right)"
    return "".join(_math(child) for child in node if child is not None and not child.tag.endswith("Pr"))


def _word(raw):
    with ZipFile(io.BytesIO(raw)) as z:
        if z.getinfo("word/document.xml").file_size > MAX_BYTES:
            raise ValueError("Word 正文太大")
        root = ET.fromstring(z.read("word/document.xml"))
        numbering = any(entry.filename == "word/numbering.xml" for entry in z.infolist())
    result = []
    for index, paragraph in enumerate(root.iter(W + "p"), 1):
        def content(node):
            if node.tag == W + "t":
                return node.text or ""
            if node.tag == W + "oMath" or node.tag == M + "oMath":
                return "$" + _math(node) + "$"
            if node.tag == W + "drawing":
                return "〔核对原稿插图〕"
            if node.tag == W + "br":
                return "\n"
            return "".join(content(child) for child in node)

        line = content(paragraph)
        if line.strip():
            result.append((index, line))
    notes = ["请对照原 Word 核对公式、矩阵、表格、插图及小问。"]
    if numbering:
        notes.append("Word 自动编号可能未被提取。请核对分题。")
    return result, notes


def read(upload):
    name = PurePath(upload.filename.replace("\\", "/")).name[:200]
    raw = upload.stream.read(MAX_BYTES + 1)
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("请上传不超过 12 MB 的电子原稿")
    try:
        if name.lower().endswith(".docx"):
            lines, notes = _word(raw)
        elif name.lower().endswith(".pdf"):
            with fitz.open(stream=raw, filetype="pdf") as doc:
                if doc.needs_pass or len(doc) > 100:
                    raise ValueError("请选择无密码、最多 100 页的电子 PDF")
                lines = [(index, line) for index, page in enumerate(doc, 1)
                         for line in page.get_text(sort=True).splitlines() if line.strip()]
            notes = ["PDF 公式、表格或图片可能失去版式。请用原 PDF 对照。"]
        else:
            raise ValueError("请选择 DOCX 或可选中文字的 PDF")
    except (ValueError, BadZipFile, ET.ParseError, KeyError, AttributeError, fitz.FileDataError) as exc:
        raise ValueError(f"{name} 读取失败。{exc}") from None
    if not lines or not "".join(line for _, line in lines).strip():
        raise ValueError("未提取到文字。请选择电子原稿")
    if sum(len(line) for _, line in lines) > 160000:
        raise ValueError("试卷文字太多，请拆为多个文件")
    return name, raw, lines, notes


def split(lines):
    result = []
    for location, line in lines:
        match = NUMBERED.match(line)
        if match or not result:
            result.append({"number": match[1] if match else "", "start": location,
                           "end": location, "text": ""})
        chunk = result[-1]
        chunk["end"] = location
        chunk["text"] += ("\n" if chunk["text"] else "") + (line[match.end():] if match else line)
    return result
