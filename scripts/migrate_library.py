"""Preview or apply the question-bank transition to an explicitly named SQLite file."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup", type=Path, help="New private backup path, required with --apply")
    args = parser.parse_args()
    if not args.db.is_file() or (args.apply and (not args.backup or args.backup.exists())):
        parser.error("Supply an existing --db and an unused --backup path for --apply")
    os.environ["MATH_DB"] = str(args.db.resolve())
    sys.path.insert(0, str(ROOT / "platform"))
    import course_store
    import library_store
    if not args.apply:
        with sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True) as db:
            tables = ("questions", "followups", "assignments", "assignment_items", "attempts", "submissions",
                      "course_quizzes", "course_participants")
            existing = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            counts = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] if t in existing else 0 for t in tables}
            counts["already_migrated"] = "library_settings" in existing and library_store.enabled(db)
            counts["open_assignments"] = db.execute("SELECT count(*) FROM assignments WHERE status='open'").fetchone()[0]
            counts["active_questions"] = db.execute("SELECT count(*) FROM questions WHERE status='active'").fetchone()[0]
        print(json.dumps(counts, indent=2))
        return
    with sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True) as src:
        fd = os.open(args.backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with sqlite3.connect(args.backup) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("Backup failed integrity check")
    course_store.init()
    library_store.init()
    with course_store.connection(write=True) as db:
        counts = library_store.migration(db, apply=True)
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
