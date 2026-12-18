"""Follow-up planning, generation and editing."""
from __future__ import annotations

import i18n
import md
import followup
import pipeline
import store
from flask import jsonify, render_template, request, url_for
from generation_views import _draft_lock, _fail, stream_generation
from web_runtime import app


def _followup_language(value: str, fallback: str = "") -> str:
    lang = (value or fallback or ("en" if i18n.EN else "zh")).strip().lower()
    return lang if lang in ("en", "zh") else ("en" if i18n.EN else "zh")


def _create_followup(parent: dict, relation: str, focus: str, lang: str, *,
                     relationship: str = "", opinion: str = "", evidence: str = "") -> dict:
    """父题上下文 → 现有 Follow-up 生成逻辑 → 独立 draft。两个入口共用。"""
    relation = (relation or "follow_up").strip().lower()
    if relation not in ("follow_up", "similar"):
        raise ValueError("关系只能是 follow_up 或 similar")
    pipeline.set_lang(_followup_language(lang))
    parent_qid = parent.get("id") or ""
    try:
        data = followup.stage_followup(parent, relation=relation, focus=focus,
                                       relationship=relationship, opinion=opinion, evidence=evidence)
    except ValueError:
        raise
    except Exception as exc:
        raise RuntimeError("Follow-up 生成失败：" + str(exc)[:200]) from exc
    design = dict(data.get("design") or {})
    design.update({
        "parent_code": parent.get("code") or "",
        "parent_question_id": parent_qid,
        "relation_type": relation,
        "paper_format": True,
        "ai_interaction": False,
        "original_visible": False,
        "prompt_version": followup.FOLLOWUP_PROMPT_VERSION,
        "teacher_relationship": relationship,
        "teacher_capability": focus,
        "teacher_evidence": evidence,
        "teacher_opinion": opinion,
    })
    pipeline.report_progress("save", 92)
    fid = store.create_followup(
        parent_question_id=parent_qid,
        parent_code=parent.get("code") or "",
        relation_type=relation,
        chapter=parent.get("chapter") or "",
        title=(data.get("title") or "(无标题)").strip(),
        statement=(data.get("statement") or "").strip(),
        delivery=(data.get("delivery") or "").strip(),
        solution=(data.get("solution") or "").strip(),
        rubric=data.get("rubric") or [],
        design=design,
        source="followup_pipeline",
        model=pipeline.current_model(),
        status="draft",
    )
    return store.get_followup(fid) or {}


def _followup_response(fid: str, parent: dict) -> dict:
    f = store.get_followup(fid) or {}
    review = followup.followup_review_for(f)
    return {
        "ok": True,
        "followup": f,
        "review_html": render_template("_followup_review.html", review=review),
        "statement_html": md.render(f.get("statement") or ""),
        "solution_html": md.render(f.get("solution") or ""),
        "parent_url": url_for("question_teacher", qid=parent["id"]),
        "detail_url": url_for("followup_detail", fid=fid),
    }


@app.post("/api/questions/<qid>/followup")
@stream_generation("followup")
def api_question_followup(qid: str):
    """教师题目详情直接生成/继续生成 Follow-up，使用父题上下文。"""
    parent = store.get(qid)
    if not parent:
        return jsonify({"error": i18n.t("父题不存在或已删除")}), 404
    return _generate_followup_for(parent)


@app.post("/api/gen/followup/<qid>/options")
@stream_generation("options")
def api_followup_options(qid: str):
    parent = store.get(qid)
    if not parent:
        return jsonify({"error": i18n.t("父题不存在或已删除")}), 404
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"error": "无效的子题参数"}), 400
    try:
        inputs = _followup_inputs(body)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    pipeline.set_lang(_followup_language(inputs.pop("lang")))
    try:
        options = followup.suggest_followup(parent, inputs.pop("opinion"), **inputs)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422
    return jsonify({"ok": True, "options": options})


def _followup_text(body: dict, key: str, limit: int = 1000) -> str:
    value = body.get(key, "")
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ValueError("子题设计字段格式不正确或过长")
    return value.strip()


def _followup_inputs(body: dict) -> dict:
    relation = _followup_text(body, "relation").lower()
    lang = _followup_text(body, "lang").lower()
    if relation and relation not in ("follow_up", "similar"):
        raise ValueError(i18n.t("关系只能是 follow_up 或 similar"))
    if lang and lang not in ("en", "zh"):
        raise ValueError(i18n.t("语言只能是 en 或 zh"))
    return {
        "relation": relation, "lang": lang, "focus": _followup_text(body, "focus"),
        "relationship": _followup_text(body, "relationship"),
        "opinion": _followup_text(body, "opinion", 1800), "evidence": _followup_text(body, "evidence"),
    }


def _generate_followup_for(parent: dict, fallback_lang: str = ""):
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"error": "无效的子题参数"}), 400
    try:
        inputs = _followup_inputs(body)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    inputs["relation"] = inputs["relation"] or "follow_up"
    inputs["lang"] = _followup_language(inputs["lang"], fallback_lang)
    lock = _draft_lock("q:" + parent["id"] + ":followup")
    if not lock.acquire(timeout=40):
        return jsonify({"error": i18n.t("上一份 Follow-up 还在生成，等几秒再试")}), 409
    try:
        try:
            f = _create_followup(parent, **inputs)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500
        except Exception as exc:
            return _fail(exc)
        return jsonify(_followup_response(f.get("id") or "", parent))
    finally:
        lock.release()


@app.post("/api/gen/draft/<did>/followup")
@stream_generation("followup")
def api_gen_followup(did: str):
    """为已入库的出题草稿生成一道独立纸面 Follow-up，并绑定父题。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    parent_qid = ((d.get("imported") or {}).get("qid") or "").strip()
    if not parent_qid:
        return jsonify({"error": i18n.t("先把这道题保存进题库，才能生成 Follow-up")}), 400
    parent = store.get(parent_qid)
    if not parent:
        return jsonify({"error": i18n.t("父题不存在或已删除")}), 404
    return _generate_followup_for(parent, d.get("lang") or "")


@app.post("/api/followups/<fid>/edit")
def api_followup_edit(fid: str):
    """编辑已生成的纸面 Follow-up（题面/答案/rubric）。"""
    f = store.get_followup(fid)
    if not f:
        return jsonify({"error": i18n.t("Follow-up 不存在")}), 404
    parent = store.get(f.get("parent_question_id") or "")
    if not parent:
        return jsonify({"error": i18n.t("父题不存在")}), 404
    body = request.get_json(silent=True) or {}
    title = str(body.get("title") if body.get("title") is not None else f.get("title") or "").strip()
    statement = str(body.get("statement") if body.get("statement") is not None else f.get("statement") or "").strip()
    delivery = str(body.get("delivery") if body.get("delivery") is not None else f.get("delivery") or "").strip()
    solution = str(body.get("solution") if body.get("solution") is not None else f.get("solution") or "").strip()
    rubric = body.get("rubric") if isinstance(body.get("rubric"), list) else f.get("rubric") or []
    design = f.get("design") or {}
    check = {"title": title, "statement": statement, "delivery": delivery,
             "solution": solution, "rubric": rubric, "design": design}
    issues = followup.check_followup(check, parent, f.get("relation_type") or "follow_up")
    if issues:
        return jsonify({"error": i18n.t("Follow-up 修改没过检查：") + "；".join(issues[:3]),
                        "issues": issues}), 400
    if not store.update_followup(fid, title, statement, delivery, solution, rubric):
        return jsonify({"error": i18n.t("保存失败")}), 500
    return jsonify(_followup_response(fid, parent))
