# -*- coding: utf-8 -*-
"""AI 批改 v5 的固定评分项校验与 canonical 最终成绩。

原则：
  * 评分项、权重来自冻结的 rubric，模型只给固定 id 的 verdict；
  * 证据必须能在学生正文或锚点值里逐字找到；
  * 教师按项改判优先于 AI；未判/待复核/失败不冒充完整总分；
  * 详情、列表、CSV 都只调用 compute_final()。
"""
from __future__ import annotations

import json
import re
import store
import rubrics
import work_store

VERDICTS = {"correct", "partial", "wrong", "missing", "uncertain"}
ANSWER_KIND = "answer"
MANUAL_KIND = "manual"
MAX_QUOTE = 200
MAX_REASON = 60
MAX_SUMMARY = 60
_BARE_CUE = re.compile(
    r"[\s,，;；:：。.!]*(?:因此|所以|由此可得|从而|于是|代入得|计算得|正交分解给出|"
    r"可以直接用|才可以直接用|therefore|thus|hence|so)[\s,，;；:：。.!]*", re.I)


def _f(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _r1(value) -> float:
    return round(_f(value), 1)


def _clean_reason(value) -> str:
    s = re.sub(r"\s+", " ", str(value or "")).strip()
    return s[:MAX_REASON]


def _clean_summary(value) -> str:
    s = re.sub(r"\s+", " ", str(value or "")).strip()
    return s[:MAX_SUMMARY]


def _collapse(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _anchor_text(value) -> str:
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        return str(value or "")


def _quote_in(quote: str, source: str) -> bool:
    quote = str(quote or "").strip()
    if not quote:
        return False
    if quote in source:
        return True
    return _collapse(quote) in _collapse(source)


def _blank(value) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _evidence_ok(ev: dict, text: str, anchors: dict, manual_keys: set[str]) -> tuple[bool, str]:
    if not isinstance(ev, dict):
        return False, "缺少证据对象"
    source = str(ev.get("source") or "").strip()
    quote = str(ev.get("quote") or "").strip()
    if len(quote) > MAX_QUOTE:
        return False, "证据引文过长"
    if source == "text":
        if not quote:
            return False, "缺逐字引文"
        return _quote_in(quote, text or ""), "引文未在学生正文中找到"
    if source.startswith("anchor:"):
        key = source.split(":", 1)[1].strip()
        if key not in manual_keys:
            return False, "evidence 指向不存在的锚点"
        if key not in (anchors or {}):
            return False, "学生没有该锚点作答"
        if not quote:
            return False, "缺逐字引文"
        return _quote_in(quote, _anchor_text((anchors or {}).get(key))), "引文未在锚点值中找到"
    return False, "source 只能是 text 或 anchor:<key>"


def validate_ai_payload(parsed: dict, rubric: dict, text: str, anchors: dict, *,
                        require_body_evidence: bool = False) -> dict:
    """把模型输出收束为固定评分项。

    返回 {ok, status, items, summary, error, errors}。
    status: completed / needs_review。解析成功但证据/项集合有问题时为 needs_review，
    问题项降为 uncertain，绝不按模型自报分值计分。
    """
    if not isinstance(parsed, dict):
        return {"ok": False, "status": "needs_review", "items": [], "summary": "",
                "error": "模型输出不是对象", "errors": ["not_object"]}
    answer_items = rubric.get("answer_items") or []
    manual = rubric.get("manual_anchors") or []
    expected = {("answer", str(x.get("id"))): x for x in answer_items}
    expected.update({("manual", str(x.get("key"))): x for x in manual})
    manual_keys = {str(x.get("key")) for x in manual}
    raw_items = parsed.get("items")
    errors: list[str] = []
    if not isinstance(raw_items, list):
        return {"ok": False, "status": "needs_review", "items": [], "summary": "",
                "error": "items 不是数组", "errors": ["items_not_list"]}

    by_key: dict[tuple[str, str], dict] = {}
    order: list[tuple[str, str]] = []
    for idx, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            errors.append("item_%d_not_object" % idx)
            continue
        if "score" in raw or "points" in raw or "weight" in raw:
            errors.append("model_returned_score")
        iid = str(raw.get("id") or "").strip()
        # 模型可以只回 id；kind 从固定表推断。也接受 kind 字段。
        matches = [(k, v) for (k, v) in expected.items() if k[1] == iid]
        if len(matches) != 1:
            errors.append("unknown_or_duplicate_id:%s" % (iid or "?"))
            continue
        key, spec = matches[0]
        if key in by_key:
            errors.append("duplicate_id:%s" % iid)
            continue
        verdict = str(raw.get("verdict") or "").strip().lower()
        reason = _clean_reason(raw.get("reason"))
        item = {"kind": key[0], "id": key[1], "verdict": verdict,
                "evidence": {"source": "", "quote": ""}, "reason": reason,
                "valid": True, "error": ""}
        if verdict not in VERDICTS:
            item.update(valid=False, verdict="uncertain", error="非法 verdict")
            errors.append("bad_verdict:%s" % iid)
        ev = raw.get("evidence") if isinstance(raw.get("evidence"), dict) else {}
        quote = str(ev.get("quote") or "").strip()
        source = str(ev.get("source") or "").strip()
        item["evidence"] = {"source": source, "quote": quote}
        # 正文项必须引用学生正文，不能拿数值锚点反推论证。
        if key[0] == "answer" and source and source != "text":
            item.update(valid=False, verdict="uncertain", error="正文项证据必须来自 text")
            errors.append("bad_evidence:%s" % iid)
        elif key[0] == "manual" and _blank((anchors or {}).get(key[1])) \
                and verdict in ("correct", "partial"):
            item.update(valid=False, verdict="uncertain",
                        error="锚点为空，不能用正文补分")
            errors.append("blank_manual:%s" % iid)
        elif key[0] == "manual" and verdict == "missing" and not _blank((anchors or {}).get(key[1])):
            item.update(valid=False, verdict="uncertain", error="该锚点已有作答，不能判为缺项")
            errors.append("filled_manual_missing:%s" % iid)
        elif verdict in ("correct", "partial", "wrong"):
            ok, why = _evidence_ok(ev, text, anchors or {}, manual_keys)
            if ok and require_body_evidence and key[0] == ANSWER_KIND and _BARE_CUE.fullmatch(quote):
                ok, why = False, "证据只有提示语，需引用实际作答"
            if not ok:
                item.update(valid=False, verdict="uncertain", error=why)
                errors.append("bad_evidence:%s" % iid)
        elif verdict == "missing":
            # missing 允许空证据；只有模型真的给了引文时才核实。
            if quote:
                ok, why = _evidence_ok(ev, text, anchors or {}, manual_keys)
                if not ok:
                    item.update(valid=False, verdict="uncertain", error=why)
                    errors.append("bad_evidence:%s" % iid)
            else:
                item["evidence"] = {"source": "", "quote": ""}
        elif verdict == "uncertain":
            if quote or source:
                ok, why = _evidence_ok(ev, text, anchors or {}, manual_keys)
                if not ok:
                    item["evidence"] = {"source": "", "quote": ""}
        by_key[key] = item
        order.append(key)

    items: list[dict] = []
    for key, spec in expected.items():
        item = by_key.get(key)
        if not item:
            errors.append("missing_id:%s" % key[1])
            item = {"kind": key[0], "id": key[1], "verdict": "uncertain",
                    "evidence": {"source": "", "quote": ""},
                    "reason": "模型未返回这一评分项，需教师复核。",
                    "valid": False, "error": "missing_id"}
        items.append(item)
    # 结构性问题（多项/重复/自报分值）不能靠其余“看起来对”的项凑出确定分。
    fatal = any(e in ("model_returned_score", "items_not_list") or
                e.startswith(("unknown_or_duplicate_id", "duplicate_id", "item_"))
                for e in errors)
    if fatal:
        for item in items:
            if item.get("verdict") != "uncertain" or item.get("valid"):
                item.update(valid=False, verdict="uncertain",
                            reason="模型未严格按固定评分项返回，需教师复核。")
    # 输出顺序固定为 rubric 顺序；未知/重复项已进 errors。
    status = "needs_review" if errors or any(x.get("verdict") == "uncertain" for x in items) else "completed"
    return {"ok": True, "status": status, "items": items,
            "summary": _clean_summary(parsed.get("summary")),
            "error": "" if status == "completed" else "；".join(dict.fromkeys(errors)),
            "errors": list(dict.fromkeys(errors))}


def body_from_items(rubric: dict, items: list[dict], policy: dict | None = None,
                    full_points=None) -> dict:
    """正文已知分/完整性；rubric 基准 3 分，按 question.answer_points 缩放（0 合法）。"""
    ratio = rubrics.partial_ratio(rubric, policy)
    base = sum(_f(x.get("points")) for x in (rubric.get("answer_items") or []))
    full = base if full_points is None else _f(full_points, 0.0)
    scale = (full / base) if base else 0.0
    by_id = {str(x.get("id")): x for x in (items or [])
             if x.get("kind") == ANSWER_KIND}
    known = 0.0
    max_points = full
    pending: list[str] = []
    rows: list[dict] = []
    for it in rubric.get("answer_items") or []:
        iid = str(it.get("id"))
        points = _f(it.get("points")) * scale
        got = by_id.get(iid)
        verdict = str((got or {}).get("verdict") or "")
        if verdict == "correct":
            pts = points
        elif verdict == "partial":
            pts = points * ratio
        elif verdict in ("wrong", "missing"):
            pts = 0.0
        else:
            pts = None
            pending.append(iid)
        if pts is not None:
            known += pts
        rows.append({"id": iid, "label": it.get("label") or "", "points": round(points, 2),
                     "verdict": verdict or "pending", "awarded": None if pts is None else round(pts, 2),
                     "reason": (got or {}).get("reason") or "",
                     "evidence": (got or {}).get("evidence") or {}})
    return {"known": _r1(known), "max": _r1(max_points),
            "complete": not pending, "pending": pending, "items": rows}


def _manual_map(items: list[dict]) -> dict[str, dict]:
    return {str(x.get("id")): x for x in (items or []) if x.get("kind") == MANUAL_KIND}


def _manual_grade(teacher: dict | None, ai: dict | None, machine_ok) -> str:
    """返回 correct/partial/wrong/missing/uncertain/pending。"""
    if teacher:
        return str(teacher.get("verdict") or "uncertain")
    if ai:
        return str(ai.get("verdict") or "uncertain")
    if machine_ok is True:
        return "correct"
    if machine_ok is False:
        return "wrong"
    return "pending"


def anchor_from_revision(q: dict, revision: dict, rubric: dict, ai_items: list[dict],
                         teacher_items: dict, policy: dict | None = None, *,
                         machine_overrides: dict | None = None, check_overrides: dict | None = None) -> dict:
    ratio = rubrics.partial_ratio(rubric, policy)
    spec = q.get("anchors") or []
    checks = q.get("checks") or []
    frozen_checks = revision.get("checks") or {}
    verdict = revision.get("verdict") or {}
    manual_ai = _manual_map(ai_items)
    manual_teacher = {k: v for k, v in (teacher_items or {}).items() if v.get("kind") == MANUAL_KIND}
    manual_keys = {str(item.get("key")) for item in rubric.get("manual_anchors") or []}
    n = len(spec) + len(checks)
    full = _f(q.get("anchor_points"), 4.0)
    if n == 0:
        return {"known": None, "max": None, "complete": True, "pending": [], "items": []}
    weight = 0.0
    pending: list[str] = []
    rows: list[dict] = []
    for s in spec:
        key = str(s.get("key"))
        mech = (verdict or {}).get(key) or {}
        teacher = manual_teacher.get(key) or (machine_overrides or {}).get(key)
        ai = manual_ai.get(key)
        status = _manual_grade(teacher, ai, mech.get("ok"))
        if (teacher or ai) and _blank((revision.get("anchors") or {}).get(key)) \
                and status in ("correct", "partial"):
            status = "pending"
        if status == "correct":
            weight += 1.0
        elif status == "partial":
            weight += ratio
        elif status in ("wrong", "missing"):
            weight += 0.0
        else:
            pending.append(key)
        review_kind = "manual" if key in manual_keys or (s.get("validator") or {}).get("name") == "manual" else "anchor"
        rows.append({"kind": "anchor", "id": key, "label": s.get("label") or key,
                     "verdict": status, "review_kind": review_kind,
                     "source": ("teacher" if teacher else ("ai" if ai else "machine")),
                     "reason": (teacher or ai or {}).get("reason") or mech.get("detail") or "",
                     "evidence": (teacher or ai or {}).get("evidence") or {}})
    for c in checks:
        cid = str(c.get("id"))
        r = (frozen_checks or {}).get(cid)
        ok = None if r is None else r.get("ok")
        teacher = (check_overrides or {}).get(cid)
        if teacher:
            status = teacher["verdict"]
        else:
            status = "correct" if ok is True else ("pending" if r is not None and ok is None else "wrong")
        if status == "correct":
            weight += 1.0
        elif status == "partial":
            weight += ratio
        elif status in ("pending", "uncertain"):
            pending.append(cid)
        rows.append({"kind": "check", "id": cid, "label": c.get("title") or cid,
                     "verdict": status, "source": "teacher" if teacher else "machine", "review_kind": "check",
                     "reason": (teacher or {}).get("reason") or (r or {}).get("detail") or ("没跑过" if r is None else ""),
                     "evidence": {}})
    return {"known": _r1(full * weight / n), "max": _r1(full),
            "complete": not pending, "pending": pending, "items": rows}


def _deductions(body: dict, manual: dict, limit: int = 8) -> list[dict]:
    out = []
    for item in body.get("items") or []:
        if item.get("verdict") in ("partial", "wrong", "missing"):
            reason = _clean_reason(item.get("reason"))
            if not reason:
                reason = "这一项未达到评分标准。"
            out.append({"id": item.get("id"), "label": item.get("label"), "review_kind": "answer",
                        "verdict": item.get("verdict"), "reason": reason,
                        "evidence": item.get("evidence") or {}})
    for item in manual.get("items") or []:
        if item.get("kind") == "anchor" and item.get("verdict") in ("partial", "wrong", "missing"):
            reason = _clean_reason(item.get("reason"))
            if not reason:
                reason = "锚点判定未达到标准。"
            out.append({"id": item.get("id"), "label": item.get("label"), "review_kind": item["review_kind"],
                        "verdict": item.get("verdict"), "reason": reason,
                        "evidence": item.get("evidence") or {}})
    out.sort(key=lambda x: (0 if x.get("verdict") == "missing" else 1))
    return out[:limit]


def _annotations(body: dict, manual: dict) -> list[dict]:
    out = []
    for item in (body.get("items") or []) + (manual.get("items") or []):
        ev = item.get("evidence") or {}
        quote = str(ev.get("quote") or "").strip()
        if not quote:
            continue
        if str(ev.get("source") or "") != "text":
            continue
        if item.get("verdict") in ("missing", "uncertain", "pending"):
            continue
        out.append({"item": item.get("id"), "label": item.get("label"), "quote": quote,
                    "review_kind": item.get("review_kind", "answer"),
                    "verdict": item.get("verdict"), "reason": item.get("reason") or ""})
    return out[:8]


def _legacy_revision(attempt_id: str, sub: dict, q: dict) -> dict:
    binding = rubrics.find_for_question(q)
    rubric = rubrics.frozen(binding["rubric"]) if binding.get("ok") else {}
    return {
        "id": "legacy:" + attempt_id,
        "attempt_id": attempt_id,
        "question_id": (q or {}).get("id") or "",
        "question_code": (q or {}).get("code") or "",
        "question_hash": sorted(rubrics.question_fingerprints(q))[0] if q else "",
        "content_hash": "",
        "rubric_version": binding.get("version") or "" if binding.get("ok") else "",
        "rubric_hash": binding.get("hash") or "" if binding.get("ok") else "",
        "rubric": rubric,
        "policy": binding.get("policy") or {} if binding.get("ok") else {},
        "question": q or {},
        "blocks": sub.get("blocks") or {},
        "anchors": sub.get("anchors") or {},
        "text": sub.get("text") or "",
        "verdict": sub.get("verdict") or {},
        "missing": sub.get("missing") or [],
        "checks": work_store.check_summary(attempt_id),
        "created_at": sub.get("ts") or 0,
        "legacy": True,
    }


def _current_revision(attempt_id: str, sub: dict, q: dict) -> dict:
    rev = work_store.latest_revision(attempt_id)
    if not rev:
        return _legacy_revision(attempt_id, sub, q)
    try:
        rev["rubric"] = json.loads(rev.get("rubric_json") or "{}")
    except Exception:
        rev["rubric"] = {}
    try:
        rev["question"] = json.loads(rev.get("question_json") or "{}")
    except Exception:
        rev["question"] = q or {}
    try:
        rev["checks"] = json.loads(rev.get("checks_json") or "{}")
    except Exception:
        rev["checks"] = {}
    try:
        rev["policy"] = json.loads(rev.get("policy_json") or "{}")
    except Exception:
        rev["policy"] = {}
    try:
        rev["anchors"] = json.loads(rev.get("anchors_json") or "{}")
        rev["verdict"] = json.loads(rev.get("verdict_json") or "{}")
        rev["blocks"] = json.loads(rev.get("blocks_json") or "{}")
        rev["missing"] = json.loads(rev.get("missing_json") or "[]")
    except Exception:
        pass
    for k in ("blocks_json", "anchors_json", "verdict_json", "missing_json",
              "checks_json", "rubric_json", "question_json", "policy_json"):
        rev.pop(k, None)
    rev["legacy"] = False
    return rev


def _teacher_covers_all(rubric: dict, teacher_items: dict) -> bool:
    answer_ids = {str(x.get("id")) for x in rubric.get("answer_items") or []}
    manual_keys = {str(x.get("key")) for x in rubric.get("manual_anchors") or []}
    got = {str(k) for k, v in (teacher_items or {}).items()
           if v.get("verdict") in ("correct", "partial", "wrong", "missing")}
    return answer_ids <= got and manual_keys <= got


def _all_items_resolved(rubric: dict, ai_items: list[dict], teacher_items: dict,
                        anchor: dict, ai_current_ok: bool,
                        overall_answer: bool = False) -> bool:
    """每项要么有同版本教师裁决，要么有当前 AI 的有效非 uncertain 结论。

    overall_answer=True 表示同 revision 的教师整份正文覆盖已生效；正文项整体解决，
    不要求逐项再判，也不伪造逐项结论。
    """
    tmap = teacher_items or {}
    valid = {"correct", "partial", "wrong", "missing"}
    if not overall_answer:
        for it in rubric.get("answer_items") or []:
            iid = str(it.get("id"))
            t = tmap.get(iid)
            if t and t.get("verdict") in valid:
                continue
            if ai_current_ok:
                ai = next((x for x in ai_items or [] if str(x.get("id")) == iid
                           and x.get("kind") == ANSWER_KIND), None)
                if ai and ai.get("valid", True) and ai.get("verdict") in valid:
                    continue
            return False
    amap = {str(x.get("id")): x for x in (anchor or {}).get("items") or []
            if str(x.get("kind")) == "anchor"}
    for it in rubric.get("manual_anchors") or []:
        key = str(it.get("key"))
        t = tmap.get(key)
        if t and t.get("verdict") in valid:
            continue
        if ai_current_ok:
            ai = next((x for x in ai_items or [] if str(x.get("id")) == key
                       and x.get("kind") == MANUAL_KIND), None)
            if ai and ai.get("valid", True) and ai.get("verdict") in valid:
                continue
        if (amap.get(key) or {}).get("verdict") in valid:
            continue
        return False
    return True


def _status_from(complete: bool, job: dict | None, ai_run: dict | None,
                 anchor: dict, body: dict, reasons: list[str]) -> str:
    if complete:
        return "completed"
    if any(r in ("no_rubric", "rubric_version_mismatch", "rubric_unavailable") for r in reasons):
        return "needs_review"
    if any(str(x.get("verdict")) == "uncertain"
           for x in (body.get("items") or []) + (anchor.get("items") or [])):
        return "needs_review"
    job_status = str((job or {}).get("status") or "")
    ai_status = str((ai_run or {}).get("status") or "")
    if job_status in ("pending", "running") or ai_status == "pending":
        return "pending"
    if job_status == "failed" or ai_status == "failed":
        return "failed"
    if job_status == "needs_review" or ai_status == "needs_review":
        return "needs_review"
    if not anchor.get("complete") or not body.get("complete"):
        return "pending"
    return "pending"


def content_scores(final: dict) -> tuple[float, float]:
    """Mathematical work only. A question without anchors has no anchor maximum."""
    anchor, body = final["anchor"], final["body"]
    return ((anchor["known"] or 0) + body["known"], (anchor["max"] or 0) + body["max"])


def compute_final(attempt_id: str, q: dict | None = None, include_items: bool = True) -> dict:
    """唯一的最终成绩计算入口。未完成时 total 为 None，known 仍可展示。"""
    sub = work_store.get_submission(attempt_id)
    attempt = work_store.get_attempt(attempt_id) or {}
    q = q or store.get(attempt.get("question_id") or "") or {}
    if not sub:
        return {"attempt_id": attempt_id, "status": "unsubmitted", "complete": False,
                "total": None, "known": None, "possible": None,
                "reasons": ["unsubmitted"], "revision_id": "", "review_status": "",
                "review_comment": "", "review_answer_points": None,
                "rubric_version": "", "rubric_hash": "", "job_status": "",
                "anchor": {"known": None, "max": _f(q.get("anchor_points"), 4),
                           "complete": False, "pending": [], "items": []},
                "body": {"known": 0.0, "max": rubrics.BODY_POINTS, "complete": False,
                         "pending": [], "items": []},
                "interaction": {"known": None, "max": _f(q.get("interaction_points"), 3),
                                "complete": False, "points": None},
                "ai_status": "", "ai_summary": "", "ai_model": "",
                "deductions": [], "passed": [], "annotations": [], "items": []}
    rev = _current_revision(attempt_id, sub, q)
    score_q = rev.get("question") or q
    rubric = rev.get("rubric") or {}
    reasons: list[str] = []
    if not rubric:
        lost = rubrics.find_for_question(score_q)
        reasons.append(lost.get("reason") or "no_rubric")
    ai_run = work_store.latest_ai_run(rev.get("id") or "")
    job = work_store.latest_job_for_revision(rev.get("id") or "")
    teacher_items = work_store.item_grade_map(rev.get("id") or "")
    ai_items = []
    if ai_run and str(ai_run.get("status") or "") != "failed":
        try:
            ai_items = json.loads(ai_run.get("items_json") or "[]")
        except Exception:
            ai_items = []
    policy = rev.get("policy") or {}
    if not policy:
        binding = rubrics.find_for_question(score_q)
        policy = binding.get("policy") or {}
    anchor = anchor_from_revision(score_q, rev, rubric, ai_items, teacher_items, policy,
                                  machine_overrides=work_store.item_grade_map(rev["id"], ("anchor",)),
                                  check_overrides=work_store.item_grade_map(rev["id"], ("check",)))
    answer_full = _f(score_q.get("answer_points"), 3.0) if score_q.get("answer_points") is not None else 3.0
    body = body_from_items(rubric, ai_items, policy, answer_full) if rubric else {
        "known": 0.0, "max": answer_full, "complete": False,
        "pending": ["rubric"], "items": []}
    # 教师对正文项的改判直接覆盖 AI；未被覆盖的项保留 AI 结果。
    if rubric:
        body = _apply_teacher_body(body, rubric, teacher_items, policy, answer_full)
    # 旧接口的整份正文改判：只在没有逐项改判时生效，保持兼容。
    tr = work_store.get_teacher_review(rev.get("id") or "") or {}
    has_answer_item_grade = any(v.get("kind") == ANSWER_KIND for v in teacher_items.values())
    if tr.get("answer_points") is not None and not has_answer_item_grade:
        body = dict(body, known=_r1(min(_f(tr.get("answer_points")), _f(body.get("max"), 3))),
                    complete=True, pending=[], teacher_overall=True, items=[])
    interaction = _interaction_from_grade(attempt_id, rev, score_q)
    if not anchor.get("complete"):
        reasons.extend("anchor_pending:%s" % x for x in anchor.get("pending") or [])
    if not body.get("complete"):
        reasons.extend("body_pending:%s" % x for x in body.get("pending") or [])
    if not interaction.get("complete"):
        reasons.append("interaction_pending")
    job_status = str((job or {}).get("status") or "")
    ai_current_ok = (bool(ai_run) and str(ai_run.get("status") or "") in ("completed", "needs_review")
                     and job_status not in ("pending", "running", "failed", "stale"))
    overall_answer = tr.get("answer_points") is not None and not has_answer_item_grade
    resolved_all = bool(rubric) and _all_items_resolved(
        rubric, ai_items, teacher_items, anchor, ai_current_ok, overall_answer=overall_answer)
    blocked = not resolved_all
    if blocked:
        reasons.append("ai_not_accepted")
    complete = (bool(rubric) and not blocked and anchor.get("complete")
                and body.get("complete") and interaction.get("complete"))
    status = _status_from(complete, job, ai_run, anchor, body, reasons)
    known = _r1(_f(anchor.get("known")) + _f(body.get("known")) + _f(interaction.get("known")))
    possible = _r1(_f(anchor.get("max")) + _f(body.get("max")) + _f(interaction.get("max")))
    status = status if complete else status
    if status == "completed" and not complete:
        status = "pending"
    review = work_store.get_teacher_review(rev.get("id") or "")
    review_status = (review or {}).get("status") or ""
    review_comment = (review or {}).get("comment") or ""
    review_answer_points = (review or {}).get("answer_points")
    if not review and rev.get("legacy"):
        g = work_store.get_grade(attempt_id) or {}
        review_status = g.get("review_status") or ""
        review_comment = g.get("review_comment") or ""
        review_answer_points = g.get("answer_points")
    deductions = _deductions(body, anchor)
    passed = [{"id": x.get("id"), "label": x.get("label"), "verdict": x.get("verdict"), "review_kind": "answer"}
              for x in (body.get("items") or []) if x.get("verdict") == "correct"]
    passed += [{"id": x.get("id"), "label": x.get("label"), "verdict": x.get("verdict"), "review_kind": x["review_kind"]}
               for x in (anchor.get("items") or []) if x.get("verdict") == "correct"]
    return {
        "attempt_id": attempt_id,
        "revision_id": rev.get("id") or "",
        "revision_content_hash": rev.get("content_hash") or "",
        "rubric_version": rev.get("rubric_version") or "",
        "rubric_hash": rev.get("rubric_hash") or "",
        "status": status,
        "complete": complete,
        "total": known if complete else None,
        "known": known,
        "possible": possible,
        "anchor": anchor,
        "body": body,
        "interaction": interaction,
        "reasons": list(dict.fromkeys(reasons)),
        "review_status": review_status,
        "review_comment": review_comment,
        "review_answer_points": review_answer_points,
        "job_status": (job or {}).get("status") or "",
        "ai_status": (ai_run or {}).get("status") or "",
        "ai_accepted": bool((ai_run or {}).get("accepted")),
        "ai_summary": (ai_run or {}).get("summary") or "",
        "ai_model": (ai_run or {}).get("model") or "",
        "deductions": deductions,
        "passed": passed,
        "annotations": _annotations(body, anchor) if include_items else [],
        "items": (body.get("items") or []) + (anchor.get("items") or []) if include_items else [],
    }


def _apply_teacher_body(body: dict, rubric: dict, teacher_items: dict, policy: dict,
                        full_points=None) -> dict:
    ratio = rubrics.partial_ratio(rubric, policy)
    tmap = {k: v for k, v in (teacher_items or {}).items() if v.get("kind") == ANSWER_KIND}
    if not tmap:
        return body
    by_id = {str(x.get("id")): x for x in rubric.get("answer_items") or []}
    base = sum(_f(x.get("points")) for x in (rubric.get("answer_items") or []))
    full = _f(full_points, body.get("max") or base)
    scale = (full / base) if base else 0.0
    known = 0.0
    pending = []
    rows = []
    for row in body.get("items") or []:
        iid = str(row.get("id"))
        spec = by_id.get(iid) or {}
        points = _f(spec.get("points")) * scale
        t = tmap.get(iid)
        verdict = str((t or {}).get("verdict") or row.get("verdict") or "")
        if verdict == "correct":
            pts = points
        elif verdict == "partial":
            pts = points * ratio
        elif verdict in ("wrong", "missing"):
            pts = 0.0
        else:
            pts = None
            pending.append(iid)
        if pts is not None:
            known += pts
        rows.append(dict(row, verdict=verdict or "pending",
                         awarded=None if pts is None else round(pts, 2),
                         reason=(t or {}).get("reason") or row.get("reason") or "",
                         teacher=bool(t), teacher_reason=(t or {}).get("reason") or ""))
    return {"known": _r1(known), "max": _r1(full), "complete": not pending,
            "pending": pending, "items": rows}


def _interaction_from_grade(attempt_id: str, rev: dict, q: dict) -> dict:
    g = work_store.get_grade(attempt_id) or {}
    maxp = _f(q.get("interaction_points"), 3.0)
    rev_id = rev.get("id") or ""
    # 新提交必须绑定当前 revision；只有旧数据（没有 revision）才接受空绑定。
    bound = (bool(rev.get("legacy")) and not g.get("revision_id")) \
        or str(g.get("revision_id") or "") == rev_id
    pts = g.get("interaction_points")
    if not bound or pts is None:
        return {"known": None, "max": _r1(maxp), "complete": False,
                "points": None, "comment": "", "tags": []}
    return {"known": _r1(pts), "max": _r1(maxp), "complete": True,
            "points": _r1(pts), "comment": g.get("interaction_comment") or "",
            "tags": g.get("interaction_tags") or []}


def teacher_verdict_points(kind: str, item_id: str, verdict: str, rubric: dict,
                           policy: dict | None = None) -> float | None:
    ratio = rubrics.partial_ratio(rubric, policy)
    if kind == ANSWER_KIND:
        spec = next((x for x in rubric.get("answer_items") or []
                     if str(x.get("id")) == item_id), None)
        if not spec:
            return None
        p = _f(spec.get("points"))
        return {"correct": p, "partial": p * ratio, "wrong": 0.0,
                "missing": 0.0}.get(verdict)
    return None
