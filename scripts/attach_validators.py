# -*- coding: utf-8 -*-
"""给现有 6 题的锚点补 validator 字段（出题产线契约 §2.2）。

做法：改 platform/seed_paper.json（单一来源），再 store.sync_seed_meta() 推进数据库。
可重复执行（幂等）。

用法：python scripts/attach_validators.py [--dry]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))

import store  # noqa: E402

SEED = ROOT / "platform" / "seed_paper.json"

W_P1 = [[1, 2, 3], [2, 4, 6]]
B_P5 = [[1, 1], [0, 1], [1, 0]]
X_P5 = [1, 2, 0]
AHAT_P3 = [[2, 3], [-1, -1]]

# code -> key -> validator。参数全部来自原来写死在 anchors.py 里的常量。
MAP: dict[str, dict[str, dict]] = {
    "P1": {
        "k1": {"name": "matvec", "params": {"W": W_P1, "y": [1, 2], "min": 2}},
        "k2": {"name": "manual", "params": {}},
    },
    "P2": {
        "k1": {"name": "text_contains",
               "params": {"any_of": [["b=0"], ["b为零"], ["零向量", "b"], ["b是零"]],
                          "normalize_space": True,
                          "missing": "条件应当是 b = 0（b 是零向量）"}},
        "k2": {"name": "text_contains",
               "params": {"any_of": [["x0∈U"], ["x_0∈U"], ["在U中"], ["属于U"], ["x0在", "U"]],
                          "normalize_space": True,
                          "missing": "条件应当是 x₀ ∈ U"}},
        "k3": {"name": "text_has_number", "params": {}},
    },
    "P3": {
        "k1": {"name": "matrix_equal", "params": {"expected": AHAT_P3}},
        # 两条路径都必须等于 Âz，且 z 非零 —— 用同一个矩阵跑两遍
        "k2": {"name": "path_compare",
               "params": {"A": AHAT_P3, "A_hat": AHAT_P3, "nonzero_z": True}},
    },
    "P4": {
        "k1": {"name": "orthogonal_to", "params": {"v": [1, 1], "nonzero": True}},
        "k2": {"name": "number_in_range", "params": {"min": 0.5, "max": 0.8, "abs_lt": 1}},
        "k3": {"name": "quadratic_form_norm",
               "params": {"pairs": [[1, 1], [1.5, 0]], "rho_key": "k2", "tol": 0.002}},
    },
    "P5": {
        "k1": {"name": "projection_check", "params": {"B": B_P5, "x": X_P5}},
        "k2": {"name": "residual_check", "params": {"B": B_P5, "x": X_P5, "projection_key": "k1"}},
    },
    "P6": {
        "k1": {"name": "orthonormal",
               "params": {"count": 2, "dim": 3, "orthogonal_to": [[1, -1, -1]]}},
        "k2": {"name": "orthonormal",
               "params": {"count": 1, "dim": 3,
                          "orthogonal_to": [[0.7071067811865476, 0.7071067811865476, 0.0],
                                            [0.4082482904638631, -0.4082482904638631,
                                             0.8164965809277261]]}},
        "k3": {"name": "int_list_equal", "params": {"values": [2, 3]}},
    },
}


def main() -> int:
    dry = "--dry" in sys.argv
    paper = json.loads(SEED.read_text(encoding="utf-8"))
    missing: list[str] = []
    added = 0
    for q in paper.get("questions", []):
        code = q.get("code", "")
        m = MAP.get(code, {})
        for a in q.get("anchors", []):
            spec = m.get(a.get("key"))
            if spec is None:
                missing.append(f"{code}.{a.get('key')}")
                continue
            if a.get("validator") != spec:
                added += 1
            a["validator"] = spec
    if missing:
        print("没有映射的锚点：", ", ".join(missing))
    print(f"新增/更新 validator：{added} 个")
    if dry:
        print("（--dry：没有写文件）")
        return 0 if not missing else 1
    SEED.write_text(json.dumps(paper, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    n = store.sync_seed_meta()
    print(f"已写回 seed_paper.json，并同步 {n} 道题到数据库")
    # 回读核对
    import sqlite3
    c = sqlite3.connect(store.DB)
    rows = c.execute("select code, anchors from questions").fetchall()
    ok = tot = 0
    for code, raw in rows:
        for a in json.loads(raw or "[]"):
            tot += 1
            ok += 1 if a.get("validator") else 0
    print(f"数据库核对：{ok}/{tot} 个锚点带 validator")
    return 0 if not missing and ok == tot else 1


if __name__ == "__main__":
    raise SystemExit(main())
