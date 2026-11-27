# -*- coding: utf-8 -*-
"""把 seed_paper.json 里的作业（和作业里的题）同步进现有库。幂等。

服务器和老本地库都是「先有题、后有作业」，所以单独一支脚本补：
- 作业里引用的题不在库里 → 按 seed 建出来（P7 就是这样进来的）；
- 作业本身 → 按 id 覆盖标题/章节/题目顺序/状态。

用法：python scripts/setup_assignment.py [--dry]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))

import store  # noqa: E402

SEED = ROOT / "platform" / "seed_paper.json"


def create_from_seed(q: dict) -> str:
    return store.create(
        chapter=q["chapter"], title=q["title"], statement=q["statement"],
        requirements=q.get("grading") or [], solution=q.get("solution", ""),
        design=q.get("design") or {}, source="seed", status=q.get("status", "draft"),
        delivery=q.get("delivery", ""), anchors=q.get("anchors") or [],
        checks=q.get("checks") or [], ui=q.get("ui") or {}, code=q.get("code", ""))


def main() -> int:
    dry = "--dry" in sys.argv
    store.init()                      # 表可能还没建（这个脚本不经过 app）
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    by_code = {q["code"]: q for q in seed.get("questions", [])}
    ids: dict[str, str] = {}
    created = []
    for code, q in by_code.items():
        row = store.get_by_code(code)
        if row:
            ids[code] = row["id"]
            continue
        if dry:
            print(f"[dry] 会新增题目 {code} · {q['title']}")
            continue
        ids[code] = create_from_seed(q)
        created.append(code)

    for a in seed.get("assignments", []):
        items = []
        for pair in a.get("items", []):
            code = pair[0]
            role = pair[1] if len(pair) > 1 else ""
            if code in ids:
                items.append((ids[code], role))
            else:
                print(f"跳过：作业 {a['title']} 里的 {code} 还不在库里（先跑一次不 dry 的）")
        if dry:
            print(f"[dry] 作业 {a['title']}：{[c for c, _ in a.get('items', [])]}")
            continue
        store.save_assignment(a["id"], a["title"], items,
                              chapters=a.get("chapters") or [],
                              description=a.get("description", ""),
                              status=a.get("status", "open"), seq=a.get("seq"))
        print(f"作业 {a['title']}（{a['id']}）：{len(items)} 题")

    if created:
        print("新增题目：" + "、".join(created))
    for a in store.list_assignments():
        qs = store.assignment_questions(a["id"])
        print(f"  {a['title']} · {a['status']} · " +
              "、".join(f"{q.get('code')}({q.get('item_role') or '-'})" for q in qs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
