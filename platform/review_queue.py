# -*- coding: utf-8 -*-
"""订正核验持久队列：复用 grading_queue 的固定 worker 循环，不每请求开线程。

每轮由 grading_queue._loop 交替 claim 至多一条原批改 + 一条订正；
MATH_GRADING_WORKER=0 时两者都不启动。测试可手动 `run_once(review_fn=stub)`。
"""
from __future__ import annotations

import json
import os
import uuid
import work_store
import review_store

LEASE_SECONDS = max(180, int(os.environ.get("MATH_REVIEW_LEASE", "1200") or 1200))
MAX_ATTEMPTS = int(os.environ.get("MATH_REVIEW_MAX_ATTEMPTS", "2") or 2)


def _load(corr: dict) -> dict:
    import student_review
    attempt_id = corr.get("attempt_id") or ""
    owner_id = corr.get("owner_id") or ""
    rev = work_store.get_revision(corr.get("base_revision_id") or "") or {}
    fb = student_review.assessment(attempt_id, owner_id)
    q = student_review._frozen_question(rev, {})
    rubric = student_review._frozen_rubric(rev)
    try:
        payload = json.loads(corr.get("payload_json") or "{}")
    except Exception:
        payload = {}
    return {
        "owner_id": owner_id, "attempt_id": attempt_id, "feedback": fb,
        "base_revision_id": rev.get("id") or "",
        "base_assessment_hash": corr.get("base_assessment_hash") or "",
        "payload": payload if isinstance(payload, dict) else {},
        "input_hash": corr.get("input_hash") or "",
        "too_long": False, "rubric": rubric, "question": q,
    }


def process_job(job: dict, review_fn=None) -> str:
    if not job:
        return "lost"
    corr = review_store.get_correction(job.get("correction_id") or "")
    if not corr or corr.get("status") not in ("pending", "running"):
        try:
            return review_store.finish_job(job, "failed", {"summary": ""},
                                           "订正版本已失效", retry=False)
        except Exception:
            return "failed"
    # 有效判定已经被教师/AI 改动或提交换版：不再调用模型，直接作废。
    try:
        import student_review
        if student_review.assessment_hash(corr.get("attempt_id") or "") != \
                (corr.get("base_assessment_hash") or ""):
            return review_store.finish_job(job, "stale", {"summary": ""},
                                           "原提交或有效判定已变化", retry=False)
    except Exception:
        pass
    try:
        prepared = _load(corr)
    except Exception as exc:
        return review_store.finish_job(job, "failed", {"summary": ""},
                                       "%s: %s" % (type(exc).__name__, str(exc)[:150]),
                                       retry=True)
    try:
        import student_review
        out = student_review.evaluate(prepared, review_fn)
    except Exception as exc:
        return review_store.finish_job(job, "failed", {"summary": ""},
                                       "%s: %s" % (type(exc).__name__, str(exc)[:150]),
                                       retry=True)
    status = str(out.get("status") or "failed")
    if status not in ("passed", "needs_fix", "needs_review", "failed"):
        status = "failed"
    return review_store.finish_job(job, status, out.get("result") or {},
                                   out.get("error") or "", retry=(status == "failed"))


def claim_and_process(worker: str = "", review_fn=None,
                      lease_seconds: int | None = None) -> str | None:
    """claim 至多一条并处理；没有任务返回 None。"""
    job = review_store.claim_next_job(worker or ("review_" + uuid.uuid4().hex[:6]),
                                      int(lease_seconds or LEASE_SECONDS))
    if not job:
        return None
    return process_job(job, review_fn)


def run_once(review_fn=None, limit: int = 100) -> dict:
    counts = {"claimed": 0, "passed": 0, "needs_fix": 0, "needs_review": 0,
              "failed": 0, "retry": 0, "stale": 0, "lost": 0}
    for _ in range(max(1, limit)):
        out = claim_and_process("review_runner", review_fn)
        if out is None:
            break
        counts["claimed"] += 1
        counts[out] = counts.get(out, 0) + 1
    return counts
