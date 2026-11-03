# -*- coding: utf-8 -*-
"""Math for AI · 题目库（按章节组织 + AI 出题）。

启动：  python platform/app.py            →  http://127.0.0.1:5055
自检：  python platform/smoke_test.py
"""
from __future__ import annotations

import os
import re
import sys
import threading
from pathlib import Path

from flask import (Flask, Response, abort, jsonify, redirect, render_template, request,
                   send_file, url_for)

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import chapters        # noqa: E402
import generator       # noqa: E402
import review as review_mod  # noqa: E402
import md              # noqa: E402
import store           # noqa: E402

app = Flask(__name__, template_folder=str(APP_DIR / "templates"),
            static_folder=str(APP_DIR / "static"))
app.secret_key = os.environ.get("MATH_SECRET", "dev")

store.init()
store.seed_if_empty()
store.sync_seed_meta()

DOC_ROOTS = [ROOT / "docs", ROOT / "platform"]


def _fmt_num(x):
    """展示用：浮点一律两位小数（学生填的、机器算的都一样）。"""
    if isinstance(x, bool) or x is None:
        return "—" if x is None else str(x)
    if isinstance(x, float):
        return f"{x:.2f}"
    if isinstance(x, (list, tuple)):
        return "[" + ", ".join(_fmt_num(i) for i in x) + "]"
    if isinstance(x, dict):
        if not x:
            return "—"
        return "，".join(f"{k} = {_fmt_num(v)}" for k, v in x.items())
    return str(x)


app.jinja_env.filters["fmt"] = _fmt_num


def _qs(q: dict) -> dict:
    q = dict(q)
    q["statement_html"] = md.render(q.get("statement") or "")
    q["solution_html"] = md.render(q.get("solution") or "")
    plain = q.get("statement") or ""
    plain = re.sub(r"\$\$.*?\$\$", "（公式）", plain, flags=re.S)   # 独立公式
    plain = re.sub(r"\$([^$\n]*)\$", r" \1 ", plain)              # 行内公式：去掉 $，保留式子
    plain = re.sub(r"[#*`>]", "", plain)
    plain = re.sub(r"\\[a-zA-Z]+", "", plain)                     # 残留的 latex 命令
    plain = re.sub(r"\n\s*[-•]\s*", " · ", plain)
    q["preview"] = re.sub(r"\s+", " ", plain).strip()[:120]
    return q


# ------------------------------------------------------------------ 页面
@app.context_processor
def _inject_role():
    return {"role": request.cookies.get("role") or ""}


@app.get("/mode/<name>")
def set_mode(name: str):
    """选学生版 / 教师版（只影响界面，不做鉴权）。"""
    if name not in ("student", "teacher"):
        abort(404)
    resp = redirect(request.args.get("next") or "/")
    resp.set_cookie("role", name, max_age=86400 * 30, samesite="Lax")
    return resp


@app.get("/")
def index():
    role = request.cookies.get("role")
    if role == "student":
        return _student_home()
    if role == "teacher":
        return _teacher_home()
    return render_template("mode.html")


def _teacher_home():
    cs = []
    allc = store.counts()
    for c in chapters.CHAPTERS:
        d = dict(c)
        d["counts"] = allc.get(c["code"], {"active": 0, "draft": 0, "total": 0})
        cs.append(d)
    total = sum(x["counts"]["total"] for x in cs)
    return render_template("index.html", chapters=cs, total=total,
                           papers=store.list_papers())


def _student_home():
    """学生版：只有题目，没有批改、出题、人审。"""
    groups = []
    for c in chapters.CHAPTERS:
        items = [_qs(q) for q in store.list_by_chapter(c["code"])]
        if items:
            groups.append({"code": c["code"], "cn": c.get("cn"), "questions": items})
    return render_template("student_home.html", groups=groups)


@app.get("/grading")
def grading():
    """批改总入口（只从首页进）。"""
    rows = []
    for p in store.list_papers():
        subs = work_store.paper_submissions(p["id"])
        rows.append({"paper": p, "n": len(subs),
                     "n_sub": sum(1 for r in subs if r.get("sub_ts"))})
    return render_template("grading.html", rows=rows)


@app.get("/chapters/<code>")
def chapter(code: str):
    c = chapters.get(code)
    if not c:
        abort(404)
    qs = [_qs(q) for q in store.list_by_chapter(c["code"])]
    return render_template("chapter.html", c=c, questions=qs)


@app.get("/questions/<qid>")
def question(qid: str):
    """对照视图：左学生、右教师，一屏核对。"""
    q = store.get(qid)
    if not q:
        abort(404)
    return render_template("compare.html", q=_qs(q), c=chapters.get(q["chapter"]))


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
    return render_template("question_teacher.html", q=_qs(q), c=chapters.get(q["chapter"]))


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
    return render_template("question_submissions.html", q=_qs(q), rows=rows)


@app.get("/papers")
def papers_page():
    return render_template("papers.html", papers=store.list_papers())


@app.get("/papers/<pid>")
def paper(pid: str):
    p = store.get_paper(pid)
    if not p:
        abort(404)
    qs = [_qs(q) for q in store.paper_questions(pid)]
    return render_template("paper.html", p=p, questions=qs)


@app.get("/papers/<pid>/teacher")
def paper_teacher(pid: str):
    p = store.get_paper(pid)
    if not p:
        abort(404)
    qs = [_qs(q) for q in store.paper_questions(pid)]
    return render_template("paper_teacher.html", p=p, questions=qs)

# ============================================================ 作答层
import json  # noqa: E402

import ai_helper          # noqa: E402
import ai_review          # noqa: E402
import anchors as anchor_mod   # noqa: E402
import validators         # noqa: E402
import work_store         # noqa: E402

work_store.init()


@app.get("/dev/as/<external_id>")
def dev_as(external_id: str):
    """开发用：一行 URL 直接以某个学号进入（MATH_DEV=1 才开）。"""
    if os.environ.get("MATH_DEV") != "1":
        abort(404)
    stu = work_store.ensure_student(external_id)
    resp = redirect(request.args.get("next") or "/papers/paper_l01_l03_01")
    resp.set_cookie("sid", stu["id"], max_age=86400 * 30, samesite="Lax")
    return resp


def _student():
    sid = request.cookies.get("sid")
    if not sid:
        return None
    return work_store.get_student(sid)


def _work_ctx(paper, q: dict) -> dict:
    q = _qs(q)
    return dict(paper=paper or {"id": "", "title": ""}, q=q,
                anchors=json.dumps(q.get("anchors") or [], ensure_ascii=False),
                ui=json.dumps(q.get("ui") or {}, ensure_ascii=False),
                checks=json.dumps(q.get("checks") or [], ensure_ascii=False))


@app.get("/papers/<pid>/q/<qid>")
def work_page(pid: str, qid: str):
    paper = store.get_paper(pid)
    q = store.get(qid)
    if not paper or not q:
        abort(404)
    return render_template("work.html", **_work_ctx(paper, q))


@app.get("/q/<qid>")
def work_question(qid: str):
    """散题入口：不进套题也能做。paper_id 记为空。"""
    q = store.get(qid)
    if not q:
        abort(404)
    return render_template("work.html", **_work_ctx(None, q))


@app.post("/api/enter")
def api_enter():
    body = request.get_json(force=True, silent=True) or {}
    ext = (body.get("external_id") or "").strip()
    if not ext:
        return jsonify({"ok": False, "error": "需要学号"}), 400
    stu = work_store.ensure_student(ext)
    resp = jsonify({"ok": True, "student": {"id": stu["id"], "anon": stu["anon"],
                                            "external_id": stu["external_id"]}})
    resp.set_cookie("sid", stu["id"], max_age=86400 * 180, samesite="Lax")
    return resp


@app.post("/api/attempt")
def api_attempt():
    stu = _student()
    if not stu:
        return jsonify({"ok": False, "need_student": True}), 401
    body = request.get_json(force=True, silent=True) or {}
    q = store.get(body.get("question_id") or "")
    if not q:
        return jsonify({"ok": False, "error": "没有这道题"}), 404
    a = work_store.open_attempt(stu["id"], body.get("paper_id") or "", q["id"])
    sub = work_store.get_submission(a["id"])
    return jsonify({"ok": True, "attempt": a, "submission": sub,
                    "draft": work_store.last_snapshot(a["id"]),
                    "solution_html": _qs(q)["solution_html"] if sub else "",
                    "messages": work_store.messages(a["id"]),
                    "dispositions": work_store.dispositions(a["id"]),
                    "checks": work_store.check_summary(a["id"]),
                    "student": {"id": stu["id"], "external_id": stu["external_id"]}})


@app.post("/api/attempts/<aid>/save")
def api_save(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    first = work_store.snapshot_count(aid) == 0
    snid = work_store.add_snapshot(aid, body.get("kind") or "auto",
                                   body.get("blocks") or {}, body.get("text") or "")
    if snid is not None:
        work_store.log_event(aid, "MAKE_ATTEMPT" if first else "REVISE_ANSWER",
                             {"chars": len(body.get("text") or "")})
    return jsonify({"ok": True, "snapshot": snid})


@app.post("/api/attempts/<aid>/check/<cid>")
def api_check(aid: str, cid: str):
    """跑一条三步校验：判 → 落一行 check_runs → 回结果。不拦提交。"""
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": "本题已提交"}), 400
    q = store.get(a["question_id"]) or {}
    conf = next((c for c in (q.get("checks") or []) if c.get("id") == cid), None)
    if not conf:
        return jsonify({"ok": False, "error": "没有这条校验"}), 404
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
        return jsonify({"ok": False, "error": f"这条校验的配置有问题：{exc}"}), 500
    run_id = work_store.add_check_run(aid, cid, inputs, res.get("ok"), res.get("detail", ""),
                                      (ev or {}).get("name", ""))
    work_store.log_event(aid, "CHECK_RUN", {"check_id": cid, "ok": res.get("ok")})
    summary = work_store.check_summary(aid).get(cid) or {}
    return jsonify({"ok": True, "result": res, "run_id": run_id, "runs": summary.get("n", 1)})


@app.post("/api/attempts/<aid>/ask")
def api_ask(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": "本题已提交"}), 400
    body = request.get_json(force=True, silent=True) or {}
    message = (body.get("message") or "").strip()
    if not message:
        return jsonify({"ok": False, "error": "没有提问"}), 400
    text = body.get("text") or ""
    msgs = work_store.messages(aid)
    if not any(m["role"] == "assistant" for m in msgs):
        work_store.add_snapshot(aid, "before_ai", body.get("blocks") or {}, text, force=True)
    work_store.log_event(aid, "ASK_AI", {"chars": len(message), "round": len(msgs) // 2 + 1})
    work_store.add_message(aid, "user", message)

    q = store.get(a["question_id"]) or {}
    mem = work_store.memory_for(a["student_id"])
    last_level = None
    for m in reversed(msgs):
        if m["role"] == "assistant" and m.get("level") is not None:
            last_level = m["level"]
            break
    res = ai_helper.ask(q, message, text, body.get("anchors") or {}, mem, last_level)
    mid = work_store.add_message(aid, "assistant", res["text"], {
        "level": res["level"], "model": res["model"],
        "prompt_version": res["prompt_version"], "context_hash": res["context_hash"],
        "injected_chars": res["injected_chars"], "latency_ms": res["latency_ms"]})
    work_store.log_event(aid, "AI_REPLY", {"level": res["level"], "model": res["model"],
                                           "prompt_version": res["prompt_version"],
                                           "message_id": mid})
    return jsonify({"ok": True, "reply": res["text"], "level": res["level"],
                    "model": res["model"], "message_id": mid,
                    "stub": res.get("stub", False)})


@app.post("/api/attempts/<aid>/submit")
def api_submit(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": "本题已提交"}), 400
    body = request.get_json(force=True, silent=True) or {}
    blocks = body.get("blocks") or {}
    text = body.get("text") or ""
    values = body.get("anchors") or {}
    q = store.get(a["question_id"]) or {}
    code = q.get("code") or ""
    spec = q.get("anchors") or []

    verdict = anchor_mod.validate(code, values, spec) if code else {}
    missing = [s["label"] for s in spec
               if values.get(s["key"]) in (None, "", [], {})]
    points = float(q.get("points") or 10)
    penalty = float(q.get("missing_penalty") if q.get("missing_penalty") is not None else 0.2)
    auto_score = max(0.0, points * (1 - penalty * len(missing)))

    work_store.add_snapshot(aid, "final", blocks, text, force=True)
    work_store.save_submission(aid, blocks, values, text, verdict, missing, auto_score)
    work_store.log_event(aid, "SUBMIT", {"chars": len(text), "missing": len(missing),
                                         "anchors": len(spec), "auto_score": auto_score})
    threading.Thread(target=_run_review, args=(aid,), daemon=True).start()

    ev = work_store.log_event(aid, "SCORE", {"items": len(verdict)})
    for key, r in verdict.items():
        if r.get("ok") is False:
            work_store.memory_add(a["student_id"],
                                  f"{code} 的 {key} 判定未通过：{r.get('detail','')}",
                                  "anchor_fail", ev, node=q.get("chapter", ""))

    cfg_checks = q.get("checks") or []
    ran = sum(1 for c in cfg_checks if c.get("id") in work_store.check_summary(aid))
    return jsonify({"ok": True, "verdict": verdict, "missing": missing,
                    "auto_score": auto_score, "points": points,
                    "checks_total": len(cfg_checks), "checks_ran": ran,
                    "solution_html": _qs(q)["solution_html"]})


@app.get("/api/attempts/<aid>/messages")
def api_messages(aid: str):
    return jsonify({"ok": True, "messages": work_store.messages(aid)})


def _run_review(aid: str) -> None:
    """AI 判正确性（后台线程；失败不影响提交）。"""
    try:
        a = work_store.get_attempt(aid)
        if not a:
            return
        sub = work_store.get_submission(aid)
        if not sub:
            return
        q = store.get(a["question_id"]) or {}
        res = ai_review.review(q, sub.get("text") or "", sub.get("anchors") or {},
                               sub.get("verdict") or {})
        a_score = _anchor_score(q, sub.get("verdict") or {},
                                work_store.check_summary(aid))
        total = (a_score or 0) + (res["score"] or 0)
        work_store.set_ai_review(aid, round(total, 1), res["verdict"], res["model"],
                                 res["prompt_version"], res["raw"], res["error"],
                                 anchor_score=a_score, answer_score=res["score"])
        work_store.log_event(aid, "AI_REVIEW",
                             {"ok": res["ok"], "anchor": a_score, "answer": res["score"],
                              "total": round(total, 1), "error": res["error"]})
    except Exception as e:
        try:
            work_store.set_ai_review(aid, None, {}, "error", ai_review.PROMPT_VERSION, "", str(e)[:200])
        except Exception:
            pass


def _anchor_score(question: dict, mech: dict, checks: dict | None = None):
    """锚点分：对=1、需复核=0.5、错=0，逐条平均 × 锚点满分。

    三步校验（questions.checks）也算在锚点分里：取**最后一次**运行结果；
    从没跑过 = 0 分（等同缺一项），但不影响能不能提交。
    """
    spec = question.get("anchors") or []
    conf = question.get("checks") or []
    full = float(question.get("anchor_points") if question.get("anchor_points") is not None else 4)
    n = len(spec) + len(conf)
    if n == 0:
        return None
    w = 0.0
    for s in spec:
        r = (mech or {}).get(s["key"]) or {}
        ok = r.get("ok")
        w += 1.0 if ok is True else (0.5 if ok is None else 0.0)
    for c in conf:
        r = (checks or {}).get(c["id"])
        if r is None:
            continue                      # 没跑过：0 分
        ok = r.get("ok")
        w += 1.0 if ok is True else (0.5 if ok is None else 0.0)
    return round(full * w / n, 1)


def _interaction_metrics(aid: str) -> dict:
    msgs = work_store.messages(aid)
    evs = work_store.events_of(aid)
    asks = [e for e in evs if e["type"] == "ASK_AI"]
    first_ask = asks[0]["ts"] if asks else None
    edits_after = sum(1 for e in evs
                      if e["type"] in ("REVISE_ANSWER", "MAKE_ATTEMPT")
                      and first_ask and e["ts"] > first_ask)
    disps = work_store.dispositions(aid)
    return {
        "n_ask": len(asks),
        "n_helpful": sum(1 for v in disps.values() if v == "helpful"),
        "n_not_helpful": sum(1 for v in disps.values() if v == "not_helpful"),
        "edits_after_ask": edits_after,
        "first_ask_at": first_ask,
        "levels": [m["level"] for m in msgs if m["role"] == "assistant" and m["level"] is not None],
        "n_msgs": len(msgs),
    }


@app.post("/api/teacher/attempts/<aid>/review")
def api_teacher_review(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    _run_review(aid)
    return jsonify({"ok": True, "review": work_store.get_ai_review(aid)})


@app.post("/api/teacher/papers/<pid>/review_missing")
def api_teacher_review_missing(pid: str):
    rows = work_store.paper_submissions(pid)
    todo = [r["attempt_id"] for r in rows if r.get("sub_ts") and not r.get("ai_ts")]
    done = 0
    for aid in todo[:20]:
        _run_review(aid)
        done += 1
    return jsonify({"ok": True, "reviewed": done, "remaining": max(0, len(todo) - done)})


@app.post("/api/teacher/attempts/<aid>/interaction")
def api_teacher_interaction(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    raw = body.get("points")
    try:
        pts = None if raw in (None, "") else float(raw)
    except (TypeError, ValueError):
        pts = None
    tags = body.get("tags") or []
    if not isinstance(tags, list):
        tags = []
    q = store.get(a["question_id"]) or {}
    imax = float(q.get("interaction_points") if q.get("interaction_points") is not None else 3)
    if pts is not None:
        pts = max(0.0, min(imax, pts))
    work_store.set_interaction_grade(aid, pts, (body.get("comment") or "").strip(),
                                     [str(t)[:30] for t in tags],
                                     (body.get("grader") or "").strip() or "teacher")
    work_store.log_event(aid, "GRADE_INTERACTION", {"points": pts, "tags": tags})
    return jsonify({"ok": True, "points": pts})


@app.post("/api/attempts/<aid>/dispositions")
def api_disposition(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    action = (body.get("action") or "").strip()
    if action not in ("helpful", "not_helpful"):
        return jsonify({"ok": False, "error": "action 只能是 helpful / not_helpful"}), 400
    try:
        mid = int(body.get("message_id"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "缺少 message_id"}), 400
    m = work_store.message_belongs(aid, mid)
    if not m or m["role"] != "assistant":
        return jsonify({"ok": False, "error": "这条消息不属于本题"}), 400
    work_store.set_disposition(aid, mid, action)
    work_store.log_event(aid, "ACCEPT_AI" if action == "helpful" else "REJECT_AI",
                         {"message_id": mid, "action": action})
    return jsonify({"ok": True, "message_id": mid, "action": action})


EVENT_WHITELIST = {"ACTIVITY", "IDLE_LOCK", "RESUME"}


@app.post("/api/attempts/<aid>/event")
def api_attempt_event(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    etype = (body.get("type") or "").strip()
    if etype not in EVENT_WHITELIST:
        return jsonify({"ok": False, "error": "不允许的事件类型"}), 400
    payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
    work_store.log_event(aid, etype, payload)
    return jsonify({"ok": True})


# ------------------------------------------------------------ 教师端：提交与批改
def _fmt_ts(ts) -> str:
    if not ts:
        return ""
    from datetime import datetime, timedelta, timezone
    return datetime.fromtimestamp(float(ts), timezone(timedelta(hours=8))).strftime("%m-%d %H:%M")

@app.get("/papers/<pid>/submissions")
def paper_submissions(pid: str):
    p = store.get_paper(pid)
    if not p:
        abort(404)
    rows = work_store.paper_submissions(pid)
    for r in rows:
        v = r.get("verdict") or {}
        r["n_ok"] = sum(1 for x in v.values() if x.get("ok") is True)
        r["n_bad"] = sum(1 for x in v.values() if x.get("ok") is False)
        r["n_manual"] = sum(1 for x in v.values() if x.get("ok") is None)
        r["missing_n"] = len(r.get("missing") or [])
        r["ai_max"] = (r.get("q_anchor_points") or 4) + (r.get("q_answer_points") or 3)
        r["imax"] = r.get("q_interaction_points") or 3
        r["started_fmt"] = _fmt_ts(r.get("started_at"))
        r["submitted_fmt"] = _fmt_ts(r.get("sub_ts"))
    submitted = [r for r in rows if r.get("sub_ts")]
    counts = {
        "all": len(rows),
        "submitted": len(submitted),
        "todo_ai": sum(1 for r in submitted if not r.get("ai_ts")),
        "todo_interaction": sum(1 for r in submitted if r.get("interaction_points") is None),
    }
    f = request.args.get("f") or "all"
    if f == "todo_ai":
        rows = [r for r in submitted if not r.get("ai_ts")]
    elif f == "todo_interaction":
        rows = [r for r in submitted if r.get("interaction_points") is None]
    elif f == "submitted":
        rows = submitted

    qcode = request.args.get("q") or ""
    if qcode:
        rows = [r for r in rows if r.get("code") == qcode]

    # 按题批改：找到该题第一个待批的提交
    queue_next = None
    if qcode:
        pend = [r for r in submitted if r.get("code") == qcode
                and r.get("interaction_points") is None]
        if pend:
            queue_next = pend[0]["attempt_id"]

    return render_template("submissions.html", p=p, rows=rows, counts=counts, f=f,
                           qcode=qcode, queue_next=queue_next,
                           n_submitted=len(submitted), n_total=counts["all"])


@app.get("/submissions/<aid>")
def submission_detail(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        abort(404)
    q = store.get(a["question_id"]) or {}
    sub = work_store.get_submission(aid)
    blocks = (sub or {}).get("blocks") or {}
    blocks_json = json.dumps(blocks, ensure_ascii=False).replace("</", "<\\/")
    msgs = work_store.messages(aid)
    for m in msgs:
        m["t_fmt"] = _fmt_ts(m["ts"])
    evs = work_store.events_of(aid)
    for e in evs:
        e["t_fmt"] = _fmt_ts(e["ts"])
        if e["type"] == "START_TASK":
            e["payload"] = ""      # {"paper":..., "question":...} 对批改没有意义
    metrics = _interaction_metrics(aid)
    metrics["first_ask_fmt"] = _fmt_ts(metrics.get("first_ask_at"))

    # ---- 批改队列：同一道题、已提交，按提交时间排 ----
    qcode = q.get("code") or ""
    same = [r for r in work_store.paper_submissions(a["paper_id"])
            if r.get("sub_ts") and (not qcode or r.get("code") == qcode)]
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
                              if r.get("interaction_points") is None), None),
    }
    review = work_store.get_ai_review(aid)
    anns = (review or {}).get("verdict", {}).get("annotations", []) if review else []
    ann_json = json.dumps(anns, ensure_ascii=False).replace("</", "<\\/")
    # ---- 三步校验：配置 + 全部运行记录（一次一行）----
    check_conf = {c.get("id"): c for c in (q.get("checks") or [])}
    c_runs = work_store.check_runs(aid)
    for r_ in c_runs:
        r_["t_fmt"] = _fmt_ts(r_["ts"])
        r_["title"] = (check_conf.get(r_["check_id"]) or {}).get("title", r_["check_id"])
    return render_template(
        "submission_detail.html", a=a, q=_qs(q),
        check_conf=check_conf, check_runs=c_runs,
        check_sum=work_store.check_summary(aid),
        stu=work_store.get_student(a["student_id"]) or {},
        sub=sub, grade=work_store.get_grade(aid),
        review=review, metrics=metrics, ann_json=ann_json, queue=queue,
        tags=["问得具体", "泛泛而问", "持续追问", "被 AI 带着走", "有验证意识", "直接要答案"],
        msgs=msgs, evs=evs, blocks_json=blocks_json,
        started_fmt=_fmt_ts(a.get("started_at")),
        submitted_fmt=_fmt_ts(a.get("submitted_at")))


@app.get("/papers/<pid>/export.csv")
def export_scores(pid: str):
    import csv as _csv
    import io as _io
    p = store.get_paper(pid)
    if not p:
        abort(404)
    rows = work_store.paper_submissions(pid)
    buf = _io.StringIO()
    w = _csv.writer(buf)
    w.writerow(["学号", "题号", "题目", "状态", "锚点分", "作答分", "交互分", "合计",
                "满分", "缺项数", "提交时间", "交互评语", "交互标签"])
    for r in rows:
        if not r.get("sub_ts"):
            continue
        ai = r.get("ai_score") or 0
        inter = r.get("interaction_points")
        total = (ai + inter) if inter is not None else ""
        g = work_store.get_grade(r["attempt_id"]) or {}
        w.writerow([r.get("external_id"), r.get("code"), r.get("title"), "已提交",
                    "" if r.get("anchor_score") is None else round(r["anchor_score"], 1),
                    "" if r.get("answer_score") is None else round(r["answer_score"], 1),
                    "" if inter is None else round(inter, 1),
                    total, r.get("points") or 10, len(r.get("missing") or []),
                    _fmt_ts(r.get("sub_ts")),
                    g.get("interaction_comment", ""),
                    "、".join(g.get("interaction_tags") or [])])
    body = "\ufeff" + buf.getvalue()
    return Response(body, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=scores_%s.csv" % pid})


@app.post("/api/teacher/attempts/<aid>/grade")
def api_grade(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    raw = body.get("points")
    try:
        pts = None if raw in (None, "") else float(raw)
    except (TypeError, ValueError):
        pts = None
    work_store.set_grade(aid, pts, (body.get("comment") or "").strip(),
                         (body.get("grader") or "").strip() or "teacher")
    work_store.log_event(aid, "GRADE", {"points": pts})
    return jsonify({"ok": True, "points": pts})




@app.get("/generate")
def generate_page():
    code = request.args.get("chapter") or (chapters.CHAPTERS[0]["code"] if chapters.CHAPTERS else "")
    return render_template("generate.html", chapters=chapters.CHAPTERS,
                           c=chapters.get(code), has_key=bool(generator._env_key()))


@app.get("/questions/new")
def new_question():
    code = request.args.get("chapter") or (chapters.CHAPTERS[0]["code"] if chapters.CHAPTERS else "")
    return render_template("new_question.html", chapters=chapters.CHAPTERS, c=chapters.get(code))


# ------------------------------------------------------------------ API
@app.post("/api/generate")
def api_generate():
    body = request.get_json(silent=True) or {}
    code = (body.get("chapter") or "").strip()
    ch = chapters.get(code)
    if not ch:
        return jsonify({"error": "章节不存在"}), 400
    try:
        r = generator.generate(code, body.get("topic") or "", body.get("difficulty") or "",
                               body.get("judgment") or "", body.get("cognitive") or "",
                               body.get("notes") or "")
    except Exception as e:
        return jsonify({"error": type(e).__name__ + ": " + str(e)}), 500
    q = r["question"]
    store.log_gen(code, body.get("topic") or "", r["model"], not r["stub"], r.get("log") or "")
    return jsonify({"ok": True, "stub": r["stub"], "model": r["model"], "question": q,
                    "statement_html": md.render(q.get("statement") or "")})


@app.post("/api/questions")
def api_create():
    body = request.get_json(silent=True) or {}
    code = (body.get("chapter") or "").strip()
    if not chapters.get(code):
        return jsonify({"error": "章节不存在"}), 400
    q = body.get("question") or {}
    title = (q.get("title") or "").strip()
    stmt = (q.get("statement") or "").strip()
    if not title or not stmt:
        return jsonify({"error": "标题和题面不能为空"}), 400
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
    ok = store.set_status(qid, body.get("status") or "")
    if not ok:
        return jsonify({"error": "状态非法或题目不存在"}), 400
    return jsonify({"ok": True, "status": body.get("status")})


@app.post("/api/questions/<qid>/delete")
def api_delete(qid: str):
    if not store.delete(qid):
        return jsonify({"error": "题目不存在"}), 404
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


# ------------------------------------------------------------------ 产线人审
@app.get("/gen/review")
def gen_review_list():
    got = review_mod.list_artifacts()
    return render_template("gen_review_list.html", items=got["items"], hidden=got["hidden"])


@app.get("/gen/review/<name>")
def gen_review_page(name: str):
    d = review_mod.load(name)
    if not d:
        abort(404)
    d["_name"] = name
    vm = review_mod.analyze(d)
    q = dict(vm["question"])
    q["statement_html"] = md.render(q.get("statement") or "")
    q["solution_html"] = md.render(q.get("solution") or "")
    vm["question"] = q
    return render_template("gen_review.html", vm=vm, q=q, name=name)


@app.post("/api/gen/review/<name>")
def api_gen_review(name: str):
    body = request.get_json(force=True, silent=True) or {}
    status = body.get("status")
    if status not in ("approved", "rejected"):
        return jsonify({"ok": False, "error": "status 只能是 approved / rejected"}), 400
    note = (body.get("note") or "").strip()[:500]
    if status == "rejected" and not note:
        return jsonify({"ok": False, "error": "打回要写理由"}), 400
    import time as _time
    payload = {"status": status, "checks": body.get("checks") or [], "note": note, "ts": _time.time()}
    if not review_mod.save_review(name, payload):
        return jsonify({"ok": False, "error": "产物不存在"}), 404
    if status == "approved":
        got = review_mod.import_artifact(name)
        if not got.get("ok"):
            return jsonify({"ok": False, "error": got.get("error") or "入库失败"}), 500
        return jsonify({"ok": True, "qid": got["qid"], "already": got.get("already", False)})
    return jsonify({"ok": True})


# ------------------------------------------------------------------ 文档兜底（GET/POST 都收）
def _safe_doc(rel: str):
    rel = (rel or "").strip().lstrip("/").replace(chr(92), "/")
    if ".." in rel.split("/"):
        return None
    for root in DOC_ROOTS:
        p = (root / rel).resolve()
        try:
            p.relative_to(root.resolve())
        except ValueError:
            continue
        if p.exists() and p.is_file():
            return p
    return None


@app.route("/docs", methods=["GET", "POST"])
def docs_index():
    items = []
    for root in DOC_ROOTS:
        if not root.exists():
            continue
        for f in sorted(root.rglob("*.md")):
            items.append({"rel": f.relative_to(ROOT).as_posix(), "name": f.stem,
                          "size": f.stat().st_size})
    return render_template("docs_index.html", items=items)


@app.route("/docs/<path:rel>", methods=["GET", "POST"])
def docs_page(rel: str):
    f = _safe_doc(rel) or _safe_doc("docs/" + rel) or _safe_doc("platform/" + rel)
    if not f:
        return ("没有这个文档", 404)
    return render_template("docs_page.html", title=f.stem, rel=rel,
                           body=md.render(f.read_text(encoding="utf-8")))


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "chapters": [c["code"] for c in chapters.CHAPTERS],
                    "questions": store.counts(), "db": str(store.DB),
                    "model": generator.MODEL, "has_key": bool(generator._env_key())})


def main():
    app.run(host="127.0.0.1", port=int(os.environ.get("MATH_PORT", "5055")), debug=False)


if __name__ == "__main__":
    main()
