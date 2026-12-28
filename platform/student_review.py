# -*- coding: utf-8 -*-
"""学生端“错题与复盘”的反馈投影与订正核验。

原则：
  * 只读 grading.compute_final 的有效逐项结果，不直接读旧 ai_reviews 当成绩；
  * 自动收录是读取时动态派生，只有主动保存的个人安排和订正历史写库；
  * 订正核验只写 review_* 新表，不改原提交、原评分、教师改判、check_runs；
  * 模型只按冻结 rubric 的固定项回 verdict，不返回分数；未知一律待复核。
"""
from __future__ import annotations

import hashlib
import json
import math
import re

import ai_review
import anchors as anchor_mod
import grading
import learning_tasks
import md
import review_store
import store
import validators
import work_zh
import work_store

MAX_NOTE = 1000
MAX_SCRATCH = 12000
REVIEW_STATUSES = ("open", "all", "passed", "bookmark", "review", "later")
MAX_REASON = 4000
MAX_COMBINED = ai_review.MAX_TEXT_CHARS
MAX_PAYLOAD = 12000
MAX_QUOTE = 200
MAX_REASON_SHOW = 300
VERDICTS = grading.VERDICTS
GOOD = {"correct"}
BAD = {"partial", "wrong", "missing"}

LABELS = {
    "needs_fix": ("待订正", "Needs correction"),
    "verify": ("待补验证", "Verification missing"),
    "needs_review": ("待复核", "Needs review"),
    "passed": ("已通过", "Passed"),
    "pending": ("核验中", "Checking"),
    "running": ("核验中", "Checking"),
    "failed": ("核验失败", "Check failed"),
    "stale": ("已过期", "Outdated"),
}

SOURCE_LABELS = {
    "assignment": ("作业", "Assignment"),
    "practice": ("练习", "Practice"),
}

AI_LABELS = {
    "completed": ("AI 初评完成", "AI initial review done"),
    "pending": ("AI 初评中", "AI initial review in progress"),
    "running": ("AI 初评中", "AI initial review in progress"),
    "failed": ("AI 初评失败", "AI initial review failed"),
    "needs_review": ("AI 初评待复核", "AI initial review needs review"),
    "": ("AI 初评未开始", "AI initial review not started"),
}


def _f(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _r1(value) -> float:
    return round(_f(value), 1)


def _collapse(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _short(s, limit: int = MAX_REASON_SHOW) -> str:
    s = _collapse(s)
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _json(raw, default):
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw or "")
    except Exception:
        return default


def _finite_num(v) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return math.isfinite(float(v))
    return False


def _all_json(obj, depth: int = 0) -> bool:
    """嵌套 JSON 只允许有限数/字符串/布尔/null；用于锚点与 check 输入。"""
    if depth > 8:
        return False
    if obj is None or isinstance(obj, (str, bool)):
        return True
    if isinstance(obj, (int, float)):
        return _finite_num(obj)
    if isinstance(obj, list):
        return len(obj) <= 64 and all(_all_json(x, depth + 1) for x in obj)
    if isinstance(obj, dict):
        return len(obj) <= 40 and all(isinstance(k, str) and _all_json(v, depth + 1)
                                     for k, v in obj.items())
    return False


def _safe_source(source: str) -> str:
    s = str(source or "")
    if s == "text" or s.startswith("anchor:"):
        return s
    return ""


def _safe_evidence(ev) -> dict:
    if not isinstance(ev, dict):
        return {"quote": ""}
    return {"quote": _short(ev.get("quote"), MAX_QUOTE)}


def _public_anchor(a: dict) -> dict:
    keep = ("key", "type", "label", "hint", "dim", "count", "rows", "cols", "labels", "maxlen")
    out = {k: a.get(k) for k in keep if k in a and a.get(k) is not None}
    if a.get("type") == "vectors":
        for k in ("min", "max"):
            if a.get(k) is not None:
                out[k] = a[k]
    return out


def _public_check(c: dict) -> dict:
    out = {"id": c.get("id"), "kind": c.get("kind"), "title": c.get("title") or c.get("id"),
           "prompt": c.get("prompt") or ""}
    out["inputs"] = [{k: v for k, v in (inp or {}).items()
                      if k in ("key", "type", "dim", "count", "rows", "cols", "label",
                               "labels", "maxlen")}
                     for inp in (c.get("inputs") or [])]
    return out


def _source_of(attempt: dict) -> str:
    return "assignment" if str(attempt.get("assignment_id") or "").strip() else "practice"


def _source_title(attempt: dict) -> str:
    aid = str(attempt.get("assignment_id") or "").strip()
    if not aid:
        return ""
    # Assignment titles live in the same DB. Use the list's read snapshot.
    with work_store._grade_read() as db:
        row = db.execute("SELECT title FROM assignments WHERE id=?", (aid,)).fetchone()
    return (row and row["title"]) or aid


def _is_own_attempt(attempt, owner_id: str) -> bool:
    return bool(attempt and owner_id and attempt.get("student_id") == owner_id
                and not str(attempt.get("student_id") or "").startswith("__tryout__:"))


def _frozen_question(rev: dict, fallback: dict | None = None) -> dict:
    q = _json(rev.get("question_json"), {})
    return q if isinstance(q, dict) and q else (fallback or {})


def _frozen_rubric(rev: dict) -> dict:
    r = _json(rev.get("rubric_json"), {})
    return r if isinstance(r, dict) else {}


def _teacher_overall(rev: dict) -> dict | None:
    tr = work_store.get_teacher_review(rev.get("id") or "") or {}
    if tr.get("answer_points") is None:
        return None
    items = work_store.item_grade_map(rev.get("id") or "")
    has_answer = any(v.get("kind") == "answer" for v in items.values())
    if has_answer:
        return None
    return {"answer_points": _f(tr.get("answer_points")), "comment": tr.get("comment") or "",
            "status": tr.get("status") or ""}


def _normalized_items(fin: dict, rubric: dict, q: dict) -> list[dict]:
    """把 compute_final 的已确定逐项结果压成稳定的公开投影。"""
    check_ids = {str(c.get("id")) for c in (q.get("checks") or []) if isinstance(c, dict)}
    out = []
    for row in fin.get("body", {}).get("items") or []:
        iid = str(row.get("id"))
        out.append({
            "kind": "answer", "id": iid, "label": row.get("label") or iid,
            "verdict": str(row.get("verdict") or "pending"),
            "source": "teacher" if row.get("teacher") else "ai",
            "reason": _short(row.get("reason")), "evidence": _safe_evidence(row.get("evidence")),
        })
    for row in fin.get("anchor", {}).get("items") or []:
        kind = "check" if str(row.get("kind")) == "check" else "manual"
        iid = str(row.get("id"))
        if kind == "check" and iid not in check_ids:
            kind = "manual"
        # 机器锚点与 rubric manual 锚点在学生侧都是“要修正的对象”，
        # 统一投影为 manual；不能把 machine wrong 漏成未知。
        out.append({
            "kind": kind, "id": iid, "label": row.get("label") or iid,
            "verdict": str(row.get("verdict") or "pending"),
            "source": str(row.get("source") or "machine"),
            "reason": _short(row.get("reason")), "evidence": _safe_evidence(row.get("evidence")),
        })
    return out


def _legacy_feedback(attempt: dict, sub: dict, owner_id: str) -> dict:
    q = store.get(attempt.get("question_id") or "") or {}
    if (q.get("design") or {}).get("traditional"):
        return {}
    old = work_store.get_ai_review(attempt.get("id") or "") or {}
    mark = review_store.get_mark(owner_id, attempt.get("id") or "") or {}
    return {
        "attempt_id": attempt.get("id") or "",
        "owner_id": owner_id,
        "submitted": True,
        "legacy": True,
        "revision_id": "",
        "assessment_hash": "",
        "question_id": attempt.get("question_id") or "",
        "code": q.get("code") or "",
        "title": q.get("title") or "",
        "chapter": q.get("chapter") or "",
        "source": _source_of(attempt),
        "source_title": _source_title(attempt),
        "submitted_at": sub.get("ts") or attempt.get("submitted_at") or 0,
        "status": "needs_review",
        "bucket": "review",
        "issues": [],
        "unknowns": [{"kind": "legacy", "id": "review", "label": "",
                      "verdict": "uncertain", "reason": "这份旧提交暂无逐项批改依据，只能查看已有反馈。",
                      "what": "如需逐项复核，请重新提交；重新提交后会生成逐项反馈。"}],
        "items": [],
        "checks": [],
        "anchors": [],
        "score": {"known": None, "possible": None, "complete": False},
        "ai_status": str(old.get("status") or ""),
        "ai_summary": _short(old.get("error") or ""),
        "teacher_overall": None,
        "bookmark": bool(mark.get("bookmark")),
        "note": mark.get("note") or "",
        "draft": _draft_view(mark, "", ""),
        "corrections": [],
        "current_correction": None,
        "correction": {"available": False,
                       "reason": "这份旧提交暂无逐项批改依据，暂不能自动核验。"},
        "solution_html": "",
        "question": {},
    }


def _check_view(q: dict, rev: dict, before_ts: float, *, include_inputs=True) -> list[dict]:
    frozen = _json(rev.get("checks_json") or rev.get("checks"), {})
    runs = (recover_check_inputs(attempt_id=rev.get("attempt_id") or "", before_ts=before_ts)
            if include_inputs and q.get("checks") else {})
    out = []
    for conf in q.get("checks") or []:
        if not isinstance(conf, dict):
            continue
        cid = str(conf.get("id") or "")
        f = (frozen or {}).get(cid) if isinstance(frozen, dict) else None
        state = "unrun"
        ok = None
        detail = ""
        if isinstance(f, dict):
            ok = f.get("ok")
            detail = _short(f.get("detail"))
            if ok is True:
                state = "passed"
            elif ok is False:
                state = "failed"
            else:
                state = "review"
        out.append({"id": cid, "title": conf.get("title") or cid,
                    "prompt": conf.get("prompt") or "",
                    "inputs": _public_check(conf).get("inputs") or [],
                    "state": state, "ok": ok, "detail": detail,
                    "original_inputs": runs.get(cid) or None})
    return out


def _issues_and_unknowns(items: list[dict], checks: list[dict]) -> tuple[list, list]:
    checks_map = {c["id"]: c for c in checks}
    issues, unknowns = [], []
    for it in items:
        verdict = it.get("verdict")
        kind = it.get("kind")
        if kind == "check":
            c = checks_map.get(it.get("id")) or {}
            if c.get("state") == "passed":
                continue
            if c.get("state") in ("unrun", "review"):
                issues.append({
                    "kind": "check", "id": it.get("id"), "label": it.get("label"),
                    "verdict": "missing" if c.get("state") == "unrun" else "uncertain",
                    "issue_type": "verify" if c.get("state") == "unrun" else "unknown",
                    "source": "machine",
                    "reason": c.get("detail") or ("没跑过" if c.get("state") == "unrun" else "需复核"),
                    "what": "在订正里补上这条校验的公开输入并重新验证。" if c.get("state") == "unrun"
                            else "这条校验需教师复核。",
                })
                continue
            if verdict in BAD:
                issues.append({
                    "kind": "check", "id": it.get("id"), "label": it.get("label"),
                    "verdict": verdict, "issue_type": "explicit", "source": "machine",
                    "reason": it.get("reason") or "校验未通过",
                    "what": "按校验提示改正后，在订正里重新验证。",
                })
            elif verdict in ("uncertain", "pending"):
                unknowns.append(dict(it, issue_type="unknown"))
            continue
        if kind not in ("answer", "manual"):
            continue
        if verdict in BAD:
            issues.append({
                "kind": kind, "id": it.get("id"), "label": it.get("label"),
                "verdict": verdict, "issue_type": "explicit",
                "source": it.get("source") or ("machine" if kind == "manual" else "ai"),
                "reason": it.get("reason") or "这一项未达到评分标准。",
                "evidence": _safe_evidence(it.get("evidence")),
                "what": _what_to_fix(kind, verdict),
            })
        elif verdict in ("uncertain", "pending"):
            unknowns.append(dict(it, issue_type="unknown"))
    return issues, unknowns


def _what_to_fix(kind: str, verdict: str) -> str:
    if kind == "answer":
        if verdict == "missing":
            return "补上这一项要求的论证；可直接写在订正理由里，不必重抄整份原稿。"
        return "在订正理由里说明修正后的判断，并给出足以支撑它的数学理由。"
    if verdict == "missing":
        return "补上这个锚点对象。"
    return "修正这个锚点对象；只改错的那一项即可。"


def _correction_availability(attempt, rev, rubric, overall, q) -> dict:
    if not work_store.get_submission(attempt.get("id") or ""):
        return {"available": False, "reason": "还没有提交，暂不开放订正。"}
    if not rev:
        return {"available": False, "reason": "这份旧提交暂无逐项批改依据，暂不能自动核验。"}
    if not rubric:
        return {"available": False, "reason": "这份提交暂无逐项批改依据，暂不能自动核验。"}
    if overall:
        return {"available": False,
                "reason": "原批改尚无逐项定位，暂不能自动核验。"}
    return {"available": True, "reason": ""}


def _display_question(q: dict) -> dict:
    """完整指纹命中的中文覆盖只做展示；id/分值/validator/评分仍用冻结 q。"""
    zh = work_zh.get(q)
    if not zh:
        return q
    out = dict(q)
    for key in ("title", "statement", "delivery", "solution"):
        if zh.get(key):
            out[key] = zh[key]
    zh_anchors = {str(a.get("key")): a for a in (zh.get("anchors") or []) if isinstance(a, dict)}
    anchors = []
    for a in q.get("anchors") or []:
        if not isinstance(a, dict):
            continue
        z = zh_anchors.get(str(a.get("key"))) or {}
        merged = dict(a)
        for key in ("label", "hint"):
            if z.get(key):
                merged[key] = z[key]
        anchors.append(merged)
    out["anchors"] = anchors
    zh_checks = {str(c.get("id")): c for c in (zh.get("checks") or []) if isinstance(c, dict)}
    checks = []
    for c in q.get("checks") or []:
        if not isinstance(c, dict):
            continue
        z = zh_checks.get(str(c.get("id"))) or {}
        merged = dict(c)
        for key in ("title", "prompt"):
            if z.get(key):
                merged[key] = z[key]
        checks.append(merged)
    out["checks"] = checks
    return out


def assessment(attempt_id: str, owner_id: str | None = None,
               conn=None, display_zh: bool = False, *, summary_only=False) -> dict:
    """读时派生当前有效判定；不在 GET 里造 attempt/revision。"""
    attempt = work_store.get_attempt(attempt_id)
    if not attempt:
        return {}
    if owner_id and not _is_own_attempt(attempt, owner_id):
        return {}
    sub = work_store.get_submission(attempt_id)
    if not sub:
        return {}
    rev = work_store.latest_revision(attempt_id)
    if not rev:
        return _legacy_feedback(attempt, sub, owner_id or attempt.get("student_id") or "")
    q = _frozen_question(rev) or store.get(attempt.get("question_id") or "") or {}
    if (q.get("design") or {}).get("traditional"):
        return {}
    q_display = _display_question(q) if display_zh else q
    rubric = _frozen_rubric(rev)
    fin = grading.compute_final(attempt_id, q, include_items=True)
    items = _normalized_items(fin, rubric, q)
    # Preserve the historical assessment hash. A teacher verdict without a note
    # must not make the old AI's explanation look like the teacher's words.
    hash_items = [{
        "kind": x.get("kind"), "id": x.get("id"), "verdict": x.get("verdict"),
        "reason": x.get("reason") or "", "evidence": x.get("evidence") or {},
    } for x in items]
    teacher_reasons = {row["id"]: row.get("teacher_reason") or "" for row in fin["body"]["items"]
                       if row.get("teacher")}
    for item in items:
        if item["kind"] == "answer" and item["id"] in teacher_reasons:
            item.update(reason=_short(teacher_reasons[item["id"]]), evidence={})
    before_ts = _f(sub.get("ts") or rev.get("created_at") or attempt.get("submitted_at"))
    checks = _check_view(q_display, rev, before_ts, include_inputs=not summary_only)
    overall = _teacher_overall(rev)
    issues, unknowns = _issues_and_unknowns(items, checks)
    if overall:
        unknowns.append({
            "kind": "overall", "id": "teacher_overall", "label": "",
            "verdict": "uncertain", "issue_type": "unknown",
            "reason": "教师给了整体正文分数，没有逐项定位。",
            "what": "暂不能自动核验；可先收藏或写笔记。",
        })
    explicit = [x for x in issues if x.get("issue_type") == "explicit"]
    verify = [x for x in issues if x.get("issue_type") == "verify"]
    unknown = [x for x in issues if x.get("issue_type") == "unknown"] + unknowns
    if explicit:
        status = "needs_fix"
    # 状态不依赖 fin.complete：人工交互分未批会让数学全批完仍 pending，
    # 学生复盘只看数学/机器/语义项的已知与未知。
    elif unknown:
        status = "needs_review"
    elif verify:
        status = "verify"
    elif not rubric:
        status = "needs_review"
    else:
        status = "passed"
    job_status = str(fin.get("job_status") or "")
    ai_status = str(fin.get("ai_status") or "")
    if not ai_status:
        if job_status in ("pending", "running"):
            ai_status = "pending"
        elif job_status == "failed":
            ai_status = "failed"
    # hash 只覆盖冻结 revision/rubric 与有效数学逐项结果；fin.status、ai_status
    # 和交互分都不入 hash。AI 重跑若改变有效项，items 会自然变化。
    hash_src = {
        "revision_id": rev.get("id") or "",
        "revision_content_hash": rev.get("content_hash") or "",
        "rubric_hash": rev.get("rubric_hash") or "",
        "items": hash_items,
        "teacher_overall": overall,
    }
    ahash = hashlib.sha256(json.dumps(hash_src, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":")).encode("utf-8")).hexdigest()[:24]
    mark = review_store.get_mark(owner_id or attempt.get("student_id") or "", attempt_id) or {}
    corrections = _corrections_view(attempt_id, owner_id or attempt.get("student_id") or "",
                                    rev.get("id") or "", ahash)
    current = next((c for c in corrections if c.get("current")), None)
    if current and current.get("status") == "passed":
        status = "passed"
    elif current and current.get("status") in ("pending", "running"):
        status = "pending"
    bucket = ("passed" if status == "passed"
              else "review" if status == "needs_review" and not explicit and not verify
              else "open")
    solution_html = md.render(q_display.get("solution") or "") if sub and not summary_only else ""
    return {
        "attempt_id": attempt_id,
        "owner_id": owner_id or attempt.get("student_id") or "",
        "submitted": True,
        "legacy": False,
        "can_practice": (attempt.get("status") == "submitted" and sub.get("revision_id") == rev.get("id")
                         and can_practice(rev)),
        "revision_id": rev.get("id") or "",
        "assessment_hash": ahash,
        "observations": learning_tasks.observations(rev, fin, rubric),
        "question_id": attempt.get("question_id") or "",
        "code": q.get("code") or rev.get("question_code") or "",
        "title": q_display.get("title") or "",
        "chapter": q.get("chapter") or "",
        "section": q.get("section") or "",
        "source": _source_of(attempt),
        "source_title": _source_title(attempt),
        "submitted_at": _f(sub.get("ts") or rev.get("created_at") or attempt.get("submitted_at")),
        "status": status,
        "bucket": bucket,
        "issues": issues,
        "unknowns": unknown,
        "items": items,
        "checks": checks,
        "anchors": _anchor_view(q_display, rev, items),
        "score": {
            "known": _r1(fin.get("known")) if fin.get("known") is not None else None,
            "possible": _r1(fin.get("possible")) if fin.get("possible") is not None else None,
            "complete": bool(fin.get("complete")),
            "math_known": _r1(_f((fin.get("anchor") or {}).get("known"))
                              + _f((fin.get("body") or {}).get("known"))),
            "math_possible": _r1(_f((fin.get("anchor") or {}).get("max"))
                                 + _f((fin.get("body") or {}).get("max"))),
            "body_known": _r1(_f((fin.get("body") or {}).get("known"))),
            "body_possible": _r1(_f((fin.get("body") or {}).get("max"))),
        },
        "ai_status": ai_status,
        "ai_summary": _short(fin.get("ai_summary")),
        "teacher_overall": overall,
        "review_comment": _short(fin.get("review_comment")),
        "review_status": fin.get("review_status") or "",
        "bookmark": bool(mark.get("bookmark")),
        "note": mark.get("note") or "",
        "draft": _draft_view(mark, rev.get("id") or "", ahash),
        "corrections": corrections,
        "current_correction": current,
        "correction": _correction_availability(attempt, rev, rubric, overall, q),
        "solution_html": solution_html,
        "question": {
            "id": q.get("id") or "",
            "code": q.get("code") or "",
            "title": q_display.get("title") or "",
            "chapter": q.get("chapter") or "",
            "statement_html": "" if summary_only else md.render(q_display.get("statement") or ""),
            "delivery": q_display.get("delivery") or "",
        },
        "original_text": rev.get("text") or "",
        "original_blocks": _json(rev.get("blocks_json"), {}),
        "assessment_mark": mark.get("updated_at") or 0,
    }


def _draft_view(mark: dict, revision_id: str, ahash: str) -> dict:
    raw = _json(mark.get("draft_json"), {})
    if not isinstance(raw, dict):
        raw = {}
    return {
        "payload": raw,
        "revision_id": mark.get("draft_revision_id") or "",
        "assessment_hash": mark.get("draft_assessment_hash") or "",
        "stale": bool(raw) and (mark.get("draft_revision_id") != revision_id
                                or mark.get("draft_assessment_hash") != ahash),
        "saved_at": mark.get("updated_at") or 0,
    }


def _corrections_view(attempt_id: str, owner_id: str, revision_id: str,
                      ahash: str) -> list[dict]:
    out = []
    for idx, c in enumerate(review_store.corrections_for(owner_id, attempt_id)):
        result = _json(c.get("result_json"), {})
        # 只看最新一版是否为当前；旧版本一律是历史，不能因为旧 base 相同就“当前”。
        current = bool(idx == 0
                       and c.get("base_revision_id") == revision_id
                       and c.get("base_assessment_hash") == ahash
                       and c.get("status") not in ("stale",))
        status = str(c.get("status") or "")
        if not current and status in ("passed", "needs_fix", "needs_review"):
            display = "stale"
        else:
            display = status
        out.append({
            "id": c.get("id"), "status": display, "raw_status": status,
            "current": current, "created_at": c.get("created_at") or 0,
            "summary": _short(result.get("summary") or "", 160),
            "result": _safe_result(result),
        })
    return out


def _safe_result(result: dict) -> dict:
    if not isinstance(result, dict):
        return {}
    items = []
    for it in result.get("items") or []:
        if not isinstance(it, dict):
            continue
        items.append({"kind": it.get("kind"), "id": it.get("id"),
                      "label": _short(it.get("label"), 120),
                      "verdict": it.get("verdict"), "source": it.get("source"),
                      "reason": _short(it.get("reason")),
                      "evidence": _safe_evidence(it.get("evidence")),
                      "what": _short(it.get("what"))})
    checks = []
    for c in result.get("checks") or []:
        if not isinstance(c, dict):
            continue
        checks.append({"id": c.get("id"), "title": _short(c.get("title"), 120),
                       "ok": c.get("ok"), "detail": _short(c.get("detail")),
                       "state": c.get("state")})
    anchors = []
    for a in result.get("anchors") or []:
        if not isinstance(a, dict):
            continue
        anchors.append({"key": a.get("key"), "ok": a.get("ok"),
                        "detail": _short(a.get("detail"))})
    return {"summary": _short(result.get("summary")), "items": items[:12],
            "checks": checks[:8], "anchors": anchors[:12],
            "missing": [_short(x, 120) for x in (result.get("missing") or [])[:12]],
            "needs_input": [_short(x, 120) for x in (result.get("needs_input") or [])[:12]],
            "message": _short(result.get("message"), 300)}


def _anchor_view(q: dict, rev: dict, items: list[dict]) -> list[dict]:
    values = _json(rev.get("anchors_json") or rev.get("anchors"), {})
    if not isinstance(values, dict):
        values = {}
    status = {str(x.get("id")): x for x in items if x.get("kind") == "manual"}
    out = []
    for spec in q.get("anchors") or []:
        if not isinstance(spec, dict):
            continue
        key = str(spec.get("key"))
        it = status.get(key) or {}
        out.append(dict(_public_anchor(spec), value=values.get(key),
                        display=_fmt_input(values.get(key)),
                        verdict=it.get("verdict") or "", source=it.get("source") or "",
                        problem=it.get("verdict") in BAD))
    return out


def feedback(attempt_id: str, owner_id: str) -> dict:
    return assessment(attempt_id, owner_id)


def assessment_hash(attempt_id: str, conn=None) -> str:
    """返回当前有效判定 hash；传入事务连接时同时校验 revision 快照。

    调用方（finish_job / 幂等创建）持有 BEGIN IMMEDIATE；其他连接在本进程内只读，
    不会在事务中途换 revision。若 revision 不一致或读取失败，返回空串让调用方
    fail closed，绝不把空 hash 当成“无变化”发布通过。
    """
    data = assessment(attempt_id)
    if not data:
        return ""
    if conn is not None:
        r = conn.execute("SELECT id FROM submission_revisions WHERE attempt_id=?"
                         " ORDER BY seq DESC LIMIT 1", (attempt_id,)).fetchone()
        if not r or str(r["id"]) != str(data.get("revision_id") or ""):
            return ""
    return data.get("assessment_hash") or ""


def can_practice(rev: dict) -> bool:
    # No fallback to a possibly edited, withdrawn or unrelated live question.
    q = _frozen_question(rev)
    return bool(not (q.get("design") or {}).get("traditional")
                and (q.get("relation_type") or "interactive") == "interactive"
                and isinstance(q.get("statement"), str) and q["statement"].strip())


@work_store.grade_snapshot()
def practice_revision(owner_id: str, aid: str) -> dict:
    attempt = work_store.get_attempt(aid)
    if not _is_own_attempt(attempt, owner_id) or attempt.get("status") != "submitted":
        return {}
    sub = work_store.get_submission(aid)
    rev = work_store.latest_revision(aid)
    if not sub or not rev or sub.get("revision_id") != rev["id"] or not can_practice(rev):
        return {}
    return rev


def practice_question(rev: dict, display_zh: bool, *, compare=False) -> dict:
    """Project the prompt and comparison separately. Never serialize the frozen question."""
    q = _frozen_question(rev)
    if display_zh:
        q = _display_question(q)
    if not compare:
        return {"code": q.get("code") or rev.get("question_code") or "",
                "title": q.get("title") or "", "statement_html": md.render(q["statement"]),
                "delivery": q.get("delivery") or ""}
    return {"text": rev.get("text") or "",
            "anchors": [{"label": a.get("label") or a["key"], "value": a["display"]}
                        for a in _anchor_view(q, rev, []) if a["display"]],
            "solution_html": md.render(q.get("solution") or "")}


def later_key(fb: dict) -> str:
    """A new verdict, submission or correction makes the old choice inapplicable."""
    if not fb.get("can_practice") or fb.get("status") not in ("needs_fix", "verify"):
        return ""
    newest = next(iter(fb.get("corrections") or []), {})
    # A teacher may revisit an item and give it the same verdict. Keep the
    # correction hash stable while bringing the teacher's new decision back.
    with work_store._grade_read() as db:
        last_review = db.execute("SELECT MAX(ts) FROM item_grades WHERE revision_id=?",
                                 (fb["revision_id"],)).fetchone()[0]
    state = (fb["revision_id"], fb["assessment_hash"], fb["status"], last_review,
             newest.get("id"), newest.get("raw_status"))
    return hashlib.sha256(json.dumps(state).encode()).hexdigest()[:24]


@work_store.grade_snapshot()
def list_rows(owner_id: str, status: str = "open", source: str = "",
              chapter: str = "", display_zh: bool = False, *, collect=None) -> dict:
    status = (status or "open").strip().lower()
    if status not in REVIEW_STATUSES:
        status = "open"
    rows, choices = [], []
    counts = dict.fromkeys(REVIEW_STATUSES, 0)
    index = review_store.practice_index(owner_id)
    for attempt in _submitted_attempts(owner_id):
        if source and _source_of(attempt) != source:
            continue
        fb = assessment(attempt["id"], owner_id, display_zh=display_zh, summary_only=True)
        if not fb or (chapter and fb.get("chapter") != chapter):
            continue
        state = index.get(attempt["id"], {})
        if state.get("revision_id") != fb["revision_id"]:
            state = {}
        key = later_key(fb)
        later = bool(key and state.get("later_key") == key)
        if collect and not fb.get("legacy") and not later:
            collect(fb)
        if status == "bookmark" and fb.get("can_practice") and not fb.get("bookmark"):
            choices.append({k: fb[k] for k in ("attempt_id", "code", "title", "source_title", "submitted_at")})
        # Passed work only enters the review list after an explicit student action.
        bucket = "later" if later else fb["bucket"]
        has_scratch = bool(state.get("has_scratch"))
        if (bucket == "passed" and not fb["bookmark"] and not has_scratch
                and not fb["note"].strip() and not fb["corrections"]):
            continue
        tabs = ["all", bucket]
        if fb["bookmark"]:
            tabs.append("bookmark")
        for tab in tabs:
            counts[tab] += 1
        if status in tabs:
            row = _row_view(fb, attempt)
            row.update(can_practice=bool(fb.get("can_practice")), has_scratch=has_scratch,
                       revision_id=fb["revision_id"], later=later, later_key=key,
                       later_version=state.get("later_version", 0))
            rows.append(row)
    rows.sort(key=lambda r: r["submitted_at"] or 0, reverse=True)
    return {"rows": rows, "counts": counts, "status": status, "choices": choices,
            "source": source, "chapter": chapter}


def _submitted_attempts(owner_id: str) -> list[dict]:
    with work_store._grade_read() as c:
        rows = c.execute("SELECT * FROM attempts WHERE student_id=? AND status='submitted'"
                         " ORDER BY COALESCE(submitted_at, started_at) DESC",
                         (owner_id,)).fetchall()
        return [dict(r) for r in rows]


def _row_view(fb: dict, attempt: dict) -> dict:
    issues = fb.get("issues") or []
    first = issues[0] if issues else None
    status = fb.get("status") or "needs_review"
    current = fb.get("current_correction") or {}
    if status == "passed" and current.get("status") == "passed":
        summary, summary_reason = "correction_passed", ""
    elif status == "passed" and not first:
        summary, summary_reason = "passed", ""
    elif first:
        summary, summary_reason = first.get("label"), first.get("reason")
    else:
        summary, summary_reason = "", ""
    return {
        "attempt_id": fb.get("attempt_id"),
        "title": fb.get("title") or "",
        "code": fb.get("code") or "",
        "chapter": fb.get("chapter") or "",
        "source": fb.get("source") or "practice",
        "source_title": fb.get("source_title") or "",
        "submitted_at": fb.get("submitted_at") or 0,
        "status": status,
        "bucket": fb.get("bucket") or "review",
        "issue_count": len(issues),
        "unknown_count": len(fb.get("unknowns") or []),
        "summary": summary,
        "summary_reason": summary_reason,
        "bookmark": bool(fb.get("bookmark")),
        "legacy": bool(fb.get("legacy")),
    }


# ---------------------------------------------------------------- 订正草稿 / 提交
def _validate_value(value, spec: dict) -> tuple[bool, str]:
    typ = str(spec.get("type") or "text")
    if typ == "text":
        if not isinstance(value, str):
            return False, "应为文本"
        if len(value) > int(spec.get("maxlen") or 500):
            return False, "文本过长（上限 %s 字）" % (spec.get("maxlen") or 500)
        return True, ""
    if typ == "number":
        return (_finite_num(value), "应为有限数字") if not _finite_num(value) else (True, "")
    if typ == "numbers":
        if not isinstance(value, list) or len(value) != int(spec.get("count") or len(value)):
            return False, "数量不符"
        return (all(_finite_num(x) for x in value), "应为有限数字")
    if typ == "ints":
        if not isinstance(value, list) or len(value) != int(spec.get("count") or len(value)):
            return False, "数量不符"
        return (all(_finite_num(x) and float(x).is_integer() for x in value), "应为整数")
    if typ == "vector":
        dim = int(spec.get("dim") or 0)
        return (isinstance(value, list) and dim and len(value) == dim
                and all(_finite_num(x) for x in value), "向量维度或数值不合法")
    if typ == "vectors":
        dim = int(spec.get("dim") or 0)
        lo = int(spec.get("min") or 1)
        hi = int(spec.get("max") or 6)
        if not isinstance(value, list) or not (lo <= len(value) <= hi):
            return False, "向量个数应在 %d–%d 个" % (lo, hi)
        if not all(isinstance(v, list) and dim and len(v) == dim
                   and all(_finite_num(x) for x in v) for v in value):
            return False, "向量维度或数值不合法"
        return True, ""
    if typ == "matrix":
        rows, cols = int(spec.get("rows") or 0), int(spec.get("cols") or 0)
        if not isinstance(value, list) or len(value) != rows:
            return False, "矩阵行数不符"
        if not all(isinstance(r, list) and len(r) == cols
                   and all(_finite_num(x) for x in r) for r in value):
            return False, "矩阵列数或数值不合法"
        return True, ""
    return False, "不支持的锚点类型"


def normalize_anchors(q: dict, values: dict, require: set | None = None) -> tuple[dict, list, list]:
    """只收题目公开锚点；返回 (清洗值, 错误, 空必填)。"""
    values = values if isinstance(values, dict) else {}
    by_key = {str(a.get("key")): a for a in (q.get("anchors") or []) if isinstance(a, dict)}
    clean, errors, missing = {}, [], []
    for key, spec in by_key.items():
        if key not in values:
            if require and key in require:
                missing.append(key)
            continue
        value = values.get(key)
        if value in (None, "", [], {}):
            if require and key in require:
                missing.append(key)
            # 未改的锚点不因为客户端留下空输入而被清空；服务端沿用冻结值。
            continue
        ok, why = _validate_value(value, spec)
        if not ok:
            errors.append("%s: %s" % (key, why))
        else:
            clean[key] = value
    return clean, errors, missing


def _check_answer(conf: dict, inputs: dict):
    fields = conf.get("inputs") or []
    key = conf.get("answer_key") or (fields[0].get("key") if fields else None)
    return inputs.get(key) if key else inputs


def _validate_check_inputs(conf: dict, inputs) -> tuple[bool, str]:
    if not isinstance(inputs, dict):
        return False, "校验输入应为对象"
    fields = conf.get("inputs") or []
    if not fields:
        return _all_json(inputs), "校验输入不合法"
    clean = {str(f.get("key")): inputs.get(f.get("key")) for f in fields if isinstance(f, dict)}
    for f in fields:
        if not isinstance(f, dict):
            continue
        key = str(f.get("key"))
        val = clean.get(key)
        ok, why = _validate_value(val, f)
        if not ok:
            return False, "%s: %s" % (key, why)
    return True, ""


def normalize_checks(q: dict, values: dict) -> tuple[dict, list, list]:
    values = values if isinstance(values, dict) else {}
    by_id = {str(c.get("id")): c for c in (q.get("checks") or []) if isinstance(c, dict)}
    clean, errors, missing = {}, [], []
    for cid, conf in by_id.items():
        if cid not in values:
            continue
        raw = values.get(cid)
        if raw in (None, "", {}, []):
            missing.append(cid)
            continue
        ok, why = _validate_check_inputs(conf, raw)
        if ok:
            fields = conf.get("inputs") or []
            clean[cid] = {str(f.get("key")): raw.get(f.get("key"))
                          for f in fields if isinstance(f, dict)}
        else:
            errors.append("%s: %s" % (cid, why))
    return clean, errors, missing


def _problem_keys(fb: dict) -> tuple[set, set]:
    anchors, checks = set(), set()
    for issue in (fb.get("issues") or []) + (fb.get("unknowns") or []):
        if issue.get("issue_type") == "verify":
            checks.add(str(issue.get("id")))
        elif issue.get("kind") == "manual":
            anchors.add(str(issue.get("id")))
        elif issue.get("kind") == "check":
            checks.add(str(issue.get("id")))
    for c in fb.get("checks") or []:
        if c.get("state") in ("unrun", "failed", "review"):
            checks.add(str(c.get("id")))
    return anchors, checks


def recover_check_inputs(attempt_id: str, before_ts: float) -> dict:
    """只取不晚于提交时间的真实最近一条 check 输入；不猜提交后的尝试。"""
    out = {}
    try:
        for r in work_store.check_runs(attempt_id):
            if before_ts and _f(r.get("ts")) > before_ts:
                continue
            if isinstance(r.get("inputs"), dict) and r.get("inputs"):
                out[str(r.get("check_id"))] = r.get("inputs")
    except Exception:
        return {}
    return out


def prepare_correction(owner_id: str, attempt_id: str, body: dict) -> tuple[dict | None, tuple]:
    """校验并生成订正草稿；不改任何原表。返回 (prepared, error_response)。"""
    fb = assessment(attempt_id, owner_id)
    if not fb or fb.get("legacy"):
        return None, (jsonify_error("这份提交不能订正", 404))
    if not fb.get("correction", {}).get("available"):
        return None, (jsonify_error(fb.get("correction", {}).get("reason") or "订正不可用", 400))
    rev = work_store.latest_revision(attempt_id) or {}
    q = _frozen_question(rev, store.get(fb.get("question_id") or "") or {})
    rubric = _frozen_rubric(rev)
    anchors_in = body.get("anchors") if isinstance(body.get("anchors"), dict) else {}
    checks_in = body.get("checks") if isinstance(body.get("checks"), dict) else {}
    reason = body.get("reason")
    reason = reason if isinstance(reason, str) else ""
    if len(reason) > MAX_REASON:
        return None, (jsonify_error("补充理由超过 4000 字，未提交；原草稿保留。", 400))
    problem_anchors, problem_checks = _problem_keys(fb)
    anchors, aerr, amiss = normalize_anchors(q, anchors_in, require=problem_anchors)
    checks, cerr, cmiss = normalize_checks(q, checks_in)
    errors = aerr + cerr
    missing = amiss + cmiss
    # 失败/未跑/需复核 check 必须有输入；已通过的 check 可沿用提交时真实输入。
    for c in fb.get("checks") or []:
        cid = str(c.get("id"))
        if c.get("state") in ("failed", "unrun") and cid not in checks:
            missing.append(cid)
    body_issue = any(i.get("kind") == "answer" for i in (fb.get("issues") or []))
    if body_issue and not reason.strip():
        missing.append("reason")
    if errors:
        return None, (jsonify_error("输入格式不合法，未提交；原草稿保留。", 400, errors=errors))
    if missing:
        return None, ({"ok": False, "error": "还有必填项没有填完整，未提交。",
                       "missing": list(dict.fromkeys(missing))}, 400)
    payload = {"anchors": anchors, "checks": checks, "reason": reason.strip()}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if len(raw) > MAX_PAYLOAD:
        return None, (jsonify_error("订正内容过长，未提交；原草稿保留。", 400))
    combined = len(rev.get("text") or "") + len(payload["reason"])
    too_long = combined > MAX_COMBINED
    input_hash = hashlib.sha256(
        json.dumps({"base_revision_id": rev.get("id") or "",
                    "base_assessment_hash": fb.get("assessment_hash") or "",
                    "payload": payload}, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")).hexdigest()[:24]
    return {
        "owner_id": owner_id, "attempt_id": attempt_id, "feedback": fb,
        "base_revision_id": rev.get("id") or "",
        "base_assessment_hash": fb.get("assessment_hash") or "",
        "payload": payload, "input_hash": input_hash, "too_long": too_long,
        "rubric": rubric, "question": q,
    }, None


def jsonify_error(message: str, status: int = 400, **extra):
    from flask import jsonify
    data = {"ok": False, "error": message}
    data.update(extra)
    return jsonify(data), status


def _ctx_changed(old: dict, new: dict) -> bool:
    return json.dumps(old or {}, sort_keys=True, ensure_ascii=False) != \
        json.dumps(new or {}, sort_keys=True, ensure_ascii=False)


def _run_checks(q: dict, rev: dict, merged: dict, payload_checks: dict,
                before_ts: float) -> tuple[list, list, bool]:
    recovered = recover_check_inputs(rev.get("attempt_id") or "", before_ts)
    changed = _ctx_changed(_json(rev.get("anchors_json") or rev.get("anchors"), {}), merged)
    frozen = _json(rev.get("checks_json") or rev.get("checks"), {})
    frozen = frozen if isinstance(frozen, dict) else {}
    rows, needs = [], []
    all_ok = True
    for conf in q.get("checks") or []:
        if not isinstance(conf, dict):
            continue
        cid = str(conf.get("id"))
        inputs = payload_checks.get(cid) if cid in payload_checks else recovered.get(cid)
        state, ok, detail = "unrun", None, ""
        if inputs:
            try:
                res = validators.check(conf.get("evaluator") or {},
                                       _check_answer(conf, inputs), merged)
                ok = res.get("ok")
                detail = _short(res.get("detail"))
                state = "passed" if ok is True else ("failed" if ok is False else "review")
            except validators.BadParams as exc:
                state, ok, detail = "failed", False, "校验配置有问题：" + str(exc)
            except Exception as exc:
                state, ok, detail = "review", None, "本次无法核验：" + str(exc)
        else:
            f = frozen.get(cid)
            if isinstance(f, dict) and not changed and f.get("ok") is not None:
                ok = f.get("ok")
                detail = _short(f.get("detail")) + "（本题上下文未变，沿用提交时核验）"
                state = "passed" if ok is True else "failed"
            else:
                state, ok = "unrun", None
                detail = "需要在订正中补这条校验的公开输入。"
                needs.append(cid)
        if ok is not True:
            all_ok = False
        rows.append({"id": cid, "title": conf.get("title") or cid,
                     "ok": ok, "detail": detail, "state": state})
    return rows, needs, all_ok


def _prior_items(fb: dict) -> dict:
    return {(str(x.get("kind")), str(x.get("id"))): x for x in (fb.get("items") or [])}


def _correction_source_quote(item: dict, correction: str) -> bool:
    q = str((item.get("evidence") or {}).get("quote") or "").strip()
    return bool(q and q in (correction or ""))


def _merge_item(kind: str, iid: str, old: dict | None, teacher: dict | None,
                model: dict | None, changed_anchor: bool, correction: str) -> dict:
    base_verdict = None
    source = "ai"
    if teacher and teacher.get("verdict") in VERDICTS:
        base_verdict = str(teacher.get("verdict"))
        source = "teacher"
    elif old and old.get("verdict") in VERDICTS:
        base_verdict = str(old.get("verdict"))
        source = str(old.get("source") or "ai")
    new = dict(model or {})
    new_verdict = str(new.get("verdict") or "uncertain")
    if new_verdict not in VERDICTS:
        new_verdict = "uncertain"
    # 原正确项的保护：只有学生改了这个锚点，或新证据确实来自本次补充理由，
    # 才允许把原本 correct 的项改判；避免无关旧项被模型随机降级、无端重做。
    if base_verdict == "correct" and new_verdict in ("partial", "wrong", "missing"):
        if changed_anchor or _correction_source_quote(new, correction):
            pass
        else:
            new, new_verdict, source = dict(old or {}), "correct", source
    if base_verdict == "correct" and new_verdict == "uncertain" and not changed_anchor:
        new, new_verdict, source = dict(old or {}), "correct", source
    # 教师对未改锚点的正判保留；改了这个锚点则按本次核验。
    if kind == "manual" and teacher and teacher.get("verdict") in VERDICTS and not changed_anchor:
        new = {"kind": kind, "id": iid, "verdict": teacher.get("verdict"),
               "reason": teacher.get("reason") or "", "evidence": {}}
        new_verdict, source = str(teacher.get("verdict")), "teacher"
    if not new:
        new = {"kind": kind, "id": iid, "verdict": "uncertain", "reason": "", "evidence": {}}
    new = dict(new)
    if teacher and str(teacher.get("verdict")) == new_verdict:
        source = "teacher"
    elif old and str(old.get("verdict")) == new_verdict and old.get("source"):
        source = str(old.get("source"))
    elif new_verdict != base_verdict:
        source = "ai"
    new.update(kind=kind, id=iid, verdict=new_verdict, source=source,
               reason=_short(new.get("reason")),
               evidence=_safe_evidence(new.get("evidence")))
    return new


def evaluate(prepared: dict, review_fn=None) -> dict:
    """本次订正核验；返回 status/result，不写库（发布由 job CAS 完成）。"""
    fb = prepared.get("feedback") or {}
    q = prepared.get("question") or {}
    rubric = prepared.get("rubric") or {}
    rev = work_store.get_revision(prepared.get("base_revision_id") or "") or {}
    payload = prepared.get("payload") or {}
    if not rev or not rubric:
        return {"status": "needs_review",
                "result": {"summary": "", "message": "这份提交暂无逐项批改依据，需人工复核。"},
                "error": "暂无逐项批改依据"}
    if prepared.get("too_long"):
        return {"status": "needs_review",
                "result": {"summary": "",
                           "message": "原文加本次补充理由超过 %d 字，系统不截断判分，需人工复核。"
                                      % MAX_COMBINED},
                "error": "订正上下文超限"}
    old_anchors = _json(rev.get("anchors_json") or rev.get("anchors"), {})
    old_anchors = old_anchors if isinstance(old_anchors, dict) else {}
    merged = dict(old_anchors)
    merged.update(payload.get("anchors") or {})
    changed_keys = {k for k, v in (payload.get("anchors") or {}).items()
                    if json.dumps(v, sort_keys=True) != json.dumps(old_anchors.get(k), sort_keys=True)}
    machine = anchor_mod.validate(q.get("code") or "", merged, q.get("anchors") or [])
    machine_rows = [{"key": k, "ok": v.get("ok"), "detail": _short(v.get("detail"))}
                    for k, v in machine.items()]
    # 只有 validator 名称不是 manual 的锚点才算机器项。manual 的达成由本次
    # merge 后的语义项判定；它们的 ok=None 不得阻挡通过。
    specs = {str(a.get("key")): a for a in (q.get("anchors") or []) if isinstance(a, dict)}
    rubric_manual_keys = {str(x.get("key")) for x in (rubric.get("manual_anchors") or [])}
    manual_validator_keys = {
        k for k, spec in specs.items()
        if str(((spec.get("validator") or {}).get("name")) or "") == "manual"
    }
    # 老题可能没有 validator 字段；rubric 明确列为 manual 的锚点，即使
    # validate 返回 ok=None 也按语义项处理，不能当机器失败。
    manual_validator_keys |= {k for k, v in machine.items()
                              if v.get("ok") is None and k in rubric_manual_keys}
    blocking = [(k, v) for k, v in machine.items()
                if k not in manual_validator_keys and v.get("ok") is not True]
    machine_ok = not blocking
    unscoped_manual = sorted(k for k in manual_validator_keys if k not in rubric_manual_keys)
    before_ts = _f((work_store.get_submission(prepared.get("attempt_id") or "") or {})
                   .get("ts") or rev.get("created_at"))
    check_rows, needs_input, checks_ok = _run_checks(
        q, rev, merged, payload.get("checks") or {}, before_ts)
    if needs_input:
        # 缺少可恢复的校验输入时先让学生补，不为一次注定不通过的核验付费。
        return {"status": "needs_fix",
                "result": {"summary": "本次订正还缺少校验输入，补齐后再交。",
                           "items": [], "checks": check_rows, "anchors": machine_rows,
                           "missing": list(needs_input), "needs_input": list(needs_input),
                           "message": ""},
                "error": ""}
    if unscoped_manual:
        return {"status": "needs_review",
                "result": {"summary": "这道题的人工判定项尚未建立逐项依据，暂不能自动核验。",
                           "items": [], "checks": check_rows, "anchors": machine_rows,
                           "message": "这道题的人工判定项尚未建立逐项依据，暂不能自动核验。"},
                "error": "人工判定项缺少逐项依据"}
    correction_text = payload.get("reason") or ""
    original_text = rev.get("text") or ""
    if review_fn is None:
        review_fn = ai_review.review_correction
    prior = _prior_items(fb)
    teacher_items = work_store.item_grade_map(rev.get("id") or "")
    try:
        model_res = review_fn(q, original_text, correction_text, merged, machine,
                              rubric, _json(rev.get("policy_json"), {}), fb.get("items") or [])
    except Exception as exc:
        return {"status": "failed",
                "result": {"summary": "", "message": "核验失败，可稍后手动重试。",
                           "checks": check_rows, "anchors": machine_rows},
                "error": "%s: %s" % (type(exc).__name__, str(exc)[:150])}
    model_status = str((model_res or {}).get("status") or "")
    if model_status == "failed":
        return {"status": "failed",
                "result": {"summary": "", "message": "核验失败，可稍后手动重试。",
                           "checks": check_rows, "anchors": machine_rows},
                "error": str((model_res or {}).get("error") or "")[:200]}
    checked = grading.validate_ai_payload(
        {"items": [x for x in (model_res or {}).get("items") or [] if isinstance(x, dict)]},
        rubric, original_text + "\n\n【本次订正】\n" + correction_text, merged)
    if not checked.get("ok"):
        return {"status": "failed",
                "result": {"summary": "", "message": "核验结果格式不合法，需重试或人工复核。",
                           "checks": check_rows, "anchors": machine_rows},
                "error": checked.get("error") or "invalid payload"}
    model_status = str(checked.get("status") or model_status)
    model_items = {(str(x.get("kind")), str(x.get("id"))): x
                   for x in checked.get("items") or [] if isinstance(x, dict)}
    merged_items = []
    for spec in rubric.get("answer_items") or []:
        iid = str(spec.get("id"))
        old = prior.get(("answer", iid))
        model = model_items.get(("answer", iid))
        merged_items.append(_merge_item("answer", iid, old, teacher_items.get(iid), model,
                                        False, correction_text))
    for spec in rubric.get("manual_anchors") or []:
        key = str(spec.get("key"))
        old = prior.get(("manual", key))
        model = model_items.get(("manual", key))
        teacher = teacher_items.get(key)
        if teacher and teacher.get("kind") != "manual":
            teacher = None
        merged_items.append(_merge_item("manual", key, old, teacher, model,
                                        key in changed_keys, correction_text))
    for it in merged_items:
        it["label"] = _label_for(rubric, it)
        # 已达成的项不再给“去修正”建议。
        it["what"] = "" if it.get("verdict") == "correct" else _what_to_fix(
            it.get("kind"), it.get("verdict"))
    model_uncertain = any(it.get("verdict") == "uncertain" for it in merged_items)
    all_items_correct = bool(merged_items) and all(
        it.get("verdict") == "correct" for it in merged_items)
    if model_status == "needs_review" and not all_items_correct:
        model_uncertain = True
    if needs_input:
        status = "needs_fix"
        summary = "本次订正还缺少校验输入，补齐后再交。"
    elif model_uncertain or any(it.get("verdict") == "pending" for it in merged_items):
        status = "needs_review"
        summary = "本次订正仍需人工复核。"
    elif not machine_ok or not checks_ok:
        status = "needs_fix"
        summary = "机器锚点或校验仍未通过，先修正后再交。"
    elif not all_items_correct:
        status = "needs_fix"
        summary = "仍有评分项未达到要求，按理由继续修正。"
    else:
        status = "passed"
        summary = "本次订正通过。"
    result = {
        "summary": summary,
        "items": [{"kind": it.get("kind"), "id": it.get("id"), "label": it.get("label"),
                   "verdict": it.get("verdict"), "source": it.get("source"),
                   "reason": it.get("reason"), "evidence": it.get("evidence"),
                   "what": it.get("what")} for it in merged_items],
        "checks": check_rows,
        "anchors": machine_rows,
        "missing": [x for x in needs_input],
        "needs_input": [x for x in needs_input],
        "message": "",
        "model_status": model_status,
    }
    return {"status": status, "result": result, "error": ""}


def _label_for(rubric: dict, item: dict) -> str:
    if item.get("kind") == "answer":
        for x in rubric.get("answer_items") or []:
            if str(x.get("id")) == str(item.get("id")):
                return x.get("label") or ""
    for x in rubric.get("manual_anchors") or []:
        if str(x.get("key")) == str(item.get("id")):
            return x.get("key") or ""
    return ""


def _fmt_input(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        if value and isinstance(value[0], list):
            return "\n".join(", ".join(_fmt_input(x) for x in row) for row in value)
        return ", ".join(_fmt_input(x) for x in value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def correction_form(fb: dict) -> dict:
    """把订正表格转成可刷新恢复的输入初值；draft 优先级最高。"""
    draft = fb.get("draft") or {}
    payload = draft.get("payload") if isinstance(draft.get("payload"), dict) else {}
    da = payload.get("anchors") if isinstance(payload.get("anchors"), dict) else {}
    dc = payload.get("checks") if isinstance(payload.get("checks"), dict) else {}
    anchors = []
    for a in fb.get("anchors") or []:
        key = str(a.get("key"))
        raw = da.get(key) if key in da else a.get("value")
        anchors.append(dict(a, input_value=_fmt_input(raw), from_draft=key in da))
    checks = []
    for c in fb.get("checks") or []:
        cid = str(c.get("id"))
        conf = next((x for x in (fb.get("checks") or []) if str(x.get("id")) == cid), {})
        values = dc.get(cid) if isinstance(dc.get(cid), dict) else (conf.get("original_inputs") or {})
        rows = []
        for inp in conf.get("inputs") or []:
            key = str(inp.get("key"))
            rows.append(dict(inp, input_value=_fmt_input((values or {}).get(key))))
        checks.append(dict(c, input_rows=rows, from_draft=isinstance(dc.get(cid), dict)))
    return {"anchors": anchors, "checks": checks, "reason": payload.get("reason") or "",
            "draft": draft}


def public_feedback(fb: dict, include_detail: bool = True) -> dict:
    """API 只回安全字段；不返回 rubric 细则、hidden_test、raw、lease。"""
    if not fb:
        return {}
    out = {
        "ok": True, "attempt_id": fb.get("attempt_id"),
        "revision_id": fb.get("revision_id"),
        "assessment_hash": fb.get("assessment_hash"),
        "status": fb.get("status"), "bucket": fb.get("bucket"),
        "legacy": bool(fb.get("legacy")),
        "can_practice": bool(fb.get("can_practice")),
        "source": fb.get("source"), "source_title": fb.get("source_title") or "",
        "code": fb.get("code") or "", "title": fb.get("title") or "",
        "chapter": fb.get("chapter") or "", "submitted_at": fb.get("submitted_at") or 0,
        "score": fb.get("score") or {},
        "ai_status": fb.get("ai_status") or "",
        "teacher_overall": fb.get("teacher_overall") or None,
        "review_comment": fb.get("review_comment") or "",
        "bookmark": bool(fb.get("bookmark")),
        "note": fb.get("note") or "",
        "issues": fb.get("issues") or [],
        "unknowns": fb.get("unknowns") or [],
        "correction": fb.get("correction") or {"available": False, "reason": ""},
        "corrections": fb.get("corrections") or [],
        "current_correction": fb.get("current_correction"),
        "draft": fb.get("draft") or {},
    }
    if include_detail:
        out.update({
            "items": fb.get("items") or [],
            "checks": fb.get("checks") or [],
            "anchors": fb.get("anchors") or [],
            "question": fb.get("question") or {},
            "solution_html": fb.get("solution_html") or "",
            "original_text": fb.get("original_text") or "",
        })
    return out
