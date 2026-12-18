# -*- coding: utf-8 -*-
"""SQLite 持久批改队列：跨进程 claim、lease、有限重试、CAS 完成。

不引入 Redis/Celery；每个 Gunicorn worker 可选一个固定大小 daemon 线程池。
进程重启后 pending 任务仍在；running 的过期 lease 会被回收，超过重试上限转 failed。
"""
from __future__ import annotations

import logging
import json
import os
import threading
import time
import uuid

import ai_review
import grading
import rubrics
import store
import work_store

LEASE_SECONDS = max(180, int(os.environ.get("MATH_GRADING_LEASE", "1200") or 1200),
                    int(ai_review.REVIEW_TIMEOUT) * 2 + 30)
MAX_ATTEMPTS = int(os.environ.get("MATH_GRADING_MAX_ATTEMPTS", "2") or 2)
CONCURRENCY = max(1, int(os.environ.get("MATH_GRADING_CONCURRENCY", "1") or 1))
WORKER_ENABLED = os.environ.get("MATH_GRADING_WORKER", "1").strip().lower() not in ("0", "false", "no")

_stop = threading.Event()
_start_lock = threading.Lock()
_started = False
_pid = os.getpid()
_threads: list[threading.Thread] = []


def _reset_after_fork() -> None:
    """Gunicorn --preload：fork 后重建本进程的 worker/lock/event 状态。"""
    global _started, _start_lock, _stop, _pid, _threads
    _pid = os.getpid()
    _started = False
    _start_lock = threading.Lock()
    _stop = threading.Event()
    _threads = []


try:
    os.register_at_fork(after_in_child=_reset_after_fork)
except AttributeError:
    pass


def _row(c, sql, args=()):
    r = c.execute(sql, args).fetchone()
    return dict(r) if r else None


def enqueue(attempt_id: str, revision_id: str, force: bool = False) -> dict:
    """入队。同一 revision 已有 pending/running 时不重复；教师重跑可 force。"""
    if not attempt_id or not revision_id:
        return {}
    if force:
        work_store.invalidate_review_confirmation(attempt_id)
    c = work_store.conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        active = _row(c, "SELECT * FROM grading_jobs WHERE revision_id=? AND"
                        " status IN ('pending','running') ORDER BY created_at DESC LIMIT 1",
                     (revision_id,))
        if active:
            c.commit()
            return active
        if not force:
            done = _row(c, "SELECT * FROM grading_jobs WHERE revision_id=?"
                         " ORDER BY created_at DESC LIMIT 1", (revision_id,))
            if done and done.get("status") in ("completed", "needs_review", "failed", "stale"):
                c.commit()
                return done
        now = work_store.now()
        jid = "job_" + uuid.uuid4().hex[:12]
        c.execute("INSERT INTO grading_jobs(id, attempt_id, revision_id, status, attempts,"
                  " max_attempts, worker, lease_token, lease_until, error, created_at, updated_at)"
                  " VALUES(?,?,?,'pending',0,?,'','',0,'',?,?)",
                  (jid, attempt_id, revision_id, MAX_ATTEMPTS, now, now))
        c.commit()
        return _row(c, "SELECT * FROM grading_jobs WHERE id=?", (jid,)) or {}
    except Exception as exc:
        c.rollback()
        # 另一个进程刚插入同 revision 的任务：返回它，不重复入队。
        if "UNIQUE" in str(exc).upper():
            row = _row(c, "SELECT * FROM grading_jobs WHERE revision_id=? AND"
                          " status IN ('pending','running') ORDER BY created_at DESC LIMIT 1",
                       (revision_id,))
            if row:
                return row
        raise
    finally:
        c.close()


def claim_next(worker: str = "", lease_seconds: int | None = None) -> dict | None:
    """原子 claim 一条 pending；过期 running 先回收。"""
    lease = int(lease_seconds or LEASE_SECONDS)
    now = work_store.now()
    worker = worker or ("worker_" + uuid.uuid4().hex[:6])
    c = work_store.conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        # 过期 lease：次数用尽转 failed，否则回到 pending 等下一次 claim。
        c.execute("UPDATE grading_jobs SET status='failed', worker='', lease_token='',"
                  " lease_until=0, updated_at=?, finished_at=?, error=?"
                  " WHERE status='running' AND (lease_until=0 OR lease_until<?)"
                  " AND attempts>=max_attempts",
                  (now, now, "lease 过期，重试次数用尽", now))
        c.execute("UPDATE grading_jobs SET status='pending', worker='', lease_token='',"
                  " lease_until=0, updated_at=?, error=?"
                  " WHERE status='running' AND (lease_until=0 OR lease_until<?)"
                  " AND attempts<max_attempts",
                  (now, "lease 过期，重新排队", now))
        job = _row(c, "SELECT * FROM grading_jobs WHERE status='pending'"
                      " AND attempts<max_attempts ORDER BY created_at, id LIMIT 1")
        if not job:
            c.commit()
            return None
        token = uuid.uuid4().hex
        c.execute("UPDATE grading_jobs SET status='running', worker=?, lease_token=?,"
                  " lease_until=?, attempts=attempts+1, updated_at=?, error='' WHERE id=?",
                  (worker, token, now + lease, now, job["id"]))
        out = _row(c, "SELECT * FROM grading_jobs WHERE id=?", (job["id"],))
        c.commit()
        return out
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def _latest_rev_id(c, attempt_id: str) -> str:
    r = c.execute("SELECT id FROM submission_revisions WHERE attempt_id=?"
                  " ORDER BY seq DESC LIMIT 1", (attempt_id,)).fetchone()
    return r["id"] if r else ""


def _insert_run(c, job: dict, status: str, run: dict | None, accepted: bool) -> str:
    rid = "airun_" + uuid.uuid4().hex[:12]
    run = run or {}
    c.execute(
        "INSERT INTO ai_review_runs(id, attempt_id, revision_id, created_at, status, model,"
        " prompt_version, rubric_version, rubric_hash, body_score, summary, items_json, raw, error,"
        " job_id, lease_token, accepted) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (rid, job["attempt_id"], job["revision_id"], work_store.now(), status,
         run.get("model") or "", run.get("prompt_version") or "",
         run.get("rubric_version") or "", run.get("rubric_hash") or "",
         run.get("body_score"), (run.get("summary") or "")[:500],
         json.dumps(run.get("items") or [], ensure_ascii=False),
         (run.get("raw") or "")[:12000], (run.get("error") or "")[:1000],
         job["id"], job.get("lease_token") or "", 1 if accepted else 0))
    return rid


def finish(job: dict, status: str, error: str = "", retry: bool = False,
           run: dict | None = None) -> str:
    """CAS 发布：job lease token + 当前 revision + AI run 同一事务。

    返回 completed/needs_review/failed/retry/stale/lost。只有 accepted run 可被
    canonical 读取；stale/lost 不写 accepted 结果。
    """
    if not job:
        return "lost"
    now = work_store.now()
    c = work_store.conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM grading_jobs WHERE id=? AND status='running'"
                        " AND lease_token=?", (job["id"], job.get("lease_token") or "")).fetchone()
        if not row:
            other = c.execute("SELECT status FROM grading_jobs WHERE id=?", (job["id"],)).fetchone()
            c.rollback()
            if other and other["status"] == "stale":
                return "stale"
            return "lost"
        if _latest_rev_id(c, job["attempt_id"]) != job["revision_id"]:
            c.execute("UPDATE grading_jobs SET status='stale', worker='', lease_token='',"
                      " lease_until=0, updated_at=?, finished_at=?, error=?"
                      " WHERE id=?", (now, now, "提交已更新，旧任务作废", job["id"]))
            c.commit()
            return "stale"
        attempts = int(row["attempts"] or 0)
        max_attempts = int(row["max_attempts"] or MAX_ATTEMPTS)
        if status == "failed" and retry and attempts < max_attempts:
            _insert_run(c, job, status, run, accepted=False)
            c.execute("UPDATE grading_jobs SET status='pending', worker='', lease_token='',"
                      " lease_until=0, updated_at=?, error=? WHERE id=?",
                      (now, (error or "")[:500], job["id"]))
            c.commit()
            return "retry"
        final = "failed" if status == "failed" else status
        _insert_run(c, job, final, run, accepted=final in ("completed", "needs_review"))
        c.execute("UPDATE grading_jobs SET status=?, worker='', lease_token='', lease_until=0,"
                  " updated_at=?, finished_at=?, error=? WHERE id=?",
                  (final, now, now, (error or "")[:500], job["id"]))
        c.commit()
        return final
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def _resolve(rev: dict, q: dict) -> tuple[dict, dict, str]:
    try:
        rubric = json.loads(rev.get("rubric_json") or "{}")
    except Exception:
        rubric = {}
    try:
        policy = json.loads(rev.get("policy_json") or "{}")
    except Exception:
        policy = {}
    if not rubric:
        binding = rubrics.find_for_question(q)
        if not binding.get("ok"):
            return {}, policy, binding.get("detail") or binding.get("reason") or "没有评分表"
        rubric = rubrics.frozen(binding["rubric"])
        policy = binding.get("policy") or {}
    return rubric, policy, ""


def process_job(job: dict, review_fn=None) -> str:
    """处理一条已 claim 的任务；失败重试/终止都走 finish 的 CAS。"""
    review_fn = review_fn or ai_review.review
    try:
        rev = work_store.get_revision(job.get("revision_id") or "")
        if not rev:
            return finish(job, "failed", "revision 不存在", retry=False)
        # 必须用提交时冻结的题目快照；不能用 store.get 当前题配旧 rubric。
        try:
            q = json.loads(rev.get("question_json") or "{}")
        except Exception:
            q = {}
        if not q:
            q = store.get(rev.get("question_id") or "") or {}
        rubric, policy, why = _resolve(rev, q)
        if not rubric:
            return finish(job, "needs_review", why, run={
                "status": "needs_review", "items": [], "summary": "", "raw": "",
                "error": why, "model": "none", "prompt_version": ai_review.PROMPT_VERSION,
                "rubric_version": rev.get("rubric_version") or "",
                "rubric_hash": rev.get("rubric_hash") or ""})
        try:
            anchors = json.loads(rev.get("anchors_json") or "{}")
            mech = json.loads(rev.get("verdict_json") or "{}")
        except Exception:
            anchors, mech = {}, {}
        res = review_fn(q, rev.get("text") or "", anchors, mech, rubric, policy)
        status = str(res.get("status") or ("completed" if res.get("ok") else "failed"))
        if status not in ("completed", "needs_review", "failed"):
            status = "failed"
        run = {
            "status": status, "items": res.get("items") or [],
            "body_score": res.get("body_score"), "summary": res.get("summary") or "",
            "raw": res.get("raw") or "", "error": res.get("error") or "",
            "model": res.get("model") or "", "prompt_version": res.get("prompt_version") or "",
            "rubric_version": rev.get("rubric_version") or "",
            "rubric_hash": rev.get("rubric_hash") or "",
        }
        outcome = finish(job, status, res.get("error") or "",
                         retry=(status == "failed"), run=run)
        # 兼容旧 ai_reviews 读取；canonical 仍以 accepted ai_review_runs + revision 为准。
        if outcome in ("completed", "needs_review"):
            fin = grading.compute_final(job["attempt_id"], q)
            work_store.set_ai_review(
                job["attempt_id"], fin.get("total"),
                {"summary": res.get("summary") or "", "items": res.get("items") or []},
                res.get("model") or "", res.get("prompt_version") or "",
                res.get("raw") or "", res.get("error") or "",
                anchor_score=(fin.get("anchor") or {}).get("known"),
                answer_score=(fin.get("body") or {}).get("known"),
                revision_id=job["revision_id"], status=fin.get("status") or "")
        return outcome
    except Exception as exc:
        try:
            return finish(job, "failed", "%s: %s" % (type(exc).__name__, str(exc)[:200]),
                          retry=True, run={
                              "status": "failed", "items": [], "summary": "", "raw": "",
                              "error": str(exc)[:200], "model": "error",
                              "prompt_version": ai_review.PROMPT_VERSION})
        except Exception:
            return "failed"


def run_once(review_fn=None, limit: int = 100) -> dict:
    """同步处理当前可 claim 的任务（测试 / 手动恢复用）。"""
    counts = {"completed": 0, "needs_review": 0, "failed": 0, "retry": 0,
              "stale": 0, "lost": 0, "claimed": 0}
    for _ in range(max(1, limit)):
        job = claim_next("runner")
        if not job:
            break
        counts["claimed"] += 1
        out = process_job(job, review_fn)
        counts[out] = counts.get(out, 0) + 1
    return counts


def _loop(worker: str, review_fn) -> None:
    while not _stop.is_set():
        did = False
        try:
            job = claim_next(worker)
        except Exception:
            logging.exception("worker=%s stage=claim_next", worker)
            _stop.wait(1.0)
            continue
        if job:
            did = True
            try:
                process_job(job, review_fn)
            except Exception:
                # 绝不让异常静默杀死线程；下一轮继续 claim。
                logging.exception("worker=%s stage=process_job", worker)
                _stop.wait(1.0)
        # 每轮最多再处理一条学生订正；与上面的原批改共用同一固定 worker 数，
        # 两条队列都有机会被 claim，不会互相饿死。
        try:
            import review_queue
            out = review_queue.claim_and_process(worker)
            if out is not None:
                did = True
        except Exception:
            logging.exception("worker=%s stage=review_queue", worker)
            _stop.wait(1.0)
        try:
            import library_review
            if library_review.run_one() is not None:
                did = True
        except Exception:
            logging.exception("worker=%s stage=library_review", worker)
            _stop.wait(1.0)
        if not did:
            _stop.wait(0.5)


def ensure_worker(review_fn=None) -> bool:
    """每进程固定 daemon 线程；--preload fork 后按 PID/线程存活状态重建。"""
    global _started, _pid, _threads, _start_lock, _stop
    if not WORKER_ENABLED:
        return False
    pid = os.getpid()
    if pid != _pid:
        _reset_after_fork()
    with _start_lock:
        if _started and _stop.is_set():
            _reset_after_fork()
        alive = [t for t in _threads if t.is_alive()]
        if _started and len(alive) >= CONCURRENCY:
            return True
        _started = True
        _pid = pid
        _threads = []
        for i in range(CONCURRENCY):
            t = threading.Thread(target=_loop, args=("worker_%d_%d" % (pid, i), review_fn),
                                 daemon=True, name="grading-worker-%d" % i)
            t.start()
            _threads.append(t)
        return True


def stop_worker() -> None:
    _stop.set()


def status_for_attempt(attempt_id: str) -> dict:
    rev = work_store.latest_revision(attempt_id) or {}
    job = work_store.latest_job_for_revision(rev.get("id") or "") or {}
    return {"revision_id": rev.get("id") or "", "job_id": job.get("id") or "",
            "status": job.get("status") or "none", "attempts": job.get("attempts") or 0,
            "error": job.get("error") or ""}


def main() -> int:
    """显式 worker 入口：python -m grading_queue（无流量也可恢复 pending）。"""
    if not ensure_worker():
        print("grading worker disabled by MATH_GRADING_WORKER")
        return 1
    print("grading worker started pid=%s" % os.getpid())
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        stop_worker()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
