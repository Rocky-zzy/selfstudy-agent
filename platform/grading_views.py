"""Teacher grading, revision checks, comparison and score export."""
from __future__ import annotations

import difflib
import json
import re

import answer_annotations
import course_store
import grading as grading_mod
import grading_queue
import i18n
import library_review
import library_store
import rubrics
import store
import tutor_evidence
import work_store
from flask import Response, abort, jsonify, render_template, request
from web_runtime import (
    _finite_number,
    _fmt_ts,
    _grade_status_label,
    _is_tryout_attempt,
    _qs,
    _teacher_name,
    app,
)
from work_views import _attempt_question

TEST_DEMO_ATTEMPT = "at_d9fc36c9264e"
TUTOR_TEST_STUDENT = "90000002"
TUTOR_TEST_CODE = "TUTOR-TEST2"


def _grading_test_card(aid: str, label: str) -> dict | None:
    a = work_store.get_attempt(aid)
    sub = work_store.get_submission(aid)
    if not a or not sub:
        return None
    q = store.get(a.get("question_id") or "") or {}
    fin = grading_mod.compute_final(aid, q, include_items=False)
    return {
        "attempt_id": aid,
        "label": label,
        "code": q.get("code") or "",
        "submitted_fmt": _fmt_ts(a.get("submitted_at") or sub.get("ts")),
        "status_label": _grade_status_label(fin),
        "final": fin,
        "possible": fin.get("possible") or q.get("points") or 10,
    }


def _grading_rows(aid):
    """Use published question kinds. Traditional answers go through whole-assignment review."""
    rows = work_store.assignment_submissions(aid)
    questions = {q["id"]: library_store.released(q["id"], aid) or q
                 for q in store.assignment_questions(aid)}
    with course_store.connection() as db:
        reviews = {r["student_id"]: r["status"] for r in db.execute(
            "SELECT student_id,status FROM library_assessment_reviews WHERE assignment_id=?", (aid,))}
    for row in rows:
        q = questions.get(row["question_id"]) or store.get(row["question_id"]) or {}
        row.update(kind=library_store.kind(q), title=q.get("title", row["title"]),
                   code=q.get("code", row["code"]), points=q.get("points", row["points"]),
                   audit=reviews.get(row["student_id"]))
    return rows, questions


def _grading_title(title: str) -> str:
    """Normalize numbered homework labels only in the grading views."""
    return re.sub(r"^(?:week|assignment)\s*(\d+)(?=\s*(?:$|[·:：–—-]))",
                  r"Homework \1", title, count=1, flags=re.IGNORECASE)


@app.get("/grading")
def grading():
    """作业复核批改总入口。"""
    rows = []
    for a in store.list_assignments():
        a = dict(a, title=_grading_title(a["title"]))
        subs, _ = _grading_rows(a["id"])
        submitted = [r for r in subs if r.get("sub_ts")]
        fins = [grading_mod.compute_final(r["attempt_id"], include_items=False) for r in submitted
                if r["kind"] == "interactive"]
        rows.append({"a": a, "n": len(subs), "n_sub": len(submitted),
                     "n_review": sum(1 for f in fins if not f.get("review_status")),
                     "n_inter": sum(1 for f in fins
                                    if not (f.get("interaction") or {}).get("complete")),
                     "n_todo": sum(1 for f in fins
                                   if f.get("status") in ("pending", "failed", "needs_review"))})
    test_cards = [_grading_test_card(TEST_DEMO_ATTEMPT, "test")]
    test2 = work_store.demo_submission_id(TUTOR_TEST_STUDENT, TUTOR_TEST_CODE)
    if test2:
        test_cards.append(_grading_test_card(test2, "test2"))
    return render_template("grading.html", rows=rows, test_cards=[card for card in test_cards if card])


def _revision_guard(aid: str, body: dict):
    """教师写评分前校验页面 revision；旧 tab 不能给新提交打分。"""
    latest = work_store.latest_revision(aid)
    req = str(body.get("revision_id") or "").strip()
    if latest:
        if req != latest.get("id"):
            return None, (jsonify({"ok": False, "error": "提交已更新，请刷新后重试",
                                   "code": "revision_mismatch"}), 409)
        return latest, None
    sub = work_store.get_submission(aid)
    if not sub:
        return None, (jsonify({"ok": False, "error": "还没有提交"}), 400)
    # 旧数据没有 revision：只允许空 revision，且只能按 legacy 处理。
    if req:
        return None, (jsonify({"ok": False, "error": "提交版本不存在",
                               "code": "revision_mismatch"}), 409)
    return None, None


def _run_review(aid: str) -> None:
    """把重跑交给持久队列；HTTP 请求不在这里等模型。"""
    try:
        a = work_store.get_attempt(aid)
        if not a or _is_tryout_attempt(a):
            return
        rev = work_store.latest_revision(aid)
        if not rev:
            return
        grading_queue.enqueue(aid, rev["id"], force=True)
        grading_queue.ensure_worker()
    except Exception:
        pass


def _interaction_metrics(aid: str) -> dict:
    msgs = work_store.messages(aid)
    evs = work_store.events_of(aid)
    asks = [e for e in evs if e["type"] == "ASK_AI"]
    first_ask = asks[0]["ts"] if asks else None
    disps = work_store.dispositions(aid)
    return {
        "n_ask": len(asks),
        "n_helpful": sum(1 for v in disps.values() if v == "helpful"),
        "n_not_helpful": sum(1 for v in disps.values() if v == "not_helpful"),
        "first_ask_at": first_ask,
        "levels": [m["level"] for m in msgs if m["role"] == "assistant" and m["level"] is not None],
        "n_msgs": len(msgs),
    }


@app.post("/api/teacher/attempts/<aid>/review")
def api_teacher_review(aid: str):
    """教师重跑：只入队，立即返回 job 状态，不在请求里等模型。"""
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if _is_tryout_attempt(a):
        return jsonify({"ok": False, "error": i18n.t("教师试做不跑 AI 复核")}), 400
    q = _attempt_question(a)
    if library_store.kind(q) != "interactive":
        return jsonify({"ok": False, "error": "Use assignment review for this question."}), 400
    binding = library_store.binding(q)
    rev_id = work_store.ensure_revision(
        aid, question=q,
        rubric=rubrics.frozen(binding["rubric"]) if binding.get("ok") else {},
        rubric_version=(binding.get("version") or "") if binding.get("ok") else "",
        rubric_hash=(binding.get("hash") or "") if binding.get("ok") else "",
        policy=(binding.get("policy") or {}) if binding.get("ok") else {})
    if not rev_id:
        return jsonify({"ok": False, "error": i18n.t("还没有提交，不能重跑")}), 400
    job = grading_queue.enqueue(aid, rev_id, force=True)
    grading_queue.ensure_worker()
    work_store.log_event(aid, "AI_RERUN", {"job_id": job.get("id") or "",
                                            "revision_id": rev_id})
    return jsonify({"ok": True, "job": job,
                    "grading": grading_mod.compute_final(aid, q, include_items=False)})


@app.post("/api/teacher/assignments/<aid>/review_missing")
def api_teacher_review_missing(aid: str):
    """批量补判：把失败、缺失、待复核的提交全部入队，HTTP 立即返回。"""
    rows, questions = _grading_rows(aid)
    queued = 0
    skipped = 0
    for row in rows:
        if not row.get("sub_ts"):
            continue
        aid0 = row["attempt_id"]
        q = questions.get(row["question_id"])
        if not q or row["kind"] != "interactive":
            skipped += 1
            continue
        rev = work_store.latest_revision(aid0)
        job = work_store.latest_job_for_revision((rev or {}).get("id") or "")
        ai = work_store.latest_ai_run((rev or {}).get("id") or "")
        job_status = str((job or {}).get("status") or "")
        ai_status = str((ai or {}).get("status") or "")
        # 只看 AI 任务是否缺失/失败/需复核；交互未批不是重跑 AI 的理由。
        need = (not rev) or (not job and not ai) or job_status in (
            "failed", "needs_review") or (job_status == "completed" and ai_status != "completed") \
            or (not ai and job_status not in ("pending", "running"))
        if not need or job_status in ("pending", "running"):
            skipped += 1
            continue
        if any(str(r).startswith(("no_rubric", "rubric_"))
               for r in (grading_mod.compute_final(aid0, q, include_items=False)
                         .get("reasons") or [])):
            skipped += 1
            continue
        binding = library_store.binding(q)
        rev_id = work_store.ensure_revision(
            aid0, question=q,
            rubric=rubrics.frozen(binding["rubric"]) if binding.get("ok") else {},
            rubric_version=(binding.get("version") or "") if binding.get("ok") else "",
            rubric_hash=(binding.get("hash") or "") if binding.get("ok") else "",
            policy=(binding.get("policy") or {}) if binding.get("ok") else {})
        if not rev_id:
            skipped += 1
            continue
        grading_queue.enqueue(aid0, rev_id, force=True)
        queued += 1
    grading_queue.ensure_worker()
    return jsonify({"ok": True, "reviewed": queued, "queued": queued,
                    "skipped": skipped, "remaining": 0})


@app.post("/api/teacher/attempts/<aid>/answer_review")
def api_teacher_answer_review(aid: str):
    """教师复核 AI 的作答判定：给结论，必要时改判作答分。"""
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    rev, err = _revision_guard(aid, body)
    if err:
        return err
    status = (body.get("status") or "").strip()
    if status not in ("", "ok", "partial", "wrong"):
        return jsonify({"ok": False, "error": i18n.t("结论只能是 ok / partial / wrong")}), 400
    q = store.get(a["question_id"]) or {}
    amax = _finite_number(q.get("answer_points") if q.get("answer_points") is not None else 3, 3.0)
    if amax is None or amax < 0:
        return jsonify({"ok": False, "error": "正文满分不合法"}), 400
    raw = body.get("answer_points")
    pts = _finite_number(raw, None)
    if raw not in (None, "") and pts is None:
        return jsonify({"ok": False, "error": "分数必须是有限数字"}), 400
    if pts is not None:
        pts = max(0.0, min(amax, pts))
    expected_rev = rev["id"] if rev else ""
    try:
        work_store.set_answer_review(aid, status, (body.get("comment") or "").strip(), pts,
                                     _teacher_name(), expected_revision_id=expected_rev)
    except work_store.RevisionConflict:
        return jsonify({"ok": False, "error": "提交已更新，请刷新后重试",
                        "code": "revision_mismatch"}), 409
    work_store.log_event(aid, "GRADE_ANSWER", {"status": status, "answer_points": pts})
    return jsonify({"ok": True, "status": status, "answer_points": pts,
                    "grading": grading_mod.compute_final(aid, q, include_items=False)})


@app.post("/api/teacher/attempts/<aid>/item_grade")
def api_teacher_item_grade(aid: str):
    """教师按固定评分项改判；绑定当前 submission revision。"""
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if _is_tryout_attempt(a):
        return jsonify({"ok": False, "error": i18n.t("教师试做不计成绩")}), 400
    body = request.get_json(force=True, silent=True) or {}
    rev, err = _revision_guard(aid, body)
    if err:
        return err
    kind = (body.get("kind") or "").strip()
    item_id = (body.get("item_id") or "").strip()
    verdict = (body.get("verdict") or "").strip().lower()
    reason = (body.get("reason") or "").strip()
    if kind not in ("answer", "manual", "anchor", "check"):
        return jsonify({"ok": False, "error": "无效的评分项类型"}), 400
    if (verdict and verdict not in grading_mod.VERDICTS) or (not verdict and not reason):
        return jsonify({"ok": False, "error": i18n.t("非法判定")}), 400
    if not rev:
        q0 = store.get(a["question_id"]) or {}
        binding0 = library_store.binding(q0)
        rev_id = work_store.ensure_revision(
            aid, question=q0,
            rubric=rubrics.frozen(binding0["rubric"]) if binding0.get("ok") else {},
            rubric_version=(binding0.get("version") or "") if binding0.get("ok") else "",
            rubric_hash=(binding0.get("hash") or "") if binding0.get("ok") else "",
            policy=(binding0.get("policy") or {}) if binding0.get("ok") else {})
        rev = work_store.get_revision(rev_id) if rev_id else None
    if not rev:
        return jsonify({"ok": False, "error": i18n.t("还没有提交")}), 400
    try:
        rubric = json.loads(rev.get("rubric_json") or "{}")
    except Exception:
        rubric = {}
    try:
        frozen_q = json.loads(rev.get("question_json") or "{}")
    except ValueError:
        frozen_q = {}
    score_q = frozen_q or store.get(a["question_id"]) or {}
    manual_ids = {str(x.get("key")) for x in rubric.get("manual_anchors") or []}
    manual_ids.update(str(x.get("key")) for x in score_q.get("anchors") or []
                      if (x.get("validator") or {}).get("name") == "manual")
    valid_ids = {
        "answer": {str(x.get("id")) for x in rubric.get("answer_items") or []},
        "manual": manual_ids,
        "anchor": {str(x.get("key")) for x in score_q.get("anchors") or []} - manual_ids,
        "check": {str(x.get("id")) for x in score_q.get("checks") or []},
    }
    valid = item_id in valid_ids[kind]
    if not valid:
        return jsonify({"ok": False, "error": i18n.t("评分表里没有这一项")}), 400
    if len(reason) > 300:
        return jsonify({"ok": False, "error": "意见请控制在 300 字以内"}), 400
    if kind in ("manual", "anchor") and verdict in ("correct", "partial"):
        values = json.loads(rev.get("anchors_json") or "{}")
        if grading_mod._blank(values.get(item_id)):
            return jsonify({"ok": False, "error": "该锚点没有填值，不能改为达成或部分达成"}), 400
    try:
        work_store.set_item_grade(rev["id"], kind if verdict else "note:" + kind, item_id, verdict, reason, _teacher_name(),
                                  expected_revision_id=rev["id"])
    except work_store.RevisionConflict:
        return jsonify({"ok": False, "error": "提交已更新，请刷新后重试",
                        "code": "revision_mismatch"}), 409
    work_store.log_event(aid, "GRADE_ITEM" if verdict else "REVIEW_ITEM_NOTE", {"kind": kind, "item_id": item_id,
                                              "verdict": verdict, "reason": reason[:120],
                                              "revision_id": rev["id"]})
    return jsonify({"ok": True, "kind": kind, "item_id": item_id, "verdict": verdict, "revision_id": rev["id"],
                    "grading": grading_mod.compute_final(aid, store.get(a["question_id"]) or {})})


@app.post("/api/teacher/attempts/<aid>/interaction")
def api_teacher_interaction(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    rev, err = _revision_guard(aid, body)
    if err:
        return err
    raw = body.get("points")
    pts = _finite_number(raw, None)
    if raw not in (None, "") and pts is None:
        return jsonify({"ok": False, "error": "分数必须是有限数字"}), 400
    tags = body.get("tags") or []
    if not isinstance(tags, list):
        tags = []
    q = store.get(a["question_id"]) or {}
    imax = _finite_number(q.get("interaction_points") if q.get("interaction_points") is not None else 3, 3.0)
    if imax is None or imax < 0:
        return jsonify({"ok": False, "error": "交互满分不合法"}), 400
    if pts is not None:
        pts = max(0.0, min(imax, pts))
    expected_rev = rev["id"] if rev else ""
    try:
        work_store.set_interaction_grade(aid, pts, (body.get("comment") or "").strip(),
                                         [str(t)[:30] for t in tags],
                                         _teacher_name(), expected_revision_id=expected_rev)
    except work_store.RevisionConflict:
        return jsonify({"ok": False, "error": "提交已更新，请刷新后重试",
                        "code": "revision_mismatch"}), 409
    work_store.log_event(aid, "GRADE_INTERACTION", {"points": pts, "tags": tags})
    return jsonify({"ok": True, "points": pts,
                    "grading": grading_mod.compute_final(aid, q, include_items=False)})


# ------------------------------------------------------------ 教师端：提交与批改
def _pending_labels(fin: dict) -> list[str]:
    labels = []
    for r in (fin or {}).get("reasons") or []:
        r = str(r)
        if r.startswith(("no_rubric", "rubric_")):
            labels.append(i18n.t("评分标准待生成（由 Codex 维护）"))
        elif r == "interaction_pending":
            labels.append(i18n.t("交互分待批"))
        elif r.startswith("body_pending"):
            labels.append(i18n.t("正文评分待完成"))
        elif r.startswith("anchor_pending"):
            labels.append(i18n.t("锚点判定待完成"))
        elif r == "ai_not_accepted":
            labels.append(i18n.t("AI 批改待完成"))
    return list(dict.fromkeys(labels))

@app.get("/grading/<aid>")
def grading_assignment(aid: str):
    p = store.get_assignment(aid)
    if not p:
        abort(404)
    p = dict(p, title=_grading_title(p["title"]))
    rows, questions = _grading_rows(aid)
    qcode = request.args.get("q") or ""
    if qcode:
        rows = [r for r in rows if r.get("code") == qcode]
    query = request.args.get("student", "").strip()
    if query:
        rows = [r for r in rows if query in r["external_id"]]
    for r in rows:
        r["started_fmt"] = _fmt_ts(r.get("started_at"))
        r["submitted_fmt"] = _fmt_ts(r.get("sub_ts"))
        if r["kind"] != "interactive":
            continue
        v = r.get("verdict") or {}
        r["n_ok"] = sum(1 for x in v.values() if x.get("ok") is True)
        r["n_bad"] = sum(1 for x in v.values() if x.get("ok") is False)
        r["n_manual"] = sum(1 for x in v.values() if x.get("ok") is None)
        r["missing_n"] = len(r.get("missing") or [])
        r["final"] = grading_mod.compute_final(r["attempt_id"], include_items=False)
        r["status_label"] = _grade_status_label(r["final"])
    submitted = [r for r in rows if r.get("sub_ts")]
    interactive = [r for r in submitted if r["kind"] == "interactive"]
    filters = {
        "all": rows, "submitted": submitted,
        "todo_ai": [r for r in interactive if r["final"].get("status") in ("pending", "failed")],
        "todo_review": [r for r in interactive if not r["final"].get("review_status")],
        "todo_interaction": [r for r in interactive if not (r["final"].get("interaction") or {}).get("complete")],
    }
    counts = {key: len(items) for key, items in filters.items()}
    f = request.args.get("f") or "all"
    rows = filters.get(f, rows)
    # 按题批改：找到该题第一个待批的提交
    queue_next = None
    if qcode:
        pend = [r for r in rows if r.get("sub_ts") and r["kind"] == "interactive" and r.get("code") == qcode
                and not ((r.get("final") or {}).get("interaction") or {}).get("complete")]
        if pend:
            queue_next = pend[0]["attempt_id"]

    codes = [q.get("code") for q in questions.values() if q.get("code")]
    return render_template("submissions.html", p=p, rows=rows, counts=counts, f=f,
                           qcode=qcode, queue_next=queue_next, codes=codes, query=query,
                           has_interactive=any(library_store.kind(q) == "interactive" for q in questions.values()),
                           n_submitted=len(submitted), n_total=counts["all"])


# ---------------------------------------------------------------- 提问前后
_MATH_TOK = re.compile(r"⟦(.*?)⟧", re.S)


def _split_prose(s: str) -> list[str]:
    """按换行和句读切块，块内原样保留（不丢字）。"""
    return [p for p in re.findall(r"[^\n。；;！？!?]+[。；;！？!?]?|\n", s) if p]


def _diff_blocks(text: str) -> list[str]:
    """切成比对块：公式 ⟦…⟧ 整块不可拆，其余按句。公式转成 $…$ 交给页面渲染。"""
    text = text or ""
    out: list[str] = []
    pos = 0
    for m in _MATH_TOK.finditer(text):
        if m.start() > pos:
            out.extend(_split_prose(text[pos:m.start()]))
        tex = m.group(1).strip()
        if tex:
            out.append("$" + tex + "$")
        pos = m.end()
    if pos < len(text):
        out.extend(_split_prose(text[pos:]))
    return [x for x in out if x]


def _diff_text(before: str, after: str) -> tuple[list[dict], int]:
    """提问前的稿子 → 最后提交的稿子。返回 (分段, 改动块数)。"""
    a, b = _diff_blocks(before), _diff_blocks(after)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    segs: list[dict] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            segs.append({"op": "same", "text": "".join(a[i1:i2])})
            continue
        if i1 < i2:
            segs.append({"op": "del", "text": "".join(a[i1:i2])})
        if j1 < j2:
            segs.append({"op": "add", "text": "".join(b[j1:j2])})
    merged: list[dict] = []
    for s in segs:
        if merged and merged[-1]["op"] == s["op"]:
            merged[-1]["text"] += s["text"]
        else:
            merged.append(dict(s))
    return merged, sum(1 for m in merged if m["op"] != "same")


@app.get("/submissions/<aid>")
def submission_detail(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        abort(404)
    q = store.get(a["question_id"]) or {}
    sub = work_store.get_submission(aid)
    pre = work_store.first_snapshot(aid, "before_ai")
    pre_text = (pre or {}).get("text") or ""
    final_text = (sub or {}).get("text") or ""
    diff, diff_changed = _diff_text(pre_text, final_text) if (pre and sub) else ([], 0)
    pre_line = (i18n.t("提问前 %s 字 · 提交时 %s 字")
                % (len(pre_text), len(final_text))) if (pre and sub) else ""
    blocks = (sub or {}).get("blocks") or {}
    msgs = work_store.messages(aid)
    for m in msgs:
        m["t_fmt"] = _fmt_ts(m["ts"])
    evs = work_store.events_of(aid)
    tutor_rounds = tutor_evidence.rounds(msgs, evs, work_store.snapshots_of(aid), work_store.dispositions(aid))
    notes = work_store.tutor_notes(aid, as_of=sub["ts"] if sub else None)
    for e in evs:
        e["t_fmt"] = _fmt_ts(e["ts"])
        if e["type"] == "TUTOR_CHECK_NOTE":
            e["payload"] = ""
        if e["type"] == "START_TASK":
            e["payload"] = ""      # {"paper":..., "question":...} 对批改没有意义
    metrics = _interaction_metrics(aid)
    metrics["first_ask_fmt"] = _fmt_ts(metrics.get("first_ask_at"))

    # ---- 批改队列：同一道题、已提交，按提交时间排 ----
    qcode = q.get("code") or ""
    same = [r for r in work_store.question_submissions(a["question_id"])
            if r.get("sub_ts") and r["assignment_id"] == a["assignment_id"]]
    same.sort(key=lambda r: r.get("sub_ts") or 0)
    ids = [r["attempt_id"] for r in same]
    idx = ids.index(aid) if aid in ids else -1
    queue = {
        "code": qcode,
        "pos": (idx + 1) if idx >= 0 else 0,
        "total": len(ids),
        "prev": ids[idx - 1] if idx > 0 else None,
        "next": ids[idx + 1] if 0 <= idx < len(ids) - 1 else None,
        "next_pending": next((r["attempt_id"] for r in same[idx + 1:]
                              if not ((grading_mod.compute_final(r["attempt_id"], q,
                                                             include_items=False)
                                       .get("interaction") or {}).get("complete"))), None),
    }
    fin = grading_mod.compute_final(aid, q)
    decisions = {it["id"]: it.get("teacher_reason") or "" for it in fin["body"]["items"] if it.get("teacher")}
    for item in fin["body"]["items"] + fin["deductions"] + fin["annotations"]:
        iid = item.get("id") or item.get("item")
        if item.get("review_kind", "answer") == "answer" and iid in decisions:
            item["reason"] = decisions[iid]
    if i18n.language() == "en":
        for item in fin["body"]["items"] + fin["deductions"] + fin["passed"]:
            item["label"] = rubrics.display_label(item.get("label"))
    anchor_view = {str(x.get("id")): x for x in (fin.get("anchor") or {}).get("items") or []}
    item_notes = {kind: work_store.item_grade_map(fin["revision_id"], ("note:" + kind,))
                  for kind in ("answer", "manual", "anchor", "check")}
    check_view = {str(x["id"]): x for x in fin["anchor"]["items"] if x["kind"] == "check"}
    review = work_store.get_ai_review(aid)
    answer_view, anns = answer_annotations.build_answer_view(blocks, final_text, fin.get("annotations") or [])
    if i18n.language() == "en":
        for item in anns:
            item["label"] = rubrics.display_label(item.get("label"))
    # ---- 三步校验：展示提交时冻结值；运行历史另列 ----
    rev = work_store.latest_revision(aid)
    try:
        check_sum = json.loads(rev.get("checks_json") or "{}") if rev else work_store.check_summary(aid)
    except Exception:
        check_sum = work_store.check_summary(aid)
    try:
        review_question = (json.loads(rev.get("question_json") or "{}") if rev else {}) or q
    except ValueError:
        review_question = q
    check_conf = {c.get("id"): c for c in review_question.get("checks") or []}
    c_runs = work_store.check_runs(aid)
    for r_ in c_runs:
        r_["t_fmt"] = _fmt_ts(r_["ts"])
        r_["title"] = (check_conf.get(r_["check_id"]) or {}).get("title", r_["check_id"])
    runs_by_id = {r["id"]: r for r in c_runs}
    for turn in tutor_rounds:
        note = notes.get((turn.get("reply") or {}).get("id"))
        turn["check_note"] = note
        if note and note.get("run"):
            note["cited_run"] = runs_by_id.get(note["run"]["id"])
    # 提交状态看提交记录/版本，不看 locked：测试期允许提交后继续修改。
    submitted = bool(sub or work_store.latest_revision(aid) or a.get("submitted_at")
                     or a.get("status") == "submitted")
    return render_template(
        "submission_detail.html", a=a, q=_qs(review_question),
        submitted=submitted,
        check_conf=check_conf, check_runs=c_runs,
        check_sum=check_sum,
        pre=pre, diff=diff, diff_changed=diff_changed, pre_line=pre_line,
        stu=work_store.get_student(a["student_id"]) or {},
        sub=sub, grade=work_store.get_grade(aid), final=fin,
        anchor_view=anchor_view, check_view=check_view, item_notes=item_notes,
        status_label=_grade_status_label(fin), pending_labels=_pending_labels(fin),
        review=review, metrics=metrics, annotations=anns, answer_view=answer_view, queue=queue,
        tags=[("问得具体", "Specific question"), ("泛泛而问", "Broad question"),
              ("持续追问", "Follow-up questions"), ("被 AI 带着走", "Relied on AI"),
              ("有验证意识", "Verified the result"), ("直接要答案", "Asked for the answer")],
        tutor_rounds=tutor_rounds, evs=evs, fmt_ts=_fmt_ts,
        started_fmt=_fmt_ts(a.get("started_at")),
        submitted_fmt=_fmt_ts(a.get("submitted_at")))


@app.get("/grading/<aid>/export.csv")
def export_scores(aid: str):
    import csv as _csv
    import io as _io
    p = store.get_assignment(aid)
    if not p:
        abort(404)
    rows, _ = _grading_rows(aid)
    buf = _io.StringIO()
    w = _csv.writer(buf)
    w.writerow(["学号", "题号", "题目", "批改状态", "是否完整", "锚点已知", "锚点满分",
                "正文已知", "正文满分", "交互分", "交互满分", "已知分", "合计", "满分",
                "缺项数", "提交时间", "复核结论", "待处理", "交互评语", "交互标签"])
    for r in rows:
        if not r.get("sub_ts"):
            continue
        if r["kind"] != "interactive":
            score = library_review.student_score(aid, r["student_id"], r["question_id"], r["revision_id"])
            total = score["score"] if score else ""
            w.writerow([r["external_id"], r["code"], r["title"], "graded" if score else "pending_assignment_review",
                        "是" if score else "否", "", "", "", "", "", "", total, total, r["points"], "",
                        _fmt_ts(r["sub_ts"]), "", "", "", ""])
            continue
        fin = grading_mod.compute_final(r["attempt_id"], include_items=False)
        anchor = (fin.get("anchor") or {}).get("known")
        body = (fin.get("body") or {}).get("known")
        inter = (fin.get("interaction") or {}).get("points")
        g = work_store.get_grade(r["attempt_id"]) or {}
        rev_review = work_store.get_teacher_review(fin.get("revision_id") or "") or {}
        w.writerow([r.get("external_id"), r.get("code"), r.get("title"),
                    fin.get("status") or "pending", "是" if fin.get("complete") else "否",
                    "" if anchor is None else round(anchor, 1),
                    "" if (fin.get("anchor") or {}).get("max") is None else round((fin.get("anchor") or {}).get("max"), 1),
                    "" if body is None else round(body, 1),
                    "" if (fin.get("body") or {}).get("max") is None else round((fin.get("body") or {}).get("max"), 1),
                    "" if inter is None else round(inter, 1),
                    "" if (fin.get("interaction") or {}).get("max") is None else round((fin.get("interaction") or {}).get("max"), 1),
                    "" if fin.get("known") is None else round(fin.get("known"), 1),
                    "" if fin.get("total") is None else round(fin.get("total"), 1),
                    fin.get("possible") if fin.get("possible") is not None else 10,
                    len(r.get("missing") or []),
                    _fmt_ts(r.get("sub_ts")),
                    fin.get("review_status") or rev_review.get("status") or "",
                    "；".join(fin.get("reasons") or []),
                    g.get("interaction_comment", ""),
                    "、".join(g.get("interaction_tags") or [])])
    body = "\ufeff" + buf.getvalue()
    return Response(body, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=scores_%s.csv" % aid})


@app.post("/api/teacher/attempts/<aid>/grade")
def api_grade(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    rev, err = _revision_guard(aid, body)
    if err:
        return err
    raw = body.get("points")
    pts = _finite_number(raw, None)
    if raw not in (None, "") and pts is None:
        return jsonify({"ok": False, "error": "分数必须是有限数字"}), 400
    work_store.set_grade(aid, pts, (body.get("comment") or "").strip(),
                         _teacher_name())
    work_store.log_event(aid, "GRADE", {"points": pts})
    return jsonify({"ok": True, "points": pts})
