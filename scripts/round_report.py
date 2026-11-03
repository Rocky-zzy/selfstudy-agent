# -*- coding: utf-8 -*-
"""一轮作业跑完，把产出的数据摊开看。

用法：python scripts/round_report.py --id sim_s22 --code P5 [--json 路径]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))
import work_store  # noqa: E402


def find(external_id: str, code: str):
    c = work_store.conn()
    try:
        r = c.execute(
            "SELECT a.* FROM attempts a JOIN students s ON s.id=a.student_id "
            "JOIN questions q ON q.id=a.question_id "
            "WHERE s.external_id=? AND q.code=? ORDER BY a.started_at DESC LIMIT 1",
            (external_id, code)).fetchone()
        return dict(r) if r else None
    finally:
        c.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--code", required=True)
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    a = find(args.id, args.code)
    if not a:
        print("没有这条作答")
        return 1
    aid = a["id"]
    evs = work_store.events_of(aid)
    msgs = work_store.messages(aid)
    runs = work_store.check_runs(aid)
    sub = work_store.get_submission(aid) or {}
    review = work_store.get_ai_review(aid) or {}
    grade = work_store.get_grade(aid) or {}

    c = work_store.conn()
    snaps = []
    for row in c.execute("SELECT id, kind, ts, length(text) AS n FROM snapshots WHERE attempt_id=? ORDER BY id", (aid,)):
        snaps.append({"id": row[0], "kind": row[1], "ts": row[2], "chars": row[3]})
    n_events = c.execute("SELECT COUNT(*) FROM events WHERE attempt_id=?", (aid,)).fetchone()[0]
    c.close()

    types = {}
    for e in evs:
        types[e["type"]] = types.get(e["type"], 0) + 1

    print("=" * 60)
    print(f"学号 {args.id} · {args.code} · attempt {aid}")
    print(f"状态 {a['status']} · 锁定 {bool(a['locked'])} · 开始 {a['started_at']:.0f} · 提交 {a['submitted_at'] or '—'}")
    print("=" * 60)

    print(f"\n【快照】{len(snaps)} 条（草稿的演化过程）")
    for s in snaps:
        print(f"  #{s['id']} {s['kind']:<10} {s['chars']:>4} 字")

    print(f"\n【事件】{n_events} 条 · {len(types)} 种")
    print("  " + "、".join(f"{k}×{v}" for k, v in sorted(types.items(), key=lambda x: -x[1])))

    print(f"\n【对话】{len(msgs)} 条")
    for m in msgs:
        who = "学生" if m["role"] == "user" else f"助教(L{m.get('level')})"
        print(f"  [{who}] {(m['content'] or '')[:70]}")

    print(f"\n【三步校验】{len(runs)} 次运行")
    for r in runs:
        print(f"  {r['check_id']} ok={r['ok']} {r['detail'][:50]} 输入={json.dumps(r['inputs'], ensure_ascii=False)[:40]}")

    print("\n【提交】")
    if sub:
        print("  verdict:", json.dumps(sub.get("verdict"), ensure_ascii=False))
        print("  missing:", sub.get("missing"), "· auto_score:", sub.get("auto_score"))
    else:
        print("  （没交）")

    print("\n【AI 判定】")
    if review:
        print(f"  score={review.get('score')} 锚点={review.get('anchor_score')} 作答={review.get('answer_score')}"
              f" · {review.get('model')} {review.get('prompt_version')}")
        anns = (review.get("verdict") or {}).get("annotations") or []
        for x in anns[:5]:
            print("   ～", (x.get("quote") or "")[:30], "→", x.get("verdict"), (x.get("correction") or "")[:30])
    else:
        print("  （还没跑）")

    print("\n【教师分】")
    if grade:
        print("  交互:", grade.get("interaction_points"), "· 评语:", (grade.get("interaction_comment") or "")[:60],
              "· 标签:", grade.get("interaction_tags"))
    else:
        print("  （还没批）")

    if args.json:
        out = {"attempt": a, "snapshots": snaps, "events": evs, "messages": msgs,
               "check_runs": runs, "submission": sub, "ai_review": review, "grade": grade}
        Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print("\n原始数据已写到", args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
