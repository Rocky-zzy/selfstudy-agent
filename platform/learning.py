"""Read-only views of submitted work. The caller controls ownership and enrolment."""
from collections import Counter, defaultdict
from contextlib import closing
import json
import re
from hashlib import sha256

import learning_tasks as tasks
import rubrics
import work_store


def _context(rows):
    """One bounded read for eligible attempts. Exclude post-submission and simulated replies."""
    lookup = {r["attempt_id"]: r["revision_id"] for r in rows if r.get("attempt_id") and r.get("revision_id")}
    context = {}
    ids = list(lookup)
    with closing(work_store.conn()) as db:
        for start in range(0, len(ids), 400):
            batch = ids[start:start + 400]
            params = ",".join("?" for _ in batch)
            for row in db.execute(f"""
                SELECT a.id,s.revision_id,i.position,r.result,r.status,m.assignment_id AS managed
                FROM attempts a JOIN submissions s ON a.id=s.attempt_id
                LEFT JOIN assignment_items i ON i.assignment_id=a.assignment_id AND i.question_id=a.question_id
                LEFT JOIN library_managed_assignments m ON m.assignment_id=a.assignment_id
                LEFT JOIN library_assessment_reviews r ON r.assignment_id=a.assignment_id AND r.student_id=a.student_id
                WHERE a.id IN ({params})""", batch):
                if lookup[row["id"]] != row["revision_id"]:
                    continue
                decisions = json.loads(row["result"] or "{}").get("decisions") or {}
                held = str(row["position"]) in decisions or bool(row["managed"] and row["status"] != "graded")
                context[row["id"]] = dict(held=held, replies={}, asks={}, seen=set(), notes={})
            for row in db.execute(f"""
                SELECT e.attempt_id,e.type,e.payload FROM events e
                JOIN submissions s ON e.attempt_id=s.attempt_id
                WHERE e.attempt_id IN ({params}) AND e.ts<=s.ts
                  AND e.type IN ('ASK_AI','AI_REPLY','AI_SEEN','TUTOR_CHECK_NOTE') ORDER BY e.seq""", batch):
                target = context.get(row["attempt_id"])
                if not target:
                    continue
                try:
                    data = json.loads(row["payload"])
                except (TypeError, ValueError):
                    continue
                if not isinstance(data, dict):
                    continue
                if row["type"] == "ASK_AI":
                    ask = data.get("user_message_id")
                    if type(ask) is int and type(data.get("round")) is int:
                        target["asks"][ask] = data["round"]
                    continue
                mid = data.get("message_id")
                if type(mid) is not int:
                    continue
                if row["type"] == "AI_REPLY" and not (data.get("stub") or data.get("error")
                                                       or data.get("model") == "stub" or "(error)" in (data.get("model") or "")):
                    ask = data.get("user_message_id")
                    target["replies"][mid] = target["asks"].get(ask) if type(ask) is int else None
                elif row["type"] == "AI_SEEN":
                    target["seen"].add(mid)
                elif row["type"] == "TUTOR_CHECK_NOTE" and data.get("judgment") in ("supports", "conflicts", "unsure"):
                    target["notes"][mid] = data["judgment"]
    for meta in context.values():
        meta["seen"] = bool(meta["seen"] & meta["replies"].keys())
        meta["pinned"] = [dict(message=mid, turn=number, judgment=meta["notes"][mid])
                          for mid, number in meta["replies"].items() if mid in meta["notes"]]
        meta["notes"] = [n["judgment"] for n in meta["pinned"]]
    return context


def _localized(row, en):
    for fact in row.get("observations") or []:
        target = tasks.describe(fact["node"], fact["task"], en, teacher_link=fact.get("teacher_link", False))
        if target:
            label = rubrics.display_label(fact["label"]) if en and not fact.get("teacher_link") else fact["label"]
            quote = re.sub(r"⟦([^⟦⟧]+)⟧", lambda m: r"\(" + m[1] + r"\)", fact["quote"])
            yield {**fact, **target, "label": label, "quote": quote}


def student_row(fb):
    """Do not retain a student's drafts, notes, reference answers or prompts in the index."""
    row = {key: fb[key] for key in ("attempt_id", "revision_id", "code", "question_id", "submitted_at",
                                    "observations", "status", "source")}
    row["corrected"] = (fb.get("current_correction") or {}).get("status") == "passed"
    return row


def student_plan(rows, en):
    """One action, with supporting and conflicting examples. Repeated attempts are not new problems."""
    context = _context(rows)
    history = defaultdict(list)
    for row in sorted(rows, key=lambda r: r["submitted_at"], reverse=True):
        meta = context.get(row["attempt_id"])
        if not meta or meta["held"]:
            continue
        for fact in _localized(row, en):
            if fact["verdict"] == "missing":
                continue
            history[fact["task"]].append(dict(
                fact, aid=row["attempt_id"], qid=row["question_id"], code=row["code"],
                moment=row["submitted_at"], corrected=row["corrected"], state=row["status"],
                seen=meta["seen"], origin=row["source"]))
    priorities, changes = [], []
    for events in history.values():
        open_items = [e for e in events if e["verdict"] in ("wrong", "partial") and e["state"] == "needs_fix"]
        if open_items:
            focus = open_items[0]
            related = {e["qid"] for e in open_items}
            other = next((e for e in open_items if e["qid"] != focus["qid"]), None)
            counter = next((e for e in events if e["verdict"] == "correct" and e["qid"] != focus["qid"]), None)
            priorities.append(dict(focus, count=len(related), other=other, counter=counter))
        # A later success can coexist with an unresolved correction. Never auto-close it.
        latest = events[0]
        if latest["verdict"] == "correct":
            prior = next((e for e in events if e["qid"] != latest["qid"] and e["moment"] < latest["moment"]
                          and e["verdict"] in ("wrong", "partial")), None)
            if prior and not any(e["verdict"] != "correct" for e in events if e["aid"] == latest["aid"]):
                changes.append(dict(latest, prior=prior))
        repaired = next((e for e in events if e["corrected"] and e["verdict"] in ("wrong", "partial")), None)
        if repaired:
            changes.append(dict(repaired, prior=None))
    priorities.sort(key=lambda x: (x["count"], x["moment"]), reverse=True)
    changes.sort(key=lambda x: x["moment"], reverse=True)
    # Follow a prerequisite only if it has its own unresolved observation.
    for item in priorities:
        parents = tasks.graph()[item["node"]]["prerequisites"]
        item["prerequisite"] = next((p for p in priorities if p["node"] in parents and p["qid"] != item["qid"]), None)
    return {"priorities": priorities, "changes": changes, "observed": len(history)}


def detail(fb, en, point=""):
    if not fb.get("observations"):
        return {}
    context = _context([fb]).get(fb["attempt_id"])
    if not context or context["held"]:
        return {}
    rows = list(_localized(fb, en))
    selected = next((r for r in rows if r["point"] == point), None)
    focus = next((r for r in rows if r["verdict"] in ("wrong", "partial")), None)
    if selected and selected["verdict"] in ("wrong", "partial"):
        focus = selected
    if fb["status"] != "needs_fix":
        focus = None
    example = focus
    if (fb.get("current_correction") or {}).get("status") == "passed":
        example = next((r for r in rows if r["verdict"] in ("wrong", "partial")), None)
    return dict(focus=focus, selected=selected, seen=context["seen"], notes=context["notes"], rows=rows,
                check=tasks.quick_check(example, en) if example else None)


def teacher_report(data, en, by_topic=False):
    """Only gradebook rows from the requested scope enter, never personal practice."""
    assignments = [a for a in data["assessments"] if a["kind"] == "assignment"]
    rows = [r for r in data["details"] if r["kind"] == "assignment" and r.get("attempt_id")]
    context = _context(rows)
    criteria, lines, notes = {}, {}, []
    used = 0
    for row in rows:
        aid, assessment = row["attempt_id"], row["assessment_id"]
        meta = context.get(aid)
        if not meta:
            continue
        who = dict(aid=aid, sid=row["student_id"], number=row["number"], name=row["name"],
                   code=row["item_code"], assessment=assessment, seen=meta["seen"])
        notes.extend(dict(who, **note) for note in meta["pinned"])
        facts = list(_localized(row, en)) if not meta["held"] else []
        if not facts:
            continue
        used += 1
        for fact in facts:
            key = (assessment, row["item_id"], fact["point"], fact["rubric_id"])
            group = criteria.setdefault(key, dict(assessment=assessment, code=row["item_code"],
                title=row["item_title"], position=row["position"], task=fact["task"], goal=fact["goal"],
                skill=fact["skill"], action=fact["action"], topic=fact["topic"], label=fact["label"],
                node=fact["node"], key=fact["node" if by_topic else "task"],
                point=fact["point"], hint=fact["hint"], teacher_link=fact.get("teacher_link"),
                counts=Counter(), students=[]))
            group["counts"][fact["verdict"]] += 1
            group["students"].append(dict(who, verdict=fact["verdict"], source=fact["source"], quote=fact["quote"]))
            line = lines.setdefault(group["key"], dict(key=group["key"], skill=fact["skill"], goal=fact["goal"],
                action=fact["topic" if by_topic else "action"], cells=defaultdict(Counter)))
            cell = line["cells"][assessment]
            cell[fact["verdict"]] += 1
            if meta["seen"]:
                cell["shown"] += 1
    for key, group in criteria.items():
        group["ref"] = sha256(json.dumps(key).encode()).hexdigest()[:16]
        count = group["counts"]
        group["gaps"] = count["partial"] + count["wrong"]
        group["judged"] = group["gaps"] + count["correct"]
        group["students"].sort(key=lambda r: (r["verdict"] == "correct", r["number"]))
    order = {a["id"]: n for n, a in enumerate(assignments)}
    groups = sorted(criteria.values(), key=lambda g: (-g["gaps"], -g["counts"]["missing"],
                                                      -order[g["assessment"]], g["position"], g["point"]))
    timeline = sorted(lines.values(), key=lambda g: ("" if by_topic else g["skill"], g["action"]))
    pairs = {}
    for pair in data["pairs"]:
        key = pair["assessment_id"], pair["position"]
        entry = pairs.setdefault(key, dict(quiz=key[0], position=key[1], code=pair["parent_code"],
                                           valid=0, total=0, pair=pair))
        entry["total"] += 1
        entry["valid"] += int(pair["child_score"] is not None and pair["parent_score"] is not None)
    return dict(assignments=assignments, titles={a["id"]: a["title"] for a in data["assessments"]},
                pairs=list(pairs.values()), quizzes=[a for a in data["assessments"] if a["kind"] == "quiz"],
                notes=notes, groups=groups, timeline=timeline, used=used, submitted=len(rows),
                goals={k: v[int(en)] for k, v in tasks.GOALS.items()},
                coverage={g["skill"] for g in groups},
                lead=next((g for g in groups if g["gaps"]), None))
