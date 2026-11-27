# -*- coding: utf-8 -*-
"""思考模式对照：判分 + 助教，在同一批样本上「开 / 关」各跑一遍。

用法：
    python scripts/compare_thinking.py            # 全跑
    python scripts/compare_thinking.py --probe    # 只探活（30 token）

产物：data/thinking_ab/report-<时间>.json / .md

判分用受控样本（标准解答当"好答案"、一句胡写的当"坏答案"、空答案），
看两种模式能不能把好答案和坏答案分开——分开得一样好，就没必要为思考付双倍钱。
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))

import ai_helper  # noqa: E402
import ai_review  # noqa: E402

DB = ROOT / "data" / "question_bank.db"
OUT = ROOT / "data" / "thinking_ab"


def q_rows(limit: int = 2) -> list[dict]:
    import sqlite3
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    rows = c.execute(
        "SELECT id, code, statement, solution, requirements, anchors, delivery, answer_points "
        "FROM questions WHERE length(solution) > 400 ORDER BY code LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        q = dict(r)
        for k in ("requirements", "anchors"):
            try:
                q[k] = json.loads(q[k] or "[]")
            except Exception:
                q[k] = []
        q["answer_points"] = q.get("answer_points") or 3
        out.append(q)
    return out


def usage_of(res: dict) -> dict:
    u = res.get("usage") or {}
    return {"in": u.get("prompt_tokens"), "out": u.get("completion_tokens"),
            "total": u.get("total_tokens")}


def probe() -> bool:
    payload = {"model": ai_helper.MODEL, "max_tokens": 30,
               **ai_helper.thinking_payload(),
               "messages": [{"role": "user", "content": "只回复两个字：收到"}]}
    try:
        data = ai_helper._post(payload, timeout=60)
        text = (data["choices"][0]["message"]["content"] or "").strip()
        print(f"[probe] ok model={data.get('model')} text={text[:20]!r} usage={data.get('usage')}")
        return True
    except Exception as e:
        print(f"[probe] FAIL {type(e).__name__}: {e}")
        return False


def run_review(q: dict, text: str, thinking: bool) -> dict:
    os.environ["MATH_REVIEW_THINKING"] = "1" if thinking else "0"
    t0 = time.time()
    try:
        res = ai_review.review(q, text, {}, {})
    except Exception as e:
        res = {"ok": False, "score": None, "error": f"{type(e).__name__}: {e}"[:200],
               "verdict": {}, "usage": None}
    res["latency_ms"] = int((time.time() - t0) * 1000)
    return res


def run_tutor(q: dict, prompt: str, draft: str, thinking: bool) -> dict:
    os.environ["MATH_THINKING"] = "1" if thinking else "0"
    t0 = time.time()
    try:
        res = ai_helper.ask(q, prompt, draft, {}, [], None, None)
    except Exception as e:
        res = {"text": "", "error": f"{type(e).__name__}: {e}"[:200], "latency_ms": 0,
               "usage": None, "level": None}
    res["latency_ms"] = int((time.time() - t0) * 1000)
    return res


def verdict_counts(v: dict) -> dict:
    items = (v or {}).get("items") or []
    c = {"correct": 0, "partial": 0, "wrong": 0, "missing": 0}
    for it in items:
        k = str((it or {}).get("verdict", "")).strip().lower()
        if k in c:
            c[k] += 1
    return c


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    args = ap.parse_args()

    if args.probe:
        return 0 if probe() else 1
    if not probe():
        print("[abort] 模型不可用，先修 key / 模型名 / thinking 参数")
        return 1

    qs = q_rows(2)
    if not qs:
        print("[abort] 库里没有可用的题")
        return 1

    samples = []
    for q in qs:
        samples.append({"q": q, "kind": "good", "text": (q.get("solution") or "")[:2500]})
        samples.append({"q": q, "kind": "bad", "text": "我的答案是 0，因为代入之后都对。"})
        samples.append({"q": q, "kind": "empty", "text": ""})

    report = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "model": ai_helper.MODEL,
              "prompt_versions": {"tutor": ai_helper.PROMPT_VERSION, "review": ai_review.PROMPT_VERSION},
              "review": [], "tutor": []}

    print(f"\n===== 判分对照：{len(samples)} 个样本 × 2 模式 =====")
    for s in samples:
        for thinking in (False, True):
            r = run_review(s["q"], s["text"], thinking)
            row = {"q": s["q"]["code"], "kind": s["kind"], "thinking": thinking,
                   "ok": r.get("ok"), "score": r.get("score"), "n_items": len((r.get("verdict") or {}).get("items") or []),
                   "counts": verdict_counts(r.get("verdict")),
                   "char": len(s["text"]), "latency_ms": r.get("latency_ms"),
                   "usage": usage_of(r), "error": r.get("error")}
            report["review"].append(row)
            print(f"  {row['q']:>3} {row['kind']:<5} think={int(thinking)} "
                  f"ok={row['ok']} score={row['score']} items={row['n_items']} "
                  f"{row['latency_ms']}ms tok={row['usage']}")
            if not row["ok"]:
                print("      error:", row["error"])

    print("\n===== 助教对照：2 题 × 2 模式 =====")
    prompts = [("这题第一步该看什么？", ""),
               ("我这样写对吗？", "我把条件代进去算了一下，感觉是对的。")]
    for q in qs[:2]:
        for text, draft in prompts:
            for thinking in (False, True):
                r = run_tutor(q, text, draft, thinking)
                body = r.get("text") or ""
                row = {"q": q["code"], "prompt": text, "thinking": thinking,
                       "level": r.get("level"), "chars": len(body),
                       "latency_ms": r.get("latency_ms"), "usage": usage_of(r),
                       "level_parsed": r.get("level") is not None,
                       "error": r.get("error"), "text": body[:600]}
                report["tutor"].append(row)
                print(f"  {row['q']:>3} think={int(thinking)} lvl={row['level']} "
                      f"chars={row['chars']} parsed={row['level_parsed']} "
                      f"{row['latency_ms']}ms tok={row['usage']}")

    # ---------- 汇总 ----------
    summary = {}
    for thinking in (False, True):
        rs = [r for r in report["review"] if r["thinking"] == thinking]
        good = [r["score"] for r in rs if r["kind"] == "good" and r.get("score") is not None]
        bad = [r["score"] for r in rs if r["kind"] in ("bad", "empty") and r.get("score") is not None]
        sep = round(statistics.mean(good) - statistics.mean(bad), 2) if good and bad else None
        tok = [r["usage"]["total"] for r in rs if r["usage"] and r["usage"]["total"]]
        lat = [r["latency_ms"] for r in rs if r["latency_ms"]]
        summary["think" if thinking else "nothink"] = {
            "separation": sep,
            "avg_good": round(statistics.mean(good), 2) if good else None,
            "avg_bad": round(statistics.mean(bad), 2) if bad else None,
            "avg_total_tokens": round(statistics.mean(tok), 0) if tok else None,
            "avg_latency_ms": round(statistics.mean(lat), 0) if lat else None,
            "ok": f"{sum(1 for r in rs if r['ok'])}/{len(rs)}",
        }
    # 两种模式分数一致的比例
    pairs = {}
    for r in report["review"]:
        pairs.setdefault((r["q"], r["kind"]), {})[r["thinking"]] = r["score"]
    same = sum(1 for v in pairs.values() if v.get(False) == v.get(True) and v.get(False) is not None)
    summary["agree"] = f"{same}/{len(pairs)}"

    report["summary"] = summary
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (OUT / f"report-{stamp}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# 思考模式对照 {report['ts']}", "",
             f"- 模型：`{report['model']}`；判分 {ai_review.PROMPT_VERSION} / 助教 {ai_helper.PROMPT_VERSION}",
             "", "## 判分", "",
             "| 模式 | 成功 | 好答案均分 | 坏/空均分 | 区分度 | 平均 token | 平均耗时 |",
             "|---|---|---|---|---|---|---|"]
    for k, label in (("nothink", "关"), ("think", "开")):
        s = summary[k]
        lines.append(f"| {label} | {s['ok']} | {s['avg_good']} | {s['avg_bad']} | {s['separation']} | "
                     f"{s['avg_total_tokens']} | {s['avg_latency_ms']} ms |")
    lines += ["", f"两种模式分数一致：{summary['agree']}（样本 × 模式配对数）", "", "## 助教", ""]
    for r in report["tutor"]:
        lines.append(f"- {r['q']} think={int(r['thinking'])}：L={r['level']}，{r['chars']} 字，"
                     f"{r['latency_ms']} ms，token={r['usage']['total']}，层级解析={r['level_parsed']}")
    (OUT / f"report-{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\n===== 汇总 =====")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\n报告：{OUT / ('report-' + stamp + '.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
