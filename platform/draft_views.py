"""Question, anchor and validation edits, including manual draft review."""
from __future__ import annotations

import time

import i18n
import md
import pipeline
import review as review_mod
from flask import abort, jsonify, render_template, request
from generation_views import (
    _draft_extra,
    _draft_issues,
    _fail,
    _issues_full,
    _rebuild_steps,
    _saved_draft_rules,
    stream_generation,
)
from web_runtime import app


def _manual_changes(old_q: dict, new_q: dict, old_anchors: list, old_checks: list) -> list[dict]:
    out = []
    for f in ("title", "statement", "solution", "delivery"):
        a, b = (old_q.get(f) or ""), (new_q.get(f) or "")
        if a != b:
            out.append({"field": f, "before": str(a)[:300], "after": str(b)[:300]})
    old_a = {a.get("key"): a for a in old_anchors if isinstance(a, dict)}
    for a in (new_q.get("anchors") or []):
        key = a.get("key")
        if key not in old_a:
            continue
        for f in ("label", "hint"):
            if (old_a[key].get(f) or "") != (a.get(f) or ""):
                out.append({"field": f"锚点 {key} 的 {f}",
                            "before": str(old_a[key].get(f) or "")[:300],
                            "after": str(a.get(f) or "")[:300]})
    old_c = {c.get("id"): c for c in old_checks if isinstance(c, dict)}
    for c in (new_q.get("checks") or []):
        cid = c.get("id")
        if cid not in old_c:
            continue
        for f in ("title", "prompt"):
            if (old_c[cid].get(f) or "") != (c.get(f) or ""):
                out.append({"field": f"校验 {cid} 的 {f}",
                            "before": str(old_c[cid].get(f) or "")[:300],
                            "after": str(c.get(f) or "")[:300]})
    return out


@app.post("/api/gen/draft/<did>/edit")
def api_gen_edit(did: str):
    """老师直接手改题目/解答/锚点文字/校验文字。判法参数不动。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    q = d.get("question") or {}
    old_q = dict(q)
    old_anchors = [dict(a) for a in (q.get("anchors") or []) if isinstance(a, dict)]
    old_checks = [dict(c) for c in (q.get("checks") or []) if isinstance(c, dict)]
    for f in ("title", "statement", "solution", "delivery"):
        if f in body and isinstance(body.get(f), str):
            q[f] = body[f].strip()
    by_key = {a.get("key"): a for a in (q.get("anchors") or []) if isinstance(a, dict)}
    anchor_items = [x for x in (body.get("anchors") or []) if isinstance(x, dict)]
    if body.get("replace_anchors"):
        # 结构化编辑：文本框清空 = 删掉这条；保持顺序，判法参数仍取原对象。
        kept = []
        for item in anchor_items:
            a = by_key.get(item.get("key"))
            if not a:
                continue
            for f in ("label", "hint"):
                if f in item and isinstance(item.get(f), str):
                    a[f] = item[f].strip()
            kept.append(a)
        q["anchors"] = kept
    else:
        for item in anchor_items:
            a = by_key.get(item.get("key"))
            if not a:
                continue
            for f in ("label", "hint"):
                if f in item and isinstance(item.get(f), str):
                    a[f] = item[f].strip()
    by_id = {c.get("id"): c for c in (q.get("checks") or []) if isinstance(c, dict)}
    check_items = [x for x in (body.get("checks") or []) if isinstance(x, dict)]
    if body.get("replace_checks"):
        kept = []
        for item in check_items:
            c0 = by_id.get(item.get("id"))
            if not c0:
                continue
            for f in ("title", "prompt"):
                if f in item and isinstance(item.get(f), str):
                    c0[f] = item[f].strip()
            kept.append(c0)
        q["checks"] = kept
    else:
        for item in check_items:
            c0 = by_id.get(item.get("id"))
            if not c0:
                continue
            for f in ("title", "prompt"):
                if f in item and isinstance(item.get(f), str):
                    c0[f] = item[f].strip()
    changes = _manual_changes(old_q, q, old_anchors, old_checks)
    if changes:
        d["manual_changes"] = ((d.get("manual_changes") or [])[-20:] + changes)[-20:]
    pipeline.normalize_question_shapes(q)
    steps_state = "kept"
    sync_issues = []
    old_statement = old_q.get("statement") or ""
    if (q.get("statement") or "") != old_statement and (q.get("anchors") or q.get("checks")):
        kind = pipeline.statement_change_kind(old_statement, q.get("statement") or "")
        need_rebuild = kind == "major"
        if kind == "minor":
            a_issues = pipeline.check_anchors(q.get("anchors") or [])
            c_issues = pipeline.check_checks(q.get("checks") or [], q.get("anchors") or [])
            need_rebuild = bool(a_issues or c_issues)
        if need_rebuild:
            try:
                q, sync_issues = _rebuild_steps(d, q)
                steps_state = "rebuilt"
            except Exception as exc:
                q.pop("anchors", None)
                q.pop("checks", None)
                steps_state = "cleared"
                sync_issues = ["题面大改后自动重生成锚点/校验失败：" + str(exc)[:120]]
    d["question"] = q
    if any(old_q.get(key) != q.get(key) for key in ("statement", "solution", "delivery")):
        d.pop("auto_review", None)
    d["edited_at"] = time.time()
    pipeline.save_draft(did, d)
    issues = _draft_issues(d, q)
    issues = list(issues or []) + list(sync_issues or [])
    return jsonify({"ok": True, "id": did, "question": q, "issues": issues,
                    "anchors": q.get("anchors") or [], "checks": q.get("checks") or [],
                    "steps": steps_state,
                    "unmet": _saved_draft_rules(d, q),
                    **_draft_extra(d),
                    "statement_html": md.render(q.get("statement") or "", draft_prose=True),
                    "solution_html": md.render(q.get("solution") or "", draft_prose=True)})


@app.post("/api/gen/draft/<did>/review")
def api_gen_draft_review(did: str):
    """AI 复核：只看真问题，不自动改稿；老师的改动优先。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    q = d.get("question") or {}
    try:
        context = {}
        if d.get("mode") == "composite":
            context = {"theme_id": d["theme"], "pairs": pipeline.parse_nodes(d["nodes"])}
        got = pipeline.review_teacher(q, d.get("manual_changes") or [],
                                      action=d.get("action") or "", rules=d.get("rules") or [], **context)
    except Exception as exc:
        return jsonify({"ok": False, "error": "复核调用失败：" + str(exc)[:160]}), 500
    issues = _draft_issues(d, q)
    return jsonify({"ok": True, "id": did, "review_status": got["status"],
                    "composite": got.get("composite"), "mode": d.get("mode") or "single",
                    "problems": pipeline.review_problems(got), "scenario_note": got["scenario_note"],
                    "action_evidence": got.get("action_evidence"), "issues": issues})


@app.post("/api/gen/draft/<did>/anchors")
@stream_generation("anchors")
def api_gen_anchors(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    q = d.get("question") or {}
    try:
        anchors = pipeline.stage_anchors(q)
        issues = pipeline.check_anchors(anchors)
    except Exception as e:
        return _fail(e)
    q["anchors"] = anchors
    q.pop("checks", None)
    d["question"] = q
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "anchors": anchors, "step_issues": issues,
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/revise-anchors")
def api_gen_revise_anchors(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": i18n.t("写一句要改什么")}), 400
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    if not anchors:
        return jsonify({"error": i18n.t("还没有锚点")}), 400
    try:
        anchors, issues = pipeline.revise_anchors(q, anchors, instruction)
    except Exception as e:
        return _fail(e)
    if issues:
        return jsonify({"error": i18n.t("这条改完没过检查，已经保留原来那版。原因：") + issues[0],
                        "issues": issues}), 400
    q["anchors"] = anchors
    d["question"] = q
    d["revisions"] = (d.get("revisions") or []) + ["锚点：" + instruction[:160]]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "anchors": anchors, "step_issues": issues,
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/revise-checks")
def api_gen_revise_checks(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": i18n.t("写一句要改什么")}), 400
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    if not anchors:
        return jsonify({"error": i18n.t("先设计锚点")}), 400
    try:
        checks, issues = pipeline.revise_checks(q, anchors, q.get("checks") or [], instruction,
                                            composite=d.get("mode") == "composite")
    except Exception as e:
        return _fail(e)
    if issues:
        return jsonify({"error": i18n.t("这条改完没过检查，已经保留原来那版。原因：") + issues[0],
                        "issues": issues}), 400
    q["checks"] = checks
    d["question"] = q
    d["revisions"] = (d.get("revisions") or []) + ["校验：" + instruction[:160]]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "checks": checks, "step_issues": issues,
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/checks")
@stream_generation("checks")
def api_gen_checks(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    q = d.get("question") or {}
    if not q.get("anchors"):
        return jsonify({"error": i18n.t("先设计锚点，再设计校验")}), 400
    try:
        checks = pipeline.stage_checks(q, q["anchors"], composite=d.get("mode") == "composite")
        issues = pipeline.check_checks(checks, q["anchors"])
    except Exception as e:
        return _fail(e)
    q["checks"] = checks
    d["question"] = q
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "checks": checks, "step_issues": issues,
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/anchor/<key>/revise")
def api_gen_anchor_revise(did: str, key: str):
    """只改这一条锚点（逐条改），别的锚点不动。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": i18n.t("写一句这条锚点要改成什么")}), 400
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    idx = next((i for i, a in enumerate(anchors) if a.get("key") == key), -1)
    if idx < 0:
        return jsonify({"error": i18n.t("没有这条锚点")}), 400
    try:
        got, issues = pipeline.revise_one_anchor(q, anchors, idx, instruction)
    except Exception as e:
        return _fail(e)
    if issues:
        return jsonify({"error": i18n.t("这条改完没过检查，已经保留原来那版。原因：") + issues[0],
                        "issues": issues}), 400
    q["anchors"] = got
    dropped = []
    if q.get("checks"):
        left = pipeline.check_checks(q["checks"], got)
        if left:
            dropped = [c.get("title") or c.get("id") for c in q["checks"]]
            q.pop("checks", None)
    d["question"] = q
    d["revisions"] = (d.get("revisions") or []) + ["锚点 %s：%s" % (key, instruction[:160])]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "anchors": got, "checks": q.get("checks") or [],
                    "dropped_checks": dropped, "step_issues": [],
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/anchor/<key>/drop")
def api_gen_anchor_drop(did: str, key: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    try:
        got, checks, issues = pipeline.drop_anchor(anchors, q.get("checks") or [], key)
    except Exception as e:
        return _fail(e)
    if issues:
        return jsonify({"error": issues[0], "issues": issues}), 400
    q["anchors"] = got
    if checks:
        q["checks"] = checks
    d["question"] = q
    d["revisions"] = (d.get("revisions") or []) + ["删掉锚点 " + key]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "anchors": got, "checks": checks,
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/check/<cid>/revise")
def api_gen_check_revise(did: str, cid: str):
    """只改这一条校验（逐条改）。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": i18n.t("写一句这条校验要改成什么")}), 400
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    checks = q.get("checks") or []
    try:
        got, issues = pipeline.revise_one_check(q, anchors, checks, cid, instruction)
    except Exception as e:
        return _fail(e)
    if issues:
        return jsonify({"error": i18n.t("这条改完没过检查，已经保留原来那版。原因：") + issues[0],
                        "issues": issues}), 400
    q["checks"] = got
    d["question"] = q
    d["revisions"] = (d.get("revisions") or []) + ["校验 %s：%s" % (cid, instruction[:160])]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "checks": got, "step_issues": [],
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/drop-check")
def api_gen_drop_check(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    cid = (body.get("id") or "").strip()
    q = d.get("question") or {}
    q["checks"] = [c for c in (q.get("checks") or []) if c.get("id") != cid]
    d["question"] = q
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "checks": q["checks"]})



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
    q["statement_html"] = md.render(q.get("statement") or "", draft_prose=True)
    q["solution_html"] = md.render(q.get("solution") or "", draft_prose=True)
    vm["question"] = q
    return render_template("gen_review.html", vm=vm, q=q, name=name)


@app.post("/api/gen/review/<name>")
def api_gen_review(name: str):
    body = request.get_json(force=True, silent=True) or {}
    status = body.get("status")
    if status not in ("approved", "rejected"):
        return jsonify({"ok": False, "error": i18n.t("status 只能是 approved / rejected")}), 400
    note = (body.get("note") or "").strip()[:500]
    if status == "rejected" and not note:
        return jsonify({"ok": False, "error": i18n.t("打回要写理由")}), 400
    import time as _time
    payload = {"status": status, "checks": body.get("checks") or [], "note": note, "ts": _time.time()}
    if not review_mod.save_review(name, payload):
        return jsonify({"ok": False, "error": i18n.t("产物不存在")}), 404
    if status == "approved":
        got = review_mod.import_artifact(name)
        if not got.get("ok"):
            return jsonify({"ok": False, "error": got.get("error") or "入库失败"}), 500
        return jsonify({"ok": True, "qid": got["qid"], "already": got.get("already", False)})
    return jsonify({"ok": True})
