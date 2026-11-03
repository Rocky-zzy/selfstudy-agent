# -*- coding: utf-8 -*-
"""题面相似度：用来挡住"换个壳的同一道题"。

字面相似度没用（P1 和某版生成题字面重合只有 0.19，但矩阵、目标向量、设问全一样）。
所以看两样东西：**数字多重集** + **概念词集合**。
"""
from __future__ import annotations

import re

KEYWORDS = ["子空间", "原像", "唯一", "附加", "线性方程", "核", "秩", "投影", "正交",
            "范数", "基", "维数", "仿射", "特征", "矩阵", "向量", "方程", "解集",
            "最小", "反例", "条件"]


def numbers(statement: str) -> dict[str, int]:
    """题面里出现的数字（多重集）。1/2 这种小整数也算，因为题目数据往往就靠它们辨认。"""
    out: dict[str, int] = {}
    for m in re.findall(r"-?\d+(?:\.\d+)?", statement or ""):
        out[m] = out.get(m, 0) + 1
    return out


def keywords(statement: str) -> set[str]:
    s = statement or ""
    return {k for k in KEYWORDS if k in s}


MATRIX_RE = __import__("re").compile(r"\\begin{(bmatrix|pmatrix)}(.*?)\\end{\1}", __import__("re").S)


def matrices(statement: str) -> set:
    """题面里的矩阵（逐项数字），用来认"同一组数据换了说法"。"""
    out = set()
    for m in MATRIX_RE.finditer(statement or ""):
        rows = []
        for row in m.group(2).split("\\\\"):
            nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", row)]
            if nums:
                rows.append(tuple(nums))
        # 太小的矩阵（如 2×1 的 [1,1]）到处都是，不算"同一组数据"
        if rows and len(rows) >= 2 and len(rows[0]) >= 2:
            out.add(tuple(rows))
    return out


def score(a: str, b: str) -> dict:
    na, nb = numbers(a), numbers(b)
    keys = set(na) | set(nb)
    inter = sum(min(na.get(k, 0), nb.get(k, 0)) for k in keys)
    union = sum(max(na.get(k, 0), nb.get(k, 0)) for k in keys) or 1
    num = inter / union
    ka, kb = keywords(a), keywords(b)
    kw = len(ka & kb) / (len(ka | kb) or 1)
    ma, mb = matrices(a), matrices(b)
    same_matrix = bool(ma & mb)
    s = 0.95 if same_matrix else max(num * 0.8, kw * 0.7)
    return {"numbers": round(num, 3), "keywords": round(kw, 3),
            "same_matrix": same_matrix, "score": round(s, 3)}


def bank_statements(db_path) -> list[dict]:
    import sqlite3
    c = sqlite3.connect(str(db_path))
    try:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute("select code, title, statement from questions")]
    finally:
        c.close()


def nearest(statement: str, bank: list[dict]) -> dict | None:
    best = None
    for q in bank:
        s = score(statement, q.get("statement") or "")
        if best is None or s["score"] > best["score"]:
            best = {"code": q.get("code"), "title": q.get("title"), **s}
    return best
