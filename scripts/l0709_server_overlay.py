# -*- coding: utf-8 -*-
"""Add Chinese work-page overlays for the six L07-L09 questions on the server."""
import json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))
import store

base = ROOT
man_path = base / "data" / "gen_out" / "l0709_en_imported.json"
zh_dir = base / "data" / "gen_out" / "l0709_zh"
overlay_path = base / "platform" / "work_zh.json"
manifest = json.loads(man_path.read_text(encoding="utf-8"))
overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
added = []
for key, info in manifest.items():
    if not key.startswith("l0709_en_"):
        continue
    code = (info or {}).get("code") or ""
    qid = (info or {}).get("db_id") or ""
    row = store.get_by_code(code) or (store.get(qid) if qid else None)
    if not row:
        print("MISSING", key, code, qid)
        continue
    zh_key = key.replace("l0709_en_", "l0709_")
    zh_path = zh_dir / (zh_key + ".json")
    d = json.loads(zh_path.read_text(encoding="utf-8"))
    q = d.get("question") or {}
    entry = {
        "id": row["id"],
        "code": row["code"],
        "chapter": row["chapter"],
        "title": q.get("title") or row["title"],
        "status": row["status"],
        "statement": q.get("statement") or "",
        "delivery": q.get("delivery") or "",
        "requirements": [r.get("text") if isinstance(r, dict) else str(r) for r in (q.get("requirements") or [])],
        "solution": q.get("solution") or "",
        "anchors": q.get("anchors") or [],
        "checks": q.get("checks") or [],
        "ui": q.get("ui") or {},
    }
    overlay[row["id"]] = entry
    added.append((row["code"], row["id"], entry["title"]))
bak = overlay_path.with_name(overlay_path.name + ".before_l0709_" + time.strftime("%Y%m%d-%H%M%S"))
if overlay_path.exists():
    bak.write_text(overlay_path.read_text(encoding="utf-8"), encoding="utf-8")
overlay_path.write_text(json.dumps(overlay, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("added", len(added), "entries; total", len(overlay), "; backup", bak.name)
for a in added:
    print("  ", a[0], a[1], a[2])
