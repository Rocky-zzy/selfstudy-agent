"""Generation requests, streaming, drafting and final save."""
from __future__ import annotations

import contextvars
import json
import queue
import threading
import time
from functools import wraps

import ai_helper
import ai_presets
import chapters
import i18n
import md
import pipeline
import rubric_authoring
import store
import work_store
from flask import (
    Response,
    abort,
    copy_current_request_context,
    jsonify,
    render_template,
    request,
    url_for,
)
from web_runtime import _qs, app, report_error


@app.get("/generate")
def generate_page():
    parent_id = (request.args.get("parent") or "").strip()
    followup_parent = store.get(parent_id) if parent_id else None
    if parent_id and not followup_parent:
        abort(404)
    tree = [{"code": c["code"], "cn": c.get("cn") or c["code"],
             "summary": c.get("summary") or "",
             "nodes": [{"id": n["id"], "title": n["title"]} for n in c.get("nodes") or []]}
            for c in chapters.CHAPTERS]
    themes = []
    links = []
    try:
        for t in pipeline.themes():
            nodes = []
            for lec, nid in t.get("path") or []:
                n = chapters.node(lec, nid)
                if n:
                    nodes.append({"lecture": lec, "id": nid, "title": n["title"],
                                  "lec_cn": (chapters.get(lec) or {}).get("cn", lec)})
            themes.append({"id": t["id"], "title": t["title"], "goal": t.get("goal") or "",
                           "hooks": t.get("hooks") or [], "nodes": nodes,
                           "recommendations": t.get("recommendations") or []})
        links = [[pipeline.qkey(a), pipeline.qkey(b)] for a, b in pipeline.selection_links()]
    except ValueError:
        themes = []
    tai = work_store.get_teacher_ai()
    tp = ai_presets.find_by_base(tai.get("base_url") or "") if tai else None
    return render_template("generate.html", chapters=chapters.CHAPTERS, tree=tree,
                           themes=themes, links=links, rules=pipeline.RULES,
                           followup_parent=_qs(followup_parent) if followup_parent else None,
                           student_actions=pipeline.STUDENT_ACTIONS,
                           rules_en=pipeline.RULES_EN, has_key=bool(ai_helper._key()),
                           preselect=(request.args.get("chapter") or "").strip().upper(),
                           teacher_ai=tai, teacher_preset=tp,
                           platform_model=ai_helper.MODEL,
                           gen_lang="en")


@app.get("/api/gen/drafts")
def api_gen_drafts():
    """列出可续出的草稿（未结束、未入库），最近保存的在前。"""
    out = []
    for did, d in pipeline.list_open_drafts(10):
        q = d.get("question") or {}
        out.append({
            "id": did,
            "title": q.get("title") or "",
            "intent": (d.get("intent") or "").strip()[:160],
            "mode": d.get("mode") or "single",
            "chapter": d.get("chapter") or "",
            "stage": _draft_stage(d),
            "ts": d.get("ts") or 0,
        })
    return jsonify({"ok": True, "drafts": out})


def _draft_stage(d: dict) -> str:
    """A=题面阶段；B=锚点阶段；C=校验阶段。靠草稿里已有的键推断。"""
    q = d.get("question") or {}
    if not q.get("anchors"):
        return "A"
    if "checks" not in q:
        return "B"
    return "C"


@app.post("/api/gen/render")
def api_gen_render():
    """把出题编辑器里的 Markdown/LaTeX 片段渲染成 HTML（只给教师端预览用）。"""
    body = request.get_json(silent=True) or {}
    texts = body.get("texts") or []
    if not isinstance(texts, list) or len(texts) > 20:
        return jsonify({"error": i18n.t("一次最多预览 20 段")}), 400
    if any(len(str(t or "")) > 20000 for t in texts):
        return jsonify({"error": i18n.t("单段太长")}), 400
    return jsonify({"ok": True, "htmls": [md.render(str(t or ""), draft_prose=True) for t in texts]})


@app.get("/api/gen/draft/<did>/resume")
def api_gen_resume(did: str):
    """恢复一份未结束的草稿：返回前端渲染三步所需的全部数据与原表单输入。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    if d.get("closed") or (d.get("imported") or {}).get("qid"):
        return jsonify({"ok": False, "closed": True,
                        "error": i18n.t("这份草稿已经结束或已入库，不能再续出")}), 410
    q = d.get("question") or {}
    if pipeline.normalize_question_shapes(q):
        d["question"] = q
        pipeline.save_draft(did, d)
    try:
        issues = _draft_issues(d, q)
    except Exception as exc:
        issues = ["草稿检查跑不通：" + str(exc)[:120]]
    out = {
        "ok": True,
        "id": did,
        "stage": _draft_stage(d),
        "question": q,
        "anchors": q.get("anchors") or [],
        "checks": q.get("checks") or [],
        "issues": issues,
        "statement_html": md.render(q.get("statement") or "", draft_prose=True),
        "solution_html": md.render(q.get("solution") or "", draft_prose=True),
        "ts": d.get("ts") or 0,
        "brief": {
            "mode": d.get("mode") or "single",
            "chapter": d.get("chapter") or "",
            "nodes": d.get("nodes") or [],
            "theme": d.get("theme") or "",
            "intent": d.get("intent") or "",
            "rules": d.get("rules") or [],
            "ref": d.get("ref") or "",
            "judgment": d.get("judgment") or "",
            "cognitive": d.get("cognitive") or "",
            "action": d.get("action") or "",
            "lang": d.get("lang") or "zh",
        },
    }
    out.update(_draft_extra(d))
    return jsonify(out)


@app.get("/questions/new")
def new_question():
    code = request.args.get("chapter") or (chapters.CHAPTERS[0]["code"] if chapters.CHAPTERS else "")
    return render_template("new_question.html", chapters=chapters.CHAPTERS, c=chapters.get(code))


# ------------------------------------------------------------------ API
def _fail(e: Exception):
    reference = report_error(e)
    message = "Generation failed. Please retry." if i18n.language() == "en" else "出题失败，请重试。"
    return jsonify(error=f"{message} ({reference})", error_id=reference), 500


def _pick(body: dict) -> tuple[str, list, str, list]:
    chapter = (body.get("chapter") or "").strip()
    nodes = [str(n).strip() for n in (body.get("nodes") or []) if str(n).strip()]
    intent = (body.get("intent") or "").strip()
    rules = [r for r in (body.get("rules") or []) if r in pipeline.RULES]
    return chapter, nodes, intent, rules


def stream_generation(stage):
    """Let the browser opt in to stage events while keeping the JSON API intact."""
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if request.headers.get("Accept") != "application/x-ndjson":
                return view(*args, **kwargs)
            request.get_json(silent=True)
            events = queue.Queue()
            context = contextvars.copy_context()

            @copy_current_request_context
            def run():
                token = pipeline.PROGRESS.set(lambda name, percent: events.put(
                    {"event": "progress", "stage": name, "percent": percent}))
                try:
                    pipeline.report_progress(stage, 12)
                    response = app.make_response(view(*args, **kwargs))
                    events.put({"event": "result", "status": response.status_code,
                                "data": response.get_json(silent=True) or {}})
                except Exception as exc:
                    response, status = _fail(exc)
                    events.put({"event": "result", "status": status, "data": response.get_json()})
                finally:
                    pipeline.PROGRESS.reset(token)

            def stream():
                yield json.dumps({"event": "progress", "stage": "prepare", "percent": 3}) + "\n"
                threading.Thread(target=context.run, args=(run,), daemon=True).start()
                while True:
                    try:
                        event = events.get(timeout=8)
                    except queue.Empty:
                        event = {"event": "heartbeat"}
                    yield json.dumps(event, ensure_ascii=False) + "\n"
                    if event["event"] == "result":
                        return

            return Response(stream(), mimetype="application/x-ndjson",
                            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
        return wrapped
    return decorate


@app.post("/api/gen/draft")
@stream_generation("draft")
def api_gen_draft():
    body = request.get_json(silent=True) or {}
    mode = (body.get("mode") or "single").strip()
    lang = (body.get("lang") or "").strip().lower()
    if lang not in ("en", "zh"):
        lang = "en" if i18n.EN else "zh"
    pipeline.set_lang(lang)
    intent = (body.get("intent") or "").strip()
    rules = [r for r in (body.get("rules") or []) if r in pipeline.RULES]
    ref = (body.get("ref") or "").strip()
    action = body.get("action") or ""
    if not isinstance(action, str) or (action and action not in pipeline.STUDENT_ACTIONS):
        return jsonify({"error": i18n.t("请选择有效的学生主要任务")}), 400
    if not intent and not action:
        return jsonify({"error": i18n.t("先写一句：想让学生判断什么")}), 400

    if mode == "composite":
        theme_id = (body.get("theme") or "").strip()
        if not theme_id:
            return jsonify({"error": i18n.t("先选一条复习主线")}), 400
        try:
            pairs = pipeline.parse_nodes(body.get("nodes") or [])
            t = pipeline.theme(theme_id)
            q = pipeline.stage_draft_composite(theme_id, pairs, intent, rules, ref,
                                               judgment=(body.get("judgment") or "").strip(),
                                               cognitive=(body.get("cognitive") or "").strip(), action=action)
            q, review, issues = pipeline.self_review_composite(q, theme_id, pairs, rules, action=action)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        except Exception as e:
            return _fail(e)
        probs = pipeline.review_problems(review)
        if probs:
            return jsonify({"error": i18n.t("综合题复核连着改了 3 轮还没过，这一版已经丢掉（没进草稿、没入库）。"
                                     "换个说法或换一条主线再试。问题示例：") + probs[0]}), 400
        pipeline.report_progress("save", 92)
        did = pipeline.new_draft({
            "prompt_version": pipeline.PROMPT_VERSION,
            "mode": "composite", "theme": theme_id, "theme_title": t.get("title"),
            "chapter": "MIX", "nodes": [pipeline.qkey(p) for p in pairs],
            "intent": intent, "rules": rules, "ref": ref,
            "judgment": (body.get("judgment") or "").strip(),
            "cognitive": (body.get("cognitive") or "").strip(),
            "action": action,
            "model": pipeline.current_model(), "lang": lang,
            "question": q, "auto_review": review})
        draft = pipeline.load_draft(did) or {"question": q, "mode": "composite"}
        return jsonify({"ok": True, "id": did, "mode": "composite", "question": q,
                        "auto_review": review,
                        "issues": _issues_full(draft, q, issues),
                        "unmet": pipeline.check_rules(q, rules),
                        "theme": {"id": theme_id,
                                                   "title": t.get("title"), "goal": t.get("goal")},
                        "statement_html": md.render(q.get("statement") or "", draft_prose=True),
                        "solution_html": md.render(q.get("solution") or "", draft_prose=True)})

    chapter, nodes, intent, rules = _pick(body)
    if not nodes:
        return jsonify({"error": i18n.t("至少勾一个知识点")}), 400
    try:
        titles = pipeline.node_titles(chapter, nodes)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    try:
        q = pipeline.stage_draft(chapter, nodes, intent, titles, rules, ref,
                                 judgment=(body.get("judgment") or "").strip(),
                                 cognitive=(body.get("cognitive") or "").strip(), action=action)
        q, review, issues = pipeline.self_review(q, rules, action=action)
    except Exception as e:
        return _fail(e)
    probs = pipeline.review_problems(review)
    if probs:
        return jsonify({"error": i18n.t("复核连着自动改了 3 轮还有数学问题，这一版已经丢掉（没进草稿、没入库）。"
                                 "换个说法再生成一次。问题示例：") + probs[0]}), 400
    pipeline.report_progress("save", 92)
    did = pipeline.new_draft({
        "prompt_version": pipeline.PROMPT_VERSION,
        "mode": "single",
        "chapter": chapter, "nodes": nodes, "intent": intent, "rules": rules, "ref": ref,
        "judgment": (body.get("judgment") or "").strip(),
        "cognitive": (body.get("cognitive") or "").strip(),
        "action": action,
        "model": pipeline.current_model(), "lang": lang,
        "question": q, "auto_review": review})
    draft = pipeline.load_draft(did) or {"question": q, "mode": "single"}
    return jsonify({"ok": True, "id": did, "mode": "single", "question": q,
                    "auto_review": review,
                    "issues": _issues_full(draft, q, issues),
                    "unmet": pipeline.check_rules(q, rules),
                    "statement_html": md.render(q.get("statement") or "", draft_prose=True),
                    "solution_html": md.render(q.get("solution") or "", draft_prose=True)})


def _saved_draft_rules(d: dict, q: dict) -> list[str]:
    return pipeline.check_rules(q, d.get("rules") or [],
                                legacy_counterexample=d.get("prompt_version") != pipeline.PROMPT_VERSION)


def _draft_issues(d: dict, q: dict) -> list[str]:
    """A/B/C/D 里能不用模型就算的检查；手改后和入库前都跑这一份。"""
    pipeline.normalize_question_shapes(q)
    anchors = q.get("anchors") or []
    issues = []
    try:
        issues += pipeline.check_draft(
            q, pipeline.anchor_ctx(anchors),
            lo=120 if d.get("mode") == "composite" else 80,
            hi=800 if d.get("mode") == "composite" else 600)
    except Exception as exc:
        issues.append("题面/解答检查跑不通：" + str(exc)[:120])
    issues += _saved_draft_rules(d, q)
    issues += pipeline.check_anchors(anchors)
    issues += pipeline.check_checks(q.get("checks") or [], anchors)
    if d.get("mode") == "composite":
        try:
            issues += pipeline.check_composite(q, d.get("theme") or "",
                                               pipeline.parse_nodes(d.get("nodes") or []),
                                               require_connected=d.get("prompt_version") == pipeline.PROMPT_VERSION)
        except Exception as exc:
            issues.append("综合题检查跑不通：" + str(exc)[:120])
    return issues


def _issues_full(d: dict, q: dict, extra: list[str] | None = None) -> list[str]:
    """整题检查：每一步生成/编辑后都按当前完整草稿重算，避免残留旧警告。"""
    out = list(extra or [])
    try:
        out += _draft_issues(d, q)
    except Exception as exc:
        out.append("整题检查跑不通：" + str(exc)[:120])
    return list(dict.fromkeys(out))


def _draft_extra(d: dict) -> dict:
    """重来/改稿的响应也要带 mode + theme，否则前端会丢掉综合题的桥接卡片。"""
    out = {"mode": d.get("mode") or "single", "auto_review": d.get("auto_review")}
    if out["mode"] == "composite":
        try:
            t = pipeline.theme(d.get("theme") or "")
            out["theme"] = {"id": t.get("id"), "title": t.get("title"), "goal": t.get("goal")}
        except ValueError:
            out["theme"] = {"id": d.get("theme"), "title": d.get("theme_title") or "", "goal": ""}
    return out


def _brief_from(body: dict) -> dict:
    """表单里的「这一轮要求」：给了就以新的为准，没给的沿用草稿。"""
    brief = {}
    for k in ("mode", "chapter", "theme", "intent", "ref", "judgment", "cognitive", "action"):
        if k in body and body.get(k) is not None:
            brief[k] = str(body.get(k)).strip()
    if body.get("lang") in ("en", "zh"):
        brief["lang"] = body["lang"]
    if "nodes" in body:
        brief["nodes"] = [str(n).strip() for n in (body.get("nodes") or []) if str(n).strip()]
    if "rules" in body:
        brief["rules"] = [r for r in (body.get("rules") or []) if r in pipeline.RULES]
    return brief


def _apply_brief(d: dict, brief: dict) -> None:
    """把新要求落到草稿上，旧的一份进 briefs 历史（这一轮改过什么，事后能查）。"""
    keep = ("mode", "chapter", "nodes", "theme", "intent", "rules", "ref", "action", "judgment", "cognitive", "lang")
    snap = {k: d.get(k) for k in keep}
    if any(brief.get(k) is not None and brief.get(k) != snap.get(k) for k in keep):
        d.setdefault("briefs", []).append(dict(ts=time.time(), **snap))
        d["briefs"] = d["briefs"][-10:]
    for k, v in brief.items():
        if v is not None:
            d[k] = v
    if d.get("mode") == "composite":
        d["chapter"] = "MIX"
        d["theme_title"] = pipeline.theme(d["theme"])["title"]
    else:
        d.pop("theme", None)
        d.pop("theme_title", None)


def _rebuild_steps(d: dict, q: dict) -> tuple[dict, list[str]]:
    """Regenerate anchors + checks for a freshly changed question, with shape normalization."""
    composite = d.get("mode") == "composite"
    q.pop("anchors", None)
    q.pop("checks", None)
    pipeline.report_progress("anchors", 73)
    anchors = pipeline.normalize_anchors(pipeline.stage_anchors(q))
    q["anchors"] = anchors
    pipeline.report_progress("checks", 85)
    checks = pipeline.normalize_checks(
        pipeline.stage_checks(q, anchors, composite=composite))
    q["checks"] = checks
    issues = pipeline.check_anchors(anchors) + pipeline.check_checks(checks, anchors)
    return q, issues


def _redraft_response(did: str, brief: dict):
    """同一轮里重出题面：带上一版 + 这次改了什么 + 这一轮的修改意见。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    old = d.get("question") or {}
    note = pipeline._brief_note(d, brief)
    mode = (brief.get("mode") or d.get("mode") or "single")
    action = brief.get("action", d.get("action")) or ""
    if action and action not in pipeline.STUDENT_ACTIONS:
        return jsonify({"error": i18n.t("请选择有效的学生主要任务")}), 400
    if "lang" in brief:
        pipeline.set_lang(brief["lang"])
    rules = [r for r in (brief.get("rules") if brief.get("rules") is not None
                         else d.get("rules") or []) if r in pipeline.RULES]
    try:
        q = pipeline.redraft(d, brief)
        if mode == "composite":
            pairs = pipeline.parse_nodes(brief.get("nodes") or d.get("nodes") or [])
            q, review, issues = pipeline.self_review_composite(
                q, brief.get("theme") or d.get("theme"), pairs, rules, action=action)
        else:
            q, review, issues = pipeline.self_review(q, rules, action=action)
    except pipeline.Impossible as exc:
        return jsonify({"ok": False, "impossible": True,
                        "error": i18n.t("这条要求做不到：") + str(exc)}), 422
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return _fail(exc)
    probs = pipeline.review_problems(review)
    if probs:
        return jsonify({"error": i18n.t("复核连着改了 3 轮还有数学问题，这一版丢掉了（草稿还是上一版）。"
                                 "问题示例：") + probs[0]}), 400
    d.setdefault("versions", []).append({
        "ts": time.time(), "title": old.get("title"),
        "statement": (old.get("statement") or "")[:300], "changed": note})
    d["versions"] = d["versions"][-8:]
    _apply_brief(d, brief)
    d["prompt_version"] = pipeline.PROMPT_VERSION
    if note:
        d["revisions"] = (d.get("revisions") or []) + ["（改了要求）" + note.replace("\n", " ")[:160]]
    q.pop("anchors", None)
    q.pop("checks", None)
    steps_state = "cleared"
    step_issues = []
    try:
        q, step_issues = _rebuild_steps(d, q)
        steps_state = "regenerated"
    except Exception as exc:
        q.pop("anchors", None)
        q.pop("checks", None)
        step_issues = ["自动重生成锚点/校验失败：" + str(exc)[:120]]
    issues = list(issues or []) + list(step_issues or [])
    d["question"] = q
    d["auto_review"] = review
    pipeline.report_progress("save", 94)
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "id": did, "question": q,
                    "issues": _issues_full(d, q, issues),
                    "anchors": q.get("anchors") or [],
                    "checks": q.get("checks") or [],
                    "steps": steps_state,
                    "unmet": pipeline.check_rules(q, rules),
                    **_draft_extra(d),
                    "statement_html": md.render(q.get("statement") or "", draft_prose=True),
                    "solution_html": md.render(q.get("solution") or "", draft_prose=True)})


@app.post("/api/gen/draft/<did>/regenerate")
@stream_generation("draft")
def api_gen_regenerate(did: str):
    """老师在表单里改了知识点 / 要求，点「按现在的选择重出」：同一轮，按新要求覆盖。"""
    body = request.get_json(silent=True) or {}
    return _redraft_response(did, _brief_from(body))


@app.post("/api/gen/draft/<did>/restate")
@stream_generation("draft")
def api_gen_restate(did: str):
    """要求不变，换一版（不吃表单：防止把表单里没提交的旧值混进来）。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    d["revisions"] = (d.get("revisions") or []) + ["要求没变，换一版（别和上一版一样）"]
    pipeline.save_draft(did, d)
    return _redraft_response(did, {})


@app.post("/api/gen/draft/<did>/close")
def api_gen_close(did: str):
    """结束这一轮：草稿留档，但不再当作当前会话。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    d["closed"] = True
    d["closed_at"] = time.time()
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "id": did})


@app.post("/api/gen/draft/<did>/revise")
def api_gen_revise(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": i18n.t("写一句要改什么")}), 400
    q = d.get("question") or {}
    rules = d.get("rules") or []
    action = d.get("action") or ""
    try:
        if d.get("mode") == "composite":
            pairs = pipeline.parse_nodes(d["nodes"])
            q = pipeline.revise_composite(q, d["theme"], pairs,
                                          [f"老师的修改意见：{instruction}"], action=action, rules=rules)
            issues = (pipeline.check_draft(q, lo=120, hi=800)
                      + _saved_draft_rules(d, q)
                      + pipeline.check_composite(q, d["theme"], pairs,
                                                 require_connected=d.get("prompt_version") == pipeline.PROMPT_VERSION))
            if issues:
                return jsonify({"error": i18n.t("按这条改完没过检查，已经保留原来那版。原因：") + issues[0],
                                "issues": issues}), 400
        else:
            q, issues = pipeline.revise_by_instruction(q, instruction, rules, action=action)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return _fail(e)
    d["question"] = q
    d.pop("auto_review", None)
    d["revisions"] = (d.get("revisions") or []) + [instruction[:200]]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "id": did, "question": q,
                    "issues": _issues_full(d, q, issues), **_draft_extra(d),
                    "statement_html": md.render(q.get("statement") or "", draft_prose=True),
                    "solution_html": md.render(q.get("solution") or "", draft_prose=True)})


_DRAFT_LOCKS: dict[str, threading.Lock] = {}
_DRAFT_LOCKS_GUARD = threading.Lock()


def _draft_lock(did: str) -> threading.Lock:
    """同一份草稿同一时刻只允许一个入库请求（防双击两次建两道题）。"""
    with _DRAFT_LOCKS_GUARD:
        return _DRAFT_LOCKS.setdefault(did, threading.Lock())


@app.post("/api/gen/draft/<did>/save")
@stream_generation("rubric")
def api_gen_save(did: str):
    lock = _draft_lock(did)
    if not lock.acquire(timeout=40):
        return jsonify({"error": i18n.t("上一次入库还没结束，等几秒再点一次")}), 409
    try:
        return _save_locked(did)
    finally:
        lock.release()


def _save_locked(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    if not anchors:
        return jsonify({"error": i18n.t("还没有锚点，入库后学生交的东西没法判")}), 400
    sha = pipeline.content_sha(q)
    prev = d.get("imported") or {}
    if prev.get("qid") and prev.get("sha") == sha and store.get(prev["qid"]):
        d["closed"] = True
        d["closed_at"] = time.time()
        pipeline.save_draft(did, d)
        return jsonify({"ok": True, "id": prev["qid"], "already": True,
                        "url": url_for("question", qid=prev["qid"])})
    same = store.find_by_sha(sha)
    if same:
        d["imported"] = {"qid": same, "sha": sha, "ts": time.time()}
        d["closed"] = True
        d["closed_at"] = time.time()
        pipeline.save_draft(did, d)
        return jsonify({"ok": True, "id": same, "already": True,
                        "url": url_for("question", qid=same)})
    bad = pipeline.check_draft(q, pipeline.anchor_ctx(anchors),
                               lo=120 if d.get("mode") == "composite" else 80,
                               hi=800 if d.get("mode") == "composite" else 600) + \
        pipeline.check_anchors(anchors) + \
        _saved_draft_rules(d, q) + \
        pipeline.check_checks(q.get("checks") or [], anchors)
    if d.get("mode") == "composite":
        try:
            bad += pipeline.check_composite(q, d["theme"], pipeline.parse_nodes(d["nodes"]),
                                            require_connected=d.get("prompt_version") == pipeline.PROMPT_VERSION)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
    if bad:
        return jsonify({"error": i18n.t("入库前复检没过，先回去改题面或重生成：") + "；".join(bad[:3]),
                        "issues": bad}), 400
    language = rubric_authoring.content_language({"design": {"authoring_language": d.get("lang")}, **q})
    pipeline.set_lang(language)
    try:
        meta = pipeline.stage_meta(q, anchors, q.get("checks") or [], d["chapter"], d["nodes"],
                                   action=d.get("action") or "")
    except Exception as e:
        return _fail(e)
    reqs = [r.get("text") if isinstance(r, dict) else str(r) for r in (meta.get("requirements") or [])]
    maps = [(r.get("text"), r.get("maps_to")) for r in (meta.get("requirements") or []) if isinstance(r, dict)]
    design = dict(meta.get("design") or {})
    design.update({"nodes": d["nodes"], "maps_to": maps, "rules": d.get("rules") or [],
                   "artifact": did, "authoring_language": language})
    rubric_warning = ""
    pipeline.report_progress("rubric", 81)
    try:
        rows, manual = rubric_authoring.suggested(
            q | {"requirements": reqs, "design": design}, 3, interactive=True)
        design["library_rubric"] = rubric_authoring.interactive_table(q.get("title", ""), "", rows, manual)
    except Exception:
        app.logger.warning("Could not generate a grading rubric for draft %s", did)
        rubric_warning = i18n.t("题目已存入草稿箱。评分标准暂未生成，可在题库重试。")
    def _pts(v):
        try:
            fv = float(v)
            return int(fv) if fv.is_integer() else fv
        except (TypeError, ValueError):
            return None

    scoring = [{"maps_to": r.get("maps_to"), "points": _pts(r.get("points")), "text": r.get("text")}
               for r in (meta.get("requirements") or [])
               if isinstance(r, dict) and _pts(r.get("points")) is not None]
    if scoring:
        design["scoring"] = scoring
    if d.get("mode") == "composite":
        design.update({"mode": "composite", "theme": d.get("theme"),
                       "theme_title": d.get("theme_title"),
                       "integration": q.get("integration") or {}})
    if d.get("judgment"):
        design["judgment"] = d["judgment"]
    if d.get("cognitive"):
        design["cognitive"] = d["cognitive"]
    if d.get("action"):
        design["student_action"] = d["action"]
    qid = store.create(
        chapter=d["chapter"], title=q.get("title") or "(无标题)",
        statement=q.get("statement") or "", requirements=reqs,
        solution=q.get("solution") or "", design=design, source="pipeline",
        model=d.get("model") or ai_helper.MODEL, status="draft", delivery=q.get("delivery") or "",
        anchors=anchors, checks=q.get("checks") or [], ui=meta.get("ui") or {},
        content_sha=sha)
    d["imported"] = {"qid": qid, "sha": sha, "ts": time.time()}
    d["closed"] = True
    d["closed_at"] = time.time()
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "id": qid, "url": url_for("question", qid=qid),
                    "library_url": url_for("library.item", qid=qid), "rubric_warning": rubric_warning})
