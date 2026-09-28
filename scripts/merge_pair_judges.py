# -*- coding: utf-8 -*-
r"""把同实例配对重判的结果还原成可对比的两个批次目录。

输入：data/mqi/batches/pair_r4r5/shard{N}_{P,Q}.json（评判者写的，id 带前缀 P/Q）
顺序映射：奇数片 P=r4；偶数片 Q=r4（见 pair_r4r5/_order.json，由重判工作流的返回写定）。
输出：data/mqi/batches/r4p/ 与 r5p/（_key.json 复制原批次，judge_result.json 为还原后的判定），
之后即可用 compare_batches.py --old r4p --new r5p 做同实例配对对比。

用途（docs/12 §八）：GLM 判官的**实例间漂移量**（r4 原判 vs r4p 同文本重判）
与**固定实例下的机制效应**（r4p vs r5p，同一批实例背靠背判的）。
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAIR = ROOT / "data" / "mqi" / "batches" / "pair_r4r5"

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def main() -> int:
    order = json.loads((PAIR / "_order.json").read_text(encoding="utf-8"))
    # order: {"1": "r4_first", "2": "r5_first", ...}；P 组 = 先判的那组
    for real, tag in (("r4", "r4p"), ("r5", "r5p")):
        src = ROOT / "data" / "mqi" / "batches" / real
        dst = ROOT / "data" / "mqi" / "batches" / tag
        dst.mkdir(exist_ok=True)
        shutil.copy(src / "_key.json", dst / "_key.json")
        blind_ids = {x["id"] for x in json.loads((src / "blind.json").read_text(encoding="utf-8"))}
        rows: dict[str, dict] = {}
        for p in sorted(PAIR.glob("shard*_P.json")):
            n = int(p.stem.split("_")[0].replace("shard", ""))
            first = order[str(n)]          # "r4_first" / "r5_first"
            for suffix, batch in (("P", first), ("Q", "r5_first" if first == "r4_first" else "r4_first")):
                if batch != real:
                    continue
                f = PAIR / f"shard{n}_{suffix}.json"
                for r in json.loads(f.read_text(encoding="utf-8")):
                    rid = r["id"].replace("P", "q", 1).replace("Q", "q", 1)
                    if rid not in blind_ids:
                        print(f"⚠️ {f.name} 里的 {r['id']} 还原成 {rid} 不在 {real} blind 里")
                        continue
                    if rid in rows:
                        print(f"⚠️ {real} 重复判定 {rid}")
                    rows[rid] = {**r, "id": rid}
        missing = blind_ids - set(rows)
        if missing:
            print(f"[{tag}] ✗ 缺 {len(missing)} 条，不写盘：{sorted(missing)[:6]}…")
            continue
        out = dst / "judge_result.json"
        out.write_text(json.dumps([rows[i] for i in sorted(rows)],
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[{tag}] 已写 {out.name}（{len(rows)} 条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
