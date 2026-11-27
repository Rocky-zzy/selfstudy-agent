# -*- coding: utf-8 -*-
"""Renumber existing question codes to chapter-scoped codes.

Scheme:
  single-chapter questions: L01-P1, L01-P2, ...
  MIX questions:             cross-P1, cross-P2, ...
Order within a chapter: old P-codes first, then G-codes, each by numeric suffix.

Usage:
  python scripts/renumber_question_codes.py --dry-run
  python scripts/renumber_question_codes.py --write
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "question_bank.db"
DEFAULT_WORK_ZH = ROOT / "platform" / "work_zh.json"


def tail_num(code: str) -> int:
    m = re.search(r"(\d+)$", code or "")
    return int(m.group(1)) if m else 0


def sort_key(row):
    code = row[2] or ""
    # Preserve the original P-series relative order before generated G-series.
    return (0 if code.startswith("P") else 1, tail_num(code), code)


def build_mapping(rows):
    mapping = {}
    by_chapter = {}
    for row in rows:
        qid, chapter, code = row[0], row[1], (row[2] or "")
        by_chapter.setdefault(chapter, []).append(row)
    for chapter, items in by_chapter.items():
        prefix = "cross-P" if chapter == "MIX" else chapter + "-P"
        for i, row in enumerate(sorted(items, key=sort_key), 1):
            mapping[row[0]] = (row[2] or "", prefix + str(i))
    return mapping


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--work-zh", default=str(DEFAULT_WORK_ZH))
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if not args.write and not args.dry_run:
        args.dry_run = True
    db = Path(args.db)
    wz = Path(args.work_zh)
    if not db.exists():
        raise SystemExit("db not found: " + str(db))
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = [(r["id"], r["chapter"], r["code"]) for r in
            conn.execute("SELECT id, chapter, code FROM questions").fetchall()]
    mapping = build_mapping(rows)
    by_old = {}
    for qid, (old, new) in mapping.items():
        by_old.setdefault(old, new)
    print("questions", len(rows), "chapters", sorted({r[1] for r in rows}))
    for qid, (old, new) in sorted(mapping.items(), key=lambda kv: (kv[1][1])):
        print(f"  {old:8s} -> {new}")
    print("P4 ->", by_old.get("P4"), "| P7 ->", by_old.get("P7"))
    if args.dry_run:
        print("DRY RUN (no writes)")
        conn.close()
        return 0

    stamp = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(db, str(db) + ".before_renumber_" + stamp)
    if wz.exists():
        shutil.copy2(wz, str(wz) + ".before_renumber_" + stamp)
    conn.execute("BEGIN")
    try:
        for qid, (old, new) in mapping.items():
            if old == new:
                continue
            row = conn.execute("SELECT design FROM questions WHERE id=?", (qid,)).fetchone()
            try:
                design = json.loads(row["design"] or "{}") if row else {}
            except Exception:
                design = {}
            if not isinstance(design, dict):
                design = {}
            design.setdefault("legacy_code", old)
            conn.execute("UPDATE questions SET code=?, design=?, updated_at=? WHERE id=?",
                         (new, json.dumps(design, ensure_ascii=False), time.time(), qid))
        # If followups table already exists, keep parent links consistent.
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "followups" in tables:
            for old, new in by_old.items():
                conn.execute("UPDATE followups SET parent_code=? WHERE parent_code=?", (new, old))
        conn.commit()
    except Exception:
        conn.rollback()
        conn.close()
        raise
    conn.close()
    if wz.exists():
        data = json.loads(wz.read_text(encoding="utf-8"))
        changed = 0
        for qid, old, new in [(qid, old, new) for qid, (old, new) in mapping.items()]:
            ent = data.get(qid)
            if isinstance(ent, dict) and ent.get("code") == old and old != new:
                ent["code"] = new
                ent.setdefault("legacy_code", old)
                changed += 1
        wz.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print("work_zh entries updated:", changed)
    print("backup: ", str(db) + ".before_renumber_" + stamp)
    print("written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
