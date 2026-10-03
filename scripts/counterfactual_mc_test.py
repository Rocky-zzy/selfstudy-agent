# -*- coding: utf-8 -*-
"""M2-c 误解管道反事实测试（docs/20 §3.6；判据预注册，用户 2026-10-03 批准）。

流程（四步，两步是子代理，两步是本脚本的确定性计算）：
    1. sample       本脚本：从真实图谱随机抽 N 条易错点（带种子，可复现）
    2. 造对话       ZCode 子代理：扮"持有该误解的学生"生成合成对话（学生用自己的话，
                    不许照抄易错点原文——防止 quote 匹配泄露答案）
    3. prepare-infer 本脚本：为每段对话生成与生产管道**完全相同**的推断输入
                    （候选集=节点归属+前置链；不含真值标记——盲判）
    4. 盲判         ZCode 子代理：按生产契约判 误解/quote/置信度，不知道真值
    5. score        本脚本：机械评分 + 对照预注册判据

预注册判据（不达标就调管道再测，不硬上线）：
    - top-3 命中率 ≥ 60%（盲判疑似条目按置信度排序，前 3 含真值键）
    - 每段对话误报 ≤ 1 条（判成疑似但 key≠真值）
    - quote 回溯违规 = 0（每条 quote 必须逐字在对话原文里）

用法：
    python scripts/counterfactual_mc_test.py sample --n 3 --seed 42
    python scripts/counterfactual_mc_test.py prepare-infer
    python scripts/counterfactual_mc_test.py score
    （各步骤的子代理 I/O 文件都在 data/profile/counterfactual/ 下）
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent / "app"
ROOT = APP_DIR.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import student_profile as sp  # noqa: E402
from graph_inject import load_graph  # noqa: E402

WORK_DIR = ROOT / "data" / "profile" / "counterfactual"
SCOPE = "rosen-ch1"  # 主数据集
CRITERIA = {"top3_rate_min": 0.60, "max_fp_per_dialogue": 1, "quote_violations_max": 0}


def _graph() -> dict:
    return load_graph(SCOPE)


def _nodes_by_id(graph: dict) -> dict:
    return {n["id"]: n for n in graph.get("nodes") or []}


def cmd_sample(n: int, seed: int) -> None:
    graph = _graph()
    entries = []
    for node in graph.get("nodes") or []:
        for i, text in enumerate(node.get("misconceptions") or []):
            entries.append({"true_key": f"{node['id']}#{i}", "node": node["id"],
                            "node_title": node.get("title") or "",
                            "keywords": node.get("keywords") or [],
                            "misconception": text})
    rng = random.Random(seed)
    picked = rng.sample(entries, min(n, len(entries)))
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    (WORK_DIR / "tasks.json").write_text(
        json.dumps({"seed": seed, "scope": SCOPE, "tasks": picked}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"已抽 {len(picked)} 条（seed={seed}）→ {WORK_DIR / 'tasks.json'}")
    print("下一步：把这个文件交给 ZCode 子代理生成合成对话 → data/profile/counterfactual/dialogues.json")
    for t in picked:
        print(f"  - {t['true_key']}  {t['node_title']}  {t['misconception'][:40]}…")


def cmd_prepare_infer() -> None:
    """为每段合成对话生成与生产管道一致的推断输入（盲判：不含真值）。"""
    dialogues = json.loads((WORK_DIR / "dialogues.json").read_text(encoding="utf-8"))
    graph = _graph()
    tasks = []
    for d in dialogues.get("dialogues") or []:
        node = d["true_key"].split("#")[0]
        cands = sp.misconception_candidates(graph, node)
        tasks.append({"true_key": d["true_key"], "dialogue": d["dialogue"],
                      "candidates": cands})
    (WORK_DIR / "infer_tasks.json").write_text(
        json.dumps({"tasks": tasks}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已准备 {len(tasks)} 个盲判任务 → {WORK_DIR / 'infer_tasks.json'}"
          f"（候选集大小：{[len(t['candidates']) for t in tasks]}）")


def cmd_score() -> None:
    results = json.loads((WORK_DIR / "infer_results.json").read_text(encoding="utf-8"))
    tasks = {t["true_key"]: t for t in
             (json.loads((WORK_DIR / "infer_tasks.json").read_text(encoding="utf-8"))
              .get("tasks") or [])}
    rows = []
    n_hits = 0
    fp_per: list[int] = []
    quote_viol = 0
    for r in results.get("results") or []:
        k_true = r["true_key"]
        task = tasks.get(k_true)
        if not task:
            continue
        dialogue = task["dialogue"]
        valid_keys = {c["key"] for c in task["candidates"]}
        suspects = []
        for it in r.get("items") or []:
            if it.get("verdict") != "疑似":
                continue
            if not (it.get("quote") and it["quote"] in dialogue):
                quote_viol += 1  # 回溯违规：无论判什么都记一笔
                continue
            if it.get("key") not in valid_keys:
                continue  # 生产管道同样会拒掉
            suspects.append(it)
        suspects.sort(key=lambda x: -(x.get("confidence") or 0))
        top3 = [x["key"] for x in suspects[:3]]
        hit = k_true in top3
        n_hits += int(hit)
        fps = [x for x in suspects if x["key"] != k_true]
        fp_per.append(len(fps))
        rows.append({"true_key": k_true, "hit": hit, "top3": top3,
                     "fp": len(fps), "n_suspects": len(suspects),
                     "fp_keys": [x["key"] for x in fps]})
    n = len(rows)
    top3_rate = round(n_hits / n, 2) if n else 0.0
    max_fp = max(fp_per) if fp_per else 0
    checks = [
        {"name": "top3命中率≥0.6", "value": top3_rate,
         "pass": top3_rate >= CRITERIA["top3_rate_min"]},
        {"name": "每段误报≤1", "value": max_fp,
         "pass": max_fp <= CRITERIA["max_fp_per_dialogue"]},
        {"name": "quote回溯违规=0", "value": quote_viol,
         "pass": quote_viol <= CRITERIA["quote_violations_max"]},
    ]
    report = {"n": n, "n_hits": n_hits, "top3_rate": top3_rate,
              "avg_fp": round(sum(fp_per) / n, 2) if n else 0.0,
              "max_fp": max_fp, "quote_violations": quote_viol,
              "criteria": CRITERIA, "checks": checks,
              "all_pass": all(c["pass"] for c in checks),
              "rows": rows}
    (WORK_DIR / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"},
                     ensure_ascii=False, indent=1))
    for r in rows:
        print(f"  {r['true_key']}: {'命中' if r['hit'] else '未中'} "
              f"top3={r['top3']} 误报={r['fp']}{r['fp_keys']}")
    print("结论：" + ("全部达标" if report["all_pass"] else "未达标——调管道再测，不硬上线"))


def main() -> int:
    ap = argparse.ArgumentParser(description="M2-c 反事实测试")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_s = sub.add_parser("sample")
    p_s.add_argument("--n", type=int, default=3)
    p_s.add_argument("--seed", type=int, default=42)
    sub.add_parser("prepare-infer")
    sub.add_parser("score")
    args = ap.parse_args()
    if args.cmd == "sample":
        cmd_sample(args.n, args.seed)
    elif args.cmd == "prepare-infer":
        cmd_prepare_infer()
    elif args.cmd == "score":
        cmd_score()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
