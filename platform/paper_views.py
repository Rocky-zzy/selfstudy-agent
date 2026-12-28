"""Authenticated teacher workspace. The student projection is registered outside this blueprint."""
from __future__ import annotations

from collections import Counter
from datetime import date
import io
import json

from flask import Blueprint, Response, abort, jsonify, render_template, request, send_file, session
from werkzeug.exceptions import RequestEntityTooLarge

import course_store
import paper_batches as batches
import paper_export
import paper_grading
import paper_import
import paper_models
import paper_policy as policy
import paper_queue as queue
import paper_recognition as scan
import paper_results as results
import paper_store as store
from paper_store import Missing, Stale, connection, dump, now, one, rows, uid, unpack
from web_runtime import app

bp = Blueprint("paper", __name__)
UI = "/teacher/paper-grading/"
API = "/api/teacher/paper-grading"


@bp.before_request
def _teacher():
    if session.get("role") != "teacher" or not session.get("teacher_id"):
        abort(404)
    if request.method == "POST":
        if not request.is_json and request.headers.get("X-Paper-Request") != "1":
            abort(415)
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            abort(403)
        size = scan.pdf.MAX_PDF_BYTES + 1024**2 if request.endpoint == "paper.upload" else 26 * 1024**2
        if (request.content_length or 0) > size:
            raise RequestEntityTooLarge()
        if hasattr(type(request._get_current_object()).max_content_length, "fset") and type(request._get_current_object()).max_content_length.fset:
            request.max_content_length = size


@bp.errorhandler(RequestEntityTooLarge)
def _too_large(_):
    return jsonify(error="The uploaded document exceeds the size limit."), 413


@bp.errorhandler(Missing)
def _missing(_):
    return jsonify(error="Not found."), 404


@bp.errorhandler(Stale)
def _conflict(exc):
    return jsonify(error=str(exc)), 409


@bp.errorhandler(ValueError)
def _bad_request(exc):
    return jsonify(error=str(exc)[:400]), 400


def _body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValueError("Use a JSON object.")
    return body


def _owned(db, aid):
    return store.assessment(db, aid, session["teacher_id"])


def _archive_list(db, aid):
    return rows(db, "SELECT id,version,epoch,created FROM pg_archives WHERE aid=? ORDER BY epoch DESC", aid)


def _summary(db, a):
    aid = a["id"]
    v = store.version(db, a)
    current = batches.board(db, a)
    count = one(db, "SELECT COUNT(*) FROM pg_roster WHERE aid=? AND absent=0", aid)[0]
    progress = queue.progress(db, aid)
    last = one(db, "SELECT mode FROM pg_batches WHERE aid=? ORDER BY created DESC LIMIT 1", aid)
    recognized = sum(bool(s["answers"]) and not s["unassigned"] and
                     all(r["status"] != "review" for r in s["answers"].values()) for s in current)
    def graded(sheets):
        return sum(bool(s["answers"]) and all(r["state"] == "done" for r in s["answers"].values()) for s in sheets)
    n = graded(current)
    identity_due = any(not s["confirmed"] for s in current)
    reading_due = any(s["unassigned"] or any(r["status"] == "review" for r in s["answers"].values())
                      for s in current)
    review = sum(not s["confirmed"] or s["unassigned"] or any(
        (r["review"] and r["state"] != "ungraded") or r["status"] == "review" for r in s["answers"].values())
                 for s in current)
    archived = _archive_list(db, aid)
    if a["paused"]:
        status = "paused"
    elif progress["failures"]:
        status = "failed"
    elif progress["active"]:
        status = "processing"
    elif archived and archived[0]["epoch"] == a["epoch"]:
        status = "final"
    elif not v["confirmed"]:
        status = "draft"
    elif last and last[0] == "trial" and not n:
        status = "trial"
        n = graded(batches.board(db, a, "trial"))
    elif current:
        status = "review"
    else:
        status = "ready"
    if status in ("paused", "failed", "processing"):
        step = "tasks"
    elif status == "final":
        step = "results"
    elif status == "draft":
        step = "questions"
    elif not current or identity_due:
        step = "identity" if current else "scans"
    elif reading_due:
        step = "transcription"
    elif status == "trial" or n < len(current):
        step = "trial"
    elif review:
        step = "review"
    elif any(not item["confirmed"] for s in current for item in s["answers"].values()):
        step = "confirm"
    else:
        step = "results"
    return dict(a, count=count, recognized=recognized, graded=n, review=review, status=status,
                step=step, failed=len(progress["failures"]))


@bp.get(UI)
def index():
    with connection() as db:
        ids = rows(db, "SELECT id FROM pg_assessments WHERE owner=? ORDER BY updated DESC", session["teacher_id"])
        items = [_summary(db, _owned(db, r["id"])) for r in ids]
    items.sort(key=lambda r:(r["status"] == "final", not (r["review"] or r["failed"])))
    return render_template("paper_index.html", items=items, classes=course_store.classes(), today=date.today().isoformat())


@bp.get(UI + "usage/")
def usage():
    """Aggregate recorded calls by assessment date, not the current version of a grade."""
    with connection() as db:
        ledger = rows(db, """
            SELECT a.id, a.title, a.day, c.role, c.model,
                   COUNT(*) AS calls, SUM(c.input) AS input, SUM(c.output) AS output,
                   SUM(MAX(0, MIN(c.cached, c.input))) AS cached,
                   SUM(c.status='failed') AS failed, SUM(c.input+c.output=0) AS unknown
              FROM pg_assessments a JOIN pg_calls c ON c.aid=a.id
             WHERE a.owner=?
             GROUP BY a.id, c.role, c.model
             ORDER BY a.day DESC, a.title, a.id, c.role, c.model
        """, session["teacher_id"])
    return render_template("paper_usage.html", ledger=ledger)


@bp.get(UI + "<aid>")
def workspace(aid):
    with connection() as db:
        a = _owned(db, aid)
    return render_template("paper_workspace.html", assessment=a, max_scan_bytes=scan.pdf.MAX_PDF_BYTES,
                           max_scan_pages=scan.pdf.MAX_PDF_PAGES)


@bp.post(API)
def create():
    return jsonify(id=store.create(session["teacher_id"], _body()))


@bp.get(API + "/<aid>")
def state(aid):
    mode = request.args.get("mode", "formal")
    bid = request.args.get("batch", "")
    with connection() as db:
        db.execute("BEGIN")
        a = _owned(db, aid)
        if bid and batches.batch(db, a, bid)["mode"] != mode:
            raise ValueError("Batch mode mismatch.")
        versions = [unpack(r, "policy","questions","impact","warnings") for r in db.execute(
            "SELECT * FROM pg_versions WHERE aid=? ORDER BY version DESC", (aid,))]
        files = rows(db, "SELECT f.id,f.pages,f.bytes,f.expected,f.state,f.generation,f.created,"
                     "(SELECT COUNT(*) FROM pg_pages WHERE file_id=f.id AND layout IS NOT NULL) AS completed"
                     " FROM pg_files f WHERE f.aid=? ORDER BY f.created", aid)
        history = rows(db, "SELECT b.id,b.version,b.mode,b.created,COUNT(DISTINCT i.sheet_id) AS count,"
                       " COUNT(*) AS size,SUM(i.run_id<>'') AS done FROM pg_batches b JOIN pg_batch_items i"
                       " ON i.batch_id=b.id WHERE aid=? GROUP BY b.id ORDER BY b.created DESC", aid)
        extras = rows(db, "SELECT id,kind,state,created,json_extract(payload,'$.question.id') AS qid,"
                      " json_extract(payload,'$.version') AS version FROM pg_jobs WHERE aid=?"
                      " AND kind IN ('suggest','material','supplement','crop') ORDER BY created DESC LIMIT 50", aid)
        return jsonify(a=a, v=store.version(db, a), versions=versions, files=files,
                       batches=history, sheets=batches.board(db, a, mode, bid),
                       roster=rows(db, "SELECT * FROM pg_roster WHERE aid=? ORDER BY class_code,number", aid),
                       archives=_archive_list(db, aid), publication=results.publication(db, a),
                       progress=queue.progress(db, aid), extras=extras, defaults=policy.DEFAULT, options=policy.OPTIONS,
                       provider=paper_models.current_models()["provider"],
                       model_configured=paper_models.model_configured())


@bp.get(API + "/<aid>/progress")
def progress(aid):
    with connection() as db:
        a = _owned(db, aid)
        return jsonify(**queue.progress(db, aid), paused=a["paused"], epoch=a["epoch"], version=a["version"])


@bp.get(API + "/<aid>/jobs/<jid>")
def job(aid, jid):
    with connection() as db:
        _owned(db, aid)
        return jsonify(unpack(one(db, "SELECT id,state,kind,error,result,attempts FROM pg_jobs"
                                   " WHERE aid=? AND id=?", aid, jid), "result"))


@bp.get(API + "/<aid>/answer/<sid>")
def answer(aid, sid):
    with connection() as db:
        db.execute("BEGIN")
        a = _owned(db, aid)
        # A teacher moving between copies normally only needs this answer.
        # Reload the board when another session has changed the exam.
        if request.args.get("epoch") not in (None, str(a["epoch"])):
            return jsonify(refresh=True)
        return jsonify(batches.details(db,a,sid,request.args.get("qid",""),request.args.get("mode","formal"),
                                        request.args.get("batch","")))


@bp.get(API + "/<aid>/history/<run_id>")
def history(aid, run_id):
    with connection() as db:
        a = _owned(db, aid)
        run = unpack(one(db, "SELECT * FROM pg_runs WHERE id=? AND aid=?", run_id, aid), "result")
        v = store.version(db, a, run["version"])
        ans = store.answer(db, run["sheet_id"], run["qid"], run["answer_id"])
        s = store.sheet(db, aid, run["sheet_id"], active=False)
        return jsonify(run=run, answer=ans, question=store.question(v,run["qid"]), policy=v["policy"],
                       linked=bool(s["active"]), view=paper_grading.answer_view(ans, run["result"]))


@bp.get(API + "/<aid>/report/<bid>")
def report(aid, bid):
    with connection() as db:
        return jsonify(batches.report(db, _owned(db, aid), bid))


@bp.get(API + "/<aid>/results")
def preview(aid):
    with connection() as db:
        db.execute("BEGIN")
        a = _owned(db, aid)
        if request.args.get("archive"):
            return jsonify(results.archive(db, a, request.args["archive"])["snapshot"])
        data = results.preview(db,a)
        data["release_changes"] = results.release_changes(db, a, data["rows"])
        return jsonify(data)


@bp.get(API + "/<aid>/export/<fmt>")
def export(aid, fmt):
    types = {"csv":"text/csv", "xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
             "zip":"application/zip"}
    if fmt not in types:
        abort(404)
    with connection() as db:
        a = _owned(db,aid)
        ar = results.archive(db,a,request.args.get("archive",""))
        number = one(db, "SELECT COUNT(*) FROM pg_archives WHERE aid=? AND epoch<=?", aid, ar["epoch"])[0]
    data = paper_export.export_results(ar["snapshot"],fmt)
    return send_file(io.BytesIO(data), mimetype=types[fmt], as_attachment=True,
                     download_name=f"{a['day']}-{aid}-a{number}-v{ar['version']}.{fmt}", conditional=False, etag=False)


@bp.get(API + "/<aid>/sources")
def sources(aid):
    with connection() as db:
        _owned(db, aid)
    return jsonify(paper_import.source_choices())


@bp.post(API + "/<aid>/material")
def material(aid):
    with connection() as db:
        a = _owned(db, aid)
    if request.is_json:
        data = _body()
        if data.get("paper_id") or data.get("question_ids"):
            if (not isinstance(data.get("paper_id",""), str) or
                not isinstance(data.get("question_ids",[]),list)):
                raise ValueError("Select a source.")
            qs = paper_import.from_bank(paper_id=data.get("paper_id",""), question_ids=data.get("question_ids"))
            return jsonify(questions=qs, warnings=[], source_quiz=data.get("paper_id",""))
        materials = []
    else:
        data = request.form.to_dict()
        materials = []
        for name in ("questions", "answers"):
            file = request.files.get(name)
            if not file or not file.filename:
                continue
            file_bytes = file.read(12*1024**2+1)
            try:
                contents = paper_import.extract_material(file.filename, file_bytes)
                if (data.get("ai") == "1" and file.filename.lower().endswith(".pdf")
                        and paper_import.material_warnings(contents)):
                    raise paper_import.MaterialNeedsRecognition("PDF glyphs require image recognition.")
            except paper_import.MaterialNeedsRecognition:
                if data.get("ai") != "1":
                    raise ValueError("No text layer. Select AI import to read the document images.") from None
                file.stream.seek(0)
                digest, info = scan.store_file(file.stream)
                materials.append(dict(role=name, digest=digest, pages=info["pages"]))
            else:
                data[name] = "\n".join(filter(None, (data.get(name,""), contents)))
    q = policy.string(data.get("questions",""), 160000)
    refs = policy.string(data.get("answers",""), 160000)
    if data.get("ai") in (True, "1"):
        if not (q or refs or materials):
            raise ValueError("Choose or paste material first.")
        if sum(m["pages"] for m in materials) > paper_import.MAX_TRANSCRIPTION_PAGES:
            raise ValueError("Import up to 32 scanned pages at a time.")
        if len(q) + len(refs) > 145_000:
            raise ValueError("Split long materials before AI import.")
        payload = dict(questions=q, answers=refs, total=a["total"], materials=materials, version=a["version"])
        with connection(True) as db:
            store.require_current(_owned(db,aid),payload)
            return jsonify(job_id=queue.enqueue(db,a,"material",payload))
    result = paper_import.parse_material(q,refs,a["total"])
    result["warnings"] = paper_import.material_warnings(q+"\n"+refs) + result["warnings"]
    return jsonify(result)


@bp.post(API + "/<aid>/scans")
def upload(aid):
    with connection() as db:
        a = _owned(db, aid)
        if not store.version(db,a)["questions"]:
            raise ValueError("Save questions before scanning.")
    file = request.files.get("file")
    if not file:
        raise ValueError("Choose the class PDF.")
    expected = request.form.get("expected",0,type=int)
    if expected is None or not 0 <= expected <= scan.pdf.MAX_PDF_PAGES:
        raise ValueError("Invalid page count.")
    digest, info = scan.store_file(file.stream)
    with connection(True) as db:
        a = _owned(db, aid)
        store.require_current(a, dict(version=request.form.get("version",type=int)))
        return jsonify(scan.attach(db,a,digest,info,expected,queue.enqueue,
                                   request.form.get("manual")=="1",request.form.get("pilot")=="1"))


@bp.get(API + "/<aid>/files/<fid>/<int:page>")
def page_image(aid, fid, page):
    with connection() as db:
        _owned(db,aid)
        f = scan.file_row(db,aid,fid)
        p = unpack(one(db,"SELECT * FROM pg_pages WHERE file_id=? AND page=?",fid,page))
        box = None
        if request.args.get("source"):
            s = store.sheet(db, aid, request.args.get("sheet", ""))
            if s["id"] != p["sheet_id"]:
                raise Missing()
            ans = store.answer(db,s["id"],request.args.get("qid",""),request.args.get("revision",""))
            seg = next((r for r in (ans or {}).get("segments",[]) if r["source"] == request.args["source"]), None)
            if not seg or seg["page"] != page or seg["generation"] != s["generation"] or seg["rotation"] != p["rotation"]:
                raise Missing()
            l,t,r,b = seg["box"]
            box = [max(0,l-.06),max(0,t-.08),min(1,r+.06),min(1,b+.08)]
        elif "preview" in request.args:
            # A teacher may position a new region before it has a persisted source ID.
            s = store.sheet(db,aid,request.args.get("sheet",""))
            if s["id"] != p["sheet_id"] or s["file_id"] != fid:
                raise Missing()
            coords = request.args["preview"]
            if len(coords) > 120:
                raise ValueError("Invalid preview coordinates.")
            box = scan.pdf.validate_box([float(v) for v in coords.split(",")])
    raw = scan.pdf.render_page(scan.path_for(f["digest"]),page,rotation=p["rotation"],box=box,
                               max_side=1600 if box else 2260)
    return Response(raw, mimetype="image/jpeg", headers={"Cache-Control":"private, no-store",
                    "Cross-Origin-Resource-Policy":"same-origin","X-Content-Type-Options":"nosniff"})


def _recalculate(db, a, s, qid):
    # Never start a full batch because a teacher corrected a single answer.
    if not store.version(db,a)["confirmed"]:
        return {}
    last = rows(db, "SELECT DISTINCT b.mode FROM pg_batch_items i JOIN pg_batches b ON i.batch_id=b.id"
                " WHERE i.sheet_id=? AND i.qid=?", s["id"], qid)
    return {r["mode"]:batches.start(db, a, {"mode":r["mode"],"single":True,"confirmed":True,
             "sheet_ids":[s["id"]],"qid":qid},queue.enqueue) for r in last}


def _assign_loose(db,a,s,data):
    unassigned = store.answer(db,s["id"],"")
    if not unassigned or data.get("answer_id") != unassigned["id"]:
        raise Stale("Loose regions changed.")
    loose = unassigned["segments"]
    segment = next((x for x in loose if x["source"] == data.get("source")),None)
    if not segment:
        raise Missing()
    qid = data.get("qid")
    if qid:
        store.question(store.version(db,a),qid)
        target = store.answer(db,s["id"],qid)
        combined = target["segments"] + [dict(segment, qid=qid)]
        store.add_answer(db,s["id"],qid,combined,"review",["relinked_region"],a["owner"])
    else:
        reason = policy.string(data.get("reason"),1000,True)
        store.log(db, a["id"], a["owner"], "non_answer", {"source":segment["source"],"reason":reason})
    remaining = [x for x in loose if x["source"] != segment["source"]]
    store.add_answer(db,s["id"],"",remaining,"review" if remaining else "resolved",[],a["owner"])
    store.touch(db,a["id"])
    return {"remaining":len(remaining)}


def _action(db, a, action, data):
    aid = a["id"]
    if action == "pause":
        db.execute("UPDATE pg_assessments SET paused=? WHERE id=?", (int(data.get("paused") is True),aid))
        return {}
    if action == "retry":
        queue.retry(db,a,data.get("job_id"))
        return {}
    store.require_current(a,data)
    if action == "continue_scan":
        return scan.continue_scan(db,a,data,queue.enqueue)
    if action == "manual_pages":
        return scan.keep_failed_pages(db,a,data)
    if action == "version":
        saved = store.save_version(db,a,data)
        if saved["saved"] and data.get("source_quiz"):
            if not one(db,"SELECT 1 FROM course_quizzes WHERE id=?",data["source_quiz"]):
                raise Missing()
            db.execute("UPDATE pg_assessments SET source_quiz=? WHERE id=?", (data["source_quiz"],aid))
        return saved
    if action == "models":
        if not isinstance(data.get("models"),dict):
            raise ValueError("Missing model configuration.")
        new = paper_models.current_models(data["models"])
        if data.get("provider") != new["provider"]:
            raise Stale("The configured provider changed. Check AI settings.")
        if one(db, "SELECT 1 FROM pg_jobs WHERE aid=? AND state IN ('pending','running')", aid):
            raise ValueError("Wait until outstanding tasks finish before changing models.")
        if a["models"] != new:
            db.execute("UPDATE pg_assessments SET models=? WHERE id=?", (dump(new),aid))
            store.touch(db,aid)
        return {"models":new}
    if action == "suggest":
        q = policy.questions([data.get("question")],a["total"])[0]
        if not q["prompt"] or not q["reference"] or not q["points"]:
            raise ValueError("Fill in the question, reference and points first.")
        return {"job_id":queue.enqueue(db,a,"suggest",dict(question=q,version=a["version"]))}
    if action in ("identity","unmatch","edit","assign","crop","supplement"):
        s = store.sheet(db,aid,data.get("sheet_id"))
        if action == "unmatch":
            return scan.unmatch(db,a,s,data)
        if action == "identity":
            scan.confirm_identity(db,a,s,data)
            if data.get("with_identity") is True and data.get("epoch") == a["epoch"]:
                identity = one(db, "SELECT id,student_id,confirmed FROM pg_sheets WHERE id=? AND aid=?", s["id"], aid)
                return {"identity": dict(identity), "epoch": one(db, "SELECT epoch FROM pg_assessments WHERE id=?", aid)[0]}
            return {}
        if action == "assign":
            return _assign_loose(db,a,s,data)
        if action == "edit":
            rid = scan.revise(db,a,s,data)
            if rid == data["answer_id"]:
                return {"answer_id":rid, "unchanged":True, "recalculated":{}}
            recalc = _recalculate(db,a,s,data["qid"]) if data.get("status") in ("ready","blank") else {}
            return {"answer_id":rid, "recalculated":recalc}
        q = store.question(store.version(db,a),data.get("qid"))
        ans = store.answer(db,s["id"],q["id"])
        if not ans or ans["id"] != data.get("answer_id"):
            raise Stale("The transcription changed.")
        if action == "crop":
            source = one(db,"SELECT position,layout FROM pg_pages WHERE sheet_id=? AND page=?",s["id"],data.get("page"))
            if not source:
                raise Missing()
            if q.get("tf_cell") or scan.local_page(source, store.version(db,a)["questions"]):
                raise ValueError("A local T/F table cannot be sent for a remote reread.")
            payload = dict(sheet_id=s["id"],qid=q["id"],answer_id=ans["id"],page=data["page"],
                           box=scan.pdf.validate_box(data.get("box")),version=a["version"])
            return {"job_id":queue.enqueue(db,a,"crop",payload)}
        run = unpack(one(db,"SELECT result FROM pg_runs WHERE aid=? AND answer_id=? AND id=?",
                         aid,ans["id"],data.get("run_id")), "result")
        verification = run["result"].get("verification")
        if not verification:
            raise ValueError("Run independent verification first.")
        return {"job_id":queue.enqueue(db,a,"supplement",dict(question=q,version=a["version"],
                segments=[{"text":s["text"]} for s in ans["segments"]],verification=verification))}
    if action == "regroup":
        if scan.file_row(db,aid,data.get("file_id"))["state"] != "ready":
            raise Stale("Finish scanning or switch failed pages to manual review first.")
        scan.regroup(db,a,data.get("file_id"),data.get("groups"),data.get("generation"))
        return {}
    if action == "batch":
        return batches.start(db,a,data,queue.enqueue)
    if action == "decide":
        return batches.decide(db,a,data)
    if action == "bulk":
        inputs = data.get("answers")
        if not isinstance(inputs,list) or not 1 <= len(inputs) <= 2500:
            raise ValueError("Choose eligible answers.")
        for item in inputs:
            if not isinstance(item, dict):
                raise ValueError("Check selected answers.")
            batches.decide(db,a,item,bulk=True)
        return {"count":len(inputs)}
    if action == "attendance":
        results.absences(db,a,data)
        return {}
    if action == "finalize":
        return results.finalize(db,a,data)
    if action in ("publish","withdraw"):
        return results.release(db,a,data,action=="publish")
    raise Missing()


@bp.post(API + "/<aid>/actions/<action>")
def action(aid, action):
    data = _body()
    with connection(True) as db:
        a = _owned(db, aid)
        result = _action(db, a, action, data)
        # A change elsewhere, a different batch or a new job needs a fresh class snapshot.
        if (action in ("decide", "edit") and data.get("with_entry") is True
                and data.get("mode", "formal") == "formal" and data.get("epoch") == a["epoch"]
                and not result.get("recalculated")):
            result["entry"] = batches.updated_entry(db, a, data["sheet_id"], data["qid"])
            result["epoch"] = one(db, "SELECT epoch FROM pg_assessments WHERE id=?", aid)[0]
        return jsonify(result)


@app.get("/api/student/paper-totals")
def student_paper_totals():
    if session.get("role") != "student" or not session.get("student_id"):
        abort(403)
    return jsonify(totals=store.published(session["student_id"]))
