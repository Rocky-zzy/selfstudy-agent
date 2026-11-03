# -*- coding: utf-8 -*-
"""章节定义：来自 L01–L03 的知识图谱（data/graph/mathforai-L0x.json）。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GRAPH_DIR = ROOT / "data" / "graph"

_META = {
    "L01": dict(
        code="L01", en="Affine Spaces", cn="仿射空间",
        summary="从群与向量空间出发，讲线性映射与矩阵表示、秩与核/像，最后落到仿射空间与仿射映射——Wx+b 为什么不是线性映射。",
        accent="#0f766e",
        key_points=["线性映射", "秩与核 / 像", "基变换", "仿射空间与仿射映射"],
    ),
    "L02": dict(
        code="L02", en="Norm, Inner Product and Positive Definite", cn="范数、内积与正定",
        summary="范数的三条公理、内积与正定矩阵、由内积诱导的范数、距离与度量——「更好」如何变成一个可比较的量。",
        accent="#b45309",
        key_points=["范数三公理", "内积与正定矩阵", "内积诱导的范数", "距离与度量"],
    ),
    "L03": dict(
        code="L03", en="Projection of Vector", cn="向量的投影",
        summary="投影的定义与矩阵、最近点、Gram–Schmidt、仿射投影与旋转——最近的点，以及「保持长度」的边界。",
        accent="#4338ca",
        key_points=["投影与投影矩阵", "最近点（残差正交）", "Gram–Schmidt", "仿射投影"],
    ),
}


def _load_nodes(code: str) -> list[dict]:
    p = GRAPH_DIR / f"mathforai-{code}.json"
    if not p.exists():
        return []
    g = json.loads(p.read_text(encoding="utf-8"))
    return [{"id": n["id"], "title": n["title"], "type": n.get("type", "concept")}
            for n in g.get("nodes", [])]


def _load_meta(code: str) -> dict:
    p = GRAPH_DIR / f"mathforai-{code}.json"
    if not p.exists():
        return {}
    g = json.loads(p.read_text(encoding="utf-8"))
    return {"pages": g.get("pages", []), "lecture_title": g.get("lecture_title", "")}


CHAPTERS: list[dict] = []
for _code in ("L01", "L02", "L03"):
    _c = dict(_META[_code])
    _c["nodes"] = _load_nodes(_code)
    _c["meta"] = _load_meta(_code)
    _c["node_count"] = len(_c["nodes"])
    CHAPTERS.append(_c)

BY_CODE = {c["code"]: c for c in CHAPTERS}


def get(code: str) -> dict | None:
    return BY_CODE.get((code or "").upper())
