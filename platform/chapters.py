# -*- coding: utf-8 -*-
"""章节定义：来自 L01–L09 的知识图谱（data/graph/mathforai-L0x.json）。

三个层次，别混：
- CHAPTERS     九讲正课（L01–L09）：首页/练习区/出题向导都用它；
- SITE_CHAPTERS = CHAPTERS + MIX：MIX 是跨讲综合题的容器，只用于站点展示与查找；
- REGISTRY      chapters.get() 查找用：SITE_CHAPTERS 的字典。
"""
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
    "L04": dict(
        code="L04", en="Matrix Decomposition 1", cn="矩阵分解（一）",
        summary="特征值与特征向量、特征分解、SVD、低秩近似与 Cholesky——同一张矩阵的几种拆法。",
        accent="#7c3aed",
        key_points=["特征分解", "谱定理", "SVD 与低秩近似", "Cholesky"],
    ),
    "L05": dict(
        code="L05", en="Differential and Gradient", cn="微分与梯度",
        summary="导数、偏导、梯度、Jacobian、矩阵求导与泰勒展开——训练为什么需要梯度。",
        accent="#0891b2",
        key_points=["梯度与 Jacobian", "矩阵求导", "泰勒展开", "线性近似"],
    ),
    "L06": dict(
        code="L06", en="Backpropagation and Automatic Differentiation", cn="反向传播与自动微分",
        summary="误差项递归、权重/偏置梯度、训练五步、梯度消失与计算图上的自动微分。",
        accent="#dc2626",
        key_points=["误差项与递归", "权重/偏置梯度", "梯度消失", "自动微分"],
    ),
    "L07": dict(
        code="L07", en="Optimization", cn="优化",
        summary="梯度下降家族、动量与 SGD、约束优化与拉格朗日对偶、凸性、线性/二次规划。",
        accent="#ca8a04",
        key_points=["梯度下降家族", "对偶与弱/强对偶", "凸集与凸函数", "LP / QP"],
    ),
    "L08": dict(
        code="L08", en="Probability and Distributions", cn="概率与分布",
        summary="概率规则、期望/方差/协方差、独立性与高斯分布——模型输出的不确定性怎么描述。",
        accent="#0d9488",
        key_points=["乘积/求和法则", "期望与协方差", "独立与条件独立", "高斯分布与采样"],
    ),
    "L09": dict(
        code="L09", en="Information Theory", cn="信息论",
        summary="自信息、熵、互信息、交叉熵、KL/JS 与 Wasserstein 距离——损失函数从哪来。",
        accent="#4f46e5",
        key_points=["熵与互信息", "交叉熵与 KL", "JS 的饱和", "Wasserstein 距离"],
    ),
    "MIX": dict(
        code="MIX", en="Cross-topic Problems", cn="跨讲综合",
        summary="按复习主线选 2–4 个节点，把两讲以上的概念串成一道题：不是两道单讲题拼起来，而是必须借一个桥接关系。",
        accent="#9333ea",
        key_points=["跨讲主线", "桥接关系", "综合判断", "反向检验"],
    ),
}


def _en() -> bool:
    """英文界面？（只影响显示用的标题，中文开发版保持原样）"""
    try:
        import i18n
        return bool(i18n.EN)
    except Exception:
        return False


NODE_TITLES_ZH = {}


def _load_nodes(code: str) -> list[dict]:
    p = GRAPH_DIR / f"mathforai-{code}.json"
    if not p.exists():
        return []
    g = json.loads(p.read_text(encoding="utf-8"))
    nodes = [{"id": n["id"], "title": n["title"], "type": n.get("type", "concept"),
             "section": n.get("section", ""),
             "keywords": n.get("keywords") or [],
             "prerequisites": n.get("prerequisites") or [],
             "broader": n.get("broader"),
             "contrast": n.get("contrast") or [],
             "misconceptions": n.get("misconceptions") or [],
             "subgoals": [s.get("label") for s in (n.get("subgoals") or [])
                          if isinstance(s, dict) and s.get("label")]}
            for n in g.get("nodes", [])]
    NODE_TITLES_ZH.update((n["id"], n["title"]) for n in nodes)
    return _en_titles(nodes)


def _en_titles(nodes: list[dict]) -> list[dict]:
    """英文模式下把知识点标题换成英文（没有译文的沿用中文）。"""
    if not _en():
        return nodes
    try:
        import bank_en
    except Exception:
        return nodes
    for n in nodes:
        n["title"] = bank_en.node_title(n["id"]) or n["title"]
    return nodes


def _load_meta(code: str) -> dict:
    p = GRAPH_DIR / f"mathforai-{code}.json"
    if not p.exists():
        return {}
    g = json.loads(p.read_text(encoding="utf-8"))
    return {"pages": g.get("pages", []), "lecture_title": g.get("lecture_title", "")}


def _build(code: str) -> dict:
    c = dict(_META[code])
    c["nodes"] = _load_nodes(code)
    c["meta"] = _load_meta(code)
    c["node_count"] = len(c["nodes"])
    return c


CHAPTERS: list[dict] = [_build(code) for code in
                        ("L01", "L02", "L03", "L04", "L05", "L06", "L07", "L08", "L09")]
ALL_CHAPTERS = CHAPTERS          # 兼容旧名字：出题向导可选的九讲
MIX = _build("MIX")              # 跨讲综合题容器（无节点，题目按主线组织）
SITE_CHAPTERS: list[dict] = CHAPTERS + [MIX]

REGISTRY: dict[str, dict] = {c["code"]: c for c in SITE_CHAPTERS}
ALL_BY_CODE = {c["code"]: c for c in CHAPTERS}



# 英文界面（MATH_LANG=en）用的章节文案：标题用 en 字段，摘要与要点在这里
_EN_TEXT = {
    "L01": [
        "From groups and vector spaces to linear maps, matrix representation, rank and kernel/image, ending in affine spaces and affine maps — why Wx+b is not a linear map.",
        [
            "Linear maps",
            "Rank and kernel / image",
            "Change of basis",
            "Affine spaces and affine maps"
        ]
    ],
    "L02": [
        "The three norm axioms, inner products and positive definite matrices, norms induced by an inner product, distance and metrics — how “better” becomes comparable.",
        [
            "Three norm axioms",
            "Inner product and positive definite matrices",
            "Norms induced by an inner product",
            "Distance and metrics"
        ]
    ],
    "L03": [
        "Definition and matrix of a projection, closest point, Gram–Schmidt, affine projection and rotation — the nearest point, and where “preserves length” stops holding.",
        [
            "Projection and projection matrices",
            "Closest point (orthogonal residual)",
            "Gram–Schmidt",
            "Affine projection"
        ]
    ],
    "L04": [
        "Eigenvalues and eigenvectors, eigendecomposition, SVD, low-rank approximation and Cholesky — several ways to split the same matrix.",
        [
            "Eigendecomposition",
            "Spectral theorem",
            "SVD and low-rank approximation",
            "Cholesky"
        ]
    ],
    "L05": [
        "Derivatives, partial derivatives, gradients, Jacobians, matrix calculus and Taylor expansion — why training needs gradients.",
        [
            "Gradient and Jacobian",
            "Matrix calculus",
            "Taylor expansion",
            "Linear approximation"
        ]
    ],
    "L06": [
        "Error-term recursion, weight and bias gradients, the five training steps, vanishing gradients, and automatic differentiation on a computation graph.",
        [
            "Error terms and recursion",
            "Weight and bias gradients",
            "Vanishing gradients",
            "Automatic differentiation"
        ]
    ],
    "L07": [
        "The gradient descent family, momentum and SGD, constrained optimisation and Lagrangian duality, convexity, linear and quadratic programming.",
        [
            "Gradient descent family",
            "Duality and weak/strong duality",
            "Convex sets and convex functions",
            "LP / QP"
        ]
    ],
    "L08": [
        "Probability rules, expectation, variance and covariance, independence and the Gaussian distribution — how to describe the uncertainty of a model's output.",
        [
            "Product and sum rules",
            "Expectation and covariance",
            "Independence and conditional independence",
            "Gaussian distribution and sampling"
        ]
    ],
    "L09": [
        "Self-information, entropy, mutual information, cross-entropy, KL/JS divergence and Wasserstein distance — where loss functions come from.",
        [
            "Entropy and mutual information",
            "Cross-entropy and KL",
            "Saturation of JS",
            "Wasserstein distance"
        ]
    ],
    "MIX": [
        "Pick 2–4 nodes along a revision thread and tie concepts from two or more lectures into one question: not two single-lecture questions glued together, but one that needs a bridge between the lectures.",
        [
            "Cross-lecture thread",
            "Bridge between lectures",
            "Synthesis judgment",
            "Reverse check"
        ]
    ]
}


def _apply_en() -> None:
    """英文模式下把站点章节换成英文标题/摘要/要点（开发版不受影响）。"""
    try:
        import i18n
    except Exception:
        return
    if not i18n.EN:
        return
    for c in SITE_CHAPTERS:
        en = _EN_TEXT.get(c["code"])
        title = c.get("en") or c["cn"]
        c["cn"] = title
        c["en"] = ""          # 英文模式下标题已经是英文，副标题行不用再重复
        if en:
            c["summary"] = en[0]
            c["key_points"] = list(en[1])


# Preserve both labels before the legacy student locale projection.
CHAPTER_LABELS = {c["code"]: dict(cn=c["cn"], en=c.get("en") or c["cn"]) for c in SITE_CHAPTERS}
_apply_en()


def get(code: str) -> dict | None:
    return REGISTRY.get((code or "").upper())


def for_display(chapter: dict, english: bool) -> dict:
    """A teacher can switch the interface without changing the course's default language."""
    import bank_en
    code = chapter["code"]
    current = {**chapter, **_META[code]}
    if english:
        current.update(cn=CHAPTER_LABELS[code]["en"], en="")
        current["summary"], current["key_points"] = _EN_TEXT[code]
    current["nodes"] = [
        dict(n, title=(bank_en.node_title(n["id"]) if english else NODE_TITLES_ZH.get(n["id"])) or n["title"])
        for n in chapter["nodes"]
    ]
    return current


def node(chapter: str, node_id: str) -> dict | None:
    ch = get(chapter)
    if not ch:
        return None
    return next((n for n in ch.get("nodes") or [] if n["id"] == node_id), None)
