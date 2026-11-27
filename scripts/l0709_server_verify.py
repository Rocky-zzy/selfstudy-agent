# -*- coding: utf-8 -*-
import json, sys
from pathlib import Path
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "platform"))
import store, work_zh, app as A

man = json.loads((BASE / "data" / "gen_out" / "l0709_en_imported.json").read_text(encoding="utf-8"))
print("manifest entries", len(man))
rows = []
for key, info in sorted(man.items()):
    if not key.startswith("l0709_en_"):
        continue
    code = info.get("code") or ""
    row = store.get_by_code(code)
    if not row:
        print("MISSING", key, code); continue
    zh = work_zh.get(row["id"], row["code"]) or {}
    print(code, row["id"], "|", row["status"], "|", row["title"][:70], "| zh:", (zh.get("title") or "")[:60])
    rows.append((row, zh))

# Unauthenticated page check is not possible; use an existing student session for the language switch.
sid = None
try:
    import sqlite3
    c = sqlite3.connect(store.DB)
    r = c.execute("SELECT id FROM students LIMIT 1").fetchone()
    sid = r[0] if r else None
    c.close()
except Exception as exc:
    print("student lookup failed", exc)
print("student used:", sid)
client = A.app.test_client()
if sid:
    with client.session_transaction() as sess:
        sess["role"] = "student"
        sess["student_id"] = sid
    for row, zh in rows:
        r1 = client.get("/q/" + row["id"])
        r2 = client.get("/q/" + row["id"] + "?lang=zh")
        b1 = r1.get_data(as_text=True)
        b2 = r2.get_data(as_text=True)
        print("page", row["code"], r1.status_code, r2.status_code,
              "| en title:", row["title"] in b1,
              "| zh title:", bool(zh.get("title")) and zh["title"] in b2)