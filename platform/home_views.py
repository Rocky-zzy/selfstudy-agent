"""Student dashboard, teacher overview and question pages."""
from __future__ import annotations

import re
import sys

import chapters
import course_grades
import paper_store
import course_store
import grading as grading_mod
import i18n
import learning
import library_store
import md
import followup
import rubrics
import store
import student_review
import work_store
from flask import (
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from web_runtime import ROOT, _fmt_ts, _grade_status_label, _qs, _student, app
from work_views import _published_assignment_questions


@app.get("/")
def index():
    if session.get("role") == "student":
        return _student_home()
    if session.get("role") == "teacher":
        return _teacher_home()
    return redirect(url_for("login"))


def _teacher_home():
    catalog = library_store.catalog()
    assignments = store.list_assignments()
    with course_store.connection() as db:
        for a in assignments:
            a["classes"] = [row[0] for row in db.execute(
                "SELECT class_code FROM course_assignment_classes WHERE assignment_id=? ORDER BY class_code",
                (a["id"],))]
            a["submitted"] = db.execute(
                "SELECT count(*) FROM attempts a JOIN submissions s ON s.attempt_id=a.id WHERE a.assignment_id=?",
                (a["id"],)).fetchone()[0]
        recent = db.execute(
            "SELECT a.assignment_id FROM attempts a JOIN submissions s ON s.attempt_id=a.id "
            "JOIN course_participants p ON p.kind='assignment' AND p.assessment_id=a.assignment_id "
            "AND p.student_id=a.student_id ORDER BY s.ts DESC LIMIT 1").fetchone()
    # Summarise only the most recently submitted homework. Never scan personal practice for this.
    lead = None
    if recent:
        try:
            report = learning.teacher_report(course_grades.records(assessment_id=recent[0], with_evidence=True),
                                              i18n.language() == "en")
            if report["lead"]:
                lead = dict(report["lead"], homework=report["titles"][recent[0]])
        except Exception:
            app.logger.exception("Could not load the most recent homework summary")
    assignments.sort(key=lambda a: (a["status"] != "open", -a["seq"]))
    return render_template("index.html", chapters=chapters.SITE_CHAPTERS, labels=chapters.CHAPTER_LABELS,
                           drafts=sum("draft" in q["banks"] for q in catalog),
                           published=sum("public" in q["banks"] for q in catalog),
                           classes=course_store.classes(), assignments=assignments, lead=lead)


def _student_home():
    """学生版：下一步卡片 + 课程章节路径。

    首页只做三件事：告诉学生现在做什么、作业进度、从 L01→L09 看整门课。
    练习不再按“每道题一张大卡”铺开，而是收进各章节的展开区。
    """
    stu = _student()
    all_questions = []
    for c in chapters.SITE_CHAPTERS:
        all_questions.extend(library_store.released(q["id"])
                             for q in store.list_by_chapter(c["code"], include_drafts=False)
                             if library_store.allowed(q["id"]))
    states = work_store.attempt_states(stu["id"], [q["id"] for q in all_questions]) if stu else {}

    # 作业：先取开放作业和每道题的作答状态；首页只做进度，不复制整张作业页。
    assigns = []
    for a in store.list_assignments():
        if a.get("status") != "open":
            continue
        if stu and not course_store.assignment_allowed(a["id"], stu["id"]):
            continue
        qs = _published_assignment_questions(a["id"], stu["id"])
        assigned_states = work_store.attempt_states(stu["id"], [q["id"] for q in qs], a["id"]) if stu else {}
        a = dict(a)
        items = []
        for q in qs:
            st = assigned_states.get(q["id"]) or {}
            item = {"q": _qs(q), "role": q.get("item_role") or "",
                    "state": st, "done": st.get("status") == "submitted"}
            item["href"] = url_for("work_in_assignment", aid=a["id"], qid=q["id"])
            items.append(item)
        a["items"] = items
        a["done"] = sum(1 for it in items if it["done"])
        a["total"] = len(items)
        a["next_item"] = min((it for it in items if not it["done"]),
                             key=lambda it: not it["state"], default=None)
        a["href"] = url_for("assignment_page", aid=a["id"])
        assigns.append(a)

    # 课程路径：章节内保留真实题目，空的章节也保留位置，明确显示“暂无题目”。
    chapter_cards = []
    for c in chapters.SITE_CHAPTERS:
        qs = []
        for q in all_questions:
            if q.get("chapter") != c["code"]:
                continue
            q = _qs(q)
            # Practice and homework have distinct attempts even for the same question.
            st = states.get(q["id"]) or {}
            q["state"] = st
            q["submitted"] = st.get("status") == "submitted"
            q["started"] = bool(st) and not q["submitted"]
            q["href"] = url_for("work_question", qid=q["id"])
            if q["submitted"]:
                q["status_label"], q["status_label_en"] = "已交", "Done"
                q["action_label"], q["action_label_en"] = "查看", "Review"
            elif q["started"]:
                q["status_label"], q["status_label_en"] = "进行中", "In progress"
                q["action_label"], q["action_label_en"] = "继续", "Continue"
            else:
                q["status_label"], q["status_label_en"] = "未开始", "Not started"
                q["action_label"], q["action_label_en"] = "开始", "Start"
            qs.append(q)
        cc = dict(c)
        cc["questions"] = qs
        cc["total"] = len(qs)
        cc["done"] = sum(1 for q in qs if q["submitted"])
        cc["started"] = sum(1 for q in qs if q["started"])
        cc["empty"] = not qs
        chapter_cards.append(cc)

    # 当前章节：第一个还有未提交题目的章节；没有则最后一个有题章节。
    current_code = ""
    for c in chapter_cards:
        if c["total"] and c["done"] < c["total"]:
            current_code = c["code"]
            break
    for c in chapter_cards:
        c["current"] = c["code"] == current_code
        c["pct"] = round(c["done"] * 100 / c["total"]) if c["total"] else 0

    # 下一步：优先未完成的作业题；作业都交了再推练习；都没有则显示完成状态。
    next_step = None
    for a in sorted(assigns, key=lambda row: not (row["next_item"] or {}).get("state")):
        if not a["next_item"]:
            continue
        it = a["next_item"]
        q = it["q"]
        started = bool(it["state"])
        next_step = {
            "kind": "assignment", "code": q.get("code") or "", "chapter": q.get("chapter"),
            "kicker": "本次作业",
            "kicker_en": "This assignment",
            "title": q.get("title") or "",
            "preview": q.get("preview") or "",
            "meta": a.get("title") or "",
            "done": a["done"],
            "total": a["total"],
            "action": "继续做题" if started else "开始做题",
            "action_en": "Continue" if started else "Start",
            "progress_label": "作业进度",
            "progress_label_en": "Assignment progress",
            "href": it["href"],
            "assignment_href": a["href"],
            "progress": round(a["done"] * 100 / a["total"]) if a["total"] else 0,
        }
        break

    if next_step is None:
        practice = []
        for c in chapter_cards:
            for q in c["questions"]:
                if not q["submitted"]:
                    practice.append((c, q))
        # 已经动过手的题优先，避免让学生每次从第一题重新开始。
        practice.sort(key=lambda pair: not pair[1]["started"])
        if practice:
            c, q = practice[0]
            next_step = {
                "kind": "practice", "code": q.get("code") or "", "chapter": c["code"],
                "kicker": "自由练习",
                "kicker_en": "Practice",
                "title": q.get("title") or "",
                "preview": q.get("preview") or "",
                "meta": f"{c['code']} · {c['cn']}",
                "done": c["done"],
                "total": c["total"],
                "action": "继续做题" if q["started"] else "开始做题",
                "action_en": "Continue" if q["started"] else "Start",
                "progress_label": "章节进度",
                "progress_label_en": "Chapter progress",
                "href": q["href"],
                "assignment_href": "",
                "progress": c["pct"],
            }

    empty_chapters = [c for c in chapter_cards if c["empty"]]
    total_done = sum(1 for q in all_questions if (states.get(q["id"]) or {}).get("status") == "submitted")
    total_started = sum(1 for q in all_questions
                        if states.get(q["id"]) and (states.get(q["id"]) or {}).get("status") != "submitted")
    # 错题与复盘：读时派生，不在首页写任何错题记录。
    review_counts = dict.fromkeys(student_review.REVIEW_STATUSES, 0)
    review_focus = None
    review_tab = None
    try:
        evidence = []
        review_counts = student_review.list_rows(stu["id"], "open",
            collect=lambda fb: evidence.append(learning.student_row(fb)))["counts"]
    except Exception:
        app.logger.exception("Review counts unavailable")
        review_todo = None
    else:
        review_todo = review_counts["open"] + review_counts["review"]
        if review_counts["open"]:
            try:
                plan = learning.student_plan(evidence, i18n.language() == "en")
                review_focus = next(iter(plan["priorities"]), None)
            except Exception:
                app.logger.exception("Review suggestion unavailable")
        elif review_counts["review"]:
            review_tab = "review"
        elif review_counts["bookmark"]:
            review_tab = "bookmark"
        elif review_counts["later"]:
            review_tab = "later"
        elif review_counts["passed"]:
            review_tab = "passed"
    return render_template("student_home.html", next_step=next_step, assignments=assigns,
                           paper_totals=paper_store.published(stu["id"]),
                           chapter_cards=chapter_cards, empty_chapters=empty_chapters, stu=stu,
                           total_done=total_done, total_started=total_started,
                           hw_done=sum(a["done"] for a in assigns),
                           hw_total=sum(a["total"] for a in assigns),
                           total_questions=len(all_questions),
                           review_todo=review_todo, review_counts=review_counts,
                           review_focus=review_focus, review_tab=review_tab)


@app.get("/chapters/<code>")
def chapter(code: str):
    c = chapters.get(code)
    if not c:
        abort(404)
    qs = [_qs(q) for q in store.list_by_chapter(c["code"], include_followup_flag=True)]
    return render_template("chapter.html", c=chapters.for_display(c, i18n.language() == "en"), questions=qs)


@app.get("/questions/<qid>")
def question(qid: str):
    """对照视图：左学生、右教师，一屏核对。"""
    q = store.get(qid)
    if not q:
        abort(404)
    return render_template("compare.html", q=_qs(q), c=chapters.get(q["chapter"]),
                           rubric_table=rubrics.display_table(library_store.binding(q), i18n.language() == "en"),
                           followups=store.list_followups(qid))


@app.get("/questions/<qid>/student")
def question_student(qid: str):
    """学生视图：只有题面与通用交付要求。"""
    q = store.get(qid)
    if not q:
        abort(404)
    return render_template("question_student.html", q=_qs(q), c=chapters.get(q["chapter"]))


@app.get("/questions/<qid>/teacher")
def question_teacher(qid: str):
    """教师视图：评分依据 + 标准解答 + 设计依据（不链接给学生）。"""
    q = store.get(qid)
    if not q:
        abort(404)
    return render_template("question_teacher.html", q=_qs(q), c=chapters.get(q["chapter"]),
                           rubric_table=rubrics.display_table(library_store.binding(q), i18n.language() == "en"),
                           followups=store.list_followups(qid))


@app.get("/followups/<fid>")
def followup_detail(fid: str):
    """教师查看独立纸面 Follow-up；学生端不暴露。"""
    f = store.get_followup(fid)
    if not f:
        abort(404)
    parent = store.get(f.get("parent_question_id") or "") if f.get("parent_question_id") else None
    return render_template("followup.html", f=f, parent=parent, review=followup.followup_review_for(f),
                           statement_html=md.render(f.get("statement") or ""),
                           solution_html=md.render(f.get("solution") or ""))


@app.get("/questions/<qid>/submissions")
def question_submissions_page(qid: str):
    """教师的"这题谁做了"：不分套题，散题也算。"""
    q = store.get(qid)
    if not q:
        abort(404)
    rows = work_store.question_submissions(qid)
    for r in rows:
        v = r.get("verdict") or {}
        r["n_ok"] = sum(1 for x in v.values() if x.get("ok") is True)
        r["n_bad"] = sum(1 for x in v.values() if x.get("ok") is False)
        r["n_manual"] = sum(1 for x in v.values() if x.get("ok") is None)
        r["missing_n"] = len(r.get("missing") or [])
        r["started_fmt"] = _fmt_ts(r.get("started_at"))
        r["submitted_fmt"] = _fmt_ts(r.get("sub_ts"))
        r["is_submitted"] = bool(r.get("sub_ts") or r.get("submitted_at")
                                 or r.get("status") == "submitted")
        r["answer_summary"] = _answer_summary(r.get("sub_text") or "")
        r["final"] = grading_mod.compute_final(r["attempt_id"], q, include_items=False)
        r["status_label"] = _grade_status_label(r["final"])
    return render_template("question_submissions.html", q=_qs(q), rows=rows)


def _answer_summary(text: str, limit: int = 90) -> str:
    """列表用的安全摘要：只取纯文本，模板负责转义，不渲染 HTML。"""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= limit:
        return s
    return s[: limit - 1].rstrip() + "…"


@app.get("/assignments/<aid>")
def assignment_page(aid: str):
    """学生版：一次作业里的题（L01 / L02 / 融合）。"""
    a = store.get_assignment(aid)
    stu = _student()
    if not a or a["status"] != "open" or (stu and not course_store.assignment_allowed(aid, stu["id"])):
        abort(404)
    qs = _published_assignment_questions(aid, stu["id"])
    states = work_store.attempt_states(stu["id"], [q["id"] for q in qs], aid) if stu else {}
    items = []
    for q in qs:
        st = states.get(q["id"]) or {}
        items.append({"q": _qs(q), "role": q.get("item_role") or "", "state": st,
                      "done": st.get("status") == "submitted"})
    return render_template("assignment.html", a=a, items=items, stu=stu)



@app.post("/api/questions")
def api_create():
    body = request.get_json(silent=True) or {}
    code = (body.get("chapter") or "").strip()
    if not chapters.get(code):
        return jsonify({"error": i18n.t("章节不存在")}), 400
    q = body.get("question") or {}
    title = (q.get("title") or "").strip()
    stmt = (q.get("statement") or "").strip()
    if not title or not stmt:
        return jsonify({"error": i18n.t("标题和题面不能为空")}), 400
    reqs = q.get("requirements") or []
    if isinstance(reqs, str):
        reqs = [x.strip() for x in reqs.splitlines() if x.strip()]
    qid = store.create(code, title, stmt, reqs, q.get("solution") or "",
                       q.get("design") or {}, source=body.get("source") or "ai",
                       model=body.get("model") or "", status="draft",
                       delivery=q.get("delivery") or "")
    return jsonify({"ok": True, "id": qid, "url": url_for("question", qid=qid)})


@app.post("/api/questions/<qid>/status")
def api_status(qid: str):
    body = request.get_json(silent=True) or {}
    if body.get("status") not in ("active", "draft") or not store.get(qid):
        return jsonify({"error": i18n.t("状态非法或题目不存在")}), 400
    try:
        library_store.publish_practice(qid, "practice" if body["status"] == "active" else "pause")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422
    return jsonify({"ok": True, "status": body.get("status")})


@app.post("/api/questions/<qid>/delete")
def api_delete(qid: str):
    with course_store.connection() as db:
        if db.execute("SELECT 1 FROM library_releases WHERE question_id=?", (qid,)).fetchone() or db.execute(
                "SELECT 1 FROM library_reviews WHERE question_id=?", (qid,)).fetchone():
            return jsonify({"error": "有审核或发布记录的题目须保留历史。可暂停发布。"}), 409
    if not store.delete(qid):
        return jsonify({"error": i18n.t("题目不存在")}), 404
    return jsonify({"ok": True})


@app.post("/questions/new")
def create_manual():
    code = (request.form.get("chapter") or "").strip()
    if not chapters.get(code):
        abort(400)
    title = (request.form.get("title") or "").strip()
    stmt = (request.form.get("statement") or "").strip()
    if not title or not stmt:
        return render_template("new_question.html", chapters=chapters.CHAPTERS,
                               c=chapters.get(code), error="标题和题面不能为空"), 400
    reqs = [x.strip() for x in (request.form.get("requirements") or "").splitlines() if x.strip()]
    qid = store.create(code, title, stmt, reqs, (request.form.get("solution") or "").strip(),
                       {}, source="manual", status="draft",
                       delivery=(request.form.get("delivery") or "").strip())
    return redirect(url_for("question", qid=qid))


@app.get("/export/dataset")
def export_dataset():
    """一键导出分析数据集：跑 scripts/export_data.py，把最新的 zip 发回去。"""
    import subprocess
    script = ROOT / "scripts" / "export_data.py"
    subprocess.run([sys.executable, str(script)], check=True, timeout=120,
                   stdout=subprocess.DEVNULL)
    zips = sorted((ROOT / "exports").glob("*.zip"))
    if not zips:
        abort(500)
    return send_file(zips[-1], as_attachment=True)
