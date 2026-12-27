"""Paper-only SQLite ledger. Immutable versions, decisions and archives are append-only."""
from __future__ import annotations

import hashlib
import json
import time
from datetime import date
from pathlib import Path

import course_store
import paper_models
import paper_policy
import work_store

connection = course_store.connection
uid = work_store._id
now = time.time
ROOT = Path(work_store.DATA) / "paper-private"

SCHEMA = """
CREATE TABLE IF NOT EXISTS pg_assessments(
 id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL,
 day TEXT NOT NULL, classes TEXT NOT NULL, total REAL NOT NULL, created REAL NOT NULL,
 updated REAL NOT NULL, version INTEGER NOT NULL DEFAULT 0, paused INTEGER NOT NULL DEFAULT 0,
 models TEXT NOT NULL, archive_id TEXT NOT NULL DEFAULT '', source_quiz TEXT NOT NULL DEFAULT '',
 epoch INTEGER NOT NULL DEFAULT 0, request_id TEXT NOT NULL, UNIQUE(owner,request_id)
);
CREATE INDEX IF NOT EXISTS pg_owner ON pg_assessments(owner,updated);
CREATE TABLE IF NOT EXISTS pg_roster(
 aid TEXT NOT NULL, student_id TEXT NOT NULL, class_code TEXT NOT NULL, number TEXT NOT NULL,
 name TEXT NOT NULL, absent INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(aid,student_id), UNIQUE(aid,number)
);
CREATE TABLE IF NOT EXISTS pg_versions(
 aid TEXT NOT NULL, version INTEGER NOT NULL, questions TEXT NOT NULL, policy TEXT NOT NULL,
 confirmed INTEGER NOT NULL, reason TEXT NOT NULL, impact TEXT NOT NULL, warnings TEXT NOT NULL,
 created REAL NOT NULL, PRIMARY KEY(aid,version)
);
CREATE TABLE IF NOT EXISTS pg_files(
 id TEXT PRIMARY KEY, aid TEXT NOT NULL, digest TEXT NOT NULL, bytes INTEGER NOT NULL,
 pages INTEGER NOT NULL, expected INTEGER NOT NULL, state TEXT NOT NULL,
 generation INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL, UNIQUE(aid,digest)
);
CREATE TABLE IF NOT EXISTS pg_pages(
 file_id TEXT NOT NULL, page INTEGER NOT NULL, sheet_id TEXT NOT NULL DEFAULT '',
 position INTEGER NOT NULL, rotation INTEGER NOT NULL DEFAULT 0, layout TEXT, PRIMARY KEY(file_id,page)
);
CREATE INDEX IF NOT EXISTS pg_page_sheet ON pg_pages(sheet_id,position);
CREATE TABLE IF NOT EXISTS pg_templates(
 aid TEXT NOT NULL, position INTEGER NOT NULL, qid TEXT NOT NULL, box TEXT NOT NULL,
 PRIMARY KEY(aid,position,qid)
);
CREATE TABLE IF NOT EXISTS pg_sheets(
 id TEXT PRIMARY KEY, aid TEXT NOT NULL, file_id TEXT NOT NULL, generation INTEGER NOT NULL,
 ordinal INTEGER NOT NULL, detected TEXT NOT NULL, student_id TEXT NOT NULL DEFAULT '',
 confirmed INTEGER NOT NULL DEFAULT 0, issues TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
 created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS pg_sheet_aid ON pg_sheets(aid,active,ordinal);
CREATE UNIQUE INDEX IF NOT EXISTS pg_confirmed_identity ON pg_sheets(aid,student_id)
 WHERE active=1 AND confirmed=1 AND student_id<>'';
CREATE TABLE IF NOT EXISTS pg_answers(
 id TEXT PRIMARY KEY, sheet_id TEXT NOT NULL, qid TEXT NOT NULL, revision INTEGER NOT NULL,
 segments TEXT NOT NULL, status TEXT NOT NULL, issues TEXT NOT NULL, author TEXT NOT NULL, created REAL NOT NULL,
 UNIQUE(sheet_id,qid,revision)
);
CREATE TABLE IF NOT EXISTS pg_jobs(
 id TEXT PRIMARY KEY, aid TEXT NOT NULL, kind TEXT NOT NULL, job_key TEXT NOT NULL,
 payload TEXT NOT NULL, state TEXT NOT NULL, lease TEXT NOT NULL DEFAULT '', expires REAL NOT NULL DEFAULT 0,
 attempts INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '', result TEXT, created REAL NOT NULL,
 updated REAL NOT NULL, UNIQUE(aid,kind,job_key)
);
CREATE INDEX IF NOT EXISTS pg_claim ON pg_jobs(state,created);
CREATE INDEX IF NOT EXISTS pg_tasks ON pg_jobs(aid,state,updated);
CREATE TABLE IF NOT EXISTS pg_calls(
 job_id TEXT NOT NULL, aid TEXT NOT NULL, role TEXT NOT NULL, model TEXT NOT NULL, status TEXT NOT NULL,
 seconds REAL NOT NULL, input INTEGER NOT NULL, output INTEGER NOT NULL, cached INTEGER NOT NULL,
 cost REAL, created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS pg_cost ON pg_calls(aid,job_id);
CREATE TABLE IF NOT EXISTS pg_batches(
 id TEXT PRIMARY KEY, aid TEXT NOT NULL, version INTEGER NOT NULL, mode TEXT NOT NULL,
 created REAL NOT NULL, fingerprint TEXT NOT NULL, UNIQUE(aid,fingerprint)
);
CREATE INDEX IF NOT EXISTS pg_batch_aid ON pg_batches(aid,created);
CREATE TABLE IF NOT EXISTS pg_batch_items(
 batch_id TEXT NOT NULL, sheet_id TEXT NOT NULL, qid TEXT NOT NULL, answer_id TEXT NOT NULL,
 signature TEXT NOT NULL, job_id TEXT NOT NULL DEFAULT '', run_id TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(batch_id,sheet_id,qid)
);
CREATE INDEX IF NOT EXISTS pg_batch_job ON pg_batch_items(job_id);
CREATE INDEX IF NOT EXISTS pg_batch_cell ON pg_batch_items(sheet_id,qid,batch_id);
CREATE TABLE IF NOT EXISTS pg_runs(
 id TEXT PRIMARY KEY, aid TEXT NOT NULL, sheet_id TEXT NOT NULL, qid TEXT NOT NULL,
 version INTEGER NOT NULL, answer_id TEXT NOT NULL, signature TEXT NOT NULL,
 job_id TEXT NOT NULL, result TEXT NOT NULL, created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS pg_run_lookup ON pg_runs(sheet_id,qid,answer_id,signature,created);
CREATE TABLE IF NOT EXISTS pg_decisions(
 id TEXT PRIMARY KEY, aid TEXT NOT NULL, sheet_id TEXT NOT NULL, qid TEXT NOT NULL,
 version INTEGER NOT NULL, answer_id TEXT NOT NULL, signature TEXT NOT NULL, run_id TEXT NOT NULL,
 mode TEXT NOT NULL, choice TEXT NOT NULL, score REAL NOT NULL, items TEXT NOT NULL,
 reason TEXT NOT NULL, author TEXT NOT NULL, created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS pg_decision_cell ON pg_decisions(sheet_id,qid,mode,created);
CREATE TABLE IF NOT EXISTS pg_archives(
 id TEXT PRIMARY KEY, aid TEXT NOT NULL, version INTEGER NOT NULL, epoch INTEGER NOT NULL,
 snapshot TEXT NOT NULL, author TEXT NOT NULL, created REAL NOT NULL, UNIQUE(aid,epoch)
);
CREATE TABLE IF NOT EXISTS pg_published(
 aid TEXT NOT NULL, student_id TEXT NOT NULL, title TEXT NOT NULL, score REAL NOT NULL,
 total REAL NOT NULL, archive_id TEXT NOT NULL, visible INTEGER NOT NULL, updated REAL NOT NULL,
 PRIMARY KEY(aid,student_id)
);
CREATE INDEX IF NOT EXISTS pg_private_totals ON pg_published(student_id,visible);
CREATE TABLE IF NOT EXISTS pg_events(
 aid TEXT NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL, actor TEXT NOT NULL, created REAL NOT NULL
);
"""


class Stale(ValueError):
    pass


class Missing(LookupError):
    pass


def init():
    with connection() as db:
        db.executescript(SCHEMA)


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()


def unpack(row, *fields):
    if row is None:
        raise Missing()
    d = dict(row)
    for f in fields:
        if d.get(f) is not None:
            d[f] = json.loads(d[f])
    return d


def one(db, sql, *args):
    return db.execute(sql, args).fetchone()


def rows(db, sql, *args):
    return [dict(r) for r in db.execute(sql, args)]


def log(db, aid, actor, action, details):
    db.execute("INSERT INTO pg_events VALUES (?,?,?,?,?)", (aid, action, dump(details), actor, now()))


def touch(db, aid):
    db.execute("UPDATE pg_assessments SET updated=?,epoch=epoch+1 WHERE id=?", (now(), aid))


def create(owner, data):
    classes = data.get("classes")
    if not isinstance(classes, list) or not classes or not all(isinstance(c, str) for c in classes):
        raise ValueError("Select participating classes.")
    classes = sorted(set(classes))
    title = paper_policy.string(data.get("title"), 120, True)
    kind = data.get("kind")
    if kind not in ("quiz", "midterm", "final", "other"):
        raise ValueError("Select the assessment type.")
    day = date.fromisoformat(paper_policy.string(data.get("day"), 10, True)).isoformat()
    total = paper_policy.points(data.get("total"))
    request_id = paper_policy.identifier(data.get("request_id") or uid("request"))
    models = paper_models.current_models(data.get("models"))
    aid = uid("pg")
    with connection(True) as db:
        existing = one(db, "SELECT id FROM pg_assessments WHERE owner=? AND request_id=?", owner, request_id)
        if existing:
            return existing[0]
        course_store._validate_classes(db, classes)
        db.execute("INSERT INTO pg_assessments(id,owner,title,kind,day,classes,total,created,updated,models,request_id)"
                   " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (aid, owner, title, kind, day, dump(classes), total, now(), now(), dump(models), request_id))
        for code in classes:
            db.execute("INSERT INTO pg_roster(aid,student_id,class_code,number,name)"
                       " SELECT ?,student_id,class_code,number,name FROM course_roster WHERE class_code=?", (aid, code))
        if not one(db, "SELECT 1 FROM pg_roster WHERE aid=?", aid):
            raise ValueError("Import a class roster before creating an assessment.")
    return aid


def assessment(db, aid, owner=None):
    row = one(db, "SELECT * FROM pg_assessments WHERE id=?", aid)
    if not row or (owner is not None and row["owner"] != owner):
        raise Missing()
    return unpack(row, "classes", "models")


def version(db, a, v=None):
    v = a["version"] if v is None else v
    if not v:
        return dict(version=0, questions=[], policy=dict(paper_policy.DEFAULT), confirmed=0, impact=[], warnings=[])
    return unpack(one(db, "SELECT * FROM pg_versions WHERE aid=? AND version=?", a["id"], v),
                  "policy", "questions", "impact", "warnings")


def question(v, qid):
    q = next((q for q in v["questions"] if q["id"] == qid), None)
    if not q:
        raise ValueError("Question no longer exists.")
    return q


def require_current(a, data, *, epoch=False):
    if data.get("version") != a["version"] or (epoch and data.get("epoch") != a["epoch"]):
        raise Stale("This assessment changed. Refresh before saving.")


def save_version(db, a, data):
    require_current(a, data)
    old = version(db, a)
    restore = data.get("restore")
    source = version(db, a, restore) if restore else data
    confirmed = data.get("confirmed") is True
    qs = paper_policy.questions(source.get("questions"), a["total"], confirmed)
    policy = paper_policy.normalize(source.get("policy", old["policy"]))
    warnings = paper_policy.conflicts(qs, policy)
    if confirmed and warnings and data.get("acknowledge") != digest(warnings):
        return {"warnings": warnings, "acknowledge": digest(warnings), "saved": False}
    # The teacher may save several drafts before confirming a single grading change.
    baseline = old
    if not old["confirmed"]:
        prior = one(db, "SELECT MAX(version) FROM pg_versions WHERE aid=? AND confirmed=1", a["id"])[0]
        baseline = version(db, a, prior or 0)
    affected = paper_policy.impact(baseline, qs, policy)
    if old["confirmed"] == confirmed and qs == old["questions"] and policy == old["policy"] and not restore:
        return {"saved": True, "version": a["version"], "impact": []}
    aid, v = a["id"], a["version"] + 1
    # A changed reference can be rescored. Relabeling the sheet structure requires fresh source links.
    old_ids = {q["id"]: (q["label"], q.get("tf_cell")) for q in old["questions"]}
    new_ids = {q["id"]: (q["label"], q.get("tf_cell")) for q in qs}
    if old_ids != new_ids and one(db, "SELECT 1 FROM pg_files WHERE aid=?", aid):
        raise ValueError("The scan uses frozen question labels. Keep the IDs and labels when revising the rubric.")
    reason = paper_policy.string(data.get("reason", ""), 1500)
    if restore:
        reason = f"Restored v{restore}. " + reason
    db.execute("INSERT INTO pg_versions VALUES(?,?,?,?,?,?,?,?,?)",
               (aid, v, dump(qs), dump(policy), int(confirmed), reason, dump(affected), dump(warnings), now()))
    db.execute("UPDATE pg_assessments SET version=? WHERE id=?", (v, aid))
    touch(db, aid)
    return {"saved": True, "version": v, "impact": affected, "warnings": warnings}


def sheet(db, aid, sid, *, active=True):
    row = one(db, "SELECT * FROM pg_sheets WHERE id=? AND aid=?", sid, aid)
    if not row:
        raise Missing()
    if active and not row["active"]:
        raise Stale("This copy was re-split. Reload the new page assignments.")
    return unpack(row, "issues")


def answer(db, sid, qid, rev=None):
    sql = "SELECT * FROM pg_answers WHERE sheet_id=? AND qid=?"
    row = (one(db, sql + " AND id=?", sid, qid, rev) if rev else
           one(db, sql + " ORDER BY revision DESC LIMIT 1", sid, qid))
    return unpack(row, "segments", "issues") if row else None


def add_answer(db, sid, qid, segments, status, issues, author):
    seq = one(db, "SELECT COALESCE(MAX(revision),0)+1 FROM pg_answers WHERE sheet_id=? AND qid=?", sid, qid)[0]
    rid = uid("pa")
    db.execute("INSERT INTO pg_answers VALUES(?,?,?,?,?,?,?,?,?)",
               (rid, sid, qid, seq, dump(segments), status, dump(issues), author, now()))
    return rid


def published(student_id):
    # The student read path has no joins to scans, rubrics, attempts, results or teacher decisions.
    with connection() as db:
        return rows(db, "SELECT title,score,total FROM pg_published WHERE student_id=? AND visible=1"
                        " ORDER BY updated DESC,aid", student_id)
