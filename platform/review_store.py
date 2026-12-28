# -*- coding: utf-8 -*-
"""“错题与复盘”持久层：收藏/笔记/草稿、订正版本、订正核验任务。

只新增自己的表；不改 work_store 既有的评分/提交表。所有读取都带 owner，
服务端不靠猜 cid 判断归属。表名避免与 work_store 原有表冲突。
"""
from __future__ import annotations

import json
import uuid
from contextlib import closing

SCHEMA = """
CREATE TABLE IF NOT EXISTS review_marks (
    owner_id     TEXT NOT NULL,
    attempt_id   TEXT NOT NULL,
    bookmark     INTEGER NOT NULL DEFAULT 0,
    note         TEXT NOT NULL DEFAULT '',
    draft_json   TEXT NOT NULL DEFAULT '{}',
    draft_revision_id TEXT NOT NULL DEFAULT '',
    draft_assessment_hash TEXT NOT NULL DEFAULT '',
    updated_at   REAL NOT NULL,
    PRIMARY KEY (owner_id, attempt_id)
);
CREATE TABLE IF NOT EXISTS review_practice (
    owner_id     TEXT NOT NULL,
    attempt_id   TEXT NOT NULL,
    revision_id  TEXT NOT NULL,
    scratch      TEXT NOT NULL DEFAULT '',
    scratch_version INTEGER NOT NULL DEFAULT 0,
    later_key    TEXT NOT NULL DEFAULT '',
    later_version INTEGER NOT NULL DEFAULT 0,
    updated_at   REAL NOT NULL,
    PRIMARY KEY (owner_id, attempt_id, revision_id)
);
CREATE TABLE IF NOT EXISTS review_corrections (
    id                   TEXT PRIMARY KEY,
    owner_id             TEXT NOT NULL,
    attempt_id           TEXT NOT NULL,
    base_revision_id     TEXT NOT NULL DEFAULT '',
    base_assessment_hash TEXT NOT NULL DEFAULT '',
    seq                  INTEGER NOT NULL DEFAULT 1,
    payload_json         TEXT NOT NULL DEFAULT '{}',
    input_hash           TEXT NOT NULL DEFAULT '',
    status               TEXT NOT NULL DEFAULT 'pending',
    result_json          TEXT NOT NULL DEFAULT '{}',
    error                TEXT NOT NULL DEFAULT '',
    created_at           REAL NOT NULL,
    updated_at           REAL NOT NULL,
    finished_at          REAL
);
CREATE INDEX IF NOT EXISTS ix_review_corr_attempt
    ON review_corrections(owner_id, attempt_id, seq);
CREATE INDEX IF NOT EXISTS ix_review_corr_input
    ON review_corrections(owner_id, attempt_id, input_hash, created_at);
CREATE TABLE IF NOT EXISTS review_correction_jobs (
    id           TEXT PRIMARY KEY,
    correction_id TEXT NOT NULL,
    owner_id     TEXT NOT NULL,
    attempt_id   TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending',
    attempts     INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 2,
    worker       TEXT NOT NULL DEFAULT '',
    lease_token  TEXT NOT NULL DEFAULT '',
    lease_until  REAL NOT NULL DEFAULT 0,
    error        TEXT NOT NULL DEFAULT '',
    created_at   REAL NOT NULL,
    updated_at   REAL NOT NULL,
    finished_at  REAL
);
CREATE INDEX IF NOT EXISTS ix_review_jobs_status
    ON review_correction_jobs(status, created_at);
CREATE INDEX IF NOT EXISTS ix_review_jobs_attempt
    ON review_correction_jobs(attempt_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS ux_review_jobs_active
    ON review_correction_jobs(correction_id)
    WHERE status IN ('pending', 'running');
"""

MAX_STORED_JSON = 24000
ACTIVE_CORRECTION = ("pending", "running")
HISTORY_CORRECTION = ("passed", "needs_fix", "needs_review", "failed")


def init(conn=None, now_fn=None) -> None:
    """幂等建表；可由 work_store.init() 或独立调用。"""
    import work_store
    own = conn is None
    c = conn or work_store.conn()
    try:
        c.executescript(SCHEMA)
        if own:
            c.commit()
    finally:
        if own:
            c.close()


def _row(c, sql, args=()):
    r = c.execute(sql, args).fetchone()
    return dict(r) if r else None


def now() -> float:
    import work_store
    return work_store.now()


def _id(prefix: str) -> str:
    return prefix + "_" + uuid.uuid4().hex[:12]


# ---------------------------------------------------------------- 收藏 / 笔记 / 草稿
def get_mark(owner_id: str, attempt_id: str) -> dict | None:
    import work_store
    with work_store._grade_read() as c:
        return _row(c, "SELECT * FROM review_marks WHERE owner_id=? AND attempt_id=?",
                    (owner_id, attempt_id))


def _ensure_mark(c, owner_id: str, attempt_id: str, ts: float) -> None:
    c.execute("INSERT OR IGNORE INTO review_marks(owner_id, attempt_id, bookmark, note,"
              " draft_json, draft_revision_id, draft_assessment_hash, updated_at)"
              " VALUES(?,?,0,'','{}','','',?)", (owner_id, attempt_id, ts))


def set_bookmark(owner_id: str, attempt_id: str, bookmark: bool) -> dict:
    import work_store
    c = work_store.conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        _ensure_mark(c, owner_id, attempt_id, now())
        c.execute("UPDATE review_marks SET bookmark=?, updated_at=?"
                  " WHERE owner_id=? AND attempt_id=?",
                  (1 if bookmark else 0, now(), owner_id, attempt_id))
        c.commit()
        return _row(c, "SELECT * FROM review_marks WHERE owner_id=? AND attempt_id=?",
                    (owner_id, attempt_id)) or {}
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def set_note(owner_id: str, attempt_id: str, note: str) -> dict:
    import work_store
    c = work_store.conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        _ensure_mark(c, owner_id, attempt_id, now())
        c.execute("UPDATE review_marks SET note=?, updated_at=?"
                  " WHERE owner_id=? AND attempt_id=?",
                  ((note or "")[:1000], now(), owner_id, attempt_id))
        c.commit()
        return _row(c, "SELECT * FROM review_marks WHERE owner_id=? AND attempt_id=?",
                    (owner_id, attempt_id)) or {}
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def save_draft(owner_id: str, attempt_id: str, payload: dict,
               revision_id: str = "", assessment_hash: str = "") -> dict:
    import work_store
    raw = _dump(payload, "draft")
    c = work_store.conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        _ensure_mark(c, owner_id, attempt_id, now())
        c.execute("UPDATE review_marks SET draft_json=?, draft_revision_id=?,"
                  " draft_assessment_hash=?, updated_at=?"
                  " WHERE owner_id=? AND attempt_id=?",
                  (raw, revision_id or "", assessment_hash or "", now(),
                   owner_id, attempt_id))
        c.commit()
        return _row(c, "SELECT * FROM review_marks WHERE owner_id=? AND attempt_id=?",
                    (owner_id, attempt_id)) or {}
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


# ---------------------------------------------------------------- 个人再练
def practice_state(owner_id: str, attempt_id: str, revision_id: str, *, read_text=False) -> dict:
    """Do not read previous answers into the blank practice page."""
    import work_store
    fields = "scratch_version, length(scratch)>0 AS has_scratch"
    if read_text:
        fields += ", scratch"
    with closing(work_store.conn()) as c:
        return _row(c, f"SELECT {fields} FROM review_practice"
                    " WHERE owner_id=? AND attempt_id=? AND revision_id=?",
                    (owner_id, attempt_id, revision_id)) or {}


def practice_index(owner_id: str) -> dict:
    """One metadata lookup for a student's whole list. Never load draft text."""
    import work_store
    with work_store._grade_read() as c:
        return {r["attempt_id"]: dict(r) for r in c.execute(
            "SELECT p.attempt_id, p.revision_id, p.later_key, p.later_version,"
            " length(p.scratch)>0 AS has_scratch FROM review_practice p"
            " JOIN submissions s ON s.attempt_id=p.attempt_id AND s.revision_id=p.revision_id"
            " WHERE p.owner_id=?", (owner_id,))}


def update_practice(owner_id: str, attempt_id: str, revision_id: str, version: int,
                    *, scratch: str | None = None, later: bool | None = None,
                    expected_key: str = "") -> bool:
    """Compare and write under one lock. A list edit never invalidates a scratchpad."""
    import work_store
    import student_review
    if (scratch is None) == (later is None):
        raise ValueError("Supply one practice action")
    key = (owner_id, attempt_id, revision_id)
    with closing(work_store.conn()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        active = _row(c, "SELECT r.question_json FROM attempts a"
                      " JOIN submissions s ON s.attempt_id=a.id"
                      " JOIN submission_revisions r ON r.attempt_id=a.id AND r.id=s.revision_id"
                      " WHERE a.student_id=? AND a.id=? AND s.revision_id=? AND a.status='submitted'"
                      " AND r.seq=(SELECT MAX(seq) FROM submission_revisions WHERE attempt_id=a.id)", key)
        if not active or not student_review.can_practice(active):
            return False
        current = _row(c, "SELECT scratch_version, later_version FROM review_practice"
                       " WHERE owner_id=? AND attempt_id=? AND revision_id=?", key) or {}
        if later is not None:
            if version != current.get("later_version", 0) or not expected_key:
                return False
            fb = student_review.assessment(attempt_id, owner_id, summary_only=True)
            if expected_key != student_review.later_key(fb):
                return False
        elif version != current.get("scratch_version", 0):
            return False
        stamp = now()
        c.execute("INSERT OR IGNORE INTO review_practice(owner_id,attempt_id,revision_id,updated_at)"
                  " VALUES(?,?,?,?)", (*key, stamp))
        where = " WHERE owner_id=? AND attempt_id=? AND revision_id=?"
        if later is not None:
            c.execute("UPDATE review_practice SET later_key=?,later_version=later_version+1,updated_at=?" + where,
                      (expected_key if later else "", stamp, *key))
        else:
            c.execute("UPDATE review_practice SET scratch=?,scratch_version=scratch_version+1,updated_at=?" + where,
                      (scratch, stamp, *key))
    return True


# ---------------------------------------------------------------- 订正版本
def get_correction(cid: str) -> dict | None:
    import work_store
    if not cid:
        return None
    c = work_store.conn()
    try:
        return _row(c, "SELECT * FROM review_corrections WHERE id=?", (cid,))
    finally:
        c.close()


def get_correction_for_owner(cid: str, owner_id: str, attempt_id: str) -> dict | None:
    import work_store
    if not cid or not owner_id or not attempt_id:
        return None
    c = work_store.conn()
    try:
        return _row(c, "SELECT * FROM review_corrections WHERE id=? AND owner_id=?"
                       " AND attempt_id=?", (cid, owner_id, attempt_id))
    finally:
        c.close()


def corrections_for(owner_id: str, attempt_id: str, limit: int = 20) -> list[dict]:
    import work_store
    with work_store._grade_read() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM review_corrections WHERE owner_id=? AND attempt_id=?"
            " ORDER BY seq DESC LIMIT ?", (owner_id, attempt_id, limit)).fetchall()]


def latest_correction(owner_id: str, attempt_id: str) -> dict | None:
    rows = corrections_for(owner_id, attempt_id, limit=1)
    return rows[0] if rows else None


def find_idempotent(owner_id: str, attempt_id: str, base_hash: str,
                    input_hash: str) -> dict | None:
    import work_store
    c = work_store.conn()
    try:
        return _row(c, "SELECT * FROM review_corrections WHERE owner_id=? AND attempt_id=?"
                       " AND base_assessment_hash=? AND input_hash=?"
                       " AND status IN ('pending','running','passed','needs_fix','needs_review')"
                       " AND seq=(SELECT MAX(seq) FROM review_corrections"
                       "          WHERE owner_id=? AND attempt_id=?)"
                       " ORDER BY seq DESC LIMIT 1",
                    (owner_id, attempt_id, base_hash, input_hash, owner_id, attempt_id))
    finally:
        c.close()


def failed_count(owner_id: str, attempt_id: str, base_hash: str, input_hash: str) -> int:
    import work_store
    c = work_store.conn()
    try:
        r = c.execute("SELECT COUNT(*) FROM review_corrections WHERE owner_id=? AND attempt_id=?"
                      " AND base_assessment_hash=? AND input_hash=? AND status='failed'",
                      (owner_id, attempt_id, base_hash, input_hash)).fetchone()
        return int(r[0] if r else 0)
    finally:
        c.close()


def _insert_correction_tx(c, owner_id: str, attempt_id: str, base_revision_id: str,
                         base_hash: str, payload: dict, input_hash: str,
                         max_attempts: int, status: str, result: dict | None) -> dict:
    ts = now()
    cid = _id("corr")
    jid = _id("corrjob")
    raw = _dump(payload, "payload")
    res_raw = _dump(result or {}, "result")
    seq = int(c.execute("SELECT COALESCE(MAX(seq),0)+1 FROM review_corrections"
                        " WHERE owner_id=? AND attempt_id=?",
                        (owner_id, attempt_id)).fetchone()[0])
    # 新订正让旧 pending/running 立即失效；旧结果保留为历史。
    c.execute("UPDATE review_corrections SET status='stale', updated_at=?"
              " WHERE owner_id=? AND attempt_id=? AND status IN ('pending','running')",
              (ts, owner_id, attempt_id))
    c.execute("UPDATE review_correction_jobs SET status='stale', worker='', lease_token='',"
              " lease_until=0, updated_at=?, finished_at=?, error=?"
              " WHERE owner_id=? AND attempt_id=? AND status IN ('pending','running')",
              (ts, ts, "被新的订正取代", owner_id, attempt_id))
    c.execute("INSERT INTO review_corrections(id, owner_id, attempt_id, base_revision_id,"
              " base_assessment_hash, seq, payload_json, input_hash, status, result_json,"
              " error, created_at, updated_at, finished_at) VALUES(?,?,?,?,?,?,?,?,?,?,'',?,?,?)",
              (cid, owner_id, attempt_id, base_revision_id or "", base_hash or "", seq,
               raw, input_hash or "", status, res_raw, ts, ts,
               ts if status != "pending" else None))
    if status == "pending":
        c.execute("INSERT INTO review_correction_jobs(id, correction_id, owner_id, attempt_id,"
                  " status, attempts, max_attempts, worker, lease_token, lease_until, error,"
                  " created_at, updated_at) VALUES(?,?,?,?,'pending',0,?,'','',0,'',?,?)",
                  (jid, cid, owner_id, attempt_id, int(max_attempts), ts, ts))
    return _row(c, "SELECT * FROM review_corrections WHERE id=?", (cid,)) or {}


def create_correction_with_job(owner_id: str, attempt_id: str, base_revision_id: str,
                               base_hash: str, payload: dict, input_hash: str,
                               max_attempts: int = 2, status: str = "pending",
                               result: dict | None = None) -> dict:
    """低层新增（调用方需自行确认幂等/并发）；新 HTTP 路径用下面的幂等事务函数。"""
    import work_store
    c = work_store.conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        corr = _insert_correction_tx(c, owner_id, attempt_id, base_revision_id, base_hash,
                                     payload, input_hash, max_attempts, status, result)
        c.commit()
        return corr
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def create_correction_idempotent(owner_id: str, attempt_id: str, base_revision_id: str,
                                 base_hash: str, payload: dict, input_hash: str,
                                 max_attempts: int = 2, status: str = "pending",
                                 result: dict | None = None, failed_limit: int = 2) -> dict:
    """幂等 + base 复核 + 创建在同一个 BEGIN IMMEDIATE 内。

    返回：
      {ok: True, correction, existing: bool}
      {ok: False, conflict: True, revision_id, assessment_hash}
      {ok: False, retry_limit: True, failed: n}
    """
    import work_store
    import student_review
    c = work_store.conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT id FROM submission_revisions WHERE attempt_id=?"
                      " ORDER BY seq DESC LIMIT 1", (attempt_id,)).fetchone()
        latest_rev = r["id"] if r else ""
        if not latest_rev or latest_rev != (base_revision_id or ""):
            c.rollback()
            return {"ok": False, "conflict": True, "revision_id": latest_rev,
                    "assessment_hash": student_review.assessment_hash(attempt_id)}
        try:
            cur_hash = student_review.assessment_hash(attempt_id, conn=c)
        except Exception:
            c.rollback()
            return {"ok": False, "conflict": True, "revision_id": latest_rev,
                    "assessment_hash": ""}
        if not cur_hash or cur_hash != (base_hash or ""):
            c.rollback()
            return {"ok": False, "conflict": True, "revision_id": latest_rev,
                    "assessment_hash": cur_hash}
        # 只把“当前最新”版本当作幂等候选；旧 A 不能冒充当前结果。
        latest = c.execute("SELECT * FROM review_corrections WHERE owner_id=? AND attempt_id=?"
                           " ORDER BY seq DESC LIMIT 1", (owner_id, attempt_id)).fetchone()
        if latest and str(latest["base_assessment_hash"] or "") == (base_hash or "") \
                and str(latest["input_hash"] or "") == (input_hash or ""):
            st = str(latest["status"] or "")
            if st in ("pending", "running", "passed", "needs_fix", "needs_review"):
                c.commit()
                return {"ok": True, "correction": dict(latest), "existing": True}
            if st == "failed":
                n = int(c.execute("SELECT COUNT(*) FROM review_corrections WHERE owner_id=?"
                                  " AND attempt_id=? AND base_assessment_hash=?"
                                  " AND input_hash=? AND status='failed'",
                                  (owner_id, attempt_id, base_hash, input_hash)).fetchone()[0])
                if n >= int(failed_limit):
                    c.rollback()
                    return {"ok": False, "retry_limit": True, "failed": n}
        corr = _insert_correction_tx(c, owner_id, attempt_id, base_revision_id, base_hash,
                                     payload, input_hash, max_attempts, status, result)
        c.commit()
        return {"ok": True, "correction": corr, "existing": False}
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def _dump(obj, what: str) -> str:
    raw = json.dumps(obj or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if len(raw) > MAX_STORED_JSON:
        raise ValueError("本次内容超过 %d 字符，未写入；原记录保留。" % MAX_STORED_JSON)
    return raw

def set_correction_result(cid: str, status: str, result: dict | None = None,
                          error: str = "") -> None:
    import work_store
    ts = now()
    raw = _dump(result or {}, "result")
    c = work_store.conn()
    try:
        c.execute("UPDATE review_corrections SET status=?, result_json=?, error=?,"
                  " updated_at=?, finished_at=CASE WHEN ? IN ('pending','running')"
                  " THEN finished_at ELSE ? END WHERE id=?",
                  (status, raw, (error or "")[:500], ts, status, ts, cid))
        c.commit()
    finally:
        c.close()


# ---------------------------------------------------------------- 任务队列（claim/lease）
def claim_next_job(worker: str = "", lease_seconds: int = 1200) -> dict | None:
    import work_store
    ts = now()
    worker = worker or ("review_" + uuid.uuid4().hex[:6])
    c = work_store.conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        c.execute("UPDATE review_corrections SET status='failed', updated_at=?, finished_at=?,"
                  " error=? WHERE id IN (SELECT correction_id FROM review_correction_jobs"
                  " WHERE status='running' AND (lease_until=0 OR lease_until<?)"
                  " AND attempts>=max_attempts)",
                  (ts, ts, "lease 过期，重试次数用尽", ts))
        c.execute("UPDATE review_correction_jobs SET status='failed', worker='', lease_token='',"
                  " lease_until=0, updated_at=?, finished_at=?, error=?"
                  " WHERE status='running' AND (lease_until=0 OR lease_until<?)"
                  " AND attempts>=max_attempts",
                  (ts, ts, "lease 过期，重试次数用尽", ts))
        c.execute("UPDATE review_corrections SET status='pending', updated_at=?, error=?"
                  " WHERE id IN (SELECT correction_id FROM review_correction_jobs"
                  " WHERE status='running' AND (lease_until=0 OR lease_until<?)"
                  " AND attempts<max_attempts)",
                  (ts, "lease 过期，重新排队", ts))
        c.execute("UPDATE review_correction_jobs SET status='pending', worker='', lease_token='',"
                  " lease_until=0, updated_at=?, error=?"
                  " WHERE status='running' AND (lease_until=0 OR lease_until<?)"
                  " AND attempts<max_attempts",
                  (ts, "lease 过期，重新排队", ts))
        job = _row(c, "SELECT * FROM review_correction_jobs WHERE status='pending'"
                      " AND attempts<max_attempts ORDER BY created_at, id LIMIT 1")
        if not job:
            c.commit()
            return None
        token = uuid.uuid4().hex
        c.execute("UPDATE review_correction_jobs SET status='running', worker=?, lease_token=?,"
                  " lease_until=?, attempts=attempts+1, updated_at=?, error='' WHERE id=?",
                  (worker, token, ts + int(lease_seconds), ts, job["id"]))
        c.execute("UPDATE review_corrections SET status='running', updated_at=?, error=''"
                  " WHERE id=? AND status in ('pending','running')", (ts, job["correction_id"]))
        out = _row(c, "SELECT * FROM review_correction_jobs WHERE id=?", (job["id"],))
        c.commit()
        return out
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def finish_job(job: dict, status: str, result: dict | None = None, error: str = "",
               retry: bool = False) -> str:
    """CAS：lease + 当前 revision + 当前 assessment hash + 最新 correction 同时成立才发布。"""
    import work_store
    import student_review
    if not job:
        return "lost"
    ts = now()
    c = work_store.conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        row = _row(c, "SELECT * FROM review_correction_jobs WHERE id=? AND status='running'"
                      " AND lease_token=?", (job["id"], job.get("lease_token") or ""))
        if not row:
            other = c.execute("SELECT status FROM review_correction_jobs WHERE id=?",
                              (job["id"],)).fetchone()
            c.rollback()
            return "stale" if other and other["status"] == "stale" else "lost"
        corr = _row(c, "SELECT * FROM review_corrections WHERE id=?", (job["correction_id"],))
        if not corr:
            c.rollback()
            return "lost"
        latest_rev = c.execute("SELECT id FROM submission_revisions WHERE attempt_id=?"
                               " ORDER BY seq DESC LIMIT 1", (job["attempt_id"],)).fetchone()
        latest_rev_id = latest_rev["id"] if latest_rev else ""
        latest_corr = c.execute("SELECT id FROM review_corrections WHERE owner_id=? AND"
                                " attempt_id=? ORDER BY seq DESC LIMIT 1",
                                (corr["owner_id"], corr["attempt_id"])).fetchone()
        latest_corr_id = latest_corr["id"] if latest_corr else ""
        try:
            cur_hash = student_review.assessment_hash(corr["attempt_id"], conn=c)
        except Exception:
            cur_hash = ""
        stale = (latest_rev_id != (corr.get("base_revision_id") or "")
                 or latest_corr_id != corr["id"]
                 or not cur_hash
                 or cur_hash != (corr.get("base_assessment_hash") or ""))
        if stale:
            c.execute("UPDATE review_correction_jobs SET status='stale', worker='', lease_token='',"
                      " lease_until=0, updated_at=?, finished_at=?, error=? WHERE id=?",
                      (ts, ts, "原提交或有效判定已变化", job["id"]))
            c.execute("UPDATE review_corrections SET status='stale', updated_at=?, finished_at=?"
                      " WHERE id=?", (ts, ts, corr["id"]))
            c.commit()
            return "stale"
        attempts = int(row.get("attempts") or 0)
        max_attempts = int(row.get("max_attempts") or 2)
        if status == "failed" and retry and attempts < max_attempts:
            try:
                raw = _dump(result or {}, "result")
            except ValueError:
                raw = _dump({"summary": "", "message": "核验结果过长，将重试。"}, "result")
            c.execute("UPDATE review_corrections SET status='pending', result_json=?, error=?,"
                      " updated_at=? WHERE id=?",
                      (raw, (error or "")[:500], ts, corr["id"]))
            c.execute("UPDATE review_correction_jobs SET status='pending', worker='', lease_token='',"
                      " lease_until=0, updated_at=?, error=? WHERE id=?",
                      (ts, (error or "")[:500], job["id"]))
            c.commit()
            return "retry"
        final = "failed" if status == "failed" else status
        try:
            raw = _dump(result or {}, "result")
        except ValueError:
            # 结果序列化超限时宁可待复核，也绝不截断成不完整 JSON 或放行通过。
            raw = _dump({"summary": "", "message": "核验结果过长，需人工复核。"}, "result")
            final = "needs_review"
            error = "核验结果过长，已转人工复核"
        c.execute("UPDATE review_corrections SET status=?, result_json=?, error=?,"
                  " updated_at=?, finished_at=? WHERE id=?",
                  (final, raw, (error or "")[:500], ts, ts, corr["id"]))
        c.execute("UPDATE review_correction_jobs SET status=?, worker='', lease_token='',"
                  " lease_until=0, updated_at=?, finished_at=?, error=? WHERE id=?",
                  (final, ts, ts, (error or "")[:500], job["id"]))
        c.commit()
        return final
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def latest_job_for_correction(correction_id: str) -> dict | None:
    import work_store
    c = work_store.conn()
    try:
        return _row(c, "SELECT * FROM review_correction_jobs WHERE correction_id=?"
                       " ORDER BY created_at DESC, rowid DESC LIMIT 1", (correction_id,))
    finally:
        c.close()


def counts(owner_id: str) -> dict:
    """轻量统计：不在这里派生错题，只数已持久化的收藏/订正。"""
    import work_store
    c = work_store.conn()
    try:
        bookmarks = int(c.execute("SELECT COUNT(*) FROM review_marks WHERE owner_id=?"
                                  " AND bookmark=1", (owner_id,)).fetchone()[0])
        notes = int(c.execute("SELECT COUNT(*) FROM review_marks WHERE owner_id=?"
                              " AND note<>''", (owner_id,)).fetchone()[0])
        corrections = int(c.execute("SELECT COUNT(*) FROM review_corrections WHERE owner_id=?",
                                    (owner_id,)).fetchone()[0])
        return {"bookmarks": bookmarks, "notes": notes, "corrections": corrections}
    finally:
        c.close()

