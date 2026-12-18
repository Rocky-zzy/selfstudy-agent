# -*- coding: utf-8 -*-
"""老判定（anchors.py 的 _p1.._p6） vs 新注册表（validators.py）双跑对照。

两部分：
1. 真实数据：库里每一份提交（submissions.anchors）逐锚点比 ok 值；
2. 合成数据：每个锚点喂 空 / 类型错 / 明显错 / 半个对 四类值，比 ok 值。
只比 ok（True/False/None），不比 detail 文案。

用法：python scripts/check_anchor_parity.py [-v]
退出码 1 = 有不一致。
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))

import anchors  # noqa: E402
import store  # noqa: E402
import validators  # noqa: E402

VERBOSE = "-v" in sys.argv


def verdict(fn) -> bool | None:
    try:
        r = fn()
    except Exception as exc:  # 老代码遇到畸形输入会抛，这里视为“判不了”
        return f"EXC:{type(exc).__name__}"
    return (r or {}).get("ok")


def compare(code: str, spec: list[dict], values: dict, label: str, diffs: list, tally: dict) -> None:
    # 产线生成的新题（G01…）没有老的逐题函数，只走注册表，没法对照
    if code not in anchors._CHECKERS:
        return
    old = anchors.validate(code, values)
    for a in spec:
        key = a.get("key")
        v = a.get("validator")
        if not v:
            continue
        o = (old.get(key) or {}).get("ok")
        n = verdict(lambda v=v, key=key: validators.check(v, values.get(key), values))
        tally["n"] += 1
        if o != n:
            diffs.append((code, key, label, o, n,
                          str(values.get(key))[:60], (old.get(key) or {}).get("detail", "")[:40]))


def synthetic_values(anchor: dict) -> list:
    t = anchor.get("type")
    if t == "text":
        return [None, "", "不知道", "随便写写"]
    if t == "number":
        return [None, "", 0, 5.0]
    if t in ("numbers", "ints"):
        return [None, [], [0, 0], [1, 2, 3]]
    if t == "vector":
        d = int(anchor.get("dim") or 3)
        return [None, [], [0] * d, [1] * d]
    if t == "vectors":
        d = int(anchor.get("dim") or 3)
        n = int(anchor.get("min") or 2)
        return [None, [], [[0] * d], [[1] * d for _ in range(n)], [[1] * d, [2] * d]]
    if t == "matrix":
        r, c = int(anchor.get("rows") or 2), int(anchor.get("cols") or 2)
        return [None, [], [[9] * c for _ in range(r)], [[0] * c for _ in range(r)]]
    return [None, "", 0]


def main() -> int:
    diffs: list = []
    tally = {"n": 0, "real": 0}

    # ---------- 1. 真实提交
    c = sqlite3.connect(store.DB)
    c.row_factory = sqlite3.Row
    qmap = {}
    for row in c.execute("select id, code, anchors from questions"):
        qmap[row["id"]] = (row["code"], json.loads(row["anchors"] or "[]"))
    rows = list(c.execute("select a.id aid, a.question_id, s.anchors from attempts a "
                          "join submissions s on s.attempt_id = a.id"))
    for r in rows:
        code, spec = qmap.get(r["question_id"], ("", []))
        if not code:
            continue
        try:
            values = json.loads(r["anchors"] or "{}")
        except Exception:
            continue
        compare(code, spec, values, f"sub:{r['aid']}", diffs, tally)
        tally["real"] += 1

    # ---------- 2. 合成值
    for qid, (code, spec) in qmap.items():
        if not code or code not in anchors._CHECKERS:
            continue
        for a in spec:
            for i, val in enumerate(synthetic_values(a)):
                compare(code, spec, {a["key"]: val}, f"syn:{code}.{a['key']}#{i}", diffs, tally)

    print(f"对照 {tally['n']} 次判定（其中真实提交 {tally['real']} 份）")
    if diffs:
        print(f"不一致 {len(diffs)} 处：")
        for d in diffs:
            print(f"  {d[0]}.{d[1]} [{d[2]}] 老={d[3]} 新={d[4]} 值={d[5]!r} 老理由={d[6]}")
    else:
        print("全部一致 ✅")
    if VERBOSE and not diffs:
        print("（-v 只在不一致时打印细节，这里没有）")
    return 1 if diffs else 0


if __name__ == "__main__":
    raise SystemExit(main())
