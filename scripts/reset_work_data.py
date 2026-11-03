# -*- coding: utf-8 -*-
"""清空作答数据（保留题库与套题），用于正式使用前清掉测试痕迹。

默认只看不删：
    python scripts/reset_work_data.py
真的删：
    python scripts/reset_work_data.py --yes
删除前会把 db 与 events.jsonl 备份到 data/backup/reset_<时间>/。
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB = DATA / "question_bank.db"
JSONL = DATA / "events.jsonl"
TABLES = ["submissions", "messages", "snapshots", "events", "attempts", "students", "memory"]


def counts(c: sqlite3.Connection) -> dict:
    out = {}
    for t in TABLES:
        try:
            out[t] = c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        except sqlite3.OperationalError:
            out[t] = -1
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="真的删除")
    a = ap.parse_args()

    c = sqlite3.connect(DB)
    before = counts(c)
    print("当前：", ", ".join("%s=%d" % (k, v) for k, v in before.items()))
    if not a.yes:
        print("预览模式，没有删除。确认后加 --yes。")
        return 0

    stamp = time.strftime("%Y%m%d_%H%M%S")
    bak = DATA / "backup" / ("reset_" + stamp)
    bak.mkdir(parents=True, exist_ok=True)
    c.close()
    for p in [DB, Path(str(DB) + "-wal"), Path(str(DB) + "-shm")]:
        if p.exists():
            shutil.copy2(p, bak / p.name)
    if JSONL.exists():
        shutil.copy2(JSONL, bak / JSONL.name)
    print("已备份到", bak)

    c = sqlite3.connect(DB)
    for t in TABLES:
        try:
            c.execute("DELETE FROM %s" % t)
        except sqlite3.OperationalError:
            pass
    c.commit()
    after = counts(c)
    c.close()
    if JSONL.exists():
        JSONL.write_text("", encoding="utf-8")
    print("清空后：", ", ".join("%s=%d" % (k, v) for k, v in after.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
