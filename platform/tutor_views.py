"""Tutor rounds, reply verification and student feedback."""
from __future__ import annotations

import json

import ai_helper
import i18n
import library_store
import tutor_evidence
import work_store
from flask import abort, jsonify, request, session
from web_runtime import ASK_LIMIT, ASK_WARN_AT, _is_tryout_attempt, app
from work_views import _attempt_question, _work_display_q


def _tutor_review_target(aid, mid):
    """Resolve a challenge against this attempt, even outside the history window."""
    messages = {m["id"]: m for m in work_store.messages(aid)}
    reply = messages.get(mid)
    if not reply or reply["role"] != "assistant":
        return None
    asks = {}
    for event in work_store.events_of(aid):
        if event["type"] not in ("ASK_AI", "AI_REPLY"):
            continue
        data = json.loads(event["payload"])
        uid = data.get("user_message_id")
        if event["type"] == "ASK_AI":
            asks[uid] = data
        elif data.get("message_id") == mid:
            if data.get("stub") or data.get("error") or uid not in asks or uid not in messages:
                return None
            original = asks[uid]
            return {"round": original.get("round"), "question": messages[uid]["content"][:2000],
                    "excerpt": (original.get("scope") or {}).get("quote", ""),
                    "reply": reply["content"][:4000]}
    return None


@app.post("/api/attempts/<aid>/ask")
def api_ask(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 400
    body = request.get_json(force=True, silent=True)
    body = body if isinstance(body, dict) else {}
    message = body.get("message")
    message = message.strip() if isinstance(message, str) else ""
    if not message:
        return jsonify({"ok": False, "error": i18n.t("没有提问")}), 400
    text = body.get("text") if isinstance(body.get("text"), str) else ""
    values = body.get("anchors") if isinstance(body.get("anchors"), dict) else {}
    blocks = body.get("blocks") if isinstance(body.get("blocks"), dict) else {}
    q = _attempt_question(a)
    if library_store.kind(q) != "interactive":
        abort(404)
    page_lang = "zh" if body.get("lang") == "zh" else "en"
    tutor_question = _work_display_q(q, page_lang)
    scope = tutor_evidence.question_scope(body.get("scope"), text, message,
                                         tutor_question.get("statement") or "")
    target = None
    if "review_reply_id" in body:
        mid = tutor_evidence.reply_id(body["review_reply_id"])
        target = _tutor_review_target(aid, mid) if mid else None
        if not target:
            return jsonify(ok=False, error="Tutor reply unavailable"), 404
        scope["review_reply_id"] = mid
    try:
        asked, user_mid, msgs = work_store.record_tutor_ask(
            aid, message, blocks, text, values, scope, ASK_LIMIT,
            tutor_evidence.reply_id(body.get("after_reply_id")),
            publication_required=not _is_tryout_attempt(a))
    except work_store.RevisionConflict:
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 400
    if user_mid is None:
        return jsonify({"ok": False, "limit_reached": True,
                        "error": i18n.t("本题问答已达上限（15 轮），不能再问了。请基于已有提示继续作答。"),
                        "asked": asked, "ask_limit": ASK_LIMIT, "remaining": 0}), 429
    round_no = asked
    previous = msgs[-1] if msgs and msgs[-1]["role"] == "assistant" else None
    last_hint = (work_store.last_tutor_hint_level(aid, previous) if previous
                 and previous.get("prompt_version") == ai_helper.PROMPT_VERSION else None)
    res = ai_helper.ask(tutor_question, message, text, values, msgs[-10:],
                        last_hint_level=last_hint, page_lang=page_lang,
                        selected_excerpt=scope.get("quote", "") if scope.get("kind") == "selection" else "",
                        review_target=target,
                        ai_cfg=None if app.config.get("ISOLATED_HTTP_FIXTURE") else work_store.get_ai(a["student_id"]))
    if app.config.get("MATH_REQUIRE_LIVE_TUTOR") and res.get("stub", True):
        return jsonify({"ok": False, "error": i18n.t("服务端 Tutor 暂不可用，请稍后重试。")}), 503
    mid = work_store.record_tutor_reply(aid, user_mid, res)
    remaining = max(0, ASK_LIMIT - round_no)
    warning = ""
    if round_no >= ASK_WARN_AT:
        warning = (f"本题问答上限 {ASK_LIMIT} 轮，这是第 {round_no} 轮，"
                   f"还剩 {remaining} 轮。请把问题集中在当前题目上。")
    return jsonify({"ok": True, "reply": res["text"], "level": res["level"],
                    "model": res["model"], "message_id": mid,
                    "reference": tutor_evidence.selection_reference(scope, text, mid, round_no),
                    "stub": res.get("stub", False),
                    "asked": round_no, "ask_limit": ASK_LIMIT,
                    "remaining": remaining, "warning": warning,
                    "limit_reached": remaining <= 0})


@app.post("/api/attempts/<aid>/tutor-seen")
def api_tutor_seen(aid: str):
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not tutor_evidence.reply_id(body.get("message_id")):
        return jsonify({"ok": False}), 400
    blocks, text, anchors = (body.get(key) for key in ("blocks", "text", "anchors"))
    if not isinstance(blocks, dict) or not isinstance(text, str) or not isinstance(anchors, dict):
        return jsonify({"ok": False}), 400
    sid = work_store.record_tutor_seen(
        aid, body["message_id"], blocks, text, anchors, tutor_evidence.reply_id(body.get("after_reply_id")))
    return (jsonify({"ok": True, "snapshot": sid}) if sid else (jsonify({"ok": False}), 404))


@app.post("/api/attempts/<aid>/tutor-note")
def api_tutor_note(aid: str):
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        abort(400)
    mid = tutor_evidence.reply_id(body.get("message_id"))
    judgment = body.get("judgment")
    reason = body.get("reason", "")
    run_id = body.get("run_id")
    version = body.get("version", "")
    if (not mid or judgment not in ("supports", "conflicts", "unsure")
            or not isinstance(reason, str) or len(reason) > 600
            or not isinstance(version, str) or len(version) > 32
            or (run_id is not None and not tutor_evidence.reply_id(run_id))
            or (not reason.strip() and run_id is None)):
        return jsonify(ok=False, error="invalid_note"), 400
    try:
        note = work_store.save_tutor_note(
            aid, mid, judgment, reason.strip(), run_id, version,
            publication_required=session.get("role") != "teacher")
    except work_store.AlreadySubmitted:
        return jsonify(ok=False, error="locked"), 409
    except work_store.RevisionConflict:
        return jsonify(ok=False, error="conflict"), 409
    except ValueError:
        return jsonify(ok=False, error="unavailable"), 404
    return jsonify(ok=True, note=note)


@app.post("/api/attempts/<aid>/dispositions")
def api_disposition(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    action = (body.get("action") or "").strip()
    if action not in ("helpful", "not_helpful"):
        return jsonify({"ok": False, "error": i18n.t("action 只能是 helpful / not_helpful")}), 400
    try:
        mid = int(body.get("message_id"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": i18n.t("缺少 message_id")}), 400
    m = work_store.message_belongs(aid, mid)
    if not m or m["role"] != "assistant":
        return jsonify({"ok": False, "error": i18n.t("这条消息不属于本题")}), 400
    work_store.set_disposition(aid, mid, action)
    work_store.log_event(aid, "ACCEPT_AI" if action == "helpful" else "REJECT_AI",
                         {"message_id": mid, "action": action})
    return jsonify({"ok": True, "message_id": mid, "action": action})
