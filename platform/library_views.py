"""Teacher catalog pages and import/release tools."""
import io
import json
import re
import time
import uuid
from datetime import date

import chapters
import course_store as course
import i18n
import library_answers as answers
import learning_links
import library_import
import library_store as library
import md
import rubric_authoring
import rubrics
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

bp = Blueprint("library", __name__, url_prefix="/teacher/library")


def chapter_options():
    return [x["code"] for x in chapters.SITE_CHAPTERS]


def _bank_context():
    rows = library.catalog()
    return rows, {key: sum(key in q["banks"] for q in rows) for key in library.BANKS}


@bp.get("/")
def index():
    bank = request.args.get("bank", "public")
    if bank not in library.BANKS:
        abort(404)
    rows, count = _bank_context()
    query = request.args.get("q", "").strip().lower()
    chapter = request.args.get("chapter", "")
    kind = request.args.get("kind", "")
    used = request.args.get("used", "")
    node = request.args.get("node", "").strip().lower()
    parents = {q["id"]: q["chapter"] for q in rows}
    def group_chapter(q):
        return parents.get(q.get("parent_question_id"), q["chapter"])

    rows = [q for q in rows if bank in q["banks"] and (not chapter or group_chapter(q) == chapter)
            and (not kind or q["kind"] == kind)
            and (not used or bool(q["usage"]) == (used == "yes"))
            and (not node or node in str(q.get("design", {}).get("nodes", [])).lower())
            and (not query or query in (q.get("code", "") + " " + q.get("parent_code", "")
                                        + " " + q["title"] + " " + q["id"]).lower())]
    groups = {}
    for q in rows:
        groups.setdefault(group_chapter(q), []).append(q)
    return render_template("library_index.html", bank=bank, banks=library.BANKS, groups=sorted(groups.items()),
                           chapter_names=chapters.CHAPTER_LABELS,
                           searching=bool(query or chapter or kind or used or node), count=count,
                           types=library.TYPES, chapters=chapter_options())


def _qid():
    return "q_" + uuid.uuid4().hex[:16]


def _insert_draft(db, data):
    qid = _qid()
    db.execute("INSERT INTO questions(id,code,chapter,title,statement,solution,delivery,design,points,"
               " anchor_points,answer_points,interaction_points,source,created_at,updated_at)"
               " VALUES(?,?,?,?,?,?,?,?,?,0,?,0,?,?,?)",
               (qid, data.get("code") or "T-" + qid[2:10].upper(), data["chapter"], data["title"],
                data["statement"], data["solution"], data.get("delivery", ""), library.encode(data["design"]),
                data["points"], data["points"], data.get("source", "manual"), time.time(), time.time()))
    return qid


def _rubric_rows(q, english=False):
    if library.kind(q) == "interactive":
        return rubrics.display_table(library.binding(q), english).get("answer_items", [])
    rows = q.get("rubric") or q.get("design", {}).get("traditional", {}).get("rubric") or []
    return [dict(row, label=row.get("label") or row.get("criterion")) for row in rows]


def _editor(q, error=""):
    qkind = library.kind(q)
    version = library.fingerprint(q)
    config = q.get("design", {}).get("traditional") or {}
    with course.connection() as db:
        review = library.current_review(db, q) if q.get("id") else None
    fields = {"options": "\n".join(config.get("options", [])),
              "correct": ",".join(map(str, config.get("correct", []))),
              "blanks": "\n".join("｜".join((b["label"], "；".join(b["accepted"]),
                                             str(b["tolerance"]) if b["tolerance"] is not None else ""))
                                  for b in config.get("blanks", []))}
    rubric = _rubric_rows(q, english=i18n.language() == "en")
    binding = library.binding(q) if qkind == "interactive" else {}
    links = learning_links.options(q, binding, review, i18n.language() == "en", request.form)
    if error and request.form and request.form.get("action") == "save":
        fields = {key: request.form.get(key, "") for key in fields}
        if "rubric_json" in request.form:
            try:
                rubric = json.loads(request.form["rubric_json"])
                if not isinstance(rubric, list) or not all(isinstance(row, dict) for row in rubric):
                    raise ValueError()
            except ValueError:
                rubric = _rubric_rows(q)
        q = q | {key: request.form.get(key, q.get(key, "")) for key in ("title", "statement", "solution",
                                                                       "delivery", "chapter", "points")}
        qkind = request.form.get("kind") if request.form.get("kind") in library.TYPES else qkind
    fallback = url_for("library.index", bank="draft")
    back = request.args.get("back", "")
    if back.split("?", 1)[0] != url_for("library.index"):
        back = fallback
    return render_template("library_edit.html", q=q, kind=qkind, types=library.TYPES, fields=fields, rubric=rubric, back=back,
                           rubric_table=rubrics.display_table(binding, i18n.language() == "en"),
                           choice_preview=[(md.render(text, draft_prose=True), index in config.get("correct", []))
                                           for index, text in enumerate(config.get("options", []), 1)],
                           blanks_preview=config.get("blanks", []),
                           chapters=chapter_options(), review=review, version=version, links=links,
                           statement=md.render(q.get("statement", ""), draft_prose=True),
                           delivery=md.render(q.get("delivery", ""), draft_prose=True),
                           answer=md.render(q.get("solution", ""), draft_prose=True), error=i18n.t(error))


@bp.route("/new", methods=["GET", "POST"])
@bp.route("/item/<qid>", methods=["GET", "POST"])
def item(qid=None):
    with course.connection() as db:
        q = library.question(db, qid) if qid else {"chapter": "L01", "points": 10,
                                                   "design": {"traditional": {"kind": "short"}}}
    if not q:
        abort(404)
    if request.method == "GET":
        return _editor(q)
    try:
        action = request.form.get("action")
        if action == "approve" and qid:
            if q.get("design", {}).get("import_sources") and not request.form.get("verified_source"):
                raise ValueError("请先核对电子原稿上的小问、公式和图表")
            library.approve(qid, session["teacher_username"], request.form.getlist("uses"),
                            request.form.get("version"), links=request.form if "link_version" in request.form else None)
        elif action in ("practice", "pause") and qid:
            library.publish_practice(qid, action)
        elif action == "save":
            qid = _save(q, qid, request.form)
        else:
            abort(400)
    except ValueError as exc:
        return _editor(q, str(exc)), 422
    return redirect(url_for("library.item", qid=qid, back=request.args.get("back")))


def _save(q, qid, form):
    qkind = library.kind(q)
    kind = form.get("kind", qkind)
    chapter = form.get("chapter", q["chapter"])
    if chapter not in chapter_options():
        raise ValueError("请选择章节")
    traditional = kind in ("choice", "fill", "short", "paper")
    if kind not in library.TYPES or (qid and kind != qkind and not (
            qkind in ("choice", "fill", "short", "paper") and traditional)):
        raise ValueError("题型无效")
    if not qid and not traditional:
        raise ValueError("请选择传统题型")
    details = {key: form.get(key, "").strip() for key in ("title", "statement", "delivery", "solution")}
    if not details["title"] or not details["statement"]:
        raise ValueError("请填写标题与题面")
    if any(len(v) > 24000 for v in details.values()):
        raise ValueError("单项内容最多 24000 字")
    design = dict(q.get("design") or {})
    maximum = q.get("points", 10)
    if qkind in ("follow_up", "similar"):
        maximum = 10
    content_changed = any(details[k] != (q.get(k) or "") for k in ("statement", "delivery", "solution"))
    rubric_changed = False
    if traditional:
        config = answers.config_from_form(form, kind)
        maximum = library.points(form.get("points", maximum))
        design["traditional"] = config
        design["nodes"] = [x.strip() for x in form.get("nodes", "").splitlines()[:20] if x.strip()]
    elif kind in ("follow_up", "similar"):
        config = answers.config_from_form(form, "paper")
        library.rubric_items(config["rubric"], maximum)
    else:
        custom = answers.config_from_form(form, "short")["rubric"]
        if custom:
            library.rubric_items(custom, float(q.get("answer_points", 3)))
            def editable(rows):
                return [{k: row.get(k, "") for k in ("id", "label", "points", "correct", "partial")} for row in rows]
            previous = library.binding(q).get("rubric", {}).get("answer_items", [])
            shown = _rubric_rows(q, english=True)
            rubric_changed = editable(custom) not in (editable(previous), editable(shown))
            if rubric_changed or content_changed or form.get("manual_json"):
                manual = library.binding(q).get("rubric", {}).get("manual_anchors", [])
                if form.get("manual_json"):
                    manual = _manual_rules(form["manual_json"], q)
                design["library_rubric"] = rubric_authoring.interactive_table(
                    details["title"], q["code"], custom if rubric_changed else previous, manual)
        elif form.get("rubric_json") == "[]" and design.get("library_rubric"):
            raise ValueError("Add at least one rubric item before saving.")
    if kind in ("interactive", "short", "paper", "follow_up", "similar") and qid:
        if form.get("rubric_confirmed"):
            design.pop("rubric_needs_review", None)
        elif content_changed or maximum != q.get("points", maximum) or rubric_changed:
            design["rubric_needs_review"] = True
    else:
        design.pop("rubric_needs_review", None)
    with course.connection(write=True) as db:
        if not qid:
            return _insert_draft(db, details | {"design": design, "chapter": chapter, "points": maximum})
        latest = library.question(db, qid)
        if not latest or library.fingerprint(latest) != form.get("version"):
            raise ValueError("题目已被更新，请刷新后重新编辑")
        if traditional and qkind != kind and db.execute(
                "SELECT 1 FROM library_releases WHERE question_id=?", (qid,)).fetchone():
            raise ValueError("已有发布记录的传统题请保留原题型")
        core = (details["title"], details["statement"], details["delivery"], details["solution"],
                chapter, time.time())
        if kind in ("follow_up", "similar"):
            db.execute("UPDATE followups SET title=?,statement=?,delivery=?,solution=?,chapter=?,updated_at=?,"
                       " rubric=?,design=? WHERE id=?", (*core, library.encode([
                           dict(row, criterion=row["label"]) for row in config["rubric"]]), library.encode(design), qid))
        else:
            db.execute("UPDATE questions SET title=?,statement=?,delivery=?,solution=?,chapter=?,updated_at=?,"
                       " design=?,points=?,answer_points=? WHERE id=?",
                       (*core, library.encode(design), maximum,
                        maximum if traditional else q.get("answer_points", 3), qid))
    return qid


def _manual_rules(value, q):
    try:
        rows = json.loads(value)
        keys = {a["key"] for a in q.get("anchors", []) if (a.get("validator") or {}).get("name") == "manual"}
        if (not isinstance(rows, list) or len(rows) != len(keys) or {r["key"] for r in rows} != keys
                or any(not isinstance(r[k], str) or not r[k].strip() for r in rows for k in ("correct", "partial"))):
            raise ValueError()
        return [{k: row[k] for k in ("key", "correct", "partial")} for row in rows]
    except (KeyError, TypeError, ValueError):
        raise ValueError("Invalid manual anchor criteria.") from None


@bp.post("/rubric-suggestion")
def suggest_rubric():
    body = request.get_json(silent=True) or {}
    kind = body.get("kind")
    qid = body.get("id")
    with course.connection() as db:
        q = library.question(db, qid) if qid else {}
    if q is None or (qid and library.kind(q) in ("interactive", "follow_up", "similar") and library.kind(q) != kind):
        abort(404)
    if kind not in ("interactive", "short", "paper", "follow_up", "similar") or (kind == "interactive" and not qid):
        abort(400)
    contents = {k: body.get(k, "") for k in ("title", "statement", "delivery", "solution")}
    if any(not isinstance(v, str) or len(v) > 24000 for v in contents.values()):
        abort(400)
    try:
        maximum = library.points(q.get("answer_points") if kind == "interactive" else
                                 10 if kind in ("follow_up", "similar") else body.get("points"))
        rows, manual = rubric_authoring.suggested(q | contents, maximum, kind == "interactive")
    except ValueError as exc:
        return jsonify(error=i18n.t(str(exc))), 422
    except Exception:
        current_app.logger.warning("Rubric suggestion failed")
        return jsonify(error=i18n.t("评分标准暂时无法生成，请重试。")), 503
    return jsonify(rows=rows, manual=manual)


@bp.get("/item/<qid>/paper-preview")
def paper_preview(qid):
    from course_views import print_paper
    try:
        with course.connection() as db:
            paper = library.paper_item(db, qid, preview=True)
        paper.update(position=1, points=sum(float(r["points"]) for r in paper["rubric"]))
        pdf = print_paper({"title": "学生卷预览", "day": date.today().isoformat(), "classes": [], "items": [paper]})
    except ValueError as exc:
        abort(422, str(exc))
    except Exception:
        current_app.logger.exception("Could not render draft paper %s", qid)
        abort(503, "暂时无法生成 PDF")
    return send_file(io.BytesIO(pdf), mimetype="application/pdf", download_name="paper-preview.pdf")


@bp.get("/item/<qid>/published")
def published(qid):
    aid = request.args.get("assignment", "")
    if not library.allowed(qid, aid):
        abort(404)
    q = library.released(qid, aid)
    config = q["design"].get("traditional") or {}
    return render_template("library_published.html", q=q, aid=aid,
                           statement=md.render(q["statement"], draft_prose=True),
                           delivery=md.render(q["delivery"], draft_prose=True),
                           options=[md.render(option, draft_prose=True) for option in config.get("options", [])])


@bp.route("/assignments", methods=["GET", "POST"])
def assignments():
    error = ""
    if request.method == "POST":
        try:
            action = request.form.get("action")
            if action == "create":
                aid = library.create_assignment(request.form.get("title", "").strip(),
                                                request.form.getlist("classes"), request.form.getlist("choices"))
                return redirect(url_for("course.assessment", assessment_id=aid))
            if action not in ("pause", "resume"):
                abort(400)
            library.assignment_action(request.form.get("assignment"), action)
            return redirect(url_for("library.assignments"))
        except ValueError as exc:
            error = str(exc)
    rows = [q for q in library.catalog() if q["review"] and (
        q["kind"] == "interactive" or "homework" in q["review"]["uses"])]
    return render_template("library_assignments.html", options=rows, types=library.TYPES, assignments=store.list_assignments(),
                           classes=course.classes(), error=error, selected=request.form.getlist("choices"))


@bp.route("/import", methods=["GET", "POST"])
def import_items():
    error, question_text, answer_text, sources, notes = "", "", "", [], []
    if request.method == "POST":
        try:
            if request.form.get("action") == "extract":
                uploads = [request.files.get(name) for name in ("worksheet", "answers")]
                files = [library_import.read(file) for file in uploads if file and file.filename]
                if not uploads[0] or not uploads[0].filename:
                    raise ValueError("请上传试卷")
                with course.connection(write=True) as db:
                    for name, content, lines, warnings in files:
                        source_id = uuid.uuid4().hex
                        db.execute("INSERT INTO library_imports VALUES(?,?,?)", (source_id, name, content))
                        sources.append({"id": source_id, "filename": name})
                        notes.extend(warnings)
                texts = ["\n\n".join(f"=== {chunk['number'] or ('unnumbered-' + str(index))} ===\n{chunk['text'].strip()}"
                                     for index, chunk in enumerate(library_import.split(file[2]), 1))
                         for file in files]
                question_text = texts[0]
                answer_text = texts[1] if len(texts) > 1 else ""
            elif request.form.get("action") == "save":
                question_text = request.form.get("questions", "")
                answer_text = request.form.get("answers", "")
                chapter = request.form.get("chapter")
                if chapter not in chapter_options():
                    raise ValueError("请选择章节")
                questions = _sections(question_text)
                answer_map = _sections(answer_text)
                if not questions or len(questions) > 100:
                    raise ValueError("请保留 1–100 道题并标上题号")
                if set(answer_map) - set(questions):
                    raise ValueError("答案题号与试题不匹配，请调整答案标记")
                with course.connection(write=True) as db:
                    for source_id in request.form.getlist("sources")[:2]:
                        row = db.execute("SELECT id,filename FROM library_imports WHERE id=?", (source_id,)).fetchone()
                        if row:
                            sources.append(dict(row))
                    for label, statement in questions.items():
                        _insert_draft(db, {"chapter": chapter, "title": f"导入题 {label}",
                                           "statement": statement, "solution": answer_map.get(label, ""),
                                           "points": 10, "source": "worksheet",
                                           "design": {"traditional": {"kind": "short", "rubric": []},
                                                      "import_sources": sources}})
                return redirect(url_for("library.index", bank="draft"))
        except (ValueError, OSError) as exc:
            error = str(exc)
    return render_template("library_import.html", sources=sources, chapters=chapter_options(), notes=notes,
                           questions=question_text, answers=answer_text, error=error)


def _sections(text):
    text = text.replace("\r\n", "\n")
    parts = re.split(r"(?m)^===[ \t]*([A-Za-z0-9_.()-]{1,24})[ \t]*===[ \t]*$", text)
    if len(text) > 180000 or parts[0].strip():
        raise ValueError("请为每段保留一行题号标记，例如 === 1 ===")
    sections = {}
    for i in range(1, len(parts), 2):
        key, value = parts[i], parts[i + 1].strip()
        if key in sections or not value:
            raise ValueError("题号须唯一且对应的内容不能为空")
        sections[key] = value
    return sections


@bp.get("/source/<source_id>")
def source(source_id):
    with course.connection() as db:
        row = db.execute("SELECT filename,content FROM library_imports WHERE id=?", (source_id,)).fetchone()
    if not row:
        abort(404)
    return send_file(io.BytesIO(row["content"]), as_attachment=True, download_name=row["filename"])
