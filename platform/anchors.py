# -*- coding: utf-8 -*-
"""每题锚点的定义与判定。

锚点 = 本题必须交出的具体对象（题面本来就要求），只要求对象、不要求过程。
判定全部机械可做；判不了的字段留 detail='需教师复核'。
"""
from __future__ import annotations

TOL = 1e-6

# ---------------------------------------------------------------- 定义
SPEC: dict[str, list[dict]] = {
    "P1": [
        {"key": "k1", "type": "vectors", "dim": 3, "min": 2, "max": 4,
         "label": "能产生 y = (1, 2) 的输入",
         "hint": "填两个不同的具体向量，它们都要真的映到 (1, 2)"},
        {"key": "k2", "type": "text", "maxlen": 140,
         "label": "让恢复唯一的方案",
         "hint": "加一个什么条件，满足它的输入就只剩一个"},
    ],
    "P2": [
        {"key": "k1", "type": "text", "maxlen": 60,
         "label": "判断一成立的条件", "hint": "写成等式或一句话"},
        {"key": "k2", "type": "text", "maxlen": 60,
         "label": "判断二成立的条件", "hint": "写成等式或一句话"},
        {"key": "k3", "type": "text", "maxlen": 160,
         "label": "你给的一个反例", "hint": "给一个具体的矩阵或向量"},
    ],
    "P3": [
        {"key": "k1", "type": "matrix", "rows": 2, "cols": 2,
         "label": "Â", "hint": "填数字"},
        {"key": "k2", "type": "vectors", "dim": 2, "min": 3, "max": 3,
         "label": "验证用的 z 与两条路径的结果", "hint": "依次填 z、原坐标路径、新坐标路径，共 3 个向量"},
    ],
    "P4": [
        {"key": "k1", "type": "vector", "dim": 2,
         "label": "你否定 ρ=1 的依据（一个具体 e）", "hint": "填一个非零误差向量"},
        {"key": "k2", "type": "number",
         "label": "你选的 ρ", "hint": "在业务区间内选一个"},
        {"key": "k3", "type": "numbers", "count": 2, "labels": ["s(eA)", "s(eB)"],
         "label": "两个模型的评分", "hint": "按你选的 ρ 算"},
    ],
    "P5": [
        {"key": "k1", "type": "vector", "dim": 3, "label": "投影 p", "hint": "填结果"},
        {"key": "k2", "type": "vector", "dim": 3, "label": "残差 r", "hint": "填结果"},
    ],
    "P6": [
        {"key": "k1", "type": "vectors", "dim": 3, "min": 2, "max": 3,
         "label": "原始向量组的标准正交基", "hint": "按列填每个基向量（允许差一个正负号）"},
        {"key": "k2", "type": "vector", "dim": 3,
         "label": "替换后新增的基向量", "hint": "只填新增的那个"},
        {"key": "k3", "type": "ints", "count": 2, "labels": ["原维数", "新维数"],
         "label": "维数变化", "hint": "两个整数"},
    ],
}


def spec_of(code: str) -> list[dict]:
    return SPEC.get(code, [])


# ---------------------------------------------------------------- 小工具
def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _vec(v) -> list[float] | None:
    if not isinstance(v, list):
        return None
    out = []
    for x in v:
        f = _num(x)
        if f is None:
            return None
        out.append(f)
    return out or None


def _mat(m) -> list[list[float]] | None:
    if not isinstance(m, list):
        return None
    rows = []
    for r in m:
        rv = _vec(r)
        if rv is None:
            return None
        rows.append(rv)
    return rows or None


def _close(a: float, b: float, tol: float = TOL) -> bool:
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _norm(a) -> float:
    return _dot(a, a) ** 0.5


def _matvec(M, v):
    return [_dot(row, v) for row in M]


def _matmul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(len(B))) for j in range(len(B[0]))]
            for i in range(len(A))]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _mat_inv2(M):
    (a, b), (c, d) = M
    det = a * d - b * c
    if abs(det) < 1e-12:
        return None
    return [[d / det, -b / det], [-c / det, a / det]]


def _ok(detail: str = "") -> dict:
    return {"ok": True, "detail": detail}


def _bad(detail: str) -> dict:
    return {"ok": False, "detail": detail}


def _manual(detail: str) -> dict:
    return {"ok": None, "detail": detail}


def _num_match(text: str) -> list[float]:
    out, cur = [], ""
    for ch in (text or ""):
        if ch.isdigit() or ch in ".-":
            cur += ch
        else:
            if cur:
                f = _num(cur)
                if f is not None:
                    out.append(f)
                cur = ""
    if cur:
        f = _num(cur)
        if f is not None:
            out.append(f)
    return out


# ---------------------------------------------------------------- 逐题判定
def _p1(a: dict) -> dict:
    res = {}
    vecs = [_vec(v) for v in (a.get("k1") or [])]
    vecs = [v for v in vecs if v and len(v) == 3]
    W = [[1.0, 2.0, 3.0], [2.0, 4.0, 6.0]]
    target = [1.0, 2.0]
    if not vecs:
        res["k1"] = _bad("没有填向量")
    elif len(vecs) < 2:
        res["k1"] = _bad("需要至少两个不同的输入")
    elif len({tuple(round(x, 6) for x in v) for v in vecs}) < 2:
        res["k1"] = _bad("两个输入不能相同")
    elif all(all(_close(_matvec(W, v)[i], target[i]) for i in range(2)) for v in vecs):
        res["k1"] = _ok("这些输入确实都映到 (1, 2)")
    else:
        res["k1"] = _bad("有输入没有映到 (1, 2)")
    t = (a.get("k2") or "").strip()
    if not t:
        res["k2"] = _bad("没有填")
    elif any(w in t for w in ("行空间", "两个", "独立", "正交", "x2", "x3")):
        res["k2"] = _manual("看起来指向行空间或两个独立条件，需教师确认")
    else:
        res["k2"] = _manual("需教师复核：这个条件是否真能把输入唯一确定")
    return res


def _p2(a: dict) -> dict:
    res = {}
    t1 = (a.get("k1") or "").replace(" ", "")
    if not t1:
        res["k1"] = _bad("没有填")
    elif ("b=0" in t1) or ("b为零" in t1) or ("零向量" in t1 and "b" in t1) or ("b是零" in t1):
        res["k1"] = _ok("条件写对了")
    else:
        res["k1"] = _bad("条件应当是 b = 0（b 是零向量）")
    t2 = (a.get("k2") or "").replace(" ", "")
    if not t2:
        res["k2"] = _bad("没有填")
    elif ("x0∈U" in t2) or ("x_0∈U" in t2) or ("在U中" in t2) or ("属于U" in t2) or ("x0在" in t2 and "U" in t2):
        res["k2"] = _ok("条件写对了")
    else:
        res["k2"] = _bad("条件应当是 x₀ ∈ U")
    t3 = (a.get("k3") or "")
    res["k3"] = _ok("已填具体例子") if any(ch.isdigit() for ch in t3) else _manual("没看到具体数值，需教师复核")
    return res


def _p3(a: dict) -> dict:
    res = {}
    M = _mat(a.get("k1"))
    target = [[2.0, 3.0], [-1.0, -1.0]]
    if not M or len(M) != 2 or any(len(r) != 2 for r in M):
        res["k1"] = _bad("矩阵没填完整")
    elif all(_close(M[i][j], target[i][j]) for i in range(2) for j in range(2)):
        res["k1"] = _ok("与 T⁻¹AS 一致")
    else:
        res["k1"] = _bad("与 T⁻¹AS 不一致")
    vecs = [_vec(v) for v in (a.get("k2") or [])]
    vecs = [v for v in vecs if v and len(v) == 2]
    if len(vecs) != 3:
        res["k2"] = _bad("需要 3 个二维向量（z、两条路径各一个）")
    else:
        z, r1, r2 = vecs
        A = [[2.0, 1.0], [1.0, 1.0]]
        S = [[1.0, 1.0], [0.0, 1.0]]
        T = [[1.0, 0.0], [1.0, 1.0]]
        Tinv = _mat_inv2(T)
        left = _matvec(_matmul(_matmul(Tinv, A), S), z)
        if _norm(z) < 1e-9:
            res["k2"] = _bad("z 不能是零向量")
        elif all(_close(left[i], r1[i]) for i in range(2)) and all(_close(left[i], r2[i]) for i in range(2)):
            res["k2"] = _ok("两条路径一致，且等于 T⁻¹ASz")
        else:
            res["k2"] = _bad("两条路径的结果与 T⁻¹ASz 不一致")
    return res


def _p4(a: dict) -> dict:
    res = {}
    e = _vec(a.get("k1")) or []
    if len(e) != 2:
        res["k1"] = _bad("需要二维向量")
    elif _norm(e) < 1e-9:
        res["k1"] = _bad("需要非零向量")
    elif _close(e[0] + e[1], 0.0):
        res["k1"] = _ok("e 与 (1,-1) 同向，确实使 ρ=1 时评分为零")
    else:
        res["k1"] = _bad("这个 e 在 ρ=1 时评分不为零")
    rho = _num(a.get("k2"))
    if rho is None:
        res["k2"] = _bad("没有填")
    elif not (0.5 - 1e-9 <= rho <= 0.8 + 1e-9):
        res["k2"] = _bad("超出业务区间 [0.5, 0.8]")
    elif abs(rho) >= 1:
        res["k2"] = _bad("|ρ| 必须小于 1")
    else:
        res["k2"] = _ok("在业务区间内且正定")
    vals = [_num(x) for x in (a.get("k3") or [])]
    if len(vals) != 2 or any(v is None for v in vals):
        res["k3"] = _bad("需要两个数")
    elif rho is None or abs(rho) >= 1:
        res["k3"] = _manual("先确定合法的 ρ 才能核对评分")
    else:
        def s(v):
            x, y = v
            return (x * x + 2 * rho * x * y + y * y) ** 0.5
        eA, eB = (1.0, 1.0), (1.5, 0.0)
        exp = [s(eA), s(eB)]
        if all(abs(vals[i] - exp[i]) <= 2e-3 for i in range(2)):
            res["k3"] = _ok("与所选 ρ 一致")
        else:
            res["k3"] = _bad("与所选 ρ 的计算结果不一致")
    return res


def _p5(a: dict) -> dict:
    res = {}
    B = [[1.0, 1.0], [0.0, 1.0], [1.0, 0.0]]
    x = [1.0, 2.0, 0.0]
    BtB = [[_dot([B[i][0] for i in range(3)], [B[i][0] for i in range(3)]),
            _dot([B[i][0] for i in range(3)], [B[i][1] for i in range(3)])],
           [_dot([B[i][0] for i in range(3)], [B[i][1] for i in range(3)]),
            _dot([B[i][1] for i in range(3)], [B[i][1] for i in range(3)])]]
    Binv = _mat_inv2(BtB)
    Btx = [_dot([B[i][0] for i in range(3)], x), _dot([B[i][1] for i in range(3)], x)]
    lam = _matvec(Binv, Btx) if Binv else [0, 0]
    p = [_dot(B[i], lam) for i in range(3)]
    r = [x[i] - p[i] for i in range(3)]

    pv = _vec(a.get("k1")) or []
    if len(pv) != 3:
        res["k1"] = _bad("需要三维向量")
    elif all(_close(pv[i], p[i]) for i in range(3)):
        res["k1"] = _ok("投影正确")
    else:
        res["k1"] = _bad("投影不对（检查 B(BᵀB)⁻¹Bᵀx）")

    rv = _vec(a.get("k2")) or []
    if len(rv) != 3:
        res["k2"] = _bad("需要三维向量")
    elif len(pv) != 3:
        res["k2"] = _bad("先填对上一步的投影 p")
    elif not all(_close(rv[i], x[i] - pv[i]) for i in range(3)):
        res["k2"] = _bad("残差不等于 x − p")
    else:
        bt_r = [_dot([B[i][0] for i in range(3)], rv), _dot([B[i][1] for i in range(3)], rv)]
        res["k2"] = _ok("r = x − p 且 Bᵀr = 0") if all(_close(c, 0.0) for c in bt_r) else _bad("Bᵀr 不为零")
    return res


def _p6(a: dict) -> dict:
    res = {}
    e1 = [1 / 2 ** 0.5, 1 / 2 ** 0.5, 0.0]
    e2 = [1 / 6 ** 0.5, -1 / 6 ** 0.5, 2 / 6 ** 0.5]
    vecs = [_vec(v) for v in (a.get("k1") or [])]
    vecs = [v for v in vecs if v and len(v) == 3]
    if len(vecs) != 2:
        res["k1"] = _bad("原始向量组只需要 2 个基向量")
    elif not all(_close(_norm(v), 1.0) for v in vecs):
        res["k1"] = _bad("有向量不是单位向量")
    elif not _close(_dot(vecs[0], vecs[1]), 0.0):
        res["k1"] = _bad("两个向量不正交")
    else:
        n = _cross([1.0, 1.0, 0.0], [1.0, 0.0, 1.0])
        inside = all(abs(_dot(v, n)) < 1e-6 for v in vecs)
        res["k1"] = _ok("是一组标准正交基且落在 span 内") if inside else _bad("向量不在 span{b1,b2} 内")
    v3 = _vec(a.get("k2")) or []
    if len(v3) != 3:
        res["k2"] = _bad("需要三维向量")
    elif not _close(_norm(v3), 1.0):
        res["k2"] = _bad("不是单位向量")
    elif not (_close(_dot(v3, e1), 0.0) and _close(_dot(v3, e2), 0.0)):
        res["k2"] = _bad("与 e1/e2 不正交")
    else:
        res["k2"] = _ok("与 e1、e2 正交且归一")
    dims = [_num(x) for x in (a.get("k3") or [])]
    if len(dims) != 2 or any(d is None for d in dims):
        res["k3"] = _bad("需要两个整数")
    elif int(round(dims[0])) == 2 and int(round(dims[1])) == 3:
        res["k3"] = _ok("2 → 3")
    else:
        res["k3"] = _bad("维数变化不对")
    return res


_CHECKERS = {"P1": _p1, "P2": _p2, "P3": _p3, "P4": _p4, "P5": _p5, "P6": _p6}


def validate(code: str, anchors: dict, spec: list[dict] | None = None) -> dict:
    """返回 {key: {ok: True/False/None, detail: str}}。

    传入 spec（questions.anchors，锚点带 validator 字段）时，挂了校验器的锚点走
    platform/validators.py 的注册表；没挂的回落到下面的逐题函数。两条路已用
    scripts/check_anchor_parity.py 对过 217 次判定，结果一致。
    """
    vals = anchors or {}
    hooked = [a for a in (spec or []) if isinstance(a, dict) and a.get("validator")]
    if hooked:
        import validators as vmod
        out = {a["key"]: vmod.check(a["validator"], vals.get(a["key"]), vals) for a in hooked}
        rest = [a for a in (spec or []) if isinstance(a, dict) and a.get("key") not in out]
        if rest:
            legacy = (_CHECKERS.get(code) or (lambda _a: {}))(vals)
            for a in rest:
                if a["key"] in legacy:
                    out[a["key"]] = legacy[a["key"]]
        return out
    fn = _CHECKERS.get(code)
    if not fn:
        return {}
    return fn(vals)
