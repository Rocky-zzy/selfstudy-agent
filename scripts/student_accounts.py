"""Issue independent random student passwords against the existing platform database."""
from __future__ import annotations

import argparse
import csv
import os
from pathlib import Path
import re
import secrets
import sys

from werkzeug.security import generate_password_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "platform"))
import work_store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--student", help="An 8-digit student ID")
    source.add_argument("--roster", type=Path, help="UTF-8 text file with one student ID per line")
    parser.add_argument("--out", type=Path, required=True, help="New private CSV for distributing the passwords")
    parser.add_argument("--reset", action="store_true", help="Replace an issued password and revoke old sessions")
    args = parser.parse_args()
    try:
        ids = ([args.student] if args.student else
               [line.strip() for line in args.roster.read_text(encoding="utf-8-sig").splitlines()
                if line.strip()])
        if not ids or any(not re.fullmatch(r"[0-9]{8}", sid) for sid in ids) or len(ids) != len(set(ids)):
            raise ValueError("Supply unique 8-digit student IDs")
        if not work_store.DB.is_file():
            raise ValueError("Existing platform database not found")
        work_store.init()
        passwords = {sid: secrets.token_urlsafe(18) for sid in ids}
        hashes = {sid: generate_password_hash(password) for sid, password in passwords.items()}
        fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(("student_id", "password"))
            writer.writerows(passwords.items())
            file.flush()
            os.fsync(file.fileno())
            work_store.issue_student_credentials(hashes, reset=args.reset)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{len(ids)} student credential(s) {'reset' if args.reset else 'issued'}.")


if __name__ == "__main__":
    main()
