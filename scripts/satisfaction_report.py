# -*- coding: utf-8 -*-
r"""满意度数据的**整理**入口：把 data/ratings.jsonl 列成表，只计数、不下结论。

为什么存在：主指标是满意度（`README` §二.2），数据落在 ratings.jsonl（含当时的讲解原文）。
`/api/stats` 只报条数与分布；本脚本补齐**离线查看**：逐条列目 + 按条件/讲法/素材分组的
计数与均值，并在显著位置写明**口径红线**（n=1、主观产品指标、不能外推）。

红线（`docs/03` §四.4 / `docs/07` §五）：满意度按定义主观，不能用来声称"讲解质量更高"；
smoke test 写入的 `[smoke test]` 记录要排除；样本没到可下结论的量级前，这里只有"记录"没有"结论"。

用法：
    python scripts/satisfaction_report.py                 # 全部记录
    python scripts/satisfaction_report.py --material rosen-ch1
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "data" / "ratings.jsonl"

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--material", default="", help="只看某素材（如 rosen-ch1）")
    args = ap.parse_args()

    if not PATH.exists():
        print(f"还没有数据文件：{PATH}（用界面打分后生成，见 docs/06 §三）")
        return 0

    rows = []
    for line in PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if "[smoke test]" in (r.get("reason") or "") + (r.get("question") or ""):
            continue  # 自检记录不是真实评分（docs/06 §六）
        if args.material and r.get("material") != args.material:
            continue
        rows.append(r)

    print(f"共 {len(rows)} 条真实评分"
          + (f"（素材 {args.material}）" if args.material else "") + "——"
            "n=1 被试、满意度是主观产品指标：**只整理，不下结论**")
    print("=" * 96)

    def cell(r: dict, k: str, w: int) -> str:
        return f"{str(r.get(k) or '—'):<{w}}"  # 旧记录可能缺字段

    for r in rows:
        q = (r.get("question") or "")[:36]
        reason = (r.get("reason") or "")[:52]
        print(f"{(r.get('ts') or '')[:16]}  {cell(r, 'material', 10)} {cell(r, 'lecture', 5)}"
              f" {cell(r, 'teaching', 9)} {cell(r, 'condition', 10)}"
              f" {r.get('score', '?')}分  {q}")
        if reason:
            print(f"{'':68}└ {reason}")

    if not rows:
        print("(无记录)")
        return 0

    print("-" * 96)
    for key in ("condition", "teaching", "material"):
        groups: dict[str, list[int]] = defaultdict(list)
        for r in rows:
            if isinstance(r.get("score"), int):
                groups[str(r.get(key))].append(r["score"])
        parts = [f"{k}: {len(v)}条 均值 {sum(v)/len(v):.2f}"
                 for k, v in sorted(groups.items()) if v]
        print(f"按{key}分组（计数与均值，**不是结论**）：{'；'.join(parts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
