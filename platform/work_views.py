"""Assignment, practice, answer validation and submission."""
from __future__ import annotations

import json

import anchors as anchor_mod
import course_store
import grading_queue
import i18n
import library_answers
import library_review
import library_store
import md
import rubrics
import store
import tutor_evidence
import validators
import work_store
import work_zh
from flask import abort, jsonify, render_template, request, session, url_for
from jinja2 import FileSystemLoader
from web_runtime import (
    APP_DIR,
    ASK_LIMIT,
    ASK_WARN_AT,
    LOCK_AFTER_SUBMIT,
    _is_tryout_attempt,
    _qs,
    _student,
    _teacher_tryout_sid,
    app,
)

_ANCHOR_PUBLIC = ("key", "type", "label", "hint", "dim", "count", "rows", "cols",
                  "labels", "min", "max", "maxlen")
_CHECK_PUBLIC = ("id", "kind", "title", "prompt", "inputs")


def _public_anchor(a: dict) -> dict:
    """作答页只需要画输入框的字段；reference / validator 留在服务端。

    min/max 只对 vectors 开放（控件行数上下限）；number 的判分区间绝不能公开。
    """
    out = {k: a.get(k) for k in _ANCHOR_PUBLIC if k in a and k not in ("min", "max")}
    if a.get("type") == "vectors":
        for k in ("min", "max"):
            if k in a:
                out[k] = a[k]
    return out


def _public_check(c: dict) -> dict:
    """作答页只需要标题、提示和输入形状；evaluator / reference_inputs 留在服务端。"""
    out = {k: c.get(k) for k in _CHECK_PUBLIC if k in c}
    if c.get("inputs"):
        out["inputs"] = [{k: v for k, v in (inp or {}).items()
                          if k in ("key", "type", "dim", "count", "rows", "cols", "label", "labels", "maxlen")}
                         for inp in c["inputs"]]
    return out


def _published_assignment_questions(aid, sid):
    return [library_store.released(q["id"], aid) | {"item_role": q["item_role"]}
            for q in store.assignment_questions(aid) if library_store.allowed(q["id"], aid, sid)]


def _display_verdict(verdict, lang):
    # Preserve the stored evidence verbatim. Only localize known system messages.
    if lang != "en":
        return verdict
    return {key: dict(item, display_detail=i18n.validation_message(item.get("detail") or "", lang))
            if isinstance(item, dict) else item for key, item in (verdict or {}).items()}


def _after_question(attempt):
    """Link only to an outstanding question in this student's open assignment."""
    aid = attempt.get("assignment_id")
    if not aid or _is_tryout_attempt(attempt):
        return None
    sid = attempt["student_id"]
    ids = [q["id"] for q in _published_assignment_questions(aid, sid)]
    states = work_store.attempt_states(sid, ids, aid)
    pending = [qid for qid in ids if states.get(qid, {}).get("status") != "submitted"]
    if not ids:
        return None
    return {"done": len(ids) - len(pending), "total": len(ids),
            "href": url_for("work_in_assignment", aid=aid, qid=pending[0]) if pending else
                    url_for("assignment_page", aid=aid)}


def _attempt_question(attempt):
    qid, aid = attempt["question_id"], attempt["assignment_id"] or ""
    if _is_tryout_attempt(attempt) and not aid:
        return store.get(qid) or {}
    if aid:
        return library_store.released(qid, aid) or {}
    return library_store.practice_question(qid, attempt=attempt["id"]) or {}


def _work_ctx(assignment, q: dict) -> dict:
    q = _qs(q)
    return dict(assignment=assignment or {"id": "", "title": ""}, q=q,
                lock_on_submit=LOCK_AFTER_SUBMIT or bool(assignment and session.get("role") == "student"),
                ask_limit=ASK_LIMIT, ask_warn_at=ASK_WARN_AT,
                anchors=json.dumps([_public_anchor(a) for a in (q.get("anchors") or [])],
                                   ensure_ascii=False),
                ui=json.dumps(q.get("ui") or {}, ensure_ascii=False),
                checks=json.dumps([_public_check(c) for c in (q.get("checks") or [])],
                                  ensure_ascii=False))


def _work_lang_url(lang: str) -> str:
    args = dict(request.view_args or {})
    args["lang"] = lang
    return url_for(request.endpoint, **args)


def _work_page_ctx(assignment, q: dict, tryout: bool = False,
                   teacher: str = "") -> dict:
    ctx = _work_ctx(assignment, q)
    ctx["work_lang"] = "en"
    ctx["work_js_lang"] = ""
    ctx["lang_switch_url"] = _work_lang_url("zh")
    ctx["tryout"] = tryout
    ctx["tryout_user"] = teacher
    if tryout:
        ctx["back_url"] = url_for("question_teacher", qid=q["id"])
        ctx["back_label"] = "← 教师视图"
        ctx["back_label_en"] = "← Teacher view"
        ctx["model_url"] = url_for("teacher_ai_page")
    elif assignment and assignment.get("id"):
        ctx["back_url"] = url_for("assignment_page", aid=assignment["id"])
        ctx["back_label"] = "← 作业"
        ctx["back_label_en"] = "← Assignment"
    else:
        ctx["back_url"] = url_for("index") + "#path"
        ctx["back_label"] = "← 学习路径"
        ctx["back_label_en"] = "← Learning path"
    return ctx


_ZH_IDENTITY_KEYS = ("id", "code", "status", "chapter", "points", "anchor_points",
                     "answer_points", "interaction_points", "missing_penalty")


def _zh_display(q: dict) -> dict | None:
    """中文覆盖只做内容层；运行身份（id/code/status/章节/分值）始终取真实 q。"""
    zh = work_zh.get(q)
    if not zh:
        return None
    out = dict(zh)
    for key in _ZH_IDENTITY_KEYS:
        if key in q:
            out[key] = q[key]
    return out


def _work_display_q(q: dict, lang: str) -> dict:
    if (lang or "").strip().lower() == "zh":
        return _zh_display(q) or q
    return q


def _render_work_zh(assignment, q: dict, tryout: bool = False,
                    teacher: str = ""):
    """用不翻译的原始模板渲染中文做题页；英文主库不动。"""
    zh = _zh_display(q)
    if not zh:
        return None
    ctx = _work_ctx(assignment, zh)
    ctx["work_lang"] = "zh"
    ctx["work_js_lang"] = "zh"
    ctx["lang_switch_url"] = _work_lang_url("en")
    ctx["tryout"] = tryout
    ctx["tryout_user"] = teacher
    if tryout:
        ctx["back_url"] = url_for("question_teacher", qid=q["id"])
        ctx["back_label"] = "← 教师视图"
        ctx["back_label_en"] = "← Teacher view"
        ctx["model_url"] = url_for("teacher_ai_page")
    elif assignment and assignment.get("id"):
        ctx["back_url"] = url_for("assignment_page", aid=assignment["id"])
        ctx["back_label"] = "← 作业"
        ctx["back_label_en"] = "← Assignment"
    else:
        ctx["back_url"] = url_for("index") + "#path"
        ctx["back_label"] = "← 学习路径"
        ctx["back_label_en"] = "← Learning path"
    app.update_template_context(ctx)
    ctx["EN"] = False
    ctx["LANG"] = "zh"
    env = app.jinja_env.overlay(loader=FileSystemLoader(str(APP_DIR / "templates")))
    return env.get_template("work.html").render(**ctx)


@app.get("/assignments/<aid>/q/<qid>")
def work_in_assignment(aid: str, qid: str):
    a = store.get_assignment(aid)
    q = library_store.released(qid, aid)
    stu = _student()
    if (not a or not q or qid not in {item["id"] for item in store.assignment_questions(aid)}
            or (stu and not library_store.allowed(qid, aid, stu["id"]))):
        abort(404)
    tryout = session.get("role") == "teacher"
    if library_store.kind(q) != "interactive":
        return _traditional_work(a, q, tryout)
    teacher = session.get("teacher_username") or ""
    if (request.args.get("lang") or "").strip().lower() == "zh":
        html = _render_work_zh(a, q, tryout=tryout, teacher=teacher)
        if html is not None:
            return html
    return render_template("work.html", **_work_page_ctx(a, q, tryout=tryout, teacher=teacher))


@app.get("/q/<qid>")
def work_question(qid: str):
    """练习入口：不进作业也能做（assignment 记为空）。"""
    tryout = session.get("role") == "teacher"
    stu = _student()
    q = store.get(qid) if tryout else library_store.practice_question(qid, student=stu["id"])
    if not q or (not tryout and not library_store.allowed(qid)):
        abort(404)
    if library_store.kind(q) != "interactive":
        return _traditional_work(None, q, tryout)
    teacher = session.get("teacher_username") or ""
    if (request.args.get("lang") or "").strip().lower() == "zh":
        html = _render_work_zh(None, q, tryout=tryout, teacher=teacher)
        if html is not None:
            return html
    return render_template("work.html", **_work_page_ctx(None, q, tryout=tryout, teacher=teacher))


def _traditional_work(assignment, q, tryout):
    kind = library_store.kind(q)
    if kind not in ("choice", "fill", "short"):
        abort(404)
    config = q["design"]["traditional"]
    return render_template("traditional_work.html", assignment=assignment, question=q, tryout=tryout,
                           config=config, single=len(config.get("correct", [])) == 1,
                           statement=md.render(q["statement"], draft_prose=True),
                           delivery=md.render(q["delivery"], draft_prose=True),
                           options=[md.render(option, draft_prose=True) for option in config.get("options", [])])


@app.post("/api/student/answer-preview")
def api_traditional_render():
    body = request.get_json(silent=True) or {}
    text = body.get("text") if isinstance(body, dict) else None
    if not isinstance(text, str) or len(text) > 12000:
        abort(400)
    return jsonify({"html": md.render(text, draft_prose=True)})


@app.post("/api/attempt")
def api_attempt():
    stu = _student()
    tryout = False
    if stu:
        sid = stu["id"]
        external_id = stu["external_id"]
    elif session.get("role") == "teacher":
        sid = _teacher_tryout_sid()
        external_id = ""
        tryout = True
    else:
        return jsonify({"ok": False, "need_student": True}), 401
    body = request.get_json(force=True, silent=True) or {}
    assignment_id = body.get("assignment_id") or ""
    qid = body.get("question_id") or ""
    if not isinstance(qid, str) or not isinstance(assignment_id, str):
        abort(400)
    if assignment_id:
        q = library_store.released(qid, assignment_id)
    else:
        q = store.get(qid) if tryout else library_store.practice_question(qid, student=sid)
    if not q:
        return jsonify({"ok": False, "error": i18n.t("没有这道题")}), 404
    if assignment_id and (q["id"] not in {item["id"] for item in store.assignment_questions(assignment_id)}
                          or (stu and not library_store.allowed(qid, assignment_id, sid))):
        return jsonify({"ok": False, "error": "本题不在你的作业范围内"}), 404
    if stu and not assignment_id and not library_store.allowed(qid):
        abort(404)
    kind = library_store.kind(q)
    if kind not in ("choice", "fill", "short", "interactive"):
        abort(404)
    qd = _work_display_q(q, body.get("lang") or "")
    a = work_store.open_attempt(sid, assignment_id, q["id"], publication_required=bool(stu))
    if stu and not assignment_id:
        library_store.pin_practice(a["id"], q)
    sub = work_store.get_submission(a["id"])
    traditional_grade = None
    if sub and kind == "interactive":
        sub["verdict"] = _display_verdict(sub.get("verdict"), "zh" if body.get("lang") == "zh" else i18n.language())
    if sub and kind != "interactive":
        if assignment_id and stu:
            traditional_grade = library_review.student_score(assignment_id, sid, qid, sub["revision_id"])
        elif kind in ("choice", "fill"):
            traditional_grade = {"score": sub["auto_score"], "possible": q["points"]}
        sub = {key: sub[key] for key in ("blocks", "text", "ts")}
    return jsonify({"ok": True, "attempt": a, "submission": sub, "tryout": tryout,
                    "traditional_grade": traditional_grade,
                    "progress": _after_question(a) if sub else None,
                    "draft": work_store.last_snapshot(a["id"]),
                    **work_store.tutor_visibility(a["id"]),
                    "solution_html": _qs(qd)["solution_html"] if sub and kind == "interactive" else "",
                    "messages": work_store.messages(a["id"]),
                    "tutor_references": [] if tryout else work_store.tutor_references(a["id"]),
                    "dispositions": work_store.dispositions(a["id"]),
                    "tutor_notes": work_store.tutor_notes(a["id"]),
                    "checks": work_store.check_summary(a["id"], include_run_id=True),
                    "student": {"id": sid, "external_id": external_id}})


@app.post("/api/attempts/<aid>/save")
def api_save(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 400
    body = request.get_json(force=True, silent=True) or {}
    q = _attempt_question(a)
    if library_store.kind(q) in ("choice", "fill", "short"):
        try:
            blocks, text, _, _ = library_answers.submission(q, body.get("traditional") or {}, required=False)
            snid = work_store.add_snapshot(aid, "manual", blocks, text, respect_lock=True,
                                           publication_required=not _is_tryout_attempt(a))
        except (ValueError, AttributeError) as exc:
            return jsonify({"error": str(exc)}), 422
        except work_store.AlreadySubmitted:
            return jsonify({"error": "本题已提交"}), 409
        return jsonify({"ok": True, "snapshot": snid})
    first = work_store.snapshot_count(aid) == 0
    kind = body.get("kind") or "auto"
    if not isinstance(kind, str) or kind in ("before_ai", "after_ai", "final"):
        kind = "auto"
    try:
        snid = work_store.add_snapshot(aid, kind, body.get("blocks") or {}, body.get("text") or "",
                                       anchors=body.get("anchors") or {}, respect_lock=True,
                                       publication_required=not _is_tryout_attempt(a))
    except work_store.AlreadySubmitted:
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 409
    if snid is not None:
        after_reply = tutor_evidence.reply_id(body.get("after_reply_id"))
        work_store.log_event(aid, "MAKE_ATTEMPT" if first else "REVISE_ANSWER",
                             {"chars": len(body.get("text") or ""), "snapshot_id": snid,
                              "after_reply_id": after_reply})
    return jsonify({"ok": True, "snapshot": snid})


@app.post("/api/attempts/<aid>/check/<cid>")
def api_check(aid: str, cid: str):
    """跑一条三步校验：判 → 落一行 check_runs → 回结果。不拦提交。"""
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 400
    q = _attempt_question(a)
    conf = next((c for c in (q.get("checks") or []) if c.get("id") == cid), None)
    if not conf:
        return jsonify({"ok": False, "error": i18n.t("没有这条校验")}), 404
    body = request.get_json(force=True, silent=True) or {}
    inputs = body.get("inputs") or {}
    ctx = body.get("anchors") or {}
    ev = conf.get("evaluator") or {}
    fields = conf.get("inputs") or []
    key = conf.get("answer_key") or (fields[0].get("key") if fields else None)
    answer = inputs.get(key) if key else inputs
    try:
        res = validators.check(ev, answer, ctx)
    except validators.BadParams as exc:
        return jsonify({"ok": False, "error": i18n.t("这条校验的配置有问题：") + str(exc)}), 500
    run_id = work_store.add_check_run(aid, cid, inputs, res.get("ok"), res.get("detail", ""),
                                      (ev or {}).get("name", ""))
    work_store.log_event(aid, "CHECK_RUN", {"check_id": cid, "ok": res.get("ok")})
    summary = work_store.check_summary(aid).get(cid) or {}
    return jsonify({"ok": True, "result": res, "run_id": run_id, "runs": summary.get("n", 1)})


def _revalidated_checks(attempt_id: str, q: dict, anchors: dict) -> dict:
    """Freeze checks after deterministic re-evaluation at submit time.

    Re-run the latest real ``check_runs`` inputs against the *current* anchors and
    current check config. This keeps a pass from surviving an anchor edit (e.g.
    lambda changed after c2 passed) without creating a fake run or calling a model.
    The real run count/timestamp stay untouched.
    """
    runs = work_store.check_runs(attempt_id)
    summary = work_store.check_summary(attempt_id)
    latest: dict[str, dict] = {}
    counts: dict[str, int] = {}
    for r in runs:
        cid = r.get("check_id") or ""
        latest[cid] = r
        counts[cid] = counts.get(cid, 0) + 1
    out: dict[str, dict] = {}
    for conf in q.get("checks") or []:
        if not isinstance(conf, dict):
            continue
        cid = conf.get("id") or ""
        run = latest.get(cid)
        if not run:
            continue
        inputs = run.get("inputs") or {}
        fields = conf.get("inputs") or []
        key = conf.get("answer_key") or (fields[0].get("key") if fields else None)
        answer = inputs.get(key) if key else inputs
        try:
            res = validators.check(conf.get("evaluator") or {}, answer, anchors)
            ok, detail = res.get("ok"), res.get("detail") or ""
        except validators.BadParams as exc:
            ok, detail = False, "提交时无法按当前配置重核验：" + str(exc)
        except Exception as exc:
            ok, detail = False, "提交时重核验失败：" + str(exc)
        prev = summary.get(cid) or {}
        out[cid] = {"ok": ok, "detail": detail,
                    "ts": prev.get("ts") or run.get("ts") or 0,
                    "n": prev.get("n") or counts.get(cid, 0)}
    return out


@app.post("/api/attempts/<aid>/submit")
def api_submit(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 409
    assignment_id = a.get("assignment_id")
    is_tryout = _is_tryout_attempt(a)
    if assignment_id and not is_tryout and (
            not course_store.assignment_allowed(assignment_id, a["student_id"])
            or a["question_id"] not in {item["id"] for item in store.assignment_questions(assignment_id)}):
        return jsonify({"ok": False, "error": "本题不在你的作业范围内"}), 404
    lock = LOCK_AFTER_SUBMIT or bool(assignment_id and not is_tryout)
    body = request.get_json(force=True, silent=True) or {}
    blocks = body.get("blocks") or {}
    text = body.get("text") or ""
    values = body.get("anchors") or {}
    q = _attempt_question(a)
    if library_store.kind(q) in ("choice", "fill", "short"):
        try:
            blocks, text, verdict, initial = library_answers.submission(q, body.get("traditional") or {})
            work_store.save_submission(aid, blocks, {}, text, verdict, [], initial,
                                       lock=True, question=q, with_snapshot=True,
                                       publication_required=not is_tryout)
        except (ValueError, AttributeError) as exc:
            return jsonify({"error": str(exc)}), 422
        except work_store.AlreadySubmitted:
            return jsonify({"error": "本题已提交"}), 409
        grade = ({"score": initial, "possible": q["points"]}
                 if not assignment_id and library_store.kind(q) != "short" else None)
        return jsonify({"ok": True, "locked": True, "traditional_grade": grade, "progress": _after_question(a)})
    qd = _work_display_q(q, body.get("lang") or "")
    code = q.get("code") or ""
    is_zh = (body.get("lang") or "").strip().lower() == "zh"
    spec = (qd.get("anchors") if is_zh else q.get("anchors")) or []
    spec_disp = qd.get("anchors") or spec

    verdict = anchor_mod.validate(code, values, spec) if code else {}
    missing = [s["label"] for s in spec_disp
               if values.get(s["key"]) in (None, "", [], {})]
    points = float(q.get("points") or 10)
    penalty = float(q.get("missing_penalty") if q.get("missing_penalty") is not None else 0.2)
    auto_score = max(0.0, points * (1 - penalty * len(missing)))

    binding = library_store.binding(q)
    frozen_rubric = rubrics.frozen(binding["rubric"]) if binding.get("ok") else {}
    rubric_ver = (binding.get("version") or "") if binding.get("ok") else ""
    rubric_hash = (binding.get("hash") or "") if binding.get("ok") else ""
    rubric_policy = (binding.get("policy") or {}) if binding.get("ok") else {}
    checks = _revalidated_checks(aid, q, values)
    try:
        rev_id, snid = work_store.save_submission(
            aid, blocks, values, text, verdict, missing, auto_score,
            lock=lock, question=q, rubric=frozen_rubric,
            rubric_version=rubric_ver, rubric_hash=rubric_hash,
            checks=checks, policy=rubric_policy, with_snapshot=True, publication_required=not is_tryout)
    except work_store.AlreadySubmitted:
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 409
    job = {}
    if not is_tryout:
        job = grading_queue.enqueue(aid, rev_id)
        grading_queue.ensure_worker()
    work_store.log_event(aid, "SUBMIT", {"chars": len(text), "missing": len(missing),
                                         "anchors": len(spec), "auto_score": auto_score,
                                         "tryout": is_tryout, "revision_id": rev_id,
                                         "snapshot_id": snid,
                                         "after_reply_id": tutor_evidence.reply_id(body.get("after_reply_id")),
                                         "rubric_version": binding.get("version") or "",
                                         "rubric_ok": bool(binding.get("ok")),
                                         "job_id": job.get("id") or ""})

    if not is_tryout:
        ev = work_store.log_event(aid, "SCORE", {"items": len(verdict)})
        for key, r in verdict.items():
            if r.get("ok") is False:
                work_store.memory_add(a["student_id"],
                                      f"{code} 的 {key} 判定未通过：{r.get('detail','')}",
                                      "anchor_fail", ev, node=q.get("chapter", ""))

    cfg_checks = (qd.get("checks") if is_zh else q.get("checks")) or []
    ran = sum(1 for c in cfg_checks if c.get("id") in work_store.check_summary(aid))
    return jsonify({"ok": True, "verdict": _display_verdict(verdict, "zh" if is_zh else i18n.language()), "missing": missing,
                    "auto_score": auto_score, "points": points,
                    "checks_total": len(cfg_checks), "checks_ran": ran,
                    "locked": lock, "progress": _after_question(a),
                    "solution_html": _qs(qd)["solution_html"]})


@app.get("/api/attempts/<aid>/messages")
def api_messages(aid: str):
    return jsonify({"ok": True, "messages": work_store.messages(aid)})


EVENT_WHITELIST = {"ACTIVITY", "IDLE_LOCK", "RESUME"}


@app.post("/api/attempts/<aid>/event")
def api_attempt_event(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    etype = (body.get("type") or "").strip()
    if etype not in EVENT_WHITELIST:
        return jsonify({"ok": False, "error": i18n.t("不允许的事件类型")}), 400
    payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
    work_store.log_event(aid, etype, payload)
    return jsonify({"ok": True})
