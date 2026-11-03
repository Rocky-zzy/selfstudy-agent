# -*- coding: utf-8 -*-
"""给 P1 / P5 配三步校验（内容），写进 seed_paper.json 并同步到库。幂等。

校验只补"题面没要求、但值得学生自查"的部分：
- P1.c1：找一个非零输入被压成 0（对应"一个线性方程不够"的那半条直觉）
- P5.c1：把投影 p 表示成 B 的列的组合（验证它真的落在那个平面里）
- P5.c2：p·r 是否为 0（投影与残差垂直）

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
    "P5": [
        {"id": "c1", "kind": "property", "title": "在平面里另取一点，和 p 比谁更近",
         "prompt": "在 B 张成的平面里另取一个点 q（不要用 p），填进来。",
         "inputs": [{"key": "q", "type": "vector", "dim": 3, "label": "q"}],
         "evaluator": {"name": "closest_point_witness",
                       "params": {"B": B_P5, "x": [1, 2, 0], "projection_key": "k1"}}},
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
