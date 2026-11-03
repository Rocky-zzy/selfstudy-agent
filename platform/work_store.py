# -*- coding: utf-8 -*-
"""作答层存储：attempts / events / snapshots / messages / submissions / memory。

真相源是 events（append-only），并镜像一份 data/events.jsonl，便于 grep / jq / 离线分析。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid
from pathlib import Path

from store import DATA, DB

EVENTS_JSONL = DATA / "events.jsonl"
ANSWERS = DATA / "answers"

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id          TEXT PRIMARY KEY,
    external_id TEXT UNIQUE,
    anon        TEXT NOT NULL,
    name        TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    id          TEXT PRIMARY KEY,
    student_id  TEXT NOT NULL,
    paper_id    TEXT NOT NULL,
    question_id TEXT NOT NULL,
    started_at  REAL NOT NULL,
    submitted_at REAL,
    status      TEXT NOT NULL DEFAULT 'open',
    locked      INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id   TEXT NOT NULL UNIQUE,
    attempt_id TEXT NOT NULL,
    ts         REAL NOT NULL,
    type       TEXT NOT NULL,
    payload    TEXT NOT NULL DEFAULT '{}',
    version    TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS snapshots (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id TEXT NOT NULL,
    ts         REAL NOT NULL,
    kind       TEXT NOT NULL,
    blocks     TEXT NOT NULL,
    text       TEXT NOT NULL DEFAULT '',
    sha        TEXT NOT NULL DEFAULT '',
    chars      INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id  TEXT NOT NULL,
    seq         INTEGER NOT NULL,
    ts          REAL NOT NULL,
    role        TEXT NOT NULL,
    content     TEXT NOT NULL,
    level       INTEGER,
    model       TEXT NOT NULL DEFAULT '',
    prompt_version TEXT NOT NULL DEFAULT '',
    context_hash TEXT NOT NULL DEFAULT '',
    injected_chars INTEGER NOT NULL DEFAULT 0,
    latency_ms  INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS submissions (
    attempt_id TEXT PRIMARY KEY,
    ts         REAL NOT NULL,
    blocks     TEXT NOT NULL DEFAULT '{}',
    anchors    TEXT NOT NULL DEFAULT '{}',
    text       TEXT NOT NULL DEFAULT '',
    verdict    TEXT NOT NULL DEFAULT '{}',
    missing    TEXT NOT NULL DEFAULT '[]',
    auto_score REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS grades (
    attempt_id TEXT PRIMARY KEY,
    points     REAL,
    comment    TEXT NOT NULL DEFAULT '',
    grader     TEXT NOT NULL DEFAULT '',
    ts         REAL NOT NULL,
    interaction_points REAL,
    interaction_comment TEXT NOT NULL DEFAULT '',
    interaction_tags   TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS ai_reviews (
    attempt_id TEXT PRIMARY KEY,
    ts         REAL NOT NULL,
    model      TEXT NOT NULL DEFAULT '',
    prompt_version TEXT NOT NULL DEFAULT '',
    score      REAL,
    verdict    TEXT NOT NULL DEFAULT '{}',
    raw        TEXT NOT NULL DEFAULT '',
    error      TEXT NOT NULL DEFAULT '',
    anchor_score REAL,
    answer_score REAL
);
CREATE TABLE IF NOT EXISTS dispositions (
    attempt_id TEXT NOT NULL,
    message_id INTEGER NOT NULL,
    action     TEXT NOT NULL,
    ts         REAL NOT NULL,
    PRIMARY KEY (attempt_id, message_id)
);
CREATE TABLE IF NOT EXISTS memory (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id   TEXT NOT NULL,
    node         TEXT NOT NULL DEFAULT '',
    statement    TEXT NOT NULL,
    source_kind  TEXT NOT NULL DEFAULT '',
    source_event_id TEXT NOT NULL DEFAULT '',
    confidence   REAL NOT NULL DEFAULT 0.5,
    active       INTEGER NOT NULL DEFAULT 1,
    created_at   REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_attempt ON events(attempt_id, seq);
CREATE INDEX IF NOT EXISTS ix_messages_attempt ON messages(attempt_id, seq);
CREATE INDEX IF NOT EXISTS ix_snap_attempt ON snapshots(attempt_id, id);
CREATE INDEX IF NOT EXISTS ix_attempt_student ON attempts(student_id);
CREATE TABLE IF NOT EXISTS check_runs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id TEXT NOT NULL,
    check_id   TEXT NOT NULL,
    ts         REAL NOT NULL,
    inputs     TEXT NOT NULL DEFAULT '{}',
    ok         INTEGER,
    detail     TEXT NOT NULL DEFAULT '',
    evaluator  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_check_attempt ON check_runs(attempt_id, check_id, id);
CREATE INDEX IF NOT EXISTS ix_memory_student ON memory(student_id, active);
"""


def now() -> float:
    return round(time.time(), 3)


def _id(prefix: str) -> str:
    return prefix + "_" + uuid.uuid4().hex[:12]


def conn() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def init() -> None:
    c = conn()
    try:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute("PRAGMA table_info(submissions)").fetchall()}
        if "auto_score" not in cols:
            c.execute("ALTER TABLE submissions ADD COLUMN auto_score REAL NOT NULL DEFAULT 0")
        gcols = {r[1] for r in c.execute("PRAGMA table_info(grades)").fetchall()}
        if "interaction_points" not in gcols:
            c.execute("ALTER TABLE grades ADD COLUMN interaction_points REAL")
        if "interaction_comment" not in gcols:
            c.execute("ALTER TABLE grades ADD COLUMN interaction_comment TEXT NOT NULL DEFAULT ''")
        if "interaction_tags" not in gcols:
            c.execute("ALTER TABLE grades ADD COLUMN interaction_tags TEXT NOT NULL DEFAULT '[]'")
        rcols = {r[1] for r in c.execute("PRAGMA table_info(ai_reviews)").fetchall()}
        if "anchor_score" not in rcols:
            c.execute("ALTER TABLE ai_reviews ADD COLUMN anchor_score REAL")
        if "answer_score" not in rcols:
            c.execute("ALTER TABLE ai_reviews ADD COLUMN answer_score REAL")
        c.commit()
    finally:
        c.close()


def anon_of(student_id: str) -> str:
    return hashlib.sha256(student_id.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- 学生 / attempt
def ensure_student(external_id: str) -> dict:
    external_id = (external_id or "").strip()[:32]
    if not external_id:
        raise ValueError("empty student id")
    c = conn()
    try:
        r = c.execute("SELECT * FROM students WHERE external_id=?", (external_id,)).fetchone()
        if r:
            return dict(r)
        sid = _id("stu")
        c.execute("INSERT INTO students(id, external_id, anon, created_at) VALUES(?,?,?,?)",
                  (sid, external_id, anon_of(sid), now()))
        c.commit()
        return dict(c.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone())
    finally:
        c.close()


def get_student(sid: str) -> dict | None:
    c = conn()
    try:
        r = c.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
        return dict(r) if r else None
    finally:
        c.close()


def open_attempt(student_id: str, paper_id: str, question_id: str) -> dict:
    c = conn()
    try:
        r = c.execute(
            "SELECT * FROM attempts WHERE student_id=? AND paper_id=? AND question_id=?"
            " ORDER BY started_at DESC LIMIT 1", (student_id, paper_id, question_id)).fetchone()
        if r:
            return dict(r)
        aid = _id("at")
        c.execute("INSERT INTO attempts(id, student_id, paper_id, question_id, started_at, status)"
                  " VALUES(?,?,?,?,?, 'open')", (aid, student_id, paper_id, question_id, now()))
        c.commit()
        a = dict(c.execute("SELECT * FROM attempts WHERE id=?", (aid,)).fetchone())
        log_event(aid, "START_TASK", {"paper": paper_id, "question": question_id})
        return a
    finally:
        c.close()


def get_attempt(aid: str) -> dict | None:
    c = conn()
    try:
        r = c.execute("SELECT * FROM attempts WHERE id=?", (aid,)).fetchone()
        return dict(r) if r else None
    finally:
        c.close()


def paper_attempts(paper_id: str) -> list[dict]:
    c = conn()
    try:
        rows = c.execute(
            "SELECT a.*, s.external_id, s.anon FROM attempts a JOIN students s ON s.id=a.student_id"
            " WHERE a.paper_id=? ORDER BY a.started_at", (paper_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        c.close()


# ---------------------------------------------------------------- 事件
def log_event(attempt_id: str, etype: str, payload: dict | None = None, version: str = "") -> str:
    eid = _id("ev")
    ts = now()
    row = {"event_id": eid, "attempt_id": attempt_id, "ts": ts, "type": etype,
           "payload": json.dumps(payload or {}, ensure_ascii=False), "version": version}
    c = conn()
    try:
        c.execute("INSERT INTO events(event_id, attempt_id, ts, type, payload, version)"
                  " VALUES(:event_id, :attempt_id, :ts, :type, :payload, :version)", row)
        c.commit()
    finally:
        c.close()
    try:
        EVENTS_JSONL.parent.mkdir(parents=True, exist_ok=True)
        with EVENTS_JSONL.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return eid


# ---------------------------------------------------------------- 快照
def last_snapshot(attempt_id: str) -> dict | None:
    c = conn()
    try:
        r = c.execute("SELECT * FROM snapshots WHERE attempt_id=? ORDER BY id DESC LIMIT 1",
                      (attempt_id,)).fetchone()
        return dict(r) if r else None
    finally:
        c.close()


def add_snapshot(attempt_id: str, kind: str, blocks: dict, text: str, force: bool = False) -> int | None:
    raw = json.dumps(blocks, ensure_ascii=False, sort_keys=True)
    sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    prev = last_snapshot(attempt_id)
    if prev and prev["sha"] == sha and not force:
        return None
    c = conn()
    try:
        cur = c.execute("INSERT INTO snapshots(attempt_id, ts, kind, blocks, text, sha, chars)"
                        " VALUES(?,?,?,?,?,?,?)",
                        (attempt_id, now(), kind, raw, text, sha, len(text)))
        c.commit()
        return int(cur.lastrowid)
    finally:
        c.close()


def snapshot_count(attempt_id: str) -> int:
    c = conn()
    try:
        return int(c.execute("SELECT COUNT(*) FROM snapshots WHERE attempt_id=?", (attempt_id,)).fetchone()[0])
    finally:
        c.close()


# ---------------------------------------------------------------- 对话
def add_message(attempt_id: str, role: str, content: str, meta: dict | None = None) -> int:
    meta = meta or {}
    c = conn()
    try:
        seq = int(c.execute("SELECT COALESCE(MAX(seq),0)+1 FROM messages WHERE attempt_id=?",
                            (attempt_id,)).fetchone()[0])
        cur = c.execute(
            "INSERT INTO messages(attempt_id, seq, ts, role, content, level, model, prompt_version,"
            " context_hash, injected_chars, latency_ms) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (attempt_id, seq, now(), role, content, meta.get("level"),
             meta.get("model", ""), meta.get("prompt_version", ""),
             meta.get("context_hash", ""), int(meta.get("injected_chars", 0)),
             int(meta.get("latency_ms", 0))))
        c.commit()
        return int(cur.lastrowid)
    finally:
        c.close()


def messages(attempt_id: str) -> list[dict]:
    c = conn()
    try:
        return [dict(r) for r in c.execute(
            "SELECT * FROM messages WHERE attempt_id=? ORDER BY seq", (attempt_id,)).fetchall()]
    finally:
        c.close()


# ---------------------------------------------------------------- 提交
def save_submission(attempt_id: str, blocks: dict, anchors: dict, text: str,
                    verdict: dict, missing: list[str], auto_score: float = 0) -> None:
    c = conn()
    try:
        c.execute("INSERT OR REPLACE INTO submissions(attempt_id, ts, blocks, anchors, text, verdict, missing, auto_score)"
                  " VALUES(?,?,?,?,?,?,?,?)",
                  (attempt_id, now(), json.dumps(blocks, ensure_ascii=False),
                   json.dumps(anchors, ensure_ascii=False), text,
                   json.dumps(verdict, ensure_ascii=False),
                   json.dumps(missing, ensure_ascii=False), float(auto_score)))
        c.execute("UPDATE attempts SET submitted_at=?, status='submitted', locked=1 WHERE id=?",
                  (now(), attempt_id))
        c.commit()
    finally:
        c.close()


def get_submission(attempt_id: str) -> dict | None:
    c = conn()
    try:
        r = c.execute("SELECT * FROM submissions WHERE attempt_id=?", (attempt_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for k in ("blocks", "anchors", "verdict", "missing"):
            try:
                d[k] = json.loads(d[k])
            except Exception:
                d[k] = {} if k in ("blocks", "anchors", "verdict") else []
        return d
    finally:
        c.close()


# ---------------------------------------------------------------- 记忆库
# ---------------------------------------------------------------- 回复处置（B 层）
def set_disposition(attempt_id: str, message_id: int, action: str) -> None:
    c = conn()
    try:
        c.execute("INSERT INTO dispositions(attempt_id, message_id, action, ts) VALUES(?,?,?,?)"
                  " ON CONFLICT(attempt_id, message_id) DO UPDATE SET action=excluded.action,"
                  " ts=excluded.ts", (attempt_id, int(message_id), action, now()))
        c.commit()
    finally:
        c.close()


def dispositions(attempt_id: str) -> dict:
    c = conn()
    try:
        return {int(r["message_id"]): r["action"] for r in c.execute(
            "SELECT message_id, action FROM dispositions WHERE attempt_id=?", (attempt_id,))}
    finally:
        c.close()


def message_belongs(attempt_id: str, message_id: int) -> dict | None:
    c = conn()
    try:
        r = c.execute("SELECT * FROM messages WHERE id=? AND attempt_id=?",
                      (int(message_id), attempt_id)).fetchone()
        return dict(r) if r else None
    finally:
        c.close()


# ---------------------------------------------------------------- 教师端
def set_grade(attempt_id: str, points, comment: str = "", grader: str = "") -> None:
    c = conn()
    try:
        c.execute("INSERT INTO grades(attempt_id, points, comment, grader, ts) VALUES(?,?,?,?,?)"
                  " ON CONFLICT(attempt_id) DO UPDATE SET points=excluded.points,"
                  " comment=excluded.comment, grader=excluded.grader, ts=excluded.ts",
                  (attempt_id, points, comment, grader, now()))
        c.commit()
    finally:
        c.close()


def get_grade(attempt_id: str):
    c = conn()
    try:
        r = c.execute("SELECT * FROM grades WHERE attempt_id=?", (attempt_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        try:
            d["interaction_tags"] = json.loads(d.get("interaction_tags") or "[]")
        except Exception:
            d["interaction_tags"] = []
        return d
    finally:
        c.close()


def set_interaction_grade(attempt_id: str, points, comment: str = "",
                          tags: list | None = None, grader: str = "") -> None:
    c = conn()
    try:
        c.execute(
            "INSERT INTO grades(attempt_id, points, comment, grader, ts, interaction_points,"
            " interaction_comment, interaction_tags) VALUES(?,NULL,'',?,?,?,?,?)"
            " ON CONFLICT(attempt_id) DO UPDATE SET interaction_points=excluded.interaction_points,"
            " interaction_comment=excluded.interaction_comment, interaction_tags=excluded.interaction_tags,"
            " grader=CASE WHEN excluded.grader<>'' THEN excluded.grader ELSE grades.grader END,"
            " ts=excluded.ts",
            (attempt_id, grader, now(), points, comment,
             json.dumps(tags or [], ensure_ascii=False)))
        c.commit()
    finally:
        c.close()


def set_ai_review(attempt_id: str, score, verdict: dict, model: str, prompt_version: str,
                  raw: str = "", error: str = "", anchor_score=None, answer_score=None) -> None:
    c = conn()
    try:
        c.execute(
            "INSERT INTO ai_reviews(attempt_id, ts, model, prompt_version, score, verdict, raw, error,"
            " anchor_score, answer_score) VALUES(?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(attempt_id) DO UPDATE SET ts=excluded.ts, model=excluded.model,"
            " prompt_version=excluded.prompt_version, score=excluded.score, verdict=excluded.verdict,"
            " raw=excluded.raw, error=excluded.error, anchor_score=excluded.anchor_score,"
            " answer_score=excluded.answer_score",
            (attempt_id, now(), model, prompt_version, score,
             json.dumps(verdict or {}, ensure_ascii=False), raw[:6000], error[:500],
             anchor_score, answer_score))
        c.commit()
    finally:
        c.close()


def get_ai_review(attempt_id: str):
    c = conn()
    try:
        r = c.execute("SELECT * FROM ai_reviews WHERE attempt_id=?", (attempt_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        try:
            d["verdict"] = json.loads(d["verdict"] or "{}")
        except Exception:
            d["verdict"] = {}
        return d
    finally:
        c.close()


def question_submissions(question_id: str) -> list[dict]:
    """一道题的全部作答（不分套题/散题）。"""
    c = conn()
    try:
        rows = c.execute(
            """SELECT a.id AS attempt_id, a.status, a.started_at, a.submitted_at, a.locked,
                      a.paper_id, s.external_id, s.anon, q.code, q.title, q.points,
                      sub.ts AS sub_ts, sub.missing, sub.verdict, sub.auto_score,
                      g.interaction_points AS interaction_points,
                      r.score AS ai_score, r.anchor_score AS anchor_score, r.answer_score AS answer_score
               FROM attempts a
               JOIN students s ON s.id = a.student_id
               JOIN questions q ON q.id = a.question_id
               LEFT JOIN submissions sub ON sub.attempt_id = a.id
               LEFT JOIN grades g ON g.attempt_id = a.id
               LEFT JOIN ai_reviews r ON r.attempt_id = a.id
               WHERE a.question_id = ? ORDER BY a.started_at DESC""", (question_id,)).fetchall()
    finally:
        c.close()
    out = []
    for r in rows:
        d = dict(r)
        for k in ("missing", "verdict"):
            try:
                d[k] = json.loads(d[k]) if d[k] else ([] if k == "missing" else {})
            except Exception:
                d[k] = [] if k == "missing" else {}
        out.append(d)
    return out


def paper_submissions(paper_id: str) -> list[dict]:
    c = conn()
    try:
        rows = c.execute(
            """SELECT a.id AS attempt_id, a.status, a.started_at, a.submitted_at, a.locked,
                      s.external_id, s.anon, q.code, q.title, q.points, q.chapter,
                      q.anchor_points AS q_anchor_points, q.answer_points AS q_answer_points,
                      q.interaction_points AS q_interaction_points,
                      sub.ts AS sub_ts, sub.missing, sub.verdict, sub.auto_score,
                      g.points AS grade_points, g.comment AS grade_comment,
                      g.interaction_points AS interaction_points,
                      g.interaction_comment AS interaction_comment,
                      r.score AS ai_score, r.error AS ai_error, r.ts AS ai_ts,
                      r.anchor_score AS anchor_score, r.answer_score AS answer_score
               FROM attempts a
               JOIN students s ON s.id = a.student_id
               JOIN questions q ON q.id = a.question_id
               LEFT JOIN submissions sub ON sub.attempt_id = a.id
               LEFT JOIN grades g ON g.attempt_id = a.id
               LEFT JOIN ai_reviews r ON r.attempt_id = a.id
               WHERE a.paper_id = ? ORDER BY a.started_at DESC""", (paper_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for k in ("missing", "verdict"):
                try:
                    d[k] = json.loads(d[k]) if d[k] else ([] if k == "missing" else {})
                except Exception:
                    d[k] = [] if k == "missing" else {}
            out.append(d)
        return out
    finally:
        c.close()


def events_of(attempt_id: str) -> list[dict]:
    c = conn()
    try:
        return [dict(r) for r in c.execute(
            "SELECT * FROM events WHERE attempt_id=? ORDER BY seq", (attempt_id,)).fetchall()]
    finally:
        c.close()


def memory_for(student_id: str, limit: int = 20) -> list[dict]:
    c = conn()
    try:
        return [dict(r) for r in c.execute(
            "SELECT * FROM memory WHERE student_id=? AND active=1 ORDER BY id DESC LIMIT ?",
            (student_id, limit)).fetchall()]
    finally:
        c.close()



# ---------------------------------------------------------------- 三步校验运行记录
def add_check_run(attempt_id: str, check_id: str, inputs: dict, ok, detail: str = "",
                  evaluator: str = "") -> int:
    """一次「验证」一行，不覆盖；重试就是多行。ok: True / False / None(需复核)。"""
    c = conn()
    try:
        cur = c.execute(
            "INSERT INTO check_runs(attempt_id, check_id, ts, inputs, ok, detail, evaluator)"
            " VALUES(?,?,?,?,?,?,?)",
            (attempt_id, check_id, now(), json.dumps(inputs or {}, ensure_ascii=False),
             None if ok is None else (1 if ok else 0), (detail or "")[:500], evaluator or ""))
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


def check_runs(attempt_id: str) -> list[dict]:
    """全部运行记录（按时间正序）。"""
    c = conn()
    try:
        rows = c.execute("SELECT * FROM check_runs WHERE attempt_id=? ORDER BY id",
                         (attempt_id,)).fetchall()
    finally:
        c.close()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["inputs"] = json.loads(d["inputs"] or "{}")
        except Exception:
            d["inputs"] = {}
        d["ok"] = None if d["ok"] is None else bool(d["ok"])
        out.append(d)
    return out


def check_summary(attempt_id: str) -> dict:
    """{check_id: {ok, detail, ts, n}} —— 取最后一次结果 + 跑了几次。"""
    out: dict[str, dict] = {}
    for r in check_runs(attempt_id):
        cur = out.setdefault(r["check_id"], {"ok": None, "detail": "", "ts": 0, "n": 0})
        cur.update(ok=r["ok"], detail=r["detail"], ts=r["ts"], n=cur["n"] + 1)
    return out

def memory_add(student_id: str, statement: str, source_kind: str, source_event_id: str = "",
               node: str = "", confidence: float = 0.6) -> int:
    c = conn()
    try:
        cur = c.execute(
            "INSERT INTO memory(student_id, node, statement, source_kind, source_event_id, confidence,"
            " active, created_at) VALUES(?,?,?,?,?,?,1,?)",
            (student_id, node, statement[:500], source_kind, source_event_id, confidence, now()))
        c.commit()
        return int(cur.lastrowid)
    finally:
        c.close()
