# -*- coding: utf-8 -*-
"""出题产线 CLI：分步生成、每步过闸门，产物落到 data/gen_out/。

网页那边（/generate）走的是同一套 platform/pipeline.py，只是把每一步点出来。

用法：
  python scripts/gen_question.py --chapter L01 --nodes subspace,linear_combination \
      --intent "……" [--rules numbers,counterexample]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))

import pipeline   # noqa: E402

OUT = ROOT / "data" / "gen_out"


def say(msg: str) -> None:
    print("  " + msg, flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", required=True)
    ap.add_argument("--nodes", required=True)
    ap.add_argument("--intent", required=True)
    ap.add_argument("--rules", default="", help="逗号分隔：" + ",".join(pipeline.RULES))
    args = ap.parse_args()

    nodes = [n.strip() for n in args.nodes.split(",") if n.strip()]
    rules = [r.strip() for r in args.rules.split(",") if r.strip()]
    bad_rules = [r for r in rules if r not in pipeline.RULES]
    if bad_rules:
        print("未知约束:", bad_rules, "可选:", list(pipeline.RULES))
        return 2
    try:
        titles = pipeline.node_titles(args.chapter, nodes)
    except ValueError as exc:
        print(exc)
        return 2

    t0 = time.time()

    def stop(stage: str, issues: list[str]) -> int:
        print(f"\n【停在 {stage}】{len(issues)} 条没过：")
        for x in issues[:6]:
            print("  - " + x)
        print("\n这一版不入库、也不算完成；请按上面几条重跑，或人工介入。")
        return 1

    print("A 出题面与解答…")
    q = pipeline.stage_draft(args.chapter, nodes, args.intent, titles, rules)
    bad = pipeline.check_draft(q) + pipeline.check_rules(q, rules)
    if bad:
        return stop("A 正确性", bad)

    probs = []
    for k in range(3):
        c = pipeline.critique(q)
        probs = c["problems"]
        note = c["scenario_note"]
        if not probs and not note:
            break
        say(f"复核第 {k + 1} 轮：{len(probs)} 条数学问题" + (f"，情境建议：{note[:30]}" if note else ""))
        q = pipeline.revise(q, probs + (["情境建议：" + note] if note else []))
    if probs:
        return stop("A 复核", probs)
    bad = pipeline.check_draft(q) + pipeline.check_rules(q, rules)
    if bad:
        return stop("A 正确性（复核后）", bad)

    print("B 设计锚点…")
    q["anchors"] = pipeline.stage_anchors(q)
    bad = pipeline.check_anchors(q["anchors"])
    if bad:
        return stop("B 锚点", bad)

    print("C 设计校验…")
    q["checks"] = pipeline.stage_checks(q, q["anchors"])
    bad = pipeline.check_checks(q["checks"], q["anchors"])
    if bad:
        return stop("C 校验", bad)

    print("D 评分依据与界面…")
    meta = pipeline.stage_meta(q, q["anchors"], q["checks"], args.chapter, nodes)
    q["requirements"] = meta.get("requirements") or []
    q["ui"] = meta.get("ui") or {}
    q["meta"] = meta.get("meta") or {"chapter": args.chapter, "nodes": nodes, "difficulty": "basic"}
    q["design"] = meta.get("design") or {}

    gates = pipeline.final_gates(q, args.chapter, nodes, rules)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"staged_{time.strftime('%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"input": {"chapter": args.chapter, "nodes": nodes,
                                          "intent": args.intent, "rules": rules},
                                "question": q, "gates": gates, "ts": time.time()},
                               ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== 总闸门 ===")
    for name, ok, detail in gates:
        print(("PASS " if ok else "FAIL ") + name + ("  " + detail if detail else ""))
    print(f"\n用时 {time.time() - t0:.1f}s，产物 {path}")
    print("\n=== 题面 ===\n" + (q.get("statement") or ""))
    print("\n=== 锚点 ===")
    for a in q.get("anchors") or []:
        print(f"- {a.get('key')} [{a.get('type')}] {a.get('label')}  ← {(a.get('validator') or {}).get('name')}")
    print("\n=== 校验 ===")
    for c in q.get("checks") or []:
        print(f"- {c.get('id')} {c.get('title')} / {c.get('prompt')}")
    return 0 if all(g[1] for g in gates) else 1


if __name__ == "__main__":
    raise SystemExit(main())
