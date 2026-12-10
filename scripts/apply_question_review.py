# -*- coding: utf-8 -*-
"""按完整内容指纹应用 2026-11-28 题库修订包。

默认 dry-run；只有显式 --apply 才写。只更新已有题目，不建/删题，不改
status/code/id/chapter/账号/作答数据。基线指纹不匹配就跳过并报告冲突。

用法：
  python scripts/apply_question_review.py --db data/question_bank.db
  python scripts/apply_question_review.py --db data/question_bank.db --apply
  python scripts/apply_question_review.py --db <db> --language zh --backup-dir <private-dir> --apply
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PACKAGE = ROOT / "data/question_bank/reviewed_20261128.json"
FIELDS = ("statement", "solution", "requirements", "anchors", "checks",
          "anchor_points", "answer_points", "interaction_points")
JSON_FIELDS = ("requirements", "anchors", "checks")
UPDATE_COLUMNS = ("title", "statement", "delivery", "requirements", "solution",
                  "design", "anchors", "checks", "ui", "content_sha", "updated_at")


def fingerprint(row: dict) -> str:
    payload = {}
    for key in FIELDS:
        value = row.get(key)
        if isinstance(value, str) and key in JSON_FIELDS:
            try:
                value = json.loads(value)
            except ValueError:
                pass
        payload[key] = value
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def content_sha(statement, solution, anchors, checks) -> str:
    blob = json.dumps({"statement": statement, "solution": solution,
                       "anchors": anchors, "checks": checks},
                      ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def load_rows(conn: sqlite3.Connection) -> list[dict]:
    conn.row_factory = sqlite3.Row
    return [dict(r) for r in conn.execute("SELECT * FROM questions")]


def block_for(entry: dict, language: str) -> dict:
    return entry.get(language) or {}


def target_fingerprint(entry: dict, language: str) -> str:
    return (entry.get("revision_fingerprints") or {}).get(language) or entry["revision_fingerprint"]


def aux_mismatch(row: dict, entry: dict, language: str) -> bool:
    """The fingerprint fields do not include title/delivery/ui; keep them in sync too."""
    block = block_for(entry, language)
    if (row.get("title") or "") != (block.get("title") or ""):
        return True
    if (row.get("delivery") or "") != (block.get("delivery") or ""):
        return True
    try:
        row_ui = json.loads(row.get("ui") or "{}")
    except ValueError:
        row_ui = {}
    return row_ui != (block.get("ui") or {})


def choose_row(rows: list[dict], entry: dict, language: str) -> tuple[str, dict | None, str]:
    new_fp = target_fingerprint(entry, language)
    base_fp = entry["baseline_fingerprint"]
    previous = set((entry.get("previous_revision_fingerprints") or {}).get(language) or [])
    for row in rows:
        if fingerprint(row) == new_fp:
            if aux_mismatch(row, entry, language):
                return "change", row, "题面指纹已是最新，仅补 title/delivery/ui"
            return "already", row, ""
    candidates = [row for row in rows if fingerprint(row) == base_fp]
    prior = [row for row in rows if fingerprint(row) in previous and row not in candidates]
    matches = candidates + prior
    if len(matches) == 1:
        return ("change" if matches[0] in candidates else "upgrade"), matches[0], (
            "" if matches[0] in candidates else "从已授权的上一修订版升级")
    if len(matches) > 1:
        return "conflict", None, f"多个题目同时匹配同一基线/先前修订指纹（{len(matches)} 行）"
    same = [row for row in rows
            if row.get("code") == entry["code"] or row.get("id") == entry.get("source_id")]
    if same:
        detail = ", ".join(f"{r.get('id')}/{r.get('code')}" for r in same)
        return "conflict", None, f"存在同 code/id 的题目但完整指纹不符：{detail}"
    return "missing", None, "目标库没有匹配基线指纹的题目"


def merge_design(old, new) -> dict:
    if isinstance(old, str):
        try:
            old = json.loads(old)
        except ValueError:
            old = {}
    if not isinstance(old, dict):
        old = {}
    out = dict(old)
    if isinstance(new, dict):
        out.update(new)
    return out


def make_backup(db_path: Path, backup_dir: Path | None) -> Path:
    target_dir = backup_dir if backup_dir else (db_path.parent / "backups")
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = target_dir / f"{db_path.name}.before_review_{stamp}"
    n = 1
    while dest.exists():
        dest = target_dir / f"{db_path.name}.before_review_{stamp}-{n}"
        n += 1
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
        dst.execute("PRAGMA integrity_check")
        dst.commit()
    finally:
        dst.close()
        src.close()
    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass
    return dest


def apply_entry(conn: sqlite3.Connection, row: dict, entry: dict, language: str) -> None:
    block = block_for(entry, language)
    existing_design = row.get("design")
    design = merge_design(existing_design, block.get("design") or {})
    anchors = block["anchors"]
    checks = block["checks"]
    now = time.time()
    sha = content_sha(block["statement"], block["solution"], anchors, checks)
    conn.execute(
        "UPDATE questions SET title=?, statement=?, delivery=?, requirements=?, solution=?,"
        " design=?, anchors=?, checks=?, ui=?, content_sha=?, updated_at=? WHERE id=?",
        (block["title"], block["statement"], block["delivery"],
         json.dumps(block["requirements"], ensure_ascii=False), block["solution"],
         json.dumps(design, ensure_ascii=False),
         json.dumps(anchors, ensure_ascii=False), json.dumps(checks, ensure_ascii=False),
         json.dumps(block.get("ui") or {}, ensure_ascii=False), sha, now, row["id"]))


def main() -> int:
    ap = argparse.ArgumentParser(description="Apply the reviewed question package by exact fingerprint.")
    ap.add_argument("--db", required=True, help="target SQLite database")
    ap.add_argument("--package", default=str(DEFAULT_PACKAGE), help="reviewed package JSON")
    ap.add_argument("--code", action="append", help="apply only this package code (repeatable)")
    ap.add_argument("--language", choices=("en", "zh"), default="en")
    ap.add_argument("--backup-dir", default="", help="private directory for the pre-write backup")
    ap.add_argument("--apply", action="store_true", help="actually write (default: dry-run)")
    args = ap.parse_args()

    db_path = Path(args.db).resolve()
    package_path = Path(args.package).resolve()
    if not db_path.is_file():
        print(json.dumps({"ok": False, "error": f"DB not found: {db_path}"}, ensure_ascii=False))
        return 1
    if not package_path.is_file():
        print(json.dumps({"ok": False, "error": f"package not found: {package_path}"}, ensure_ascii=False))
        return 1
    package = json.loads(package_path.read_text(encoding="utf-8"))
    entries = package.get("questions") or []
    if len(entries) != 20:
        print(json.dumps({"ok": False, "error": f"package has {len(entries)} questions"}, ensure_ascii=False))
        return 1
    if args.code:
        wanted = set(args.code)
        unknown = wanted - {entry["code"] for entry in entries}
        if unknown:
            ap.error("unknown package code: " + ", ".join(sorted(unknown)))
        entries = [entry for entry in entries if entry["code"] in wanted]

    report = {"ok": True, "dry_run": not args.apply, "db": str(db_path), "language": args.language,
              "package": package.get("package_version"), "changed": [], "upgraded": [],
              "already": [], "missing": [], "conflict": [], "backup": "", "errors": []}
    conn = sqlite3.connect(str(db_path), timeout=10, isolation_level=None)
    try:
        rows = load_rows(conn)
        planned = []
        for entry in entries:
            status, row, detail = choose_row(rows, entry, args.language)
            if status in ("change", "upgrade"):
                planned.append((entry, row, status))
                if status == "upgrade":
                    report["upgraded"].append({"code": entry["code"], "id": row["id"]})
            elif status == "already":
                report["already"].append({"code": entry["code"], "id": row["id"]})
            elif status == "missing":
                report["missing"].append({"code": entry["code"], "reason": detail})
            else:
                report["conflict"].append({"code": entry["code"], "reason": detail})
            # 目标行已是最新时也要检查同 code 的旧行，不能只报 already 把旧版本静默留下。
            if status in ("change", "upgrade", "already") and row:
                others = [r for r in rows
                          if r["id"] != row["id"] and r.get("code") == entry["code"]]
                if others:
                    report["conflict"].append({
                        "code": entry["code"],
                        "reason": "同 code 另有不同内容行，未改动：" + ", ".join(r["id"] for r in others)})

        if not args.apply:
            report["changed"] = [{"code": e["code"], "id": r["id"]} for e, r, _ in planned]
            report["summary"] = {"changed": len(report["changed"]), "upgraded": len(report["upgraded"]),
                                 "already": len(report["already"]),
                                 "missing": len(report["missing"]), "conflict": len(report["conflict"])}
            print(json.dumps(report, ensure_ascii=False, indent=1))
            return 0

        if planned:
            backup_dir = Path(args.backup_dir).resolve() if args.backup_dir else None
            report["backup"] = str(make_backup(db_path, backup_dir))

        conn.execute("BEGIN IMMEDIATE")
        try:
            rows_now = {r["id"]: r for r in load_rows(conn)}
            for entry, row, status in planned:
                current = rows_now.get(row["id"])
                allowed = {entry["baseline_fingerprint"], target_fingerprint(entry, args.language),
                           *((entry.get("previous_revision_fingerprints") or {}).get(args.language) or [])}
                if current is None or fingerprint(current) not in allowed:
                    report["conflict"].append({"code": entry["code"],
                                               "reason": "事务内复核发现基线/先前修订指纹已变化，跳过"})
                    continue
                apply_entry(conn, current, entry, args.language)
                report["changed"].append({"code": entry["code"], "id": current["id"]})
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

        # Post-write verification: the changed rows must now carry the target-language fingerprint.
        after = {r["id"]: r for r in load_rows(conn)}
        for item in report["changed"]:
            entry = next(e for e in entries if e["code"] == item["code"])
            got = fingerprint(after[item["id"]])
            if got != target_fingerprint(entry, args.language):
                report["errors"].append(f"{item['code']} post-write fingerprint mismatch")
        report["ok"] = not report["errors"]
        report["summary"] = {"changed": len(report["changed"]), "upgraded": len(report["upgraded"]),
                             "already": len(report["already"]),
                             "missing": len(report["missing"]), "conflict": len(report["conflict"]),
                             "errors": len(report["errors"])}
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0 if report["ok"] else 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
