"""Trial sampling, per-answer cache, batch comparisons and teacher decisions."""
from __future__ import annotations

from collections import Counter, defaultdict
import random
import statistics

import paper_grading as grading
import paper_policy as policy
import paper_store as store
from paper_store import Missing, Stale, digest, dump, now, one, rows, uid, unpack


def active_sheets(db, aid):
    return [unpack(r, "issues") for r in db.execute(
        "SELECT * FROM pg_sheets WHERE aid=? AND active=1 ORDER BY ordinal", (aid,))]


def heads(db, aid):
    return {(r["sheet_id"], r["qid"]): unpack(r, "issues") for r in db.execute(
        "SELECT a.id,a.sheet_id,a.qid,a.status,a.revision,a.issues FROM pg_answers a"
        " JOIN pg_sheets s ON s.id=a.sheet_id WHERE s.aid=? AND s.active=1"
        " AND a.revision=(SELECT MAX(revision) FROM pg_answers WHERE sheet_id=a.sheet_id AND qid=a.qid)",
        (aid,))}


def batch(db, a, bid):
    return unpack(one(db, "SELECT * FROM pg_batches WHERE aid=? AND id=?", a["id"], bid))


def _select(sheets, data, mode):
    requested = data.get("sheet_ids")
    if requested:
        if not isinstance(requested, list) or not all(isinstance(s, str) for s in requested):
            raise ValueError("Choose copies.")
        picked = [s for s in sheets if s["id"] in requested]
        if len(picked) != len(set(requested)):
            raise Stale("One of these copies was replaced.")
        return picked
    if mode == "trial":
        count = data.get("count", 10)
        if type(count) is not int or not 1 <= count <= 2000:
            raise ValueError("Select a valid trial size.")
        return random.Random(sheets[0]["aid"]).sample(sheets, min(count, len(sheets)))
    return sheets


def start(db, a, data, enqueue):
    v = store.version(db, a)
    if not v["confirmed"]:
        raise ValueError("Confirm the current rubric first.")
    mode = data.get("mode", "formal")
    if mode not in ("trial", "formal"):
        raise ValueError("Choose trial or formal grading.")
    sheets = active_sheets(db, a["id"])
    if not sheets:
        raise ValueError("Wait for copies to be recognized.")
    if mode == "formal" and not data.get("confirmed"):
        raise ValueError("Confirm the formal grading scope.")
    if data.get("repeat"):
        prev = batch(db, a, data["repeat"])
        if prev["mode"] != mode:
            raise ValueError("Choose a batch in the same mode.")
        data = dict(data, sheet_ids=[r[0] for r in db.execute(
            "SELECT DISTINCT sheet_id FROM pg_batch_items WHERE batch_id=?", (prev["id"],))])
    picked = _select(sheets, data, mode)
    questions = v["questions"]
    if data.get("qid"):
        questions = [store.question(v, data["qid"])]
    force = data.get("force") is True or data.get("verify") is True
    if mode == "formal" and not data.get("single") and (len(picked) != len(sheets) or len(questions) != len(v["questions"])):
        raise ValueError("Unified grading covers the entire assessment.")
    if data.get("single") and (len(picked) != 1 or len(questions) != 1):
        raise ValueError("Select one answer to regrade.")
    if force and (not data.get("single") or not data.get("request_id")):
        raise ValueError("Select one answer to run again.")
    answers = heads(db, a["id"])
    entries = []
    for q in questions:
        sig = grading.signature(q, v["policy"], a["models"])
        for s in picked:
            ans = answers.get((s["id"], q["id"]))
            if not ans:
                raise Stale("A page assignment changed.")
            entries.append((s["id"], q["id"], ans["id"], sig, ans["status"]))
    fp = digest([v["version"], mode, sorted(entries), data.get("request_id") if force else "cached"])
    old = one(db, "SELECT id FROM pg_batches WHERE aid=? AND fingerprint=?", a["id"], fp)
    if old:
        return {"batch_id": old[0], "reused": True}
    bid = uid("pb")
    db.execute("INSERT INTO pg_batches VALUES(?,?,?,?,?,?)", (bid, a["id"], v["version"], mode, now(), fp))
    blocked = cached = 0
    for sid, qid, rid, sig, state in entries:
        job_id = run_id = ""
        if state not in ("ready", "blank"):
            blocked += 1
        else:
            cached_run = one(db, "SELECT id FROM pg_runs WHERE sheet_id=? AND qid=? AND answer_id=? AND signature=?"
                             " ORDER BY created DESC LIMIT 1", sid, qid, rid, sig)
            if cached_run and not force:
                run_id = cached_run[0]
                cached += 1
            else:
                payload = dict(sheet_id=sid, qid=qid, answer_id=rid, signature=sig, version=v["version"],
                               verify=data.get("verify") is True)
                key = digest([sid, qid, rid, sig, data.get("request_id") if force else "cached"])
                job_id = enqueue(db, a, "grade", payload, key=key)
        db.execute("INSERT INTO pg_batch_items VALUES(?,?,?,?,?,?,?)", (bid, sid, qid, rid, sig, job_id, run_id))
    if mode == "formal":
        store.touch(db, a["id"])
    return {"batch_id": bid, "copies": len(picked), "cached": cached, "blocked": blocked,
            "queued": len(entries) - cached - blocked}


def grade_input(db, a, payload):
    s = store.sheet(db, a["id"], payload["sheet_id"])
    ans = store.answer(db, s["id"], payload["qid"])
    v = store.version(db, a, payload["version"])
    current = store.version(db, a)
    if not ans or ans["id"] != payload["answer_id"] or not current["confirmed"]:
        raise Stale("Superseded transcription or rubric.")
    q = store.question(v, payload["qid"])
    current_q = store.question(current, payload["qid"])
    if grading.signature(current_q, current["policy"], a["models"]) != payload["signature"]:
        raise Stale("Superseded grading policy.")
    return q, v["policy"], ans


def accept_run(db, a, job, result):
    p = job["payload"]
    grade_input(db, a, p)
    run_id = uid("pgRun")
    db.execute("INSERT INTO pg_runs VALUES(?,?,?,?,?,?,?,?,?,?)",
               (run_id, a["id"], p["sheet_id"], p["qid"], p["version"], p["answer_id"], p["signature"],
                job["id"], dump(result), now()))
    db.execute("UPDATE pg_batch_items SET run_id=? WHERE job_id=? AND run_id=''", (run_id, job["id"]))
    if one(db, "SELECT 1 FROM pg_batch_items i JOIN pg_batches b ON b.id=i.batch_id"
           " WHERE i.job_id=? AND b.mode='formal'", job["id"]):
        store.touch(db, a["id"])
    return {"run_id": run_id}


def _latest(db, a, mode, *, bid="", sid="", qid=""):
    # Latest attempt and latest teacher decision are read separately. Neither overwrites the other.
    params = [a["id"], mode]
    where = " WHERE b.aid=? AND b.mode=?"
    for col, value in (("i.batch_id", bid), ("i.sheet_id", sid), ("i.qid", qid)):
        if value:
            where += " AND " + col + "=?"
            params.append(value)
    records = {}
    for r in db.execute(
            "SELECT i.*,b.version,b.mode,j.state,j.error,r.result,r.version AS run_version"
            " FROM pg_batch_items i JOIN pg_batches b ON b.id=i.batch_id"
            " LEFT JOIN pg_jobs j ON j.id=i.job_id LEFT JOIN pg_runs r ON r.id=i.run_id"
            + where + " ORDER BY b.created DESC,b.rowid DESC", params):
        key = (r["sheet_id"], r["qid"])
        if key not in records:
            records[key] = unpack(r, "result")
    decisions = {}
    for r in db.execute("SELECT * FROM pg_decisions WHERE aid=? AND mode=?"
                        + (" AND sheet_id=?" if sid else "") + (" AND qid=?" if qid else "") +
                        " ORDER BY created DESC,rowid DESC", [a["id"], mode] + [v for v in [sid, qid] if v]):
        key = (r["sheet_id"], r["qid"])
        if key not in decisions:
            decisions[key] = unpack(r, "items")
    return records, decisions


def cell(record, decision, ans, signature, *, historical=False):
    current = bool(record and record["answer_id"] == ans["id"] and record["signature"] == signature)
    result = record["result"] if current else None
    run_id = record["run_id"] if current else ""
    state = ("done" if result else record["state"] or "blocked" if current else "ungraded")
    if ans["status"] == "review":
        state = "recognition"
    matches = bool(decision and current and decision["answer_id"] == ans["id"]
                   and decision["signature"] == signature and decision["run_id"] == run_id)
    standard = (result or {}).get("standard") or {}
    flags = (result or {}).get("flags", [])
    return dict(answer_id=ans["id"], run_id=run_id, state=state, result=result, flags=flags,
                signature=signature, decision=decision if matches else None,
                previous=decision if not matches else None, confirmed=matches,
                score=decision["score"] if matches else standard.get("score"),
                review=not matches and bool(not result or result.get("review") or decision),
                blocked=state in ("pending", "running", "recognition", "stale", "ungraded", "blocked"),
                batch_id=record["batch_id"] if current else "", run_version=record.get("run_version") if current else None,
                job_id=record["job_id"] if current else "", error=(record.get("error") or "") if current else "")


def _board_entry(ans, record, decision, signature):
    c = cell(record, decision, ans, signature)
    return {**ans, **{k: c[k] for k in
            ("score", "state", "flags", "review", "confirmed", "run_id", "batch_id", "job_id")},
            "changed": bool(c["previous"]), "decision_id": (decision or {}).get("id", "")}


def updated_entry(db, a, sid, qid):
    """Return the authoritative formal board row in the same transaction as an edit."""
    v = store.version(db, a)
    q = store.question(v, qid)
    ans = unpack(one(db, "SELECT id,sheet_id,qid,status,revision,issues FROM pg_answers"
                     " WHERE sheet_id=? AND qid=? ORDER BY revision DESC LIMIT 1", sid, qid), "issues")
    jobs, decisions = _latest(db, a, "formal", sid=sid, qid=qid)
    sig = grading.signature(q, v["policy"], a["models"])
    return _board_entry(ans, jobs.get((sid, qid)), decisions.get((sid, qid)), sig)


def board(db, a, mode="formal", bid=""):
    if mode not in ("trial", "formal"):
        raise ValueError("Invalid review mode.")
    v = store.version(db, a)
    sheets = active_sheets(db, a["id"])
    answers = heads(db, a["id"])
    jobs, decisions = _latest(db, a, mode, bid=bid)
    sig = {q["id"]: grading.signature(q, v["policy"], a["models"]) for q in v["questions"]}
    for s in sheets:
        sid = s["id"]
        s["unassigned"] = int((answers.get((sid, "")) or {}).get("status") == "review")
        s["answers"] = {}
        s["pages"] = []
        for q in v["questions"]:
            key = (sid, q["id"])
            ans = answers.get(key)
            if ans:
                s["answers"][q["id"]] = _board_entry(ans, jobs.get(key), decisions.get(key), sig[q["id"]])
    by_id = {s["id"]:s for s in sheets}
    for r in db.execute("SELECT p.sheet_id,p.position,p.page,p.rotation,p.layout FROM pg_pages p"
                        " JOIN pg_sheets s ON s.id=p.sheet_id WHERE s.aid=? AND s.active=1 ORDER BY p.position",
                        (a["id"],)):
        row = unpack(r, "layout")
        row["issues"] = (row.pop("layout") or {}).get("issues", [])
        by_id[row["sheet_id"]]["pages"].append(row)
    return sheets


def _table_strip(db, v, s, q):
    """Link the current readings to a single row of the same physical copy."""
    table = q.get("tf_cell")
    if not table:
        return None
    position = table["page"]
    items = sorted((item for item in v["questions"] if item.get("tf_cell", {}).get("page") == position),
                   key=lambda item: item["tf_cell"]["column"])
    page = one(db, "SELECT page,rotation FROM pg_pages WHERE sheet_id=? AND position=?", s["id"], position)
    if not page:
        return None
    cells = []
    for item in items:
        current = store.answer(db, s["id"], item["id"])
        if not current or len(current["segments"]) != 1:
            return None
        seg = current["segments"][0]
        box = seg["box"]
        if (seg["page"] != page["page"] or seg["rotation"] != page["rotation"]
                or seg["generation"] != s["generation"] or seg["file_id"] != s["file_id"]):
            return None
        if cells:
            prev = cells[-1]["box"]
            if box[0] <= prev[0] or box[2] <= prev[2] or box[1] >= prev[3] or box[3] <= prev[1]:
                return None  # A manually linked, displaced region is not a row.
        cells.append(dict(qid=item["id"], revision=current["id"], box=box,
                          text=seg["text"] if seg["text"] in ("T", "F") else "?"))
    return dict(page=page["page"], cells=cells)


def details(db, a, sid, qid, mode, bid=""):
    if mode not in ("trial", "formal"):
        raise ValueError("Invalid grading mode.")
    s = store.sheet(db, a["id"], sid)
    v = store.version(db, a)
    ans = store.answer(db, sid, qid)
    if not ans:
        raise Missing()
    if not qid:
        return dict(answer=ans, unassigned=True)
    q = store.question(v, qid)
    jobs, decisions = _latest(db, a, mode, bid=bid, sid=sid, qid=qid)
    key = (sid,qid)
    sig = grading.signature(q, v["policy"], a["models"])
    c = cell(jobs.get(key), decisions.get(key), ans, sig)
    history = {
        "answers": [unpack(r, "segments", "issues") for r in db.execute(
            "SELECT * FROM pg_answers WHERE sheet_id=? AND qid=? ORDER BY revision DESC", key)],
        "runs": [unpack(r, "result") for r in db.execute(
            "SELECT * FROM pg_runs WHERE sheet_id=? AND qid=? ORDER BY created DESC", key)],
        "decisions": [unpack(r, "items") for r in db.execute(
            "SELECT * FROM pg_decisions WHERE sheet_id=? AND qid=? ORDER BY created DESC", key)]}
    extra_views = {}
    other = (c["result"] or {}).get("independent")
    if other:
        extra_views["independent"] = grading.answer_view(ans, {"standard":other})
    if (c["decision"] or {}).get("choice") == "manual":
        maximum = {i["id"]: i["points"] for i in q["criteria"]}
        manual = [dict(i, status="correct" if i["score"] == maximum.get(i["id"]) else "partial")
                  for i in c["decision"]["items"]]
        extra_views["manual"] = grading.answer_view(ans, {"standard":{"items":manual}})
    return dict(answer=ans, cell=c, view=grading.answer_view(ans, c["result"]), views=extra_views, history=history,
                table=_table_strip(db, v, s, q),
                template=[unpack(r, "box") for r in db.execute("SELECT * FROM pg_templates WHERE aid=? AND qid=?",
                                                               (a["id"], qid))])


def decide(db, a, data, *, bulk=False):
    v = store.version(db, a)
    mode = data.get("mode", "formal")
    if mode not in ("trial", "formal") or not v["confirmed"]:
        raise ValueError("Confirm the current rubric before reviewing.")
    sid, qid = data.get("sheet_id"), data.get("qid")
    s = store.sheet(db, a["id"], sid)
    loose = store.answer(db, sid, "")
    if not s["confirmed"] or (loose and loose["status"] == "review"):
        raise ValueError("Confirm the student and assign all loose handwriting first.")
    q = store.question(v, qid)
    ans = store.answer(db, sid, qid)
    jobs, decisions = _latest(db, a, mode, sid=sid, qid=qid)
    key = (sid, qid)
    prior = decisions.get(key)
    c = cell(jobs.get(key), prior, ans, grading.signature(q, v["policy"], a["models"]))
    if (data.get("answer_id") != ans["id"] or data.get("run_id") != c["run_id"]
            or data.get("decision_id", "") != (prior or {}).get("id", "")
            or data.get("batch_id") != c["batch_id"]):
        raise Stale("Answer, batch or teacher decision changed. Reload before confirming.")
    if c["blocked"] or ans["status"] == "review":
        raise ValueError("A required task or recognition check is outstanding.")
    choice = data.get("choice")
    reason = policy.string(data.get("reason", ""), 3000)
    result = c["result"] or {}
    if bulk and (choice != "standard" or c["review"] or prior or c["score"] != q["points"]
                 or c["flags"] or ans["status"] != "ready"):
        raise ValueError("Only unconfirmed, issue-free full marks can be bulk confirmed.")
    if choice in ("standard", "independent"):
        selected = result.get(choice)
        if not selected or selected.get("score") is None or selected["problems"]:
            raise ValueError("Invalid suggestion. Review the evidence and enter a manual decision.")
        if "recognition" in c["flags"]:
            raise ValueError("Correct or confirm the transcription and regrade before accepting this suggestion.")
        if (c["review"] or (prior and prior["choice"] == "manual")) and not data.get("reviewed"):
            raise ValueError("Inspect the flagged evidence and confirm your decision.")
        items = selected["items"]
        score = selected["score"]
    elif choice == "manual":
        if not reason:
            raise ValueError("Explain the manual adjustment.")
        raw = data.get("items")
        if not isinstance(raw, list) or len(raw) != len(q["criteria"]):
            raise ValueError("Enter one score per criterion.")
        items = []
        for entry, criterion in zip(raw, q["criteria"]):
            if not isinstance(entry, dict) or entry.get("id") != criterion["id"]:
                raise ValueError("Criterion mismatch.")
            value = policy.points(entry.get("score"), zero=True, maximum=criterion["points"])
            source = entry.get("source") or ans["segments"][0]["source"]
            seg = next((s for s in ans["segments"] if s["source"] == source), None)
            quote = policy.string(entry.get("quote", ""), 5000)
            if not seg or (quote and quote not in seg["text"]):
                raise ValueError("Select an actual answer region and quote.")
            items.append(dict(id=criterion["id"], score=value, source=source, quote=quote,
                              reason=policy.string(entry.get("reason", ""), 1800) or reason,
                              reference=criterion["reference"]))
        score = round(sum(i["score"] for i in items), 4)
    else:
        raise ValueError("Choose one recommendation or enter a manual mark.")
    if ans["status"] == "blank" and score:
        raise ValueError("Edit the transcription before giving credit for a blank.")
    if prior and prior["choice"] == "manual" and choice != "manual" and not reason:
        raise ValueError("Explain why the previous manual decision should change.")
    did = uid("pd")
    db.execute("INSERT INTO pg_decisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (did, a["id"], sid, qid, a["version"], ans["id"], c["signature"], c["run_id"], mode,
                choice, score, dump(items), reason, a["owner"], now()))
    if mode == "formal":
        store.touch(db, a["id"])
    return {"decision_id": did, "score": score}


def report(db, a, bid):
    b = batch(db, a, bid)
    v = store.version(db, a, b["version"])
    recs, _ = _latest(db, a, b["mode"], bid=bid)
    qs = {q["id"]:q for q in v["questions"]}
    by_sheet, by_question, by_criterion = defaultdict(list), defaultdict(list), defaultdict(list)
    deductions, issues = Counter(), Counter()
    details, totals, arithmetic = [], {}, []
    for (sid, qid), r in recs.items():
        result = r["result"] or {}
        standard = result.get("standard") or {}
        score = standard.get("score")
        by_sheet[sid].append(score)
        if score is not None:
            by_question[qid].append(score)
            lost = 0
            for c, it in zip(qs[qid]["criteria"], standard["items"]):
                by_criterion[qid, c["id"]].append(it["score"])
                if it["score"] < c["points"]:
                    deductions[it["reason"]] += 1
                    if it["error"] == "arithmetic":
                        lost += c["points"] - it["score"]
            arithmetic.append(lost)
        issues.update(result.get("flags", []))
        if not r["job_id"] and not r["run_id"]:
            issues["recognition"] += 1
        details.append(dict(sheet_id=sid, qid=qid, score=score, run_id=r["run_id"], answer_id=r["answer_id"],
                            reasons=[i["reason"] for i in standard.get("items", []) if i["status"] != "correct"]))
    for sid, marks in by_sheet.items():
        if len(marks) == len(qs) and None not in marks:
            totals[sid] = round(sum(marks), 4)
    adj = one(db, "SELECT COUNT(*) FROM pg_decisions d JOIN pg_batch_items i ON i.sheet_id=d.sheet_id"
              " AND d.qid=i.qid AND d.run_id=i.run_id AND d.answer_id=i.answer_id"
              " WHERE i.batch_id=? AND d.choice='manual' AND d.mode=?", bid, b["mode"])[0]
    avg = lambda seq: round(statistics.mean(seq), 4) if seq else None
    bands = [0] * 5
    for n in totals.values():
        bands[min(4, int(5*n/a["total"]))] += 1
    return dict(batch=b, version=v["version"], copies=len(by_sheet), complete=len(totals), mean=avg(totals.values()),
                questions={k:avg(x) for k,x in by_question.items()},
                criteria=[dict(qid=k[0], id=k[1], mean=avg(x), count=len(x)) for k,x in by_criterion.items()],
                deductions=deductions.most_common(10), flags=issues, adjustments=adj, bands=bands, totals=totals,
                arithmetic_loss=avg(arithmetic), details=details)
