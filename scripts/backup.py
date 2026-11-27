# -*- coding: utf-8 -*-
"""每日备份：SQLite 在线热备 + 事件流归档，按时间戳留档，只保留最近 N 份。

用法：
    python scripts/backup.py                  # 备份到 backups/
    python scripts/backup.py --out /some/dir  # 指定目录
    python scripts/backup.py --keep 14        # 保留份数（默认 14）

为什么不用 cp：SQLite 正在写的时候直接复制可能拿到半个事务，
要按 SQLite 官方建议用 backup API（本脚本就是这么做的），不阻塞正常读写。
"""
from __future__ import annotations

import argparse
import gzip
import shutil
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB = DATA / "question_bank.db"
EVENTS = DATA / "events.jsonl"


def _snapshot(dst: Path) -> tuple[bool, str]:
    """用 backup API 热备一份，并做 integrity_check。"""
    src = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True, timeout=10)
    try:
        out = sqlite3.connect(dst)
        try:
            src.backup(out)
            # 源库是 WAL 模式；快照要落成单文件，不然会带 -wal/-shm 两个尾巴
            out.execute("PRAGMA journal_mode=DELETE")
            ok = out.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            out.close()
    finally:
        src.close()
    for suffix in ("-wal", "-shm"):
        Path(str(dst) + suffix).unlink(missing_ok=True)
    return ok == "ok", str(ok)


def _prune(out: Path, pattern: str, keep: int) -> int:
    if keep <= 0:
        return 0
    files = sorted(out.glob(pattern))
    for p in files[:-keep]:
        p.unlink(missing_ok=True)
    return max(0, len(files) - keep)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "backups"), help="备份目录")
    ap.add_argument("--keep", type=int, default=14, help="保留最近几份")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")

    if not DB.exists():
        print(f"[backup] 没有数据库：{DB}")
        return 2

    dst = out / f"question_bank_{stamp}.db"
    ok, detail = _snapshot(dst)
    if not ok:
        print(f"[backup] 完整性检查失败：{detail}")
        dst.unlink(missing_ok=True)
        return 1
    print(f"[backup] 数据库 {dst.name} {dst.stat().st_size / 1024:.0f} KB")

    if EVENTS.exists():
        gz = out / f"events_{stamp}.jsonl.gz"
        with EVENTS.open("rb") as f, gzip.open(gz, "wb") as g:
            shutil.copyfileobj(f, g)
        print(f"[backup] 事件流 {gz.name} {gz.stat().st_size / 1024:.0f} KB")

    removed = _prune(out, "question_bank_*.db", args.keep) + _prune(out, "events_*.jsonl.gz", args.keep)
    if removed:
        print(f"[backup] 清理旧备份 {removed} 个")
    print(f"[backup] 完成，目录：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
