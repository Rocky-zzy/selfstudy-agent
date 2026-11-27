# -*- coding: utf-8 -*-
"""给 P2 / P5 / P6 配三步校验（内容），写进 seed_paper.json 并同步到库。幂等。

校验只补"锚点没覆盖、但值得学生自查"的部分：
- P2.c1：判断二的反例——平移量不在 U 里，平移后的集合才会丢掉原点
- P5.c1：在平面里另取一点，验证 p 确实最近（最小性）
- P6.c1：b₃ 是 b₁、b₂ 的组合（零残差 = 冗余的机器见证）

P1 故意不配：两个锚点已经把能验的都验了，再配就是换个方式重算。
P3 / P4 也留空：锚点已经覆盖了它们唯一的可机器验结论，凑一条只会是废动作。

用法：python scripts/attach_checks.py [--dry]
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

# 标准：① 和锚点不同角度；② 只说验证什么，怎么验归学生。
CHECKS: dict[str, list[dict]] = {
    "P1": [],
    "P2": [
        {"id": "c1", "kind": "counterexample", "title": "平移之后还算不算子空间",
         "prompt": "取 U 为 x 轴（所有形如 (t, 0) 的向量）。填一个平移量 x₀，"
                   "使 x₀ + U 这个集合不含原点。",
         "inputs": [{"key": "x0", "type": "vector", "dim": 2, "label": "x₀"}],
         "evaluator": {"name": "outside_span", "params": {"basis": [[1, 0]]}},
         "reference_inputs": {"x0": [0, 1]}},
    ],
    "P5": [
        {"id": "c1", "kind": "property", "title": "在平面里另取一点，和 p 比谁更近",
         "prompt": "在 B 张成的平面里另取一个点 q（不要用 p），填进来。",
         "inputs": [{"key": "q", "type": "vector", "dim": 3, "label": "q"}],
         "evaluator": {"name": "closest_point_witness",
                       "params": {"B": B_P5, "x": [1, 2, 0], "projection_key": "k1"}}},
    ],
    "P6": [
        {"id": "c1", "kind": "property", "title": "b₃ 是前两个方向的组合",
         "prompt": "把 b₃ 写成 b₁、b₂ 的组合，填这两个系数（b₃ = λ₁b₁ + λ₂b₂ 里的 λ₁、λ₂）。",
         "inputs": [{"key": "lam", "type": "numbers", "dim": 2, "label": "λ₁, λ₂"}],
         "evaluator": {"name": "matvec",
                       "params": {"W": [[1, 1], [1, 0], [0, 1]], "y": [2, 1, 1]}},
         "reference_inputs": {"lam": [1, 1]}},
    ],
}


def main() -> int:
    dry = "--dry" in sys.argv
    paper = json.loads(SEED.read_text(encoding="utf-8"))
    n = 0
    for q in paper.get("questions", []):
        code = q.get("code", "")
        if code in CHECKS:
            q["checks"] = CHECKS[code]
            n += len(CHECKS[code])
            print(f"{code}: {len(CHECKS[code])} 条 —— " + "、".join(c["title"] for c in CHECKS[code]))
    if dry:
        print("（--dry：没有写文件）")
        return 0
    SEED.write_text(json.dumps(paper, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    synced = store.sync_seed_meta()
    print(f"写入 seed_paper.json，同步 {synced} 道题；共 {n} 条校验")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
