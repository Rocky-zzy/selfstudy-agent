# -*- coding: utf-8 -*-
"""模拟老师批一次交互分（给子代理用）。

用法：
  python scripts/sim_teacher.py --id sim_a1 --code P5 --points 2.5 \
      --comment "问得具体，但没验证残差" --tags "问得具体,有验证意识" [--review]
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))
import work_store  # noqa: E402

BASE = "http://127.0.0.1:5055"


def post(path: str, body: dict) -> dict:
    req = urllib.request.Request(BASE + path,
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode("utf-8"))


def find_attempt(external_id: str, code: str) -> dict | None:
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
    ap.add_argument("--id", required=True, help="学号（学生的 external_id）")
    ap.add_argument("--code", required=True)
    ap.add_argument("--points", type=float, required=True)
    ap.add_argument("--comment", default="")
    ap.add_argument("--tags", default="", help="逗号分隔")
    ap.add_argument("--review", action="store_true", help="顺手补跑一次 AI 判定")
    args = ap.parse_args()

    a = find_attempt(args.id, args.code)
    if not a:
        print("找不到这个学号在这道题上的作答")
        return 1
    print("attempt:", a["id"], "| locked:", a["locked"])
    tags = [t.strip() for t in args.tags.split(",") if t.strip()]
    res = post("/api/teacher/attempts/%s/interaction" % a["id"],
               {"points": args.points, "comment": args.comment, "tags": tags, "grader": "sim_teacher"})
    print("interaction:", res)
    if args.review:
        r = post("/api/teacher/attempts/%s/review" % a["id"], {})
        rv = r.get("review") or {}
        print("ai review:", {k: rv.get(k) for k in ("score", "anchor_score", "answer_score", "error")})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
