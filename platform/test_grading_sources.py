# -*- coding: utf-8 -*-
"""44 个 local/deployed 题目实例必须按完整 fingerprint 跨 code 精确匹配。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))
import rubrics  # noqa: E402

FAILS = []


def main() -> int:
    data = rubrics.load(force=True)
    src = json.loads((ROOT / "outputs" / "dsh" / "grading-question-sources.json")
                     .read_text(encoding="utf-8"))
    total = 0
    for group in ("local", "deployed"):
        for q in src.get(group) or []:
            total += 1
            got = rubrics.find_for_question(q, data)
            if not got.get("ok"):
                FAILS.append("%s %s no match: %s" % (group, q.get("code"), got.get("reason")))
                continue
            r = got["rubric"]
            if q.get("code") != r.get("code"):
                # 题号冲突时只按 fingerprint 匹配，code 可以不同；记录但不判失败。
                print("  code conflict %s -> rubric %s" % (q.get("code"), r.get("id")))
            if q.get("fingerprint") not in {str(x).lower() for x in r.get("question_fingerprints") or []}:
                FAILS.append("%s %s fingerprint mismatch" % (group, q.get("code")))
            exact = rubrics.find_for_fingerprint(q.get("fingerprint"), data)
            if not exact.get("ok") or exact["rubric"].get("id") != r.get("id"):
                FAILS.append("%s %s fingerprint lookup mismatch" % (group, q.get("code")))
    print("sources checked:", total)
    if total != 44:
        FAILS.append("expected 44 sources, got %s" % total)
    if FAILS:
        for x in FAILS:
            print("FAIL", x)
        return 1
    print("PASS 44/44 fingerprint matches")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
