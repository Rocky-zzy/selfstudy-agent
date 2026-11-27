# -*- coding: utf-8 -*-
"""Import the v1 paper follow-up bank into the independent followups table."""
from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))
import store  # noqa: E402


def main() -> int:
    store.init()
    bank = json.loads((ROOT / "data" / "followups" / "bank.json").read_text(encoding="utf-8"))
    made = 0
    for rec in bank.get("items", []):
        if store.get_followup(rec["id"]):
            print("skip existing", rec["id"])
            continue
        parent = store.get_by_code(rec["parent_code"])
        if not parent:
            print("MISSING parent", rec["parent_code"], "for", rec["id"])
            continue
        design = dict(rec.get("design") or {})
        design.update({
            "parent_code": rec["parent_code"],
            "parent_question_id": parent["id"],
            "relation_type": rec["relation_type"],
            "paper_format": True,
            "ai_interaction": False,
            "original_visible": False,
            "new_nodes": rec.get("new_nodes") or [],
            "new_theorems": rec.get("new_theorems") or [],
            "preserved_core": rec.get("preserved_core") or "",
            "changed_dimension": rec.get("changed_dimension") or "",
            "why_parent_needed": rec.get("why_parent_needed") or "",
            "anti_copy": rec.get("anti_copy") or "",
            "difficulty_delta": rec.get("difficulty_delta"),
            "estimated_minutes": rec.get("estimated_minutes"),
            "common_errors": rec.get("common_errors") or [],
            "teacher_notes": rec.get("teacher_notes") or "",
            "bank_version": bank.get("schema_version"),
        })
        fid = store.create_followup(
            parent_question_id=parent["id"], parent_code=rec["parent_code"],
            relation_type=rec["relation_type"], chapter=rec["chapter"],
            title=rec["title"], statement=rec["statement"],
            delivery=rec.get("delivery") or "", solution=rec.get("solution") or "",
            rubric=rec.get("rubric") or [], design=design,
            source="followup_bank_v1", model="", status=rec.get("status") or "draft",
            fid=rec["id"])
        made += 1
        print("created", fid, "->", parent["code"], parent["id"])
    print("imported", made)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
