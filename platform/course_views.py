"""Teacher pages for grade records and printable Follow-up quizzes."""
import csv
import io
import re
import uuid
from collections import Counter
from datetime import date

import course_grades as grades
import course_pdf
import course_store as course
import i18n
import learning
import library_review
import library_store as library
import md
import store
from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

bp = Blueprint("course", __name__, url_prefix="/teacher")


@bp.before_request
def teacher_only():
    if session.get("role") != "teacher":
        abort(404)


def _filters():
    class_code = request.args.get("class", "")
    if class_code and class_code not in course.classes():
        abort(404)
    return class_code, request.args.get("assessment", "")


@bp.get("/scores")
def overview():
    class_code, assessment_id = _filters()
    data = grades.records(class_code, assessment_id, paper_owner=session["teacher_id"])
    if assessment_id and not data["assessments"]:
        abort(404)
    lookup = {(r["student_id"], r["assessment_id"]): r for r in data["totals"]}
    returns = (r for r in data["review_rows"] if (not class_code or r["class_code"] == class_code)
               and (not assessment_id or r["assignment_id"] == assessment_id))
    return render_template("course_scores.html", data=data, classes=course.classes(), class_code=class_code,
                           assessment_id=assessment_id, lookup=lookup, reviews=list(returns), status=grades.STATUS,
                           kinds=grades.ASSESSMENT_KINDS)


@bp.get("/scores/evidence")
def evidence():
    class_code, assessment_id = _filters()
    sid = request.args.get("student", "")
    data = grades.records(class_code, assessment_id, student_id=sid, with_evidence=True)
    if (sid and not data["students"]) or (assessment_id and not data["assessments"]):
        abort(404)
    by_topic = request.args.get("by") == "topic"
    report = learning.teacher_report(data, i18n.language() == "en", by_topic)
    # A matrix cell can represent multiple criteria. Show exactly those, even without JavaScript.
    key, column = request.args.get("row", ""), request.args.get("column", "")
    cases = [g for g in report["groups"] if (not key or g["key"] == key)
             and (not column or g["assessment"] == column)]
    focus = request.args.get("focus", "")
    # A selected cell stays in context after a teacher edits a verdict.
    selected = next((g for g in cases if g["ref"] == focus), None)
    if key or column or selected:
        report["lead"] = selected if selected else next((g for g in cases if g["gaps"]), None)
    opened = focus or (cases[0]["ref"] if key and cases else "")
    return render_template("course_evidence.html", report=report, data=data, classes=course.classes(),
                           class_code=class_code, assessment_id=assessment_id, focus=focus,
                           by_topic=by_topic, cases=cases, opened=opened, row_key=key, column=column,
                           person=data["students"][0] if sid else None)


@bp.get("/scores/student/<student_id>")
def student(student_id):
    class_code, _ = _filters()
    data = grades.records(class_code, student_id=student_id, paper_owner=session["teacher_id"])
    if not data["students"]:
        abort(404)
    totals = {r["assessment_id"]: r for r in data["totals"]}
    assessments = [a for a in data["assessments"] if a["id"] in totals]
    return render_template("course_student.html", student=data["students"][0], class_code=class_code,
                           assessments=assessments, totals=totals, details=data["details"], status=grades.STATUS,
                           kinds=grades.ASSESSMENT_KINDS)


@bp.route("/scores/assignment/<aid>/review/<sid>", methods=["GET", "POST"])
def assignment_review(aid, sid):
    assignment = store.get_assignment(aid)
    review = library_review.review_for(aid, sid)
    if not assignment or not review:
        abort(404)
    error = ""
    if request.method == "POST":
        try:
            action = request.form.get("action")
            version = request.form.get("version", "")
            if action == "retry":
                library_review.retry(aid, sid, version)
            elif action == "decide":
                library_review.decide(aid, sid, version, request.form.get("position", ""),
                                      request.form.get("score", ""), request.form.get("reason", ""),
                                      session["teacher_username"])
            else:
                abort(400)
            return redirect(url_for("course.assignment_review", aid=aid, sid=sid))
        except ValueError as exc:
            error = str(exc)
    for row in review["initial"]:
        row["solution_html"] = md.render(row.get("solution", ""), draft_prose=True)
        row["statement_html"] = md.render(row.get("statement", ""), draft_prose=True)
        if row["kind"] == "interactive":
            published = library.released(row["question_id"], aid) or {}
            row["labels"] = {item["key"]: item.get("label") for item in published.get("anchors", [])}
    return render_template("library_review.html", assignment=assignment, review=review,
                           status=grades.STATUS, error=error)


@bp.get("/scores/assessment/<assessment_id>")
def assessment(assessment_id):
    class_code, _ = _filters()
    data = grades.records(class_code, assessment_id, paper_owner=session["teacher_id"])
    if not data["assessments"]:
        abort(404)
    current = data["assessments"][0]
    raw = request.args.get("item", "")
    choice = request.args.get("band", "")
    items = data["items"][assessment_id]
    if raw and raw not in {str(it["position"]) for it in items}:
        abort(404)
    rows = [r for r in data["details"] if str(r["position"]) == raw] if raw else data["totals"]
    summary = Counter(r["status"] for r in rows)
    chart = {}
    for row in rows:
        bands = chart.setdefault(row["class_code"], [0] * 5)
        if row["rate"] is not None:
            bands[_band(row["rate"])] += 1
    if choice in ("0", "1", "2", "3", "4"):
        rows = [r for r in rows if r["rate"] is not None and _band(r["rate"]) == int(choice)]
    return render_template("course_assessment.html", current=current, rows=rows, status=grades.STATUS,
                           class_code=class_code, classes=course.classes(), items=items, selected=raw, band=choice,
                           chart=chart, summary=summary, kinds=grades.ASSESSMENT_KINDS)


def _band(rate):
    return min(4, max(0, int(rate * 5)))


@bp.get("/scores/quiz/<quiz_id>/pairs")
def pairs(quiz_id):
    class_code, _ = _filters()
    quiz = course.quiz(quiz_id)
    if not quiz:
        abort(404)
    candidates = [it for it in quiz["items"] if it["parent_question_id"] and it["assignment_id"]]
    position = request.args.get("item", type=int)
    item = next((it for it in candidates if position is None or it["position"] == position), None)
    if not item:
        abort(404)
    position = item["position"]
    data = grades.records(class_code, quiz_id)
    rows = [r for r in data["pairs"] if r["position"] == position]
    valid = [r for r in rows if r["parent_rate"] is not None and r["child_rate"] is not None]
    return render_template("course_pairs.html", quiz=quiz, item=item, candidates=candidates, rows=rows, valid=valid,
                           class_code=class_code, classes=quiz["classes"], status=grades.STATUS)


@bp.get("/scores/export/<format>")
def export(format):
    class_code, assessment_id = _filters()
    if format not in ("xlsx", "zip"):
        abort(404)
    data = grades.records(class_code, assessment_id, paper_owner=session["teacher_id"])
    if assessment_id and not data["assessments"]:
        abort(404)
    result = grades.workbook(data) if format == "xlsx" else grades.analysis_zip(data)
    return send_file(result, as_attachment=True, download_name="course_scores." + format)


def _import_text():
    upload = request.files.get("upload")
    if upload and upload.filename:
        try:
            raw = upload.stream.read(500_001)
            if len(raw) > 500_000:
                raise ValueError("文件太大")
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("请将文件另存为 UTF-8 CSV，或直接从 Excel 粘贴") from None
    return request.form.get("content", "")


@bp.route("/scores/roster", methods=["GET", "POST"])
def roster():
    code, content, error, preview = request.form.get("class", "").strip().upper(), "", "", []
    if request.method == "POST":
        try:
            content = _import_text()
            confirmed = request.form.get("action") == "save"
            preview = course.roster_import(code, content, apply=confirmed)
            if confirmed:
                return redirect(url_for("course.overview", **{"class": code}))
        except (ValueError, csv.Error) as exc:
            error = str(exc)
    return render_template("course_roster.html", class_code=code, content=content, error=error, preview=preview)


@bp.route("/scores/assignment/<aid>/scope", methods=["GET", "POST"])
def scope(aid):
    assignment = store.get_assignment(aid)
    if not assignment:
        abort(404)
    error = ""
    if request.method == "POST":
        try:
            course.set_assignment_scope(aid, request.form.getlist("classes"))
            return redirect(url_for("course.assessment", assessment_id=aid))
        except ValueError as exc:
            error = str(exc)
    return render_template("course_scope.html", assignment=assignment, classes=course.classes(),
                           selected=course.assignment_scope(aid), error=error)


@bp.route("/followups", methods=["GET", "POST"])
def bank():
    title = request.form.get("title", "").strip()
    day = request.form.get("day") or date.today().isoformat()
    class_codes = request.form.getlist("classes")
    previous = request.form.get("previous") or request.args.get("from") or ""
    key = request.form.get("key") or uuid.uuid4().hex
    if not re.fullmatch(r"[a-f0-9]{32}", key):
        abort(400)
    prev = course.quiz(previous) if previous else None
    if previous and not prev:
        abort(404)
    chosen = request.form.getlist("choices")
    sources = {fid: request.form.get("source_" + fid, "") for fid in chosen}
    error = ""
    if request.method == "POST":
        try:
            quiz_id = course.create_quiz(title, day, class_codes, [
                {"id": fid, "assignment": sources[fid]} for fid in chosen], previous, key)
            if request.accept_mimetypes.best == "application/json":
                return jsonify({"url": url_for("course.quiz_detail", quiz_id=quiz_id, download=1)})
            return redirect(url_for("course.paper", quiz_id=quiz_id))
        except (ValueError, TypeError, KeyError) as exc:
            error = str(exc)
            if request.accept_mimetypes.best == "application/json":
                return jsonify({"error": error}), 422
    elif prev:
        title, class_codes = prev["title"], prev["classes"]
        chosen = [row["id"] for row in prev["items"]]
        sources = {row["id"]: row["assignment_id"] for row in prev["items"]}
    options = []
    with course.connection() as db:
        for item in library.catalog():
            if "paper" not in item["banks"]:
                continue
            paper_item = library.paper_item(db, item["id"])
            parent_id = paper_item["parent_question_id"]
            options.append({"id": item["id"], "title": item["title"], "chapter": item["chapter"],
                            "code": item.get("code", ""), "parent_code": item.get("parent_code", ""),
                            "relation_type": item.get("relation_type", "ordinary"),
                            "label": library.TYPES[item["kind"]], "usage": item["usage"],
                            "sources": course.parent_assignments(parent_id) if parent_id else [],
                            "points": sum(float(row["points"]) for row in paper_item["rubric"]),
                            "source": sources.get(item["id"], "")})
    return render_template("course_bank.html", options=options, classes=course.classes(), quizzes=course.quizzes(),
                           title=title, day=day, previous=previous, key=key, chosen=chosen, class_codes=class_codes,
                           error=error)


@bp.get("/quizzes/<quiz_id>")
def quiz_detail(quiz_id):
    quiz = course.quiz(quiz_id)
    if not quiz:
        abort(404)
    return render_template("course_quiz.html", quiz=quiz, auto_download=request.args.get("download") == "1")


@bp.get("/quizzes/<quiz_id>/student.pdf")
def paper(quiz_id):
    quiz = course.quiz(quiz_id)
    if not quiz:
        abort(404)
    try:
        pdf = print_paper(quiz)
    except ValueError as exc:
        return render_template("course_quiz.html", quiz=quiz, error=str(exc)), 422
    except Exception:
        current_app.logger.exception("Could not render paper %s", quiz_id)
        return render_template("course_quiz.html", quiz=quiz,
                               error="PDF 暂时无法生成。试卷已保存，可以重新下载。"), 503
    return send_file(io.BytesIO(pdf), mimetype="application/pdf", as_attachment=True,
                     download_name=f"{quiz['title']}-{quiz['day']}.pdf",
                     max_age=0)


def print_paper(quiz):
    items = []
    for item in quiz["items"]:
        output = {key: item[key] for key in ("title", "position", "points")}
        output["parent_code"] = item["parent_code"] if item.get("parent_question_id") else ""
        for field in ("statement", "delivery"):
            output[field + "_html"] = re.sub(r"<a\b[^>]*>(.*?)</a>", r"\1", md.render(item[field], draft_prose=True))
        items.append(output)
    document = render_template("course_paper.html", quiz=quiz, items=items,
                               points=sum(i["points"] for i in items), origin=course_pdf.ORIGIN)
    return course_pdf.render_pdf(document)


@bp.route("/quizzes/<quiz_id>/marks/<class_code>", methods=["GET", "POST"])
def marks(quiz_id, class_code):
    quiz = course.quiz(quiz_id)
    if not quiz or class_code not in quiz["classes"]:
        abort(404)
    error, preview, content = "", [], ""
    entered = {}
    version = course.marks_version(quiz_id, class_code)
    data = grades.records(class_code, quiz_id)
    totals = {row["student_id"]: row for row in data["totals"]}
    students = list(totals.values())
    points = {(row["student_id"], row["position"]): row for row in data["details"]}
    headers = ["学号", "缺考", *(f"Q{it['position']}:{it['id']}" for it in quiz["items"])]
    if request.args.get("template") == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(headers)
        for row in students:
            sid = row["student_id"]
            writer.writerow([row["number"], "是" if row["status"] == "absent" else "",
                             *(points[sid, it["position"]]["score"] for it in quiz["items"])])
        return send_file(io.BytesIO(buffer.getvalue().encode("utf-8-sig")), as_attachment=True,
                         download_name=f"{quiz_id}-{class_code}.csv")
    if request.method == "POST":
        try:
            action = request.form.get("action")
            if action == "grid":
                buf = io.StringIO()
                writer = csv.writer(buf)
                writer.writerow(headers)
                for row in students:
                    sid = row["student_id"]
                    writer.writerow([row["number"], request.form.get("absent_" + sid, ""),
                                     *(request.form.get(f"score_{sid}_{it['position']}", "") for it in quiz["items"])])
                content = buf.getvalue()
            else:
                content = _import_text()
            preview = course.record_marks(quiz, class_code, content, session["teacher_username"],
                                          action in ("save", "grid"), expected_version=request.form.get("version", ""))
            if action in ("save", "grid"):
                return redirect(url_for("course.marks", quiz_id=quiz_id, class_code=class_code, saved=1))
        except course.StaleMarks as exc:
            error = str(exc)
        except (ValueError, csv.Error) as exc:
            error = str(exc)
            if action == "grid":
                entered = request.form
    return render_template("course_marks.html", quiz=quiz, class_code=class_code, students=students,
                           points=points, status=grades.STATUS, preview=preview, content=content, error=error,
                           version=version, entered=entered, saved=request.args.get("saved") == "1")
