"""Student review, bookmarks and corrections."""
from __future__ import annotations

import json
import re

import chapters
import grading_queue
import i18n
import learning
import rubrics
import review_queue
import review_store
import student_review
import work_store
from flask import abort, jsonify, render_template, request, url_for
from jinja2 import FileSystemLoader
from web_runtime import APP_DIR, _fmt_ts, _is_tryout_attempt, _student, app

# ============================================================ 错题与复盘（学生）
REVIEW_STATUSES = student_review.REVIEW_STATUSES


def _review_lang_override() -> str:
    if i18n.EN and (request.args.get("lang") or "").lower() == "zh":
        return "zh"
    return ""


def _review_display_zh() -> bool:
    return (not i18n.EN) or _review_lang_override() == "zh"


def _review_lang_switch() -> tuple[str, str]:
    if not i18n.EN:
        return "", ""
    args = request.args.to_dict()
    if args.get("lang") == "zh":
        args.pop("lang", None)
        label = "English"
    else:
        args["lang"] = "zh"
        label = "中文"
    args.update(request.view_args or {})
    return url_for(request.endpoint, **args), label


def _render_review_template(name: str, **ctx):
    """英文平台支持 ?lang=zh 只看复盘页；模板仍用原始中文源，不翻译内容。"""
    lang = _review_lang_override()
    ctx["lang_override"] = lang
    if not lang:
        return render_template(name, **ctx)
    app.update_template_context(ctx)
    ctx["EN"] = False
    ctx["LANG"] = "zh"
    env = app.jinja_env.overlay(loader=FileSystemLoader(str(APP_DIR / "templates")))
    return env.get_template(name).render(**ctx)


def _review_owned(aid: str):
    """页面入口：学生只能看自己的已交 attempt；教师试做/他人/未交一律 404。"""
    stu = _student()
    if not stu:
        abort(404)
    a = work_store.get_attempt(aid)
    if not a or a.get("student_id") != stu["id"] or _is_tryout_attempt(a):
        abort(404)
    return stu, a


def _review_owned_api(aid: str):
    stu = _student()
    if not stu:
        return None, None, (jsonify({"ok": False, "error": i18n.t("没有访问权限")}), 403)
    a = work_store.get_attempt(aid)
    if not a or a.get("student_id") != stu["id"] or _is_tryout_attempt(a):
        return None, None, (jsonify({"ok": False, "error": i18n.t("没有这份作答")}), 404)
    return stu, a, None


def _review_draft_payload(body: dict) -> dict:
    anchors = body.get("anchors") if isinstance(body.get("anchors"), dict) else {}
    checks = body.get("checks") if isinstance(body.get("checks"), dict) else {}
    reason = body.get("reason")
    reason = reason if isinstance(reason, str) else ""
    return {"anchors": anchors, "checks": checks, "reason": reason}


def _review_save_draft(stu: dict, aid: str, body: dict) -> bool:
    payload = _review_draft_payload(body)
    # 不截断用户输入：超限就明确拒绝，旧草稿原样保留。
    if len(payload["reason"]) > student_review.MAX_REASON:
        return False
    raw = json.dumps(payload, ensure_ascii=False)
    if len(raw) > student_review.MAX_PAYLOAD:
        return False
    rev = work_store.latest_revision(aid) or {}
    try:
        ahash = student_review.assessment_hash(aid)
        review_store.save_draft(stu["id"], aid, payload, rev.get("id") or "", ahash)
    except Exception:
        return False
    return True


def _public_correction(corr: dict, fb: dict) -> dict:
    result = student_review._json(corr.get("result_json"), {})
    current = (corr.get("base_revision_id") == fb.get("revision_id")
               and corr.get("base_assessment_hash") == fb.get("assessment_hash")
               and corr.get("status") not in ("stale",))
    status = corr.get("status") if current else "stale"
    return {"id": corr.get("id"), "status": status, "raw_status": corr.get("status"),
            "current": current, "created_at": corr.get("created_at") or 0,
            "finished_at": corr.get("finished_at") or 0,
            "summary": student_review._short(result.get("summary") or "", 160),
            "result": student_review._safe_result(result)}


@app.get("/student/review")
def student_review_list():
    stu = _student()
    if not stu:
        abort(404)
    status = (request.args.get("status") or "open").strip().lower()
    if status not in REVIEW_STATUSES:
        status = "open"
    source = (request.args.get("source") or "").strip().lower()
    if source not in ("", "assignment", "practice"):
        source = ""
    chapter = (request.args.get("chapter") or "").strip()
    evidence = []
    en = not _review_display_zh()
    want_plan = status in ("open", "all", "passed")
    collect = (lambda fb: evidence.append(learning.student_row(fb))) if want_plan else None
    data = student_review.list_rows(stu["id"], status, source, chapter, display_zh=not en, collect=collect)
    plan = learning.student_plan(evidence, en) if want_plan else {}
    for choice in data["choices"]:
        choice["submitted_fmt"] = _fmt_ts(choice["submitted_at"])
    if status == "passed":
        plan["priorities"] = []
    for row in data["rows"]:
        row["submitted_fmt"] = _fmt_ts(row.get("submitted_at"))
        if en:
            row["summary"] = rubrics.display_label(row["summary"])
            if row.get("summary_reason") in {"这一项未达到评分标准。", "没跑过", "校验未通过", "需复核"}:
                row["summary_reason"] = i18n.t(row["summary_reason"], "en")
    switch_url, switch_label = _review_lang_switch()
    return _render_review_template("review_list.html", data=data, rows=data["rows"], plan=plan,
                                   counts=data["counts"], status=status, source=source,
                                   chapter=chapter, labels=student_review.LABELS,
                                   source_labels=student_review.SOURCE_LABELS,
                                   site_chapters=chapters.SITE_CHAPTERS, chapter_names=chapters.CHAPTER_LABELS,
                                   switch_url=switch_url, switch_label=switch_label)


def _answer_display(text: str) -> str:
    """Render formulas saved by the work editor without changing the submitted text."""
    return re.sub(r"⟦([^⟦⟧]+)⟧", lambda m: r"\(" + m[1] + r"\)", text or "")


def _review_copy(fb, en):
    """Translate only platform copy. Preserve authored answers, excerpts and feedback."""
    if not en:
        return
    if fb.get("correction", {}).get("reason"):
        fb["correction"]["reason"] = i18n.t(fb["correction"]["reason"], "en")
    for it in fb["issues"] + fb["unknowns"]:
        if it.get("kind") == "answer":
            it["label"] = rubrics.display_label(it.get("label") or "")
        if it.get("what"):
            it["what"] = i18n.t(it["what"], "en")
        if it.get("reason") in {"这一项未达到评分标准。", "没跑过", "校验未通过", "需复核",
                               "教师给了整体正文分数，没有逐项定位。"}:
            it["reason"] = i18n.t(it["reason"], "en")


@app.get("/student/review/<aid>")
def student_review_detail(aid: str):
    stu, a = _review_owned(aid)
    fb = student_review.assessment(aid, stu["id"], display_zh=_review_display_zh())
    if not fb:
        abort(404)
    fb["submitted_fmt"] = _fmt_ts(fb.get("submitted_at"))
    fb["original_text"] = _answer_display(fb.get("original_text"))
    fb["form"] = student_review.correction_form(fb)
    en = not _review_display_zh()
    study = learning.detail(fb, en, request.args.get("step"))
    _review_copy(fb, en)
    featured = study.get("selected") or study.get("focus")
    issues = fb["issues"]
    if featured:
        match = next((it for it in issues if it["kind"] == "answer" and it["id"] == featured["point"]), None)
        if match:
            featured["reason"] = match.get("reason") or ""
            issues = [it for it in issues if it is not match]
    switch_url, switch_label = _review_lang_switch()
    return _render_review_template("review_detail.html", fb=fb, study=study, issues=issues, labels=student_review.LABELS,
                                   source_labels=student_review.SOURCE_LABELS,
                                   ai_labels=student_review.AI_LABELS,
                                   switch_url=switch_url, switch_label=switch_label)


@app.get("/student/review/<aid>/practice")
def student_review_practice(aid: str):
    stu, _ = _review_owned(aid)
    rev = student_review.practice_revision(stu["id"], aid)
    if not rev:
        abort(404)
    state = review_store.practice_state(stu["id"], aid, rev["id"])
    switch_url, switch_label = _review_lang_switch()
    return _render_review_template(
        "review_practice.html", question=student_review.practice_question(rev, _review_display_zh()),
        aid=aid, revision_id=rev["id"], version=state.get("scratch_version", 0),
        has_scratch=bool(state.get("has_scratch")), limit=student_review.MAX_SCRATCH,
        switch_url=switch_url, switch_label=switch_label)


@app.get("/api/student/review/<aid>/practice/<action>")
def api_student_practice_read(aid: str, action: str):
    stu, _, err = _review_owned_api(aid)
    if err:
        return err
    rev = student_review.practice_revision(stu["id"], aid)
    if not rev or action not in ("compare", "scratch"):
        return jsonify(ok=False, code="not_available"), 404
    if request.args.get("revision") != rev["id"]:
        return jsonify(ok=False, code="revision_changed"), 409
    if action == "compare":
        answer = student_review.practice_question(rev, _review_display_zh(), compare=True)
        answer["text"] = _answer_display(answer["text"])
        return jsonify(ok=True, **answer)
    state = review_store.practice_state(stu["id"], aid, rev["id"], read_text=True)
    return jsonify(ok=True, text=state.get("scratch", ""), version=state.get("scratch_version", 0))


@app.post("/api/student/review/<aid>/practice/<action>")
def api_student_practice_write(aid: str, action: str):
    stu, _, err = _review_owned_api(aid)
    if err:
        return err
    rev = student_review.practice_revision(stu["id"], aid)
    if not rev or action not in ("scratch", "later"):
        return jsonify(ok=False, code="not_available"), 404
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or type(body.get("version")) is not int or body["version"] < 0:
        return jsonify(ok=False, code="invalid_version"), 400
    if body.get("revision") != rev["id"]:
        return jsonify(ok=False, code="revision_changed"), 409
    version = body["version"]
    if action == "scratch":
        text = body.get("text")
        if (not isinstance(text, str) or not text.strip() or len(text) > student_review.MAX_SCRATCH
                or "\x00" in text or any(0xd800 <= ord(ch) <= 0xdfff for ch in text)):
            return jsonify(ok=False, code="invalid_scratch"), 400
        changes = {"scratch": text}
    else:
        if type(body.get("later")) is not bool or not isinstance(body.get("key"), str) or not body["key"]:
            return jsonify(ok=False, code="invalid_choice"), 400
        changes = {"later": body["later"], "expected_key": body["key"]}
    if not review_store.update_practice(stu["id"], aid, rev["id"], version, **changes):
        return jsonify(ok=False, code="state_changed"), 409
    return jsonify(ok=True, version=version + 1)


@app.get("/api/student/review/<aid>")
def api_student_review(aid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    fb = student_review.assessment(aid, stu["id"])
    if not fb:
        return jsonify({"ok": False, "error": i18n.t("没有这份复盘")}), 404
    return jsonify(student_review.public_feedback(fb, include_detail=True))


@app.get("/api/attempts/<aid>/feedback")
def api_attempt_feedback(aid: str):
    """做题页入口：只回已交提交的安全反馈；教师试做不进入错题。"""
    a = work_store.get_attempt(aid)
    if not a or _is_tryout_attempt(a):
        return jsonify({"ok": False, "error": i18n.t("没有这份作答")}), 404
    stu = _student()
    if not stu or a.get("student_id") != stu["id"]:
        return jsonify({"ok": False, "error": i18n.t("没有访问权限")}), 403
    if not work_store.get_submission(aid):
        return jsonify({"ok": False, "error": i18n.t("还没有提交")}), 404
    fb = student_review.assessment(aid, stu["id"])
    if not fb:
        return jsonify({"ok": False, "error": i18n.t("没有这份复盘")}), 404
    en = not _review_display_zh()
    _review_copy(fb, en)
    payload = student_review.public_feedback(fb, include_detail=False)
    focus = learning.detail(fb, en).get("focus")
    if focus:
        payload["next_check"] = focus["hint"]
    return jsonify(payload)


@app.post("/api/student/review/<aid>/bookmark")
def api_student_review_bookmark(aid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    if a.get("status") != "submitted" or not work_store.get_submission(aid):
        return jsonify({"ok": False, "error": i18n.t("还没有提交")}), 400
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or "bookmark" not in body:
        return jsonify(ok=False, code="invalid_bookmark"), 400
    val = body.get("bookmark")
    if type(val) not in (bool, int, str) or str(val).lower() not in (
            "1", "true", "yes", "on", "0", "false", "no", "off"):
        return jsonify(ok=False, code="invalid_bookmark"), 400
    flag = val is True or val == 1 or str(val).lower() in ("1", "true", "yes", "on")
    if flag and not student_review.assessment(aid, stu["id"], summary_only=True):
        return jsonify(ok=False, code="not_available"), 404
    mark = review_store.set_bookmark(stu["id"], aid, flag)
    return jsonify({"ok": True, "bookmark": bool(mark.get("bookmark"))})


@app.post("/api/student/review/<aid>/note")
def api_student_review_note(aid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    if not work_store.get_submission(aid):
        return jsonify({"ok": False, "error": i18n.t("还没有提交")}), 400
    body = request.get_json(silent=True) or {}
    note = body.get("note")
    if note is None:
        note = ""
    if not isinstance(note, str):
        return jsonify({"ok": False, "error": i18n.t("笔记应为文本")}), 400
    if len(note) > student_review.MAX_NOTE:
        return jsonify({"ok": False, "error": i18n.t("笔记最多 1000 字")}), 400
    mark = review_store.set_note(stu["id"], aid, note)
    return jsonify({"ok": True, "note": mark.get("note") or ""})


@app.post("/api/student/review/<aid>/draft")
def api_student_review_draft(aid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    if not work_store.get_submission(aid):
        return jsonify({"ok": False, "error": i18n.t("还没有提交")}), 400
    body = request.get_json(silent=True) or {}
    if not _review_save_draft(stu, aid, body):
        return jsonify({"ok": False,
                        "error": i18n.t("草稿超过长度限制，未保存；原草稿保留")}), 400
    rev = work_store.latest_revision(aid) or {}
    return jsonify({"ok": True, "revision_id": rev.get("id") or "",
                    "assessment_hash": student_review.assessment_hash(aid)})


@app.post("/api/student/review/<aid>/corrections")
def api_student_review_correction(aid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    fb = student_review.assessment(aid, stu["id"])
    if not fb:
        return jsonify({"ok": False, "error": i18n.t("没有这份复盘")}), 404
    # 旧 tab 防串：必须携带提交时看到的 base revision + 有效判定 hash。
    base_rev = str(body.get("base_revision_id") or "").strip()
    base_hash = str(body.get("assessment_hash") or "").strip()
    if not base_rev or not base_hash:
        _review_save_draft(stu, aid, body)
        return jsonify({"ok": False, "error": i18n.t("缺少提交版本，请刷新后重试"),
                        "code": "revision_mismatch"}), 409
    if base_rev != (fb.get("revision_id") or "") or base_hash != (fb.get("assessment_hash") or ""):
        _review_save_draft(stu, aid, body)
        return jsonify({"ok": False, "error": i18n.t("原提交或有效判定已更新，请刷新后重试"),
                        "code": "revision_mismatch",
                        "revision_id": fb.get("revision_id") or "",
                        "assessment_hash": fb.get("assessment_hash") or ""}), 409
    prepared, bad = student_review.prepare_correction(stu["id"], aid, body)
    if bad:
        _review_save_draft(stu, aid, body)
        return bad
    # 从准备到创建之间 teacher/AI 可能已改有效判定；旧 tab 不能被新 hash 放行。
    if (prepared.get("base_revision_id") != base_rev
            or prepared.get("base_assessment_hash") != base_hash):
        _review_save_draft(stu, aid, body)
        return jsonify({"ok": False, "error": i18n.t("原提交或有效判定已更新，请刷新后重试"),
                        "code": "revision_mismatch",
                        "revision_id": prepared.get("base_revision_id") or "",
                        "assessment_hash": prepared.get("base_assessment_hash") or ""}), 409
    initial_status = "needs_review" if prepared.get("too_long") else "pending"
    initial_result = ({"summary": "",
                       "message": "原文加本次补充理由超过 %d 字，系统不截断判分，需人工复核。"
                                  % student_review.MAX_COMBINED}
                      if prepared.get("too_long") else None)
    try:
        outcome = review_store.create_correction_idempotent(
            stu["id"], aid, prepared["base_revision_id"], prepared["base_assessment_hash"],
            prepared["payload"], prepared["input_hash"],
            max_attempts=review_queue.MAX_ATTEMPTS, status=initial_status,
            result=initial_result, failed_limit=2)
    except ValueError as exc:
        _review_save_draft(stu, aid, body)
        return jsonify({"ok": False, "error": str(exc)}), 400
    if not outcome.get("ok"):
        if outcome.get("conflict"):
            _review_save_draft(stu, aid, body)
            return jsonify({"ok": False, "error": i18n.t("原提交或有效判定已更新，请刷新后重试"),
                            "code": "revision_mismatch",
                            "revision_id": outcome.get("revision_id") or "",
                            "assessment_hash": outcome.get("assessment_hash") or ""}), 409
        if outcome.get("retry_limit"):
            return jsonify({"ok": False,
                            "error": i18n.t("这次订正核验已连续失败，请检查内容后再试。")}), 429
        return jsonify({"ok": False, "error": i18n.t("这次订正暂时无法创建")}), 500
    corr = outcome.get("correction") or {}
    if not outcome.get("existing") and corr.get("status") == "pending":
        grading_queue.ensure_worker()
    return jsonify({"ok": True, "correction_id": corr.get("id"),
                    "status": corr.get("status") or "pending",
                    "revision_id": prepared["base_revision_id"],
                    "assessment_hash": prepared["base_assessment_hash"]}), 202


@app.get("/api/student/review/<aid>/corrections/<cid>")
def api_student_review_correction_status(aid: str, cid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    corr = review_store.get_correction_for_owner(cid, stu["id"], aid)
    if not corr:
        return jsonify({"ok": False, "error": i18n.t("没有这次订正")}), 404
    fb = student_review.assessment(aid, stu["id"])
    if not fb:
        return jsonify({"ok": False, "error": i18n.t("没有这份复盘")}), 404
    return jsonify({"ok": True, **_public_correction(corr, fb)})
