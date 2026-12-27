"""Finalization and total-only releases. Older archives and manual quizzes never change."""
from __future__ import annotations

from collections import Counter
from statistics import mean

import paper_batches as batches
import paper_grading as grading
import paper_store as store
from paper_store import Stale, digest, dump, now, one, rows, uid, unpack


def absences(db, a, data):
    store.require_current(a, data, epoch=True)
    numbers = data.get("student_ids")
    if not isinstance(numbers, list) or not numbers or not all(isinstance(s, str) for s in numbers):
        raise ValueError("Select one or more roster entries.")
    absent = data.get("absent") is True
    for sid in set(numbers):
        if absent and one(db, "SELECT 1 FROM pg_sheets WHERE aid=? AND student_id=? AND active=1 AND confirmed=1",
                          a["id"], sid):
            raise ValueError("A confirmed copy already exists for this student.")
        if db.execute("UPDATE pg_roster SET absent=? WHERE aid=? AND student_id=?", (int(absent),a["id"],sid)).rowcount != 1:
            raise ValueError("Unknown student.")
    store.touch(db, a["id"])
    store.log(db, a["id"], a["owner"], "attendance", {"students": numbers, "absent": absent})


def _comparison(db, a, results):
    if a["kind"] != "quiz":
        return []
    candidates = rows(db, "SELECT id,title,day FROM course_quizzes WHERE id=? OR (day=? AND lower(trim(title))=lower(trim(?)))",
                      a["source_quiz"], a["day"], a["title"])
    comparisons = []
    for quiz in candidates:
        count = one(db, "SELECT count(*) FROM course_quiz_items WHERE quiz_id=?", quiz["id"])[0]
        existing = rows(db, "SELECT student_id,COUNT(score) AS n,SUM(score) AS score FROM course_quiz_marks"
                        " WHERE quiz_id=? GROUP BY student_id", quiz["id"])
        original = {r["student_id"]: (r["score"] if r["n"] == count else "partial") for r in existing}
        for row in db.execute("SELECT student_id FROM course_quiz_absences WHERE quiz_id=?", (quiz["id"],)):
            original[row[0]] = "absent"
        if original:
            compared = []
            for r in results:
                if r["student_id"] in original:
                    old = original[r["student_id"]]
                    proposed = "absent" if r["status"] == "absent" else r["score"]
                    compared.append(dict(number=r["number"], previous=old, proposed=proposed, changed=old != proposed))
            if compared:
                comparisons.append({"title": quiz["title"], "day": quiz["day"], "rows": compared})
    return comparisons


def preview(db, a):
    aid = a["id"]
    v = store.version(db, a)
    sheets = batches.active_sheets(db, aid)
    answers = batches.heads(db, aid)
    jobs, decisions = batches._latest(db, a, "formal")
    copies = {s["student_id"]: s for s in sheets if s["confirmed"]}
    students = rows(db, "SELECT * FROM pg_roster WHERE aid=? ORDER BY class_code,number", aid)
    sigs = {q["id"]:grading.signature(q, v["policy"], a["models"]) for q in v["questions"]}
    blockers = Counter()
    if not v["confirmed"]:
        blockers["unconfirmed_policy"] += 1
    blockers["unmatched"] = len(sheets)-len(copies)
    blockers["scanning"] = one(db, "SELECT COUNT(*) FROM pg_files WHERE aid=? AND state<>'ready'", aid)[0]
    out = []
    for student in students:
        sid = student["student_id"]
        s = copies.get(sid)
        row = dict(student_id=sid, number=student["number"], class_code=student["class_code"],
                   status="unrecorded", score=None, questions=[], sheet_id=s["id"] if s else "")
        out.append(row)
        if student["absent"]:
            row["status"] = "absent"
            continue
        if not s:
            blockers["unrecorded"] += 1
            continue
        if (answers.get((s["id"], "")) or {}).get("status") == "review":
            blockers["unassigned"] += 1
        for q in v["questions"]:
            key = (s["id"], q["id"])
            ans = answers.get(key)
            if not ans or ans["status"] == "review":
                blockers["recognition"] += 1
                continue
            c = batches.cell(jobs.get(key), decisions.get(key), ans, sigs[q["id"]])
            d = c["decision"]
            if not d or c["blocked"]:
                blockers["unconfirmed"] += 1
                continue
            run = c["result"] or {}
            std = run.get("standard") or {}
            comparison = {it["id"]:it["score"] for it in std.get("items", [])}
            marks = [dict(id=it["id"], score=it["score"], ai_score=comparison.get(it["id"])) for it in d["items"]]
            row["questions"].append(dict(id=q["id"], score=d["score"], ai_score=std.get("score"),
                         independent_score=(run.get("independent") or {}).get("score"), choice=d["choice"],
                         reason=d["reason"], version=d["version"], items=marks, decision_id=d["id"],
                         answer_id=d["answer_id"], run_id=d["run_id"], blank=ans["status"] == "blank"))
        if row["questions"] and len(row["questions"]) == len(v["questions"]):
            row["status"] = "graded"
            row["score"] = round(sum(q["score"] for q in row["questions"]), 4)
    graded = [r["score"] for r in out if r["status"] == "graded"]
    if not graded:
        blockers["no_grades"] = 1
    bands = [0] * 5
    for score in graded:
        bands[min(4, int(5*score/a["total"]))] += 1
    comparisons = _comparison(db, a, out)
    questions = [dict(id=q["id"], label=q["label"], points=q["points"],
                 criteria=[dict(id=c["id"], points=c["points"]) for c in q["criteria"]]) for q in v["questions"]]
    return dict(title=a["title"], version=a["version"], total=a["total"], rows=out, questions=questions,
                blockers={k:v for k,v in blockers.items() if v}, mean=round(mean(graded), 4) if graded else None,
                count=len(graded), bands=bands, comparisons=comparisons,
                comparison_id=digest(comparisons) if comparisons else "")


def finalize(db, a, data):
    store.require_current(a, data, epoch=True)
    if data.get("confirmed") is not True:
        raise ValueError("Confirm the assessment before archiving.")
    snapshot = preview(db, a)
    if snapshot["blockers"]:
        raise ValueError("Resolve missing copies, recognition flags and unconfirmed marks before finalizing.")
    if snapshot["comparison_id"] and data.get("comparison_id") != snapshot["comparison_id"]:
        raise Stale("Review the existing manual quiz scores first. Both records will be retained.")
    old = one(db, "SELECT id FROM pg_archives WHERE aid=? AND epoch=?", a["id"], a["epoch"])
    if old:
        return {"archive_id": old[0]}
    archive_id = uid("par")
    db.execute("INSERT INTO pg_archives VALUES(?,?,?,?,?,?,?)",
               (archive_id, a["id"], a["version"], a["epoch"], dump(snapshot), a["owner"], now()))
    db.execute("UPDATE pg_assessments SET archive_id=?,updated=? WHERE id=?", (archive_id,now(),a["id"]))
    store.log(db, a["id"], a["owner"], "archive", {"archive": archive_id})
    return {"archive_id": archive_id}


def archive(db, a, archive_id=""):
    return unpack(one(db, "SELECT * FROM pg_archives WHERE id=? AND aid=?",
                      archive_id or a["archive_id"], a["id"]), "snapshot")


def publication(db, a):
    return dict(one(db, "SELECT COUNT(*) AS count,COALESCE(MAX(archive_id),'') AS archive_id,"
                    " COALESCE(MAX(updated),0) AS updated FROM pg_published WHERE aid=? AND visible=1", a["id"]))


def release_changes(db, a, current_rows):
    """Teacher-only comparison. Never put this list in archived or student records."""
    if not a["archive_id"] or not one(db, "SELECT 1 FROM pg_archives WHERE id=? AND aid=? AND epoch=?",
                                     a["archive_id"], a["id"], a["epoch"]):
        return None
    old = dict(db.execute("SELECT student_id,score FROM pg_published WHERE aid=? AND visible=1 AND archive_id<>?",
                          (a["id"], a["archive_id"])))
    if not old:
        return None
    return [dict(number=row["number"], previous=old.get(row["student_id"]), proposed=row["score"])
            for row in current_rows if old.get(row["student_id"]) != row["score"]]


def release(db, a, data, publish):
    if data.get("confirmed") is not True or data.get("archive_id") != a["archive_id"]:
        raise Stale("Check the current official version before publishing or withdrawing.")
    if data.get("published_id", "") != publication(db,a)["archive_id"]:
        raise Stale("Published totals changed. Refresh before continuing.")
    stamp = now()
    if publish:
        store.require_current(a, data, epoch=True)
        official = archive(db, a)
        if official["epoch"] != a["epoch"]:
            raise Stale("Reconfirm the revised scores before releasing totals.")
        snapshot = official["snapshot"]
    db.execute("UPDATE pg_published SET visible=0,updated=? WHERE aid=? AND visible=1", (stamp,a["id"]))
    if publish:
        db.executemany("INSERT INTO pg_published VALUES(?,?,?,?,?,?,1,?) ON CONFLICT(aid,student_id) DO UPDATE SET"
                       " title=excluded.title,score=excluded.score,total=excluded.total,archive_id=excluded.archive_id,"
                       " visible=1,updated=excluded.updated", [
            (a["id"], r["student_id"], snapshot["title"], r["score"], snapshot["total"], official["id"], stamp)
            for r in snapshot["rows"] if r["status"] == "graded" and r["score"] is not None])
    store.log(db, a["id"], a["owner"], "publish" if publish else "withdraw", {"archive": a["archive_id"]})
    return publication(db, a)
