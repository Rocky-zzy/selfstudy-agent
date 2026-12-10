# -*- coding: utf-8 -*-
"""通用校验器注册表（出题产线 vs 现有逐题判定的第一块地基）。

契约见 docs/platform/8_出题产线_契约.md §2.2 / §4 G2：
锚点不自己写判定代码，只挂 {"name": ..., "params": ...}，由这里统一执行。

和 platform/anchors.py 的关系：
- anchors.py 里的 _p1.._p6 是**逐题手写**的判定，参数（W、目标向量）写死在函数体里；
- 本文件是**通用**的：同一个 matvec，换一组 params 就能判另一道题——产线生成的新题只能走这条路。
两者现在并存：老题仍走 anchors.py（不动，零回归风险），新题与产线产物走这里。

运行自检：python platform/validators.py
"""
from __future__ import annotations

import math
from typing import Any, Callable

TOL = 1e-6


class UnknownValidator(ValueError):
    """注册表里没有这个名字 —— G2 直接判不过。"""


class BadParams(ValueError):
    """锚点声明的 params 不够/不对。"""


# ---------------------------------------------------------------- 基础工具
def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _vec(v: Any) -> list[float] | None:
    if not isinstance(v, (list, tuple)):
        return None
    out = []
    for x in v:
        f = _num(x)
        if f is None:
            return None
        out.append(f)
    return out or None


def _mat(m: Any) -> list[list[float]] | None:
    if not isinstance(m, (list, tuple)):
        return None
    rows = []
    for r in m:
        rv = _vec(r)
        if rv is None:
            return None
        rows.append(rv)
    if not rows or len({len(r) for r in rows}) != 1:
        return None
    return rows


def _close(a: float, b: float, tol: float = TOL, *, abs_tol: float | None = None) -> bool:
    if abs_tol is not None:
        return math.isclose(a, b, rel_tol=0.0, abs_tol=abs_tol)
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


def _transpose(A):
    return [list(r) for r in zip(*A)]


def _inv(M):
    """Gauss-Jordan；奇异返回 None。够 2–4 阶用。"""
    n = len(M)
    A = [list(map(float, row)) + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(M)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(A[r][col]))
        if abs(A[piv][col]) < 1e-12:
            return None
        A[col], A[piv] = A[piv], A[col]
        d = A[col][col]
        A[col] = [x / d for x in A[col]]
        for r in range(n):
            if r != col and A[r][col] != 0.0:
                f = A[r][col]
                A[r] = [x - f * y for x, y in zip(A[r], A[col])]
    return [row[n:] for row in A]


def _rank(vectors) -> int:
    """向量组的秩（行最简，容差 TOL）。"""
    M = [list(map(float, v)) for v in vectors]
    if not M:
        return 0
    rows, cols = len(M), len(M[0])
    r = 0
    for c in range(cols):
        piv = max(range(r, rows), key=lambda i: abs(M[i][c]), default=None)
        if piv is None or abs(M[piv][c]) <= TOL:
            continue
        M[r], M[piv] = M[piv], M[r]
        d = M[r][c]
        M[r] = [x / d for x in M[r]]
        for i in range(rows):
            if i != r and abs(M[i][c]) > 0:
                f = M[i][c]
                M[i] = [x - f * y for x, y in zip(M[i], M[r])]
        r += 1
        if r == rows:
            break
    return r


def _ok(detail: str = "") -> dict:
    return {"ok": True, "detail": detail}


def _bad(detail: str) -> dict:
    return {"ok": False, "detail": detail}


def _manual(detail: str) -> dict:
    return {"ok": None, "detail": detail}


def _fmt(x) -> str:
    """判定文案里的数字：整数不带小数点，其余两位小数。"""
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, int):
        return str(x)
    if isinstance(x, float):
        if abs(x - round(x)) < 1e-9:
            return str(int(round(x)))
        return f"{x:.2f}"
    if isinstance(x, (list, tuple)):
        return "(" + ", ".join(_fmt(i) for i in x) + ")"
    return str(x)


def _det(M) -> float:
    """小矩阵行列式（高斯消元，<6 阶够用）。"""
    n = len(M)
    A = [list(map(float, row)) for row in M]
    if n == 0 or any(len(row) != n for row in A):
        raise BadParams("行列式要算方阵")
    det = 1.0
    for i in range(n):
        piv = max(range(i, n), key=lambda r: abs(A[r][i]))
        if abs(A[piv][i]) < 1e-12:
            return 0.0
        if piv != i:
            A[i], A[piv] = A[piv], A[i]
            det = -det
        det *= A[i][i]
        for r in range(i + 1, n):
            f = A[r][i] / A[i][i]
            if f:
                for c in range(i, n):
                    A[r][c] -= f * A[i][c]
    return det


def _need(params: dict, *keys):
    missing = [k for k in keys if params.get(k) in (None, "", [], {})]
    if missing:
        raise BadParams(f"缺参数：{', '.join(missing)}")


def _as_vector_list(answer) -> list[list[float]]:
    """接受单个向量，也接受向量列表；非法项丢掉。"""
    if isinstance(answer, (list, tuple)) and answer and all(isinstance(x, (int, float)) for x in answer):
        v = _vec(answer)
        return [v] if v else []
    if isinstance(answer, (list, tuple)):
        return [v for v in (_vec(x) for x in answer) if v]
    return []


# ---------------------------------------------------------------- 校验器
def matvec(answer, params: dict, ctx: dict | None = None) -> dict:
    """学生给的 x 代入 Wx，必须等于题目给的 y。params: {W, y, min?}"""
    _need(params, "W", "y")
    W, y = _mat(params["W"]), _vec(params["y"])
    if not W or not y or len(W) != len(y):
        raise BadParams("W 的行数必须等于 y 的维数")
    vecs = _as_vector_list(answer)
    if not vecs:
        return _bad("没有填向量")
    min_n = int(params.get("min", 1))
    bad = []
    for v in vecs:
        if len(v) != len(W[0]):
            bad.append("维数不对")
            continue
        got = _matvec(W, v)
        if not all(_close(got[i], y[i]) for i in range(len(y))):
            bad.append(f"把 {_fmt(v)} 代进去得到 {_fmt(got)}，不等于 {_fmt(y)}")
    if bad:
        return _bad("；".join(bad[:2]))
    if len(vecs) < min_n:
        return _bad(f"要至少 {min_n} 个不同的输入，你给了 {len(vecs)} 个")
    uniq = {tuple(round(x, 6) for x in v) for v in vecs}
    if len(uniq) < min_n:
        return _bad(f"要至少 {min_n} 个**不同**的输入")
    if len(vecs) == 1:
        return _ok(f"把 {_fmt(vecs[0])} 代进去，得到 {_fmt(y)}，对上了")
    return _ok(f"{len(vecs)} 个输入代进去都得到 {_fmt(y)}")


def in_kernel(answer, params: dict, ctx: dict | None = None) -> dict:
    """每个向量都满足 Wx=0，且彼此线性无关。params: {W, span_dim?}"""
    _need(params, "W")
    W = _mat(params["W"])
    if not W:
        raise BadParams("W 不是矩阵")
    vecs = _as_vector_list(answer)
    if not vecs:
        return _bad("没有填向量")
    for v in vecs:
        if len(v) != len(W[0]):
            return _bad("向量维数和矩阵对不上")
        got = _matvec(W, v)
        tol = float(params.get("tol", TOL))
        if not all(abs(x) <= tol * max(1.0, _norm(v)) for x in got):
            return _bad(f"W·{v} = {[round(x, 6) for x in got]}，不是零向量")
    if params.get("nonzero") and all(_norm(v) < 1e-9 for v in vecs):
        return _bad("只给零向量不算：要一个非零的")
    r = _rank(vecs)
    if r < len(vecs):
        return _bad(f"这 {len(vecs)} 个向量只有 {r} 个线性无关")
    if "span_dim" in params and r != int(params["span_dim"]):
        return _bad(f"这组基张成的维数是 {r}，题目要 {params['span_dim']}")
    return _ok(f"{len(vecs)} 个向量都在核里且线性无关")


def orthonormal(answer, params: dict, ctx: dict | None = None) -> dict:
    """两两正交、每个单位长。params: {count?, dim?, orthogonal_to?, tol?}"""
    vecs = _as_vector_list(answer)
    if not vecs:
        return _bad("没有填向量")
    tol = float(params.get("tol", TOL))
    if "dim" in params and any(len(v) != int(params["dim"]) for v in vecs):
        return _bad(f"每个向量应当是 {params['dim']} 维")
    if "count" in params and len(vecs) != int(params["count"]):
        return _bad(f"应当填 {params['count']} 个向量")
    for v in vecs:
        n = _norm(v)
        if not _close(n, 1.0, tol):
            return _bad(f"{v} 的长度是 {n:.4f}，不是 1")
    for i in range(len(vecs)):
        for j in range(i + 1, len(vecs)):
            d = _dot(vecs[i], vecs[j])
            if abs(d) > tol * max(1.0, _norm(vecs[i]) * _norm(vecs[j])):
                return _bad(f"第 {i + 1} 个和第 {j + 1} 个不正交（点积 {d:.4g}）")
    for ti, target in enumerate(params.get("orthogonal_to") or []):
        tv = _vec(target)
        if not tv:
            raise BadParams("orthogonal_to 里的向量不合法")
        for i, v in enumerate(vecs):
            if abs(_dot(v, tv)) > tol * max(1.0, _norm(v) * _norm(tv)):
                return _bad(f"第 {i + 1} 个向量和给定方向 {ti + 1} 不正交")
    return _ok(f"{len(vecs)} 个向量两两正交且单位长")


def projection_check(answer, params: dict, ctx: dict | None = None) -> dict:
    """学生给的 p 是否等于 B(BᵀB)⁻¹Bᵀx。params: {B, x, tol?, abs_tol?}"""
    _need(params, "B", "x")
    B, x = _mat(params["B"]), _vec(params["x"])
    if not B or not x:
        raise BadParams("B/x 形状不对")
    p = _vec(answer) or (_as_vector_list(answer) or [None])[0]
    if not p:
        return _bad("没有填向量")
    Bt = _transpose(B)
    inv = _inv(_matmul(Bt, B))
    if inv is None:
        raise BadParams("BᵀB 不可逆，这组 B 不能直接用投影公式")
    p_star = _matvec(B, _matvec(inv, _matvec(Bt, x)))
    if len(p) != len(p_star):
        return _bad(f"投影结果应当是 {len(p_star)} 维向量，你填了 {len(p)} 维")
    tol = float(params.get("tol", TOL))
    abs_tol = params.get("abs_tol")
    if not all(_close(actual, expected, tol, abs_tol=abs_tol) for actual, expected in zip(p, p_star)):
        return _bad(f"期望 {[round(t, 6) for t in p_star]}，你填的是 {p}")
    return _ok("投影算对了")


def path_compare(answer, params: dict, ctx: dict | None = None) -> dict:
    """answer = [z, 路径一结果, 路径二结果]。

    新题用 {A, S, T, A_hat_key}：从 ctx 读学生自己填的 Â，要求
    ASz 与 TÂz 在原坐标下相等，并分别与两路径一致。
    旧题仍可用 {A, A_hat}：两条路径各自等于 A z / Â z。
    """
    _need(params, "A")
    A = _mat(params["A"])
    if not A:
        raise BadParams("A 不是矩阵")
    vecs = _as_vector_list(answer)
    if len(vecs) != 3:
        return _bad("要依次填：z、路径一的结果、路径二的结果（3 个向量）")
    z, r1, r2 = vecs
    tol = float(params.get("tol", TOL))
    if params.get("nonzero_z") and _norm(z) < 1e-9:
        return _bad("z 不能是零向量")

    new_style = any(k in params for k in ("S", "T", "A_hat_key"))
    if new_style:
        _need(params, "S", "T")
        S, T = _mat(params["S"]), _mat(params["T"])
        if S is None or T is None:
            raise BadParams("S / T 不是矩阵")
        key = params.get("A_hat_key")
        Ah = _mat((ctx or {}).get(key)) if key else _mat(params.get("A_hat"))
        if Ah is None:
            return _bad("先把你自己算的 Â 填好")
        old_route = _matvec(_matmul(A, S), z)
        new_route = _matvec(_matmul(T, Ah), z)
        if len(r1) != len(old_route) or not all(_close(r1[i], old_route[i], tol) for i in range(len(old_route))):
            return _bad(f"原坐标路径应得 ASz = {[round(t, 6) for t in old_route]}")
        if len(r2) != len(new_route) or not all(_close(r2[i], new_route[i], tol) for i in range(len(new_route))):
            return _bad(f"新坐标路径用你填的 Â 换回原坐标应得 TÂz = {[round(t, 6) for t in new_route]}")
        if not all(_close(old_route[i], new_route[i], tol) for i in range(len(old_route))):
            return _bad("两条路径在原坐标下不相等：你填的 Â 或路线的换算不一致")
        return _ok("两条路径在原坐标下相等，且都用你填的 Â")

    _need(params, "A_hat")
    Ah = _mat(params["A_hat"])
    if not Ah:
        raise BadParams("A_hat 不是矩阵")
    e1 = _matvec(A, z)
    e2 = _matvec(Ah, z)
    if not all(_close(r1[i], e1[i], tol) for i in range(len(e1))):
        return _bad(f"路径一应当得到 {[round(t, 6) for t in e1]}")
    if not all(_close(r2[i], e2[i], tol) for i in range(len(e2))):
        return _bad(f"路径二应当得到 {[round(t, 6) for t in e2]}")
    return _ok("两条路径的结果和矩阵都对得上")


def number_in_range(answer, params: dict, ctx: dict | None = None) -> dict:
    """一个数落在区间里。params: {min?, max?, abs_lt?}"""
    if "min" not in params and "max" not in params and "abs_lt" not in params:
        raise BadParams("至少要给 min / max / abs_lt 之一")
    x = _num(answer)
    if x is None and isinstance(answer, (list, tuple)) and answer:
        x = _num(answer[0])
    if x is None:
        return _bad("没有填数")
    if "abs_lt" in params and not abs(x) < float(params["abs_lt"]):
        return _bad(f"|{x}| 必须小于 {params['abs_lt']}")
    if "min" in params and x < float(params["min"]):
        return _bad(f"{_fmt(x)} 小于下限 {_fmt(float(params['min']))}")
    if "max" in params and x > float(params["max"]):
        return _bad(f"{_fmt(x)} 大于上限 {_fmt(float(params['max']))}")
    lo, hi = params.get("min"), params.get("max")
    if lo is not None and hi is not None and abs(float(lo) - float(hi)) < 1e-9:
        return _ok(f"等于 {_fmt(x)}，正确")
    return _ok(f"{_fmt(x)} 在范围里")


def manual(answer, params: dict, ctx: dict | None = None) -> dict:
    """只存不判，留给教师复核。"""
    text = "" if answer is None else str(answer).strip()
    if not text:
        return _bad("没有填")
    return _manual("已存档，需教师复核")


def matrix_equal(answer, params: dict, ctx: dict | None = None) -> dict:
    """矩阵逐项等于期望值。params: {expected, tol?}"""
    _need(params, "expected")
    exp = _mat(params["expected"])
    if exp is None:
        raise BadParams("expected 不是矩阵")
    got = _mat(answer)
    if got is None:
        return _bad("矩阵没填完整")
    if len(got) != len(exp) or any(len(got[i]) != len(exp[i]) for i in range(len(exp))):
        return _bad(f"应当是 {len(exp)}×{len(exp[0])} 矩阵")
    tol = float(params.get("tol", TOL))
    for i in range(len(exp)):
        for j in range(len(exp[i])):
            if abs(got[i][j] - exp[i][j]) > tol * max(1.0, abs(exp[i][j])):
                return _bad(f"第 {i + 1} 行第 {j + 1} 列应当是 {exp[i][j]}")
    return _ok("矩阵对上了")


def affine_map(answer, params: dict, ctx: dict | None = None) -> dict:
    """仿射映射 T(x)=Ax+b 的值。params: {A, b, y}；answer 是输入向量 x。"""
    _need(params, "A", "b", "y")
    A = _mat(params["A"])
    b = _vec(params["b"])
    y = _vec(params["y"])
    if A is None or b is None or y is None:
        raise BadParams("A / b / y 形状不对")
    x = _vec(answer)
    if x is None:
        return _bad("没有填输入向量")
    if len(x) != len(A[0]) or len(b) != len(A):
        return _bad(f"应当是 {len(A)} 维输入")
    got = [sum(A[i][j] * x[j] for j in range(len(x))) + b[i] for i in range(len(A))]
    if len(got) != len(y):
        raise BadParams("y 的长度和 A 对不上")
    for i, (g, e) in enumerate(zip(got, y)):
        if not _close(g, e):
            return _bad(f"第 {i + 1} 个分量是 {_fmt(g)}，不是 {_fmt(e)}")
    return _ok(f"T(x) = {_fmt(got)}，对上了")


def determinant(answer, params: dict, ctx: dict | None = None) -> dict:
    """方阵的行列式是否等于期望值。params: {expect?, tol?}"""
    got = _mat(answer)
    if got is None:
        return _bad("矩阵没填完整")
    n = len(got)
    if n == 0 or any(len(r) != n for r in got):
        return _bad("要填 n×n 方阵")
    d = _det(got)
    if d is None:
        raise BadParams("矩阵形状不对")
    if "expect" not in params:
        return _ok(f"det = {_fmt(d)}")
    exp = float(params["expect"])
    tol = float(params.get("tol", 1e-6))
    if abs(d - exp) > tol:
        return _bad(f"det = {_fmt(d)}，不是 {_fmt(exp)}")
    return _ok(f"det = {_fmt(d)}，正确")


def orthogonal_to(answer, params: dict, ctx: dict | None = None) -> dict:
    """向量与给定方向正交。params: {v, nonzero?}"""
    _need(params, "v")
    tv, v = _vec(params["v"]), _vec(answer)
    if tv is None or v is None:
        return _bad("需要填一个向量")
    if len(v) != len(tv):
        return _bad(f"应当是 {len(tv)} 维向量")
    if params.get("nonzero") and _norm(v) < 1e-9:
        return _bad("需要非零向量")
    d = _dot(v, tv)
    if abs(d) > 1e-6 * max(1.0, _norm(v) * _norm(tv)):
        return _bad(f"和 {tv} 不正交（点积 {d:.4g}）")
    return _ok(f"与 {tv} 正交")


def text_contains(answer, params: dict, ctx: dict | None = None) -> dict:
    """文本里出现指定关键词组合（任一组全中即可）。params: {any_of: [[..],[..]], normalize_space?, missing?}"""
    groups = params.get("any_of") or []
    t = "" if answer is None else str(answer)
    if params.get("normalize_space"):
        t = t.replace(" ", "")
    if params.get("ignore_case"):
        t = t.lower()
        groups = [[str(p).lower() for p in g] for g in groups]
    for g in (params.get("not_any") or []):
        if g and all(str(p).lower() in t for p in g):
            return _bad(params.get("missing") or "没看到关键内容")
    for g in groups:
        if g and all(part in t for part in g):
            return _ok("答到了要点")
    return _bad(params.get("missing") or "没看到关键内容")


def text_has_number(answer, params: dict, ctx: dict | None = None) -> dict:
    """文本里至少有一个数字才算具体例子，否则交教师复核。"""
    t = "" if answer is None else str(answer)
    if any(ch.isdigit() for ch in t):
        return _ok("已填具体例子")
    return _manual("没看到具体数值，需教师复核")


def int_list_equal(answer, params: dict, ctx: dict | None = None) -> dict:
    """一组整数等于期望值。params: {values}"""
    exp = [int(v) for v in (params.get("values") or [])]
    if not exp:
        raise BadParams("缺参数：values")
    vals = [_num(x) for x in answer] if isinstance(answer, (list, tuple)) else []
    if len(vals) != len(exp) or any(v is None for v in vals):
        return _bad(f"需要 {len(exp)} 个整数")
    for i, v in enumerate(vals):
        if int(round(v)) != exp[i]:
            return _bad(f"第 {i + 1} 个数应当是 {exp[i]}")
    return _ok("对上了")


def quadratic_form_norm(answer, params: dict, ctx: dict | None = None) -> dict:
    """按同题所选 ρ 算 s(e)=√(eᵀMe)（M=[[1,ρ],[ρ,1]]）并核对。params: {pairs, rho_key, tol?}"""
    pairs = params.get("pairs") or []
    if not pairs:
        raise BadParams("缺参数：pairs")
    vals = [_num(x) for x in answer] if isinstance(answer, (list, tuple)) else []
    if len(vals) != len(pairs) or any(v is None for v in vals):
        return _bad(f"需要 {len(pairs)} 个数")
    rho = _num((ctx or {}).get(params.get("rho_key") or "k2"))
    if rho is None or abs(rho) >= 1:
        return _manual("先确定合法的 ρ 才能核对评分")
    tol = float(params.get("tol", 2e-3))
    exp = [(x * x + 2 * rho * x * y + y * y) ** 0.5 for x, y in pairs]
    for i, v in enumerate(vals):
        if abs(v - exp[i]) > tol:
            return _bad(f"第 {i + 1} 个应当在 {exp[i]:.3f} 附近")
    return _ok("与所选 ρ 一致")


def residual_check(answer, params: dict, ctx: dict | None = None) -> dict:
    """r = x − p 且 Bᵀr = 0；abs_tol 只用于分量比较，正交性仍按 tol 核验。"""
    _need(params, "B", "x")
    B, x = _mat(params["B"]), _vec(params["x"])
    if B is None or x is None:
        raise BadParams("B/x 形状不对")
    p = _vec((ctx or {}).get(params.get("projection_key") or "k1"))
    if p is None or len(p) != len(x):
        return _bad("先填对上一步的投影 p")
    r = _vec(answer)
    if r is None or len(r) != len(x):
        return _bad(f"需要 {len(x)} 维向量")
    tol = float(params.get("tol", TOL))
    abs_tol = params.get("abs_tol")
    if not all(_close(r[i], x[i] - p[i], tol, abs_tol=abs_tol) for i in range(len(x))):
        return _bad("残差不等于 x − p")
    cols = [[B[i][j] for i in range(len(B))] for j in range(len(B[0]))]
    if not all(abs(_dot(col, r)) <= tol * max(1.0, _norm(r)) for col in cols):
        return _bad("Bᵀr 不为零")
    return _ok("r = x − p 且 Bᵀr = 0")


def linear_combo(answer, params: dict, ctx: dict | None = None) -> dict:
    """一组系数 λ，验证 Bλ 等于同题另一个空里填的目标向量。params: {B, target_key}"""
    _need(params, "B", "target_key")
    B = _mat(params["B"])
    if B is None:
        raise BadParams("B 不是矩阵")
    target = _vec((ctx or {}).get(params["target_key"]))
    if target is None:
        return _bad("先把要验证的那个向量填好")
    lam = _vec(answer)
    if lam is None or len(lam) != len(B[0]):
        return _bad(f"需要 {len(B[0])} 个系数")
    got = _matvec(B, lam)
    tol = float(params.get("tol", 5e-3))     # 学生填的是四舍五入过的小数，不能用 1e-6
    if len(got) != len(target) or not all(
            abs(got[i] - target[i]) <= tol * max(1.0, abs(target[i])) for i in range(len(got))):
        return _bad(f"Bλ = {[round(x, 6) for x in got]}，和你填的不一致")
    return _ok("确实能由 B 的列组合出来")


def pair_difference(answer, params: dict, ctx: dict | None = None) -> dict:
    """学生填两个输入之差；验证它确实等于同题前两个向量之差，且非零。params: {source_key}"""
    src = (ctx or {}).get(params.get("source_key") or "k1")
    vecs = _as_vector_list(src)
    if len(vecs) < 2:
        return _bad("先把上面两个输入都填好")
    d = _vec(answer)
    if d is None:
        return _bad("需要填一个向量")
    a, b = vecs[0], vecs[1]
    if len(d) != len(a):
        return _bad(f"差应当是 {len(a)} 维向量")
    if _norm(d) < 1e-9:
        return _bad("差不能是零向量：那说明你填的两个输入其实一样")
    tol = float(params.get("tol", 2e-3))
    cands = [[a[i] - b[i] for i in range(len(a))], [b[i] - a[i] for i in range(len(a))]]
    if not any(all(abs(d[i] - c[i]) <= tol * max(1.0, abs(c[i])) for i in range(len(d))) for c in cands):
        return _bad(f"和你填的两个输入对不上（v1−v2 = {[round(x, 4) for x in cands[0]]}）")
    return _ok(f"差是 {[round(x, 4) for x in d]}，它映到 0 —— 同一个 y 至少有两个原像，所以恢复不唯一")


def closest_point_witness(answer, params: dict, ctx: dict | None = None) -> dict:
    """学生在平面里另取一点 q，验证它不比同题的 p 更接近 x。params: {B, x, projection_key}"""
    _need(params, "B", "x", "projection_key")
    B, x = _mat(params["B"]), _vec(params["x"])
    if B is None or x is None:
        raise BadParams("B/x 形状不对")
    p = _vec((ctx or {}).get(params["projection_key"]))
    if p is None or len(p) != len(x):
        return _bad("先把你自己算的 p 填好")
    q = _vec(answer)
    if q is None or len(q) != len(x):
        return _bad(f"要填一个 {len(x)} 维向量")
    if all(_close(q[i], p[i]) for i in range(len(q))):
        return _bad("换个点：填的和 p 一样，比不出东西")
    cols = [[B[i][j] for i in range(len(B))] for j in range(len(B[0]))]
    if _rank(cols + [q]) != _rank(cols):
        return _bad("这个点不在 B 张成的平面里，跟 p 比没有意义")
    dp = _norm([x[i] - p[i] for i in range(len(x))])
    dq = _norm([x[i] - q[i] for i in range(len(x))])
    if dp - dq > 1e-6 * max(1.0, dp):
        return _bad(f"q 离 x 更近（{dq:.4f} < {dp:.4f}）—— 你给的 p 还不是最近的点")
    return _ok(f"q 距 x = {dq:.4f}，p 距 x = {dp:.4f}；这个 q 没有更近")


def solution_dim(answer, params: dict, ctx: dict | None = None) -> dict:
    """线性方程组（可再附加若干行）的解集维数；无解记 -1。params: {A, b, extra?: [[a, c], ...]}"""
    _need(params, "A", "b")
    A, b = _mat(params["A"]), _vec(params["b"])
    if A is None or b is None or len(A) != len(b):
        raise BadParams("A 的行数必须等于 b 的维数")
    rows = [list(map(float, r)) for r in A]
    rhs = [float(x) for x in b]
    for e in params.get("extra") or []:
        a, c = _vec(e[0]), _num(e[1])
        if a is None or c is None:
            raise BadParams("extra 里每项要是 [a, c]")
        rows.append(a); rhs.append(c)
    rk = _rank(rows)
    rk_aug = _rank([rows[i] + [rhs[i]] for i in range(len(rows))])
    dim = -1 if rk_aug > rk else len(rows[0]) - rk
    got = _num(answer)
    if got is None:
        return _bad("要填一个整数（无解填 -1）")
    if int(round(got)) != dim:
        return _bad(f"解集维数是 {dim}" + ("（无解）" if dim == -1 else ""))
    return _ok(f"解集维数确实是 {dim}")


def quadratic_form(answer, params: dict, ctx: dict | None = None) -> dict:
    """xᵀMx 等于期望值。params: {M, expect?, tol?}"""
    _need(params, "M")
    M = _mat(params["M"])
    if M is None or len(M) != len(M[0]):
        raise BadParams("M 不是方阵")
    x = _vec(answer)
    if x is None or len(x) != len(M):
        return _bad(f"需要 {len(M)} 维向量")
    n = len(x)
    val = sum(x[i] * M[i][j] * x[j] for i in range(n) for j in range(n))
    expect = float(params.get("expect", 0.0))
    tol = float(params.get("tol", 1e-6))
    if abs(val - expect) > tol * max(1.0, abs(expect)):
        return _bad(f"xᵀMx = {_fmt(val)}，不等于 {_fmt(expect)}")
    return _ok(f"xᵀMx = {_fmt(val)}")


def positive_definite(answer, params: dict, ctx: dict | None = None) -> dict:
    """判断一个对称矩阵是否正定（Sylvester 判据：各阶顺序主子式 > 0）。params: {}"""
    M = _mat(answer)
    if M is None or len(M) != len(M[0]):
        return _bad("需要填一个方阵")
    n = len(M)
    for i in range(n):
        for j in range(i + 1, n):
            if not _close(M[i][j], M[j][i]):
                return _bad("不是对称矩阵")
    for k in range(1, n + 1):
        d = _det([[M[i][j] for j in range(k)] for i in range(k)])
        if d <= 1e-9:
            return _bad(f"第 {k} 阶顺序主子式 = {_fmt(d)}，不是正定")
    return _ok("各阶顺序主子式都大于 0，是正定矩阵")


def _vec_any(answer):
    """向量答案：接受 [..]，也接受 1×n / n×1 矩阵（模型常把行向量写成矩阵）。"""
    v = _vec(answer)
    if v is not None:
        return v
    m = _mat(answer)
    if m is None:
        return None
    if len(m) == 1:
        return m[0]
    if all(len(r) == 1 for r in m):
        return [r[0] for r in m]
    return None


def vector_equal(answer, params: dict, ctx: dict | None = None) -> dict:
    """向量与期望值逐项相等。params: {expected, tol?}"""
    _need(params, "expected")
    exp = _vec_any(params["expected"])
    if exp is None:
        raise BadParams("expected 不是向量")
    got = _vec_any(answer)
    if got is None:
        return _bad("要填一个向量")
    if len(got) != len(exp):
        return _bad(f"应当是 {len(exp)} 维，你填了 {len(got)} 维")
    tol = float(params.get("tol", 1e-3))
    for i in range(len(exp)):
        if abs(got[i] - exp[i]) > tol * max(1.0, abs(exp[i])):
            return _bad(f"第 {i + 1} 个分量应当是 {_fmt(exp[i])}，你填的是 {_fmt(got[i])}")
    return _ok(f"和期望值 {_fmt(exp)} 一致")


def _square(params: dict) -> list[list[float]]:
    A = _mat(params.get("A"))
    if A is None or len(A) != len(A[0]):
        raise BadParams("A 不是方阵")
    return A


def _eig_val(A: list[list[float]], lam: float, tol: float) -> bool:
    n = len(A)
    M = [[A[i][j] - (lam if i == j else 0.0) for j in range(n)] for i in range(n)]
    d = _det(M)
    scale = max(1.0, (sum(abs(x) for row in A for x in row) + abs(lam)) ** n)
    return abs(d) <= tol * scale


def eigenvalue(answer, params: dict, ctx: dict | None = None) -> dict:
    """数（或一组数）是不是 A 的特征值：det(A−λI)=0。params: {A, expect?}"""
    A = _square(params)
    tol = float(params.get("tol", 1e-6))
    vals = _vec(answer)
    if vals is None:
        lam = _num(answer)
        if lam is None:
            return _bad("要填一个数")
        vals = [lam]
    for lam in vals:
        if not _eig_val(A, lam, tol):
            return _bad(f"det(A−λI) ≠ 0：{_fmt(lam)} 不是特征值")
    if params.get("expect") is not None:
        exp = float(params["expect"])
        if len(vals) != 1 or abs(vals[0] - exp) > tol * max(1.0, abs(exp)):
            return _bad(f"这些是特征值，但题目要的是 {_fmt(exp)}")
    if len(vals) == 1:
        return _ok(f"det(A−λI)=0，{_fmt(vals[0])} 是特征值")
    return _ok(f"{len(vals)} 个数都满足 det(A−λI)=0，是特征值")


def eigenvector(answer, params: dict, ctx: dict | None = None) -> dict:
    """非零 v 满足 Av=λv（可指定 λ）。params: {A, expect_lambda?}"""
    A = _square(params)
    v = _vec_any(answer)
    if v is None:
        return _bad("要填一个向量")
    if len(v) != len(A):
        return _bad(f"应当是 {len(A)} 维向量")
    nv = _norm(v)
    if nv < 1e-9:
        return _bad("零向量不能当特征向量")
    Av = _matvec(A, v)
    lam = _dot(v, Av) / (nv * nv)
    resid = [Av[i] - lam * v[i] for i in range(len(v))]
    tol = float(params.get("tol", 1e-6))
    if _norm(resid) > tol * max(1.0, _norm(Av), abs(lam) * nv):
        return _bad(f"Av 与 v 不成比例：Av={_fmt(Av)}，v={_fmt(v)}")
    if params.get("expect_lambda") is not None:
        exp = float(params["expect_lambda"])
        if abs(lam - exp) > tol * max(1.0, abs(exp)):
            return _bad(f"这个方向对应的值是 {_fmt(lam)}，不是 {_fmt(exp)}")
    return _ok(f"Av = {_fmt(lam)}·v，是特征向量")


def singular_value(answer, params: dict, ctx: dict | None = None) -> dict:
    """数（或一组数）是不是 A 的奇异值：σ² 是 AᵀA 的特征值。params: {A, expect?}"""
    A = _mat(params.get("A"))
    if A is None:
        raise BadParams("A 不是矩阵")
    M = _matmul(_transpose(A), A)
    n = len(M)
    tol = float(params.get("tol", 1e-6))
    vals = _vec(answer)
    if vals is None:
        s = _num(answer)
        if s is None:
            return _bad("要填一个数")
        vals = [s]
    for s in vals:
        if s < -1e-9:
            return _bad("奇异值不能是负数")
        s2 = s * s
        B = [[M[i][j] - (s2 if i == j else 0.0) for j in range(n)] for i in range(n)]
        d = _det(B)
        scale = max(1.0, (sum(abs(x) for row in M for x in row) + abs(s2)) ** n)
        if abs(d) > tol * scale:
            return _bad(f"det(AᵀA−σ²I) ≠ 0：{_fmt(s)} 不是奇异值")
    if params.get("expect") is not None:
        exp = float(params["expect"])
        if len(vals) != 1 or abs(vals[0] - exp) > tol * max(1.0, abs(exp)):
            return _bad(f"这些是奇异值，但题目要的是 {_fmt(exp)}")
    if len(vals) == 1:
        return _ok(f"{_fmt(vals[0])} 是 A 的奇异值")
    return _ok(f"{len(vals)} 个数都是 A 的奇异值")


def cholesky_factor(answer, params: dict, ctx: dict | None = None) -> dict:
    """正对角下三角 L 满足 LLᵀ=A。params: {A, tol?}"""
    A = _mat(params.get("A"))
    if A is None or len(A) != len(A[0]):
        raise BadParams("A 不是方阵")
    L = _mat(answer)
    if L is None:
        return _bad("矩阵没填完整")
    n = len(A)
    if len(L) != n or any(len(r) != n for r in L):
        return _bad(f"应当是 {n}×{n} 矩阵")
    tol = float(params.get("tol", 1e-3))
    for i in range(n):
        if L[i][i] <= 0:
            return _bad(f"第 {i + 1} 个对角元应当是正数")
        for j in range(i + 1, n):
            if abs(L[i][j]) > tol * max(1.0, abs(L[i][i])):
                return _bad("L 必须是下三角（对角线右上方为 0）")
    P = _matmul(L, _transpose(L))
    for i in range(n):
        for j in range(n):
            if abs(P[i][j] - A[i][j]) > tol * max(1.0, abs(A[i][j])):
                return _bad(f"L Lᵀ 的第 ({i + 1},{j + 1}) 项对不上 A")
    return _ok("L Lᵀ = A，且 L 是正对角下三角")



def negative_quadratic_witness(answer, params: dict, ctx: dict | None = None) -> dict:
    """非零向量 q 使 qᵀMq < 0（否定半正定/正定用）。params: {M, tol?}"""
    _need(params, "M")
    M = _mat(params["M"])
    if M is None or len(M) != len(M[0]):
        raise BadParams("M 不是方阵")
    q = _vec(answer)
    if q is None:
        return _bad("要填一个向量")
    if len(q) != len(M):
        return _bad(f"应当是 {len(M)} 维向量")
    if _norm(q) < 1e-9:
        return _bad("零向量不能当反例")
    val = sum(q[i] * M[i][j] * q[j] for i in range(len(q)) for j in range(len(q)))
    if val >= -float(params.get("tol", 1e-9)):
        return _bad(f"qᵀMq = {_fmt(val)}，不是负数")
    return _ok(f"qᵀMq = {_fmt(val)} < 0")

def in_span(answer, params: dict, ctx: dict | None = None) -> dict:
    """向量是否落在给定向量组的张成里。params: {basis}"""
    _need(params, "basis")
    basis = [_vec(x) for x in params["basis"]]
    if not basis or any(x is None for x in basis):
        raise BadParams("basis 里有不合法的向量")
    v = _vec(answer)
    if v is None:
        return _bad("要填一个向量")
    rk_b = _rank(basis)
    rk_v = _rank(basis + [v])
    if rk_v > rk_b:
        return _bad("不在张成里")
    return _ok("在张成里")


def _affine_nearest(B, x0, y):
    """y 在 x0 + span(B) 上的最近点；BᵀB 不可逆时返回 None。"""
    Bt = _transpose(B)
    inv = _inv(_matmul(Bt, B))
    if inv is None:
        return None
    d = [y[i] - x0[i] for i in range(len(y))]
    lam = _matvec(inv, _matvec(Bt, d))
    shift = _matvec(B, lam)
    return [x0[i] + shift[i] for i in range(len(x0))]


def affine_projection(answer, params: dict, ctx: dict | None = None) -> dict:
    """答案是不是 y 在仿射集合 x0+span(B) 上的最近点。params: {B, x0, y}"""
    _need(params, "B", "x0", "y")
    B, x0, y = _mat(params["B"]), _vec(params["x0"]), _vec(params["y"])
    if B is None or x0 is None or y is None:
        raise BadParams("B / x0 / y 形状不对")
    p = _vec(answer)
    if p is None:
        return _bad("没有填点")
    p_star = _affine_nearest(B, x0, y)
    if p_star is None:
        raise BadParams("BᵀB 不可逆，这组方向没法唯一定位")
    if len(p) != len(p_star):
        return _bad(f"应当是 {len(p_star)} 维的点，你填了 {len(p)} 维")
    if not all(_close(p[i], p_star[i]) for i in range(len(p_star))):
        return _bad(f"最近点应当是 {_fmt(p_star)}，你填的是 {_fmt(p)}")
    return _ok(f"{_fmt(p_star)} 确实是最近点")


def affine_closest_witness(answer, params: dict, ctx: dict | None = None) -> dict:
    """在仿射集合里另取一点 q，验证它不比 p 更近。params: {B, x0, y, projection_key}"""
    _need(params, "B", "x0", "y")
    B, x0, y = _mat(params["B"]), _vec(params["x0"]), _vec(params["y"])
    if B is None or x0 is None or y is None:
        raise BadParams("B / x0 / y 形状不对")
    p = _vec((ctx or {}).get(params.get("projection_key") or "k1"))
    if p is None:
        return _bad("先把你算的最近点填好，才能比")
    q = _vec(answer)
    if q is None:
        return _bad("需要填一个点")
    if len(q) != len(x0):
        return _bad(f"应当是 {len(x0)} 维的点")
    basis = [list(row) for row in zip(*B)]           # B 的列 = 张成的方向
    shift = [q[i] - x0[i] for i in range(len(x0))]
    if _rank(basis + [shift]) > _rank(basis):
        return _bad(f"{_fmt(q)} 不在这个集合里，跟 p 比没有意义")
    dq = _norm([q[i] - y[i] for i in range(len(y))])
    dp = _norm([p[i] - y[i] for i in range(len(y))])
    if dq < dp - 1e-9:
        return _bad(f"{_fmt(q)} 离 y 更近（{dq:.4f} < {dp:.4f}）：你填的 p 还不是最近点")
    return _ok(f"比过了：{_fmt(q)} 离 y {dq:.4f}，不比 p 的 {dp:.4f} 近")


def distortion_witness(answer, params: dict, ctx: dict | None = None) -> dict:
    """这两个点在 A 下距离变了——用来否定「A 保持距离」。params: {A}"""
    _need(params, "A")
    A = _mat(params["A"])
    if A is None:
        raise BadParams("A 不是矩阵")
    vecs = _as_vector_list(answer)
    if len(vecs) < 2:
        return _bad("要填两个点 x、y")
    x, y = vecs[0], vecs[1]
    if len(x) != len(A[0]) or len(y) != len(A[0]):
        return _bad(f"点应当是 {len(A[0])} 维")
    d = [x[i] - y[i] for i in range(len(x))]
    if _norm(d) < 1e-9:
        return _bad("两个点是同一个点，距离本来就是 0")
    ax, ay = _matvec(A, x), _matvec(A, y)
    nd = _norm([ax[i] - ay[i] for i in range(len(ax))])
    od = _norm(d)
    if abs(nd - od) <= 1e-6 * max(1.0, od):
        return _bad(f"这两个点在 f 下距离没变（都是 {od:.4f}），当不了反例")
    return _ok(f"f 之后距离从 {od:.4f} 变成了 {nd:.4f}")


def outside_span(answer, params: dict, ctx: dict | None = None) -> dict:
    """向量是否落在张成之外——找反例用。params: {basis}"""
    _need(params, "basis")
    basis = [_vec(x) for x in params["basis"]]
    if not basis or any(x is None for x in basis):
        raise BadParams("basis 里有不合法的向量")
    v = _vec(answer)
    if v is None:
        return _bad("要填一个向量")
    if _rank(basis + [v]) > _rank(basis):
        return _ok("不在张成里，平移之后确实离开了原来的集合")
    return _bad("这个向量还在张成里，当不了反例")


def joint_cov_check(answer, params: dict | None = None, ctx: dict | None = None) -> dict:
    """联合分布表是否给出「协方差为 0 但不独立」的反例。

    answer 是 n×n 矩阵，P[i][j] = P(X=values[i], Y=values[j])。
    params: {values?（取值列表，长度须等于阶数）, prob_tol?, cov_tol?, dep_tol?}
    """
    params = params or {}
    P = _mat(answer)
    if P is None:
        return _bad("联合分布表没填完整")
    n = len(P)
    values = params.get("values")
    if values is None:
        values = list(range(-(n // 2), n - n // 2))
    vals = [_num(v) for v in values]
    if len(vals) != n or any(v is None for v in vals):
        raise BadParams("values 的长度必须等于联合分布表的行数")
    prob_tol = float(params.get("prob_tol", 1e-2))
    cov_tol = float(params.get("cov_tol", 5e-3))
    dep_tol = float(params.get("dep_tol", 1e-2))
    for i in range(n):
        for j in range(n):
            if P[i][j] < -prob_tol:
                return _bad(f"第 {i + 1} 行第 {j + 1} 列的概率是负数")
            if P[i][j] > 1 + prob_tol:
                return _bad(f"第 {i + 1} 行第 {j + 1} 列的概率超过 1")
    total = sum(sum(row) for row in P)
    if abs(total - 1.0) > prob_tol:
        return _bad(f"所有概率加起来是 {_fmt(total)}，应当为 1")
    px = [sum(P[i][j] for j in range(n)) for i in range(n)]
    py = [sum(P[i][j] for i in range(n)) for j in range(n)]
    mean_x = sum(px[i] * vals[i] for i in range(n))
    mean_y = sum(py[j] * vals[j] for j in range(n))
    exy = sum(vals[i] * vals[j] * P[i][j] for i in range(n) for j in range(n))
    cov = exy - mean_x * mean_y
    if abs(cov) > cov_tol * max(1.0, abs(exy), abs(mean_x * mean_y)):
        return _bad(f"协方差约等于 {_fmt(cov)}，不是 0")
    gaps = [(abs(P[i][j] - px[i] * py[j]), i, j) for i in range(n) for j in range(n)]
    gap, i0, j0 = max(gaps)
    if gap <= dep_tol:
        return _bad("这张表满足 p(x,y)=p(x)p(y)，两个变量其实独立，构不成反例")
    return _ok(f"Cov≈0；但 P(X={_fmt(vals[i0])},Y={_fmt(vals[j0])})={_fmt(P[i0][j0])}"
               f" != p_X*p_Y={_fmt(px[i0] * py[j0])}，所以不独立")


def vector_nonzero(answer, params: dict, ctx: dict | None = None) -> dict:
    """非零向量（可指定维数）。params: {dim?}"""
    v = _vec(answer) or (_as_vector_list(answer) or [None])[0]
    if v is None:
        return _bad("要填一个向量")
    if "dim" in params and len(v) != int(params["dim"]):
        return _bad(f"应当是 {params['dim']} 维向量")
    if _norm(v) < 1e-9:
        return _bad("零向量不算：要给一个非零的")
    return _ok(f"{v} 是非零向量")


def closer_point_witness(answer, params: dict, ctx: dict | None = None) -> dict:
    """在 U=col(B) 中取 q，验证 ||x-q|| < ||x-BBᵀx||。

    用于反驳把 BBᵀx 当投影的实现；不要求 q 等于最优投影。
    params: {B, x, tol?}
    """
    _need(params, "B", "x")
    B, x = _mat(params["B"]), _vec(params["x"])
    if B is None or x is None:
        raise BadParams("B / x 形状不对")
    q = _vec(answer)
    if q is None or len(q) != len(x):
        return _bad(f"需要 {len(x)} 维向量")
    tol = float(params.get("tol", 1e-6))
    Bt = _transpose(B)
    inv = _inv(_matmul(Bt, B))
    if inv is None:
        raise BadParams("BᵀB 不可逆，这组 B 不能直接用该检验")
    q_in = _matvec(B, _matvec(inv, _matvec(Bt, q)))
    off = _norm([q[i] - q_in[i] for i in range(len(q))])
    if off > tol * max(1.0, _norm(q)):
        return _bad(f"{_fmt(q)} 不在 B 的张成空间里")
    tilde = _matvec(B, _matvec(Bt, x))
    dq = _norm([x[i] - q[i] for i in range(len(x))])
    dt = _norm([x[i] - tilde[i] for i in range(len(x))])
    if dq >= dt - 1e-9:
        return _bad(f"q 距 x 为 {dq:.4f}，没有比 BBᵀx 的 {dt:.4f} 更近")
    return _ok(f"q 距 x 为 {dq:.4f}，确实比 BBᵀx 的 {dt:.4f} 更近")


def interval_pair(answer, params: dict, ctx: dict | None = None) -> dict:
    """两个数作为开/闭区间的端点。params: {expected: [lo, hi], open?, tol?}"""
    exp = params.get("expected")
    if not isinstance(exp, (list, tuple)) or len(exp) != 2:
        raise BadParams("expected 必须是两个端点")
    lo, hi = float(exp[0]), float(exp[1])
    vals = _vec(answer)
    if vals is None or len(vals) != 2:
        return _bad("需要两个数（下端点、上端点）")
    tol = float(params.get("tol", 1e-6))
    if abs(vals[0] - lo) > tol * max(1.0, abs(lo)) or abs(vals[1] - hi) > tol * max(1.0, abs(hi)):
        return _bad(f"区间端点应为 {_fmt(lo)} 与 {_fmt(hi)}")
    if vals[0] >= vals[1]:
        return _bad("下端点必须小于上端点")
    shape = "开" if params.get("open") else "闭"
    return _ok(f"端点正确（{shape}区间），端点本身不满足严格不等式")


def number_pair(answer, params: dict, ctx: dict | None = None) -> dict:
    """一对数逐项匹配。params: {expected: [a, b], tol?}"""
    exp = params.get("expected")
    if not isinstance(exp, (list, tuple)) or len(exp) != 2:
        raise BadParams("expected 必须是两个数")
    vals = _vec(answer)
    if vals is None or len(vals) != 2:
        return _bad("需要两个数")
    tol = float(params.get("tol", 1e-3))
    for i in range(2):
        e = float(exp[i])
        if abs(vals[i] - e) > tol * max(1.0, abs(e)):
            return _bad(f"第 {i + 1} 个应当是 {_fmt(e)}")
    return _ok(f"和期望值 {_fmt([float(x) for x in exp])} 一致")


def dual_certificate_gap(answer, params: dict, ctx: dict | None = None) -> dict:
    """从学生填的 λ 计算原−对偶证书差距，并核验对偶可行与原问题可行。

    params: {A, b, c, x, lambda_key, tol?}
    """
    _need(params, "A", "b", "c", "x")
    A, b, c = _mat(params["A"]), _vec(params["b"]), _vec(params["c"])
    x = _vec(params["x"])
    if A is None or b is None or c is None or x is None:
        raise BadParams("A / b / c / x 形状不对")
    lam = _vec((ctx or {}).get(params.get("lambda_key") or "k1"))
    if lam is None:
        return _bad("先在上面填对偶乘子 λ")
    if len(lam) != len(b):
        return _bad(f"λ 应当是 {len(b)} 维")
    tol = float(params.get("tol", 1e-6))
    if any(v < -tol for v in lam):
        return _bad("λ 有负分量，不满足 λ≥0")
    At = _transpose(A)
    station = [c[i] + _dot(At[i], lam) for i in range(len(c))]
    if _norm(station) > tol * max(1.0, _norm(c), _norm(lam)):
        return _bad(f"c+Aᵀλ = {_fmt([round(v, 6) for v in station])}，不是零向量")
    Ax = _matvec(A, x)
    if any(Ax[i] > b[i] + tol * max(1.0, abs(b[i])) for i in range(len(b))):
        return _bad("原问题的 x 不可行（Ax≤b 不成立）")
    primal = _dot(c, x)
    dual = -_dot(b, lam)
    gap = primal - dual
    got = _num(answer)
    if got is None:
        return _bad("需要填证书差距")
    if abs(got - gap) > tol * max(1.0, abs(gap), abs(primal)):
        return _bad(f"由你的 λ 算出的差距是 {_fmt(gap)}，不是你填的 {_fmt(got)}")
    if abs(gap) > tol * max(1.0, abs(primal)):
        return _bad(f"证书差距为 {_fmt(gap)}，不为零：这个 λ 还不能证明最优")
    return _ok(f"差距为 0：对偶目标 {_fmt(dual)} 与原目标 {_fmt(primal)} 相遇")


HESSIAN_FORMULAS = {"x2_plus_y2_plus_x2y2"}


def _hessian_2d(formula: str, x: float, y: float):
    if formula not in HESSIAN_FORMULAS:
        raise BadParams(f"未知 Hessian 公式 {formula!r}")
    # f = x^2 + y^2 + x^2 y^2
    return [[2.0 + 2.0 * y * y, 4.0 * x * y],
            [4.0 * x * y, 2.0 + 2.0 * x * x]]


def nonpsd_hessian_point(answer, params: dict, ctx: dict | None = None) -> dict:
    """学生选的二维点处 Hessian 不是半正定。params: {formula, tol?}"""
    p = _vec(answer)
    if p is None or len(p) != 2:
        return _bad("要填一个二维点 (x0, y0)")
    H = _hessian_2d(str(params.get("formula") or ""), p[0], p[1])
    det = H[0][0] * H[1][1] - H[0][1] * H[1][0]
    tol = float(params.get("tol", 1e-9))
    if det >= -tol:
        return _bad(f"该点 det H = {_fmt(det)}，不是负的，Hessian 仍半正定")
    return _ok(f"该点 det H = {_fmt(det)} < 0，Hessian 不是半正定")


def negative_quadratic_at_point(answer, params: dict, ctx: dict | None = None) -> dict:
    """q 使学生所选点处的 Hessian 二次型为负。params: {point_key, formula, tol?}"""
    point = _vec((ctx or {}).get(params.get("point_key") or "k1"))
    if point is None or len(point) != 2:
        return _bad("先把上面的点 (x0, y0) 填好")
    q = _vec(answer)
    if q is None or len(q) != 2:
        return _bad("要填一个二维方向 q")
    if _norm(q) < 1e-9:
        return _bad("零向量不能当负曲率方向")
    H = _hessian_2d(str(params.get("formula") or ""), point[0], point[1])
    val = sum(q[i] * H[i][j] * q[j] for i in range(2) for j in range(2))
    tol = float(params.get("tol", 1e-9))
    if val >= -tol:
        return _bad(f"在你所选点，qᵀHq = {_fmt(val)}，不是负数")
    return _ok(f"在你所选点，qᵀHq = {_fmt(val)} < 0")


def spd_det_consistency(answer, params: dict, ctx: dict | None = None) -> dict:
    """读学生 k2 矩阵：对称、正定、行列式匹配，并与传播结果一致。

    params: {matrix_key, expected, det, tol?}
    """
    M = _mat((ctx or {}).get(params.get("matrix_key") or "k2"))
    if M is None:
        return _bad("先把协方差矩阵填好")
    n = len(M)
    if n == 0 or any(len(r) != n for r in M):
        return _bad("协方差应当是方阵")
    tol = float(params.get("tol", 1e-6))
    for i in range(n):
        for j in range(n):
            if abs(M[i][j] - M[j][i]) > tol * max(1.0, abs(M[i][j])):
                return _bad("协方差矩阵不对称")
    det = _det(M)
    if det is None or det <= 0:
        return _bad(f"det = {_fmt(det)}，不是正定矩阵")
    exp = _mat(params.get("expected"))
    if exp is None:
        raise BadParams("expected 不是矩阵")
    if len(exp) != n or any(len(exp[i]) != n for i in range(n)):
        raise BadParams("expected 形状不对")
    for i in range(n):
        for j in range(n):
            if abs(M[i][j] - exp[i][j]) > tol * max(1.0, abs(exp[i][j])):
                return _bad("矩阵与传播得到的协方差 AΣAᵀ 不一致")
    want = float(params.get("det"))
    if abs(det - want) > tol * max(1.0, abs(want)):
        return _bad(f"det = {_fmt(det)}，不是 {_fmt(want)}")
    got = _num(answer)
    if got is None:
        return _bad("需要填行列式")
    if abs(got - det) > tol * max(1.0, abs(det)):
        return _bad(f"你填的 det 与你矩阵的行列式 {_fmt(det)} 不一致")
    return _ok(f"矩阵对称正定，det = {_fmt(det)}，与传播结果一致")


REGISTRY: dict[str, dict] = {
    "matvec": {"fn": matvec, "params": ["W", "y"], "doc": "代入 Wx，和题目给的 y 比对"},
    "in_kernel": {"fn": in_kernel, "params": ["W"], "doc": "每个向量都在 W 的核里，且线性无关"},
    "orthonormal": {"fn": orthonormal, "params": [], "doc": "两两正交、单位长"},
    "projection_check": {"fn": projection_check, "params": ["B", "x"], "doc": "p 是否等于 B(BᵀB)⁻¹Bᵀx"},
    "path_compare": {"fn": path_compare, "params": ["A"], "doc": "两条路径算出来的结果是否一致（可读学生 Â）"},
    "number_in_range": {"fn": number_in_range, "params": [], "doc": "一个数是否落在给定区间"},
    "matrix_equal": {"fn": matrix_equal, "params": ["expected"], "doc": "矩阵与期望值逐项相等"},
    "determinant": {"fn": determinant, "params": [], "doc": "方阵行列式是否等于期望值（可只报值）"},
    "affine_map": {"fn": affine_map, "params": ["A", "b", "y"], "doc": "仿射映射 T(x)=Ax+b 的值"},
    "orthogonal_to": {"fn": orthogonal_to, "params": ["v"], "doc": "向量与给定方向正交（可要求非零）"},
    "quadratic_form_norm": {"fn": quadratic_form_norm, "params": ["pairs", "rho_key"], "doc": "按同题所选 ρ 算 s(e) 并核对", "context": True},
    "residual_check": {"fn": residual_check, "params": ["B", "x", "projection_key"], "doc": "r = x − p 且 Bᵀr = 0", "context": True},
    "int_list_equal": {"fn": int_list_equal, "params": ["values"], "doc": "一组整数与期望值相等"},
    "text_contains": {"fn": text_contains, "params": ["any_of"], "doc": "文本里出现指定关键词组合"},
    "text_has_number": {"fn": text_has_number, "params": [], "doc": "文本里至少有一个数字"},
    "linear_combo": {"fn": linear_combo, "params": ["B", "target_key"], "doc": "Bλ 是否等于同题另一个空填的向量", "context": True},
    "pair_difference": {"fn": pair_difference, "params": ["source_key"], "doc": "两个输入之差（非零）", "context": True},
    "closest_point_witness": {"fn": closest_point_witness, "params": ["B", "x", "projection_key"], "doc": "另取一点，验证它不比 p 更近", "context": True},
    "solution_dim": {"fn": solution_dim, "params": ["A", "b"], "doc": "线性方程组（可加附加行）的解集维数"},
    "in_span": {"fn": in_span, "params": ["basis"], "doc": "向量是否在给定向量组的张成里"},
    "outside_span": {"fn": outside_span, "params": ["basis"], "doc": "向量是否不在给定向量组的张成里（找反例用）"},
    "affine_projection": {"fn": affine_projection, "params": ["B", "x0", "y"], "doc": "y 在 x0+span(B) 上的最近点"},
    "affine_closest_witness": {"fn": affine_closest_witness, "params": ["B", "x0", "y", "projection_key"],
                               "doc": "在仿射集合里另取一点，验证不比 p 更近", "context": True},
    "distortion_witness": {"fn": distortion_witness, "params": ["A"],
                           "doc": "这对点被 A 拉伸/压缩了（否定保距）"},
    "quadratic_form": {"fn": quadratic_form, "params": ["M"], "doc": "xᵀMx 是否等于期望值"},
    "positive_definite": {"fn": positive_definite, "params": [], "doc": "对称矩阵是否正定（顺序主子式）"},
    "vector_equal": {"fn": vector_equal, "params": ["expected"], "doc": "向量与期望值逐项相等"},
    "negative_quadratic_witness": {"fn": negative_quadratic_witness, "params": ["M"],
                                    "doc": "非零向量 q 使 qᵀMq < 0（否定半正定用）"},
    "eigenvalue": {"fn": eigenvalue, "params": ["A"], "doc": "数是不是 A 的特征值（det(A−λI)=0）"},
    "eigenvector": {"fn": eigenvector, "params": ["A"], "doc": "非零向量 v 是否满足 Av=λv"},
    "singular_value": {"fn": singular_value, "params": ["A"], "doc": "数是不是 A 的奇异值（σ² 是 AᵀA 的特征值）"},
    "cholesky_factor": {"fn": cholesky_factor, "params": ["A"], "doc": "正对角下三角 L 是否满足 LLᵀ=A"},
    "manual": {"fn": manual, "params": [], "doc": "只存档，教师复核"},
    "joint_cov_check": {"fn": joint_cov_check, "params": [],
                        "doc": "联合分布表是否给出 Cov=0 但不独立的反例"},
    "vector_nonzero": {"fn": vector_nonzero, "params": [], "doc": "非零向量（可指定维数）"},
    "closer_point_witness": {"fn": closer_point_witness, "params": ["B", "x"],
                             "doc": "在 col(B) 中取点，反驳 BBᵀx 是最接近点"},
    "interval_pair": {"fn": interval_pair, "params": ["expected"],
                      "doc": "一对数作为区间端点（可标开区间）"},
    "number_pair": {"fn": number_pair, "params": ["expected"], "doc": "一对数逐项匹配"},
    "dual_certificate_gap": {"fn": dual_certificate_gap,
                             "params": ["A", "b", "c", "x", "lambda_key"],
                             "doc": "从学生 λ 核验对偶可行并算证书差距", "context": True},
    "nonpsd_hessian_point": {"fn": nonpsd_hessian_point, "params": ["formula"],
                             "doc": "所选点处 Hessian 不是半正定"},
    "negative_quadratic_at_point": {"fn": negative_quadratic_at_point,
                                    "params": ["point_key", "formula"],
                                    "doc": "在学生所选点求负曲率方向", "context": True},
    "spd_det_consistency": {"fn": spd_det_consistency,
                            "params": ["matrix_key", "expected", "det"],
                            "doc": "读取学生矩阵，核验对称正定、行列式与传播结果", "context": True},
}


def names() -> list[str]:
    return sorted(REGISTRY)


def validate_spec(validator: dict) -> None:
    """G2 用：名字必须存在，必填参数必须齐。"""
    if not isinstance(validator, dict):
        raise UnknownValidator("锚点没挂校验器")
    name = validator.get("name")
    if name not in REGISTRY:
        raise UnknownValidator(f"注册表里没有校验器 {name!r}，可用：{', '.join(names())}")
    missing = [k for k in REGISTRY[name]["params"] if (validator.get("params") or {}).get(k) in (None, "", [], {})]
    if missing:
        raise BadParams(f"校验器 {name} 缺参数：{', '.join(missing)}")


def check(validator: dict | None, answer, context: dict | None = None) -> dict:
    """入口：{"name": ..., "params": {...}} + 学生的作答 → {ok, detail}。"""
    if validator is None:
        return _manual("锚点没挂校验器（G2 不过）")
    validate_spec(validator)
    entry = REGISTRY[validator["name"]]
    try:
        return entry["fn"](answer, validator.get("params") or {}, context)
    except BadParams:
        raise
    except Exception as exc:  # 答案格式畸形不该把整页打挂
        return _bad(f"答案格式不对：{exc}")


# ---------------------------------------------------------------- 自检
if __name__ == "__main__":
    W12 = [[1, 2, 3], [2, 4, 6]]
    cases: list[tuple[str, dict, Any, bool | None]] = [
        ("P1 两个正确输入", {"name": "matvec", "params": {"W": W12, "y": [1, 2], "min": 2}},
         [[1, 0, 0], [0, 0.5, 0]], True),
        ("P1 只给一个", {"name": "matvec", "params": {"W": W12, "y": [1, 2], "min": 2}},
         [[1, 0, 0]], False),
        ("P1 两个相同", {"name": "matvec", "params": {"W": W12, "y": [1, 2], "min": 2}},
         [[1, 0, 0], [1, 0, 0]], False),
        ("P1 有一个映错", {"name": "matvec", "params": {"W": W12, "y": [1, 2], "min": 2}},
         [[1, 0, 0], [1, 1, 0]], False),
        ("核基正确", {"name": "in_kernel", "params": {"W": W12, "span_dim": 2}},
         [[2, -1, 0], [3, 0, -1]], True),
        ("核里但相关", {"name": "in_kernel", "params": {"W": W12}},
         [[2, -1, 0], [4, -2, 0]], False),
        ("不在核里", {"name": "in_kernel", "params": {"W": W12}},
         [[1, 0, 0]], False),
        ("标准正交基", {"name": "orthonormal", "params": {"count": 2, "dim": 3}},
         [[1, 0, 0], [0, 1, 0]], True),
        ("没归一", {"name": "orthonormal", "params": {"count": 2}},
         [[1, 0, 0], [0, 2, 0]], False),
        ("投影正确", {"name": "projection_check", "params": {"B": [[1, 0], [0, 1], [0, 0]], "x": [3, 4, 5]}},
         [3, 4, 0], True),
        ("两条路径一致", {"name": "path_compare",
                          "params": {"A": [[2, 1], [-1, 0]], "A_hat": [[1, 0], [0, 1]]}},
         [[1, 1], [3, -1], [1, 1]], True),
        ("两条路径不一致", {"name": "path_compare",
                            "params": {"A": [[2, 1], [-1, 0]], "A_hat": [[1, 0], [0, 1]]}},
         [[1, 1], [3, -1], [1, 0]], False),
        ("rho 合法", {"name": "number_in_range", "params": {"min": -1, "max": 1}}, 0.9, True),
        ("文本锚点", {"name": "manual", "params": {}}, "加一个条件让解唯一", None),
        ("仿射映射对上了", {"name": "affine_map",
                          "params": {"A": [[2, 1], [1, -3]], "b": [0, 1], "y": [0, 1]}}, [0, 0], True),
        ("仿射映射没对上", {"name": "affine_map",
                          "params": {"A": [[2, 1], [1, -3]], "b": [0, 1], "y": [0, 0]}}, [0, 0], False),
        ("行列式为零", {"name": "determinant", "params": {"expect": 0}}, [[1, 0], [0, 0]], True),
        ("行列式不为零", {"name": "determinant", "params": {"expect": 0}}, [[1, 0], [0, 1]], False),
        ("三阶行列式", {"name": "determinant", "params": {"expect": 1}},
         [[1, 2, 3], [0, 1, 4], [5, 6, 0]], True),
        ("矩阵对上了", {"name": "matrix_equal", "params": {"expected": [[2, 3], [-1, -1]]}}, [[2, 3], [-1, -1]], True),
        ("矩阵差一项", {"name": "matrix_equal", "params": {"expected": [[2, 3], [-1, -1]]}}, [[2, 3], [-1, -2]], False),
        ("矩阵近似值默认不过", {"name": "matrix_equal", "params": {"expected": [[0.001088]]}},
         [[0.00109]], False),
        ("矩阵近似值放宽容差后过", {"name": "matrix_equal",
                                     "params": {"expected": [[0.001088]], "tol": 0.0005}},
         [[0.00109]], True),
        ("与 (1,1) 正交", {"name": "orthogonal_to", "params": {"v": [1, 1], "nonzero": True}}, [1, -1], True),
        ("不正交", {"name": "orthogonal_to", "params": {"v": [1, 1]}}, [1, 1], False),
        ("零向量不算", {"name": "orthogonal_to", "params": {"v": [1, 1], "nonzero": True}}, [0, 0], False),
        ("条件写对", {"name": "text_contains",
                     "params": {"any_of": [["b=0"], ["b为零"], ["零向量", "b"]], "normalize_space": True}},
         "b = 0", True),
        ("条件写错", {"name": "text_contains", "params": {"any_of": [["b=0"]], "normalize_space": True}},
         "b 可以是任何向量", False),
        ("反例带数字", {"name": "text_has_number", "params": {}}, "取 A=[[1,0],[0,1]]", True),
        ("反例没数字", {"name": "text_has_number", "params": {}}, "用一个反例即可", None),
        ("维数 2→3", {"name": "int_list_equal", "params": {"values": [2, 3]}}, [2, 3], True),
        ("维数反了", {"name": "int_list_equal", "params": {"values": [2, 3]}}, [3, 2], False),
        ("核向量非零", {"name": "in_kernel", "params": {"W": [[1, 2, 3], [2, 4, 6]], "nonzero": True}}, [[2, -1, 0]], True),
        ("只给零向量不算", {"name": "in_kernel", "params": {"W": [[1, 2, 3], [2, 4, 6]], "nonzero": True}}, [[0, 0, 0]], False),
        ("二次型算对", {"name": "quadratic_form",
                            "params": {"M": [[1, 2], [2, 1]], "expect": -2}}, [1, -1], True),
        ("二次型不为 0", {"name": "quadratic_form",
                          "params": {"M": [[1, 2], [2, 1]], "expect": 0}}, [1, 0], False),
        ("正定", {"name": "positive_definite", "params": {}}, [[2, 1], [1, 2]], True),
        ("不正定", {"name": "positive_definite", "params": {}}, [[1, 2], [2, 1]], False),
        ("非对称", {"name": "positive_definite", "params": {}}, [[1, 2], [0, 1]], False),
        ("负二次型见证", {"name": "negative_quadratic_witness", "params": {"M": [[1, 2], [2, 1]]}}, [1, -1], True),
        ("负二次型见证：不为负", {"name": "negative_quadratic_witness", "params": {"M": [[1, 2], [2, 1]]}}, [1, 0], False),
        ("负二次型见证：零向量", {"name": "negative_quadratic_witness", "params": {"M": [[1, 2], [2, 1]]}}, [0, 0], False),
        ("向量对上了", {"name": "vector_equal", "params": {"expected": [-8, -5]}}, [-8, -5], True),
        ("向量写成一行", {"name": "vector_equal", "params": {"expected": [-8, -5]}}, [[-8, -5]], True),
        ("向量错一项", {"name": "vector_equal", "params": {"expected": [-8, -5]}}, [-8, -4], False),
        ("特征值对", {"name": "eigenvalue", "params": {"A": [[2, 1], [1, 2]]}}, 3, True),
        ("特征值错", {"name": "eigenvalue", "params": {"A": [[2, 1], [1, 2]]}}, 4, False),
        ("指定特征值", {"name": "eigenvalue", "params": {"A": [[2, 1], [1, 2]], "expect": 1}}, 1, True),
        ("特征向量对", {"name": "eigenvector", "params": {"A": [[2, 1], [1, 2]]}}, [1, 1], True),
        ("特征向量不是", {"name": "eigenvector", "params": {"A": [[2, 1], [1, 2]]}}, [1, 0], False),
        ("零向量不是特征向量", {"name": "eigenvector", "params": {"A": [[2, 1], [1, 2]]}}, [0, 0], False),
        ("奇异值对", {"name": "singular_value", "params": {"A": [[3, 0], [0, 2]]}}, 3, True),
        ("奇异值错", {"name": "singular_value", "params": {"A": [[3, 0], [0, 2]]}}, 1, False),
        ("Cholesky 对", {"name": "cholesky_factor", "params": {"A": [[4, 2], [2, 5]]}},
         [[2, 0], [1, 2]], True),
        ("Cholesky 错", {"name": "cholesky_factor", "params": {"A": [[4, 2], [2, 5]]}},
         [[2, 0], [1, 3]], False),
        ("解集维数：唯一", {"name": "solution_dim",
                              "params": {"A": [[1, 2, 0], [0, 1, 1]], "b": [1, 1],
                                         "extra": [[[1, 0, 0], 0]]}}, 0, True),
        ("解集维数：说是直线其实是 1", {"name": "solution_dim",
                                          "params": {"A": [[1, 2, 0], [0, 1, 1]], "b": [1, 1]}}, 1, True),
        ("解集维数：填错", {"name": "solution_dim",
                            "params": {"A": [[1, 2, 0], [0, 1, 1]], "b": [1, 1]}}, 2, False),
        ("解集维数：无解", {"name": "solution_dim",
                            "params": {"A": [[1, 1], [1, 1]], "b": [1, 2]}}, -1, True),
        ("在张成里", {"name": "in_span", "params": {"basis": [[1, 2, 0], [0, 1, 1]]}}, [1, 3, 1], True),
        ("不在张成里", {"name": "in_span", "params": {"basis": [[1, 2, 0], [0, 1, 1]]}}, [1, 0, 0], False),
        ("仿射最近点对上了", {"name": "affine_projection",
                              "params": {"B": [[1, 1], [1, 0], [0, 1]], "x0": [1, -1, 0], "y": [5, -1, 1]}},
         [4, 0, 2], True),
        ("仿射最近点算错", {"name": "affine_projection",
                            "params": {"B": [[1, 1], [1, 0], [0, 1]], "x0": [1, -1, 0], "y": [5, -1, 1]}},
         [4, 0, 3], False),
        ("保距反例：距离确实变了", {"name": "distortion_witness", "params": {"A": [[1, 1], [0, 1]]}},
         [[0, 0], [0, 1]], True),
        ("保距反例：点选错了", {"name": "distortion_witness", "params": {"A": [[1, 1], [0, 1]]}},
         [[0, 0], [1, 0]], False),
        ("反例：确实不在张成里", {"name": "outside_span", "params": {"basis": [[1, 0]]}}, [0, 1], True),
        ("反例：还在张成里", {"name": "outside_span", "params": {"basis": [[1, 0]]}}, [2, 0], False),
        ("联合反例：四分表", {"name": "joint_cov_check", "params": {"values": [-1, 0, 1]}},
         [[0, 0.25, 0], [0.25, 0, 0.25], [0, 0.25, 0]], True),
        ("联合反例：三分之一表", {"name": "joint_cov_check", "params": {"values": [-1, 0, 1]}},
         [[0, 0, 1 / 3], [0, 1 / 3, 0], [0, 0, 1 / 3]], True),
        ("联合表其实独立", {"name": "joint_cov_check", "params": {"values": [-1, 0, 1]}},
         [[1 / 9] * 3, [1 / 9] * 3, [1 / 9] * 3], False),
        ("联合表协方差非零", {"name": "joint_cov_check", "params": {"values": [-1, 0, 1]}},
         [[1 / 3, 0, 0], [0, 1 / 3, 0], [0, 0, 1 / 3]], False),
        ("联合表概率和不对", {"name": "joint_cov_check", "params": {"values": [-1, 0, 1]}},
         [[0, 0.2, 0], [0.2, 0, 0.2], [0, 0.2, 0]], False),
        ("没挂校验器", None, "任意", None),
    ]
    bad = 0
    for label, spec, ans, want in cases:
        got = check(spec, ans)
        flag = "ok " if got["ok"] == want else "FAIL"
        bad += got["ok"] != want
        print(f"[{flag}] {label}: ok={got['ok']} {got['detail']}")
    ctx_cases = [
        ("按 ρ 核对评分", {"name": "quadratic_form_norm",
                           "params": {"pairs": [[1, 1], [1.5, 0]], "rho_key": "k2"}},
         [1.789, 1.5], {"k2": 0.6}, True),
        ("评分对不上", {"name": "quadratic_form_norm",
                        "params": {"pairs": [[1, 1], [1.5, 0]], "rho_key": "k2"}},
         [1.0, 1.5], {"k2": 0.6}, False),
        ("ρ 不合法先复核", {"name": "quadratic_form_norm",
                            "params": {"pairs": [[1, 1], [1.5, 0]], "rho_key": "k2"}},
         [1.0, 1.5], {"k2": 1.2}, None),
        ("残差正确", {"name": "residual_check",
                      "params": {"B": [[1, 1], [0, 1], [1, 0]], "x": [1, 2, 0], "projection_key": "k1"}},
         [-1 / 3, 1 / 3, 1 / 3], {"k1": [4 / 3, 5 / 3, -1 / 3]}, True),
        ("残差错", {"name": "residual_check",
                    "params": {"B": [[1, 1], [0, 1], [1, 0]], "x": [1, 2, 0], "projection_key": "k1"}},
         [0, 0, 0], {"k1": [4 / 3, 5 / 3, -1 / 3]}, False),
        ("没填投影先判错", {"name": "residual_check",
                            "params": {"B": [[1, 1], [0, 1], [1, 0]], "x": [1, 2, 0], "projection_key": "k1"}},
         [-1 / 3, 1 / 3, 1 / 3], {}, False),
        ("还要求与法向正交", {"name": "orthonormal",
                              "params": {"count": 1, "dim": 3, "orthogonal_to": [[1, -1, -1]]}},
         [[2 ** 0.5 / 2, 2 ** 0.5 / 2, 0]], None, True),
        ("B 的系数对上了", {"name": "linear_combo",
                             "params": {"B": [[1, 1], [0, 1], [1, 0]], "target_key": "k1"}},
         [3, 4], {"k1": [7, 4, 3]}, True),
        ("B 的系数不对", {"name": "linear_combo",
                          "params": {"B": [[1, 1], [0, 1], [1, 0]], "target_key": "k1"}},
         [1, 1], {"k1": [7, 4, 3]}, False),
        ("目标向量还没填", {"name": "linear_combo",
                            "params": {"B": [[1, 1], [0, 1], [1, 0]], "target_key": "k1"}},
         [3, 4], {}, False),
        ("差算对了", {"name": "pair_difference", "params": {"source_key": "k1"}},
         [2, -1, 0], {"k1": [[1, 0, 0], [3, -1, 0]]}, True),
        ("差的顺序反了也行", {"name": "pair_difference", "params": {"source_key": "k1"}},
         [-2, 1, 0], {"k1": [[1, 0, 0], [3, -1, 0]]}, True),
        ("差和输入对不上", {"name": "pair_difference", "params": {"source_key": "k1"}},
         [1, 1, 0], {"k1": [[1, 0, 0], [3, -1, 0]]}, False),
        ("差是零", {"name": "pair_difference", "params": {"source_key": "k1"}},
         [0, 0, 0], {"k1": [[1, 0, 0], [3, -1, 0]]}, False),
        ("差：输入还没填", {"name": "pair_difference", "params": {"source_key": "k1"}},
         [2, -1, 0], {"k1": [[1, 0, 0]]}, False),
        ("差：输入填好了", {"name": "pair_difference", "params": {"source_key": "k1"}},
         [2, -1, 0], {"k1": [[1, 0, 0], [3, -1, 0]]}, True),
        ("仿射：另取一点都不更近", {"name": "affine_closest_witness",
                                     "params": {"B": [[1, 1], [1, 0], [0, 1]], "x0": [1, -1, 0],
                                                "y": [5, -1, 1], "projection_key": "k1"}},
         [3, 0, 1], {"k1": [4, 0, 2]}, True),
        ("仿射：取的点更近", {"name": "affine_closest_witness",
                              "params": {"B": [[1, 1], [1, 0], [0, 1]], "x0": [1, -1, 0],
                                         "y": [5, -1, 1], "projection_key": "k1"}},
         [4, 0, 2], {"k1": [10, 0, 0]}, False),
        ("仿射：点不在集合里", {"name": "affine_closest_witness",
                                "params": {"B": [[1, 1], [1, 0], [0, 1]], "x0": [1, -1, 0],
                                           "y": [5, -1, 1], "projection_key": "k1"}},
         [9, 9, 9], {"k1": [4, 0, 2]}, False),
        ("取个更远的点", {"name": "closest_point_witness",
                            "params": {"B": [[1, 1], [0, 1], [1, 0]], "x": [1, 2, 0], "projection_key": "k1"}},
         [2, 1, 1], {"k1": [4 / 3, 5 / 3, -1 / 3]}, True),
        ("取的点离得更近", {"name": "closest_point_witness",
                             "params": {"B": [[1, 1], [0, 1], [1, 0]], "x": [1, 2, 0], "projection_key": "k1"}},
         [4 / 3, 5 / 3, -1 / 3], {"k1": [3, 3, 0]}, False),
        ("不在平面里的点", {"name": "closest_point_witness",
                            "params": {"B": [[1, 1], [0, 1], [1, 0]], "x": [1, 2, 0], "projection_key": "k1"}},
         [1, 1, 1], {"k1": [4 / 3, 5 / 3, -1 / 3]}, False),
        ("和 p 一样", {"name": "closest_point_witness",
                       "params": {"B": [[1, 1], [0, 1], [1, 0]], "x": [1, 2, 0], "projection_key": "k1"}},
         [4 / 3, 5 / 3, -1 / 3], {"k1": [4 / 3, 5 / 3, -1 / 3]}, False),
        ("z 不能为零", {"name": "path_compare",
                        "params": {"A": [[2, 1], [-1, 0]], "A_hat": [[2, 1], [-1, 0]], "nonzero_z": True}},
         [[0, 0], [0, 0], [0, 0]], None, False),
    ]
    for label, spec, ans, ctx, want in ctx_cases:
        got = check(spec, ans, ctx)
        flag = "ok " if got["ok"] == want else "FAIL"
        bad += got["ok"] != want
        print(f"[{flag}] {label}: ok={got['ok']} {got['detail']}")

    try:
        check({"name": "不存在的", "params": {}}, [1])
        print("[FAIL] 未知校验器没报错"); bad += 1
    except UnknownValidator as exc:
        print(f"[ok ] 未知校验器被拦下：{exc}")
    try:
        check({"name": "matvec", "params": {"W": W12}}, [1])
        print("[FAIL] 缺参数没报错"); bad += 1
    except BadParams as exc:
        print(f"[ok ] 缺参数被拦下：{exc}")
    print(f"\n{len(cases) + 2 - bad}/{len(cases) + 2} 通过")
    raise SystemExit(1 if bad else 0)
