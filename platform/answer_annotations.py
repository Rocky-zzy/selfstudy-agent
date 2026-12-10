"""Locate grading evidence in the submitted answer before rendering math."""
from __future__ import annotations

import re


_MATH = re.compile(r"(⟦[\s\S]*?⟧|\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|"
                   r"\\\([^\n]*?\\\)|\$[^$\n]+?\$)")
_SENTENCE_END = re.compile(r"\n|[。！？；!?;]|[.](?=\s|$)")
MAX_CONTEXT = 260


def _tokens(text):
    for i, raw in enumerate(_MATH.split(text)):
        if not raw:
            continue
        if i % 2:
            display = raw.startswith(("$$", r"\["))
            width = 2 if display or raw.startswith(r"\(") else 1
            yield {"raw": raw, "tex": raw[width:-width], "display": display}
        else:
            yield {"raw": raw}


def _paragraphs(blocks, text):
    rows = blocks.get("blocks") if isinstance(blocks, dict) else None
    if not isinstance(rows, list) or not rows:
        return [{"display": False, "tokens": list(_tokens(line))} for line in text.splitlines()]
    out = []
    for block in rows:
        if not isinstance(block, dict):
            continue
        display = block.get("t") == "math"
        tokens = []
        plain = ""
        kids = block.get("kids")
        for piece in [block] if display else (kids if isinstance(kids, list) else []):
            if not isinstance(piece, dict):
                continue
            if piece.get("t") != "math":
                plain += str(piece.get("s") or "")
                continue
            tokens.extend(_tokens(plain))
            plain = ""
            tex = str(piece.get("tex", piece.get("src")) or "")
            tokens.append({"raw": "⟦" + tex + "⟧", "tex": tex, "display": display})
        tokens.extend(_tokens(plain))
        out.append({"display": display, "tokens": tokens})
    return out


def _locate(text, masked, quote, formulas):
    matches = list(re.finditer(r"\s+".join(map(re.escape, quote.split())), text))
    if len(matches) != 1:
        return None
    start, end = matches[0].span()
    for left, right in formulas:
        if left < start < right:
            start = left
        if left < end < right:
            end = right
    # Put short historical excerpts back into the statement they point to.
    # The surrounding words remain a display aid, separate from the stored quote.
    if end - start < 32:
        left = max((m.end() for m in _SENTENCE_END.finditer(masked, 0, start)), default=0)
        boundary = _SENTENCE_END.search(masked, end - 1)
        right = (boundary.start() if boundary.group() == "\n" else boundary.end()) if boundary else len(text)
        right = max(end, right)
        if right - left <= MAX_CONTEXT:
            start, end = left, right
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def build_answer_view(blocks, text, annotations):
    paragraphs = _paragraphs(blocks, text)
    display_text, masked, formulas = "", "", []
    for i, paragraph in enumerate(paragraphs):
        if i:
            display_text += "\n"
            masked += "\n"
        for token in paragraph["tokens"]:
            start = len(display_text)
            display_text += token["raw"]
            token["offset"] = start
            if "tex" in token:
                formulas.append((start, len(display_text)))
                masked += " " * len(token["raw"])
            else:
                masked += token["raw"]
    locations, notes = [], []
    for index, annotation in enumerate(annotations):
        quote = annotation["quote"]
        span = _locate(display_text, masked, quote, formulas)
        if span:
            start, end = span
            excerpt = display_text[start:end]
            locations.append((start, end, index))
        else:
            excerpt = quote
        notes.append({**annotation, "excerpt": excerpt, "located": bool(span),
                      "expanded": bool(span and excerpt != quote)})
    for paragraph in paragraphs:
        pieces = []
        for token in paragraph.pop("tokens"):
            start = token.pop("offset")
            end = start + len(token["raw"])
            cuts = {start, end}
            if "tex" not in token:
                for left, right, _ in locations:
                    cuts.update(x for x in (left, right) if start < x < end)
            cuts = sorted(cuts)
            for left, right in zip(cuts, cuts[1:]):
                indexes = [i for s, e, i in locations if s < right and left < e]
                markers = [i for _, e, i in locations if left < e <= right]
                pieces.append({**token, "raw": token["raw"][left - start:right - start],
                               "indexes": indexes, "markers": markers})
        paragraph["pieces"] = pieces
    return paragraphs, notes
