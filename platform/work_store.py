# -*- coding: utf-8 -*-
"""作答层存储：attempts / events / snapshots / messages / submissions / memory。

真相源是 events（append-only），并镜像一份 data/events.jsonl，便于 grep / jq / 离线分析。
"""
from __future__ import annotations

from contextlib import closing, contextmanager, nullcontext
from contextvars import ContextVar
import hashlib
import json
import sqlite3
import secrets
import os
import time
import uuid

from werkzeug.security import check_password_hash, generate_password_hash

from store import DATA, DB

EVENTS_JSONL = DATA / "events.jsonl"
ANSWERS = DATA / "answers"


class RevisionConflict(RuntimeError):
    """教师写评分时发现当前提交版本已变化。"""

FEDERATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS federation_identity_map (
    issuer TEXT NOT NULL,
    identity_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('student','teacher')),
    local_account_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (issuer, identity_id, role),
    UNIQUE (role, local_account_id)
);
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id          TEXT PRIMARY KEY,
    external_id TEXT UNIQUE,
    anon        TEXT NOT NULL,
    name        TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS student_credentials (
    student_id    TEXT PRIMARY KEY REFERENCES students(id),
    password_hash TEXT NOT NULL,
    session_key   TEXT NOT NULL
);
-- 教师端账号。教师（开发者）是同一个角色；密码只存哈希。
CREATE TABLE IF NOT EXISTS teachers (
    id           TEXT PRIMARY KEY,
    username     TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    created_at   REAL NOT NULL,
    last_login_at REAL
);
CREATE TABLE IF NOT EXISTS attempts (
    id          TEXT PRIMARY KEY,
    student_id  TEXT NOT NULL,
    paper_id    TEXT NOT NULL DEFAULT '',
    assignment_id TEXT NOT NULL DEFAULT '',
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
    anchors    TEXT NOT NULL DEFAULT '{}',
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
    answer_score REAL,
    revision_id TEXT NOT NULL DEFAULT '',
    status     TEXT NOT NULL DEFAULT ''
);
-- 每次提交冻结一份；重交只新增，不覆盖历史。
CREATE TABLE IF NOT EXISTS submission_revisions (
    id             TEXT PRIMARY KEY,
    attempt_id     TEXT NOT NULL,
    seq            INTEGER NOT NULL,
    created_at     REAL NOT NULL,
    question_id    TEXT NOT NULL DEFAULT '',
    question_code  TEXT NOT NULL DEFAULT '',
    question_hash  TEXT NOT NULL DEFAULT '',
    content_hash   TEXT NOT NULL DEFAULT '',
    rubric_version TEXT NOT NULL DEFAULT '',
    rubric_hash    TEXT NOT NULL DEFAULT '',
    rubric_json    TEXT NOT NULL DEFAULT '{}',
    policy_json    TEXT NOT NULL DEFAULT '{}',
    question_json  TEXT NOT NULL DEFAULT '{}',
    blocks_json    TEXT NOT NULL DEFAULT '{}',
    anchors_json   TEXT NOT NULL DEFAULT '{}',
    text           TEXT NOT NULL DEFAULT '',
    verdict_json   TEXT NOT NULL DEFAULT '{}',
    missing_json   TEXT NOT NULL DEFAULT '[]',
    checks_json    TEXT NOT NULL DEFAULT '{}',
    auto_score     REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_rev_attempt ON submission_revisions(attempt_id, seq);
-- AI 每次结果都留历史，不覆盖；绑定 revision。
CREATE TABLE IF NOT EXISTS ai_review_runs (
    id             TEXT PRIMARY KEY,
    attempt_id     TEXT NOT NULL,
    revision_id    TEXT NOT NULL,
    created_at     REAL NOT NULL,
    status         TEXT NOT NULL DEFAULT '',
    model          TEXT NOT NULL DEFAULT '',
    prompt_version TEXT NOT NULL DEFAULT '',
    rubric_version TEXT NOT NULL DEFAULT '',
    rubric_hash    TEXT NOT NULL DEFAULT '',
    body_score     REAL,
    summary        TEXT NOT NULL DEFAULT '',
    items_json     TEXT NOT NULL DEFAULT '[]',
    raw            TEXT NOT NULL DEFAULT '',
    error          TEXT NOT NULL DEFAULT '',
    job_id         TEXT NOT NULL DEFAULT '',
    lease_token    TEXT NOT NULL DEFAULT '',
    accepted       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_airun_rev ON ai_review_runs(revision_id, created_at);
-- 教师按固定评分项改判，绑定 revision。
CREATE TABLE IF NOT EXISTS item_grades (
    revision_id TEXT NOT NULL,
    kind        TEXT NOT NULL,
    item_id     TEXT NOT NULL,
    verdict     TEXT NOT NULL,
    reason      TEXT NOT NULL DEFAULT '',
    grader      TEXT NOT NULL DEFAULT '',
    ts          REAL NOT NULL,
    PRIMARY KEY (revision_id, kind, item_id)
);
CREATE TABLE IF NOT EXISTS teacher_reviews (
    revision_id TEXT PRIMARY KEY,
    status      TEXT NOT NULL DEFAULT '',
    comment     TEXT NOT NULL DEFAULT '',
    answer_points REAL,
    grader      TEXT NOT NULL DEFAULT '',
    ts          REAL NOT NULL,
    superseded  INTEGER NOT NULL DEFAULT 0
);
-- 持久批改任务：有限并发、跨进程 lease、CAS 完成。
CREATE TABLE IF NOT EXISTS grading_jobs (
    id          TEXT PRIMARY KEY,
    attempt_id  TEXT NOT NULL,
    revision_id TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',
    attempts    INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 2,
    worker      TEXT NOT NULL DEFAULT '',
    lease_token TEXT NOT NULL DEFAULT '',
    lease_until REAL NOT NULL DEFAULT 0,
    error       TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON grading_jobs(status, created_at);
CREATE INDEX IF NOT EXISTS ix_jobs_rev ON grading_jobs(revision_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_jobs_active ON grading_jobs(revision_id)
    WHERE status IN ('pending', 'running');
CREATE TABLE IF NOT EXISTS dispositions (
    attempt_id TEXT NOT NULL,
    message_id INTEGER NOT NULL,
    action     TEXT NOT NULL,
    ts         REAL NOT NULL,
    PRIMARY KEY (attempt_id, message_id)
);
-- 学生自接的模型（助教 / 出题 / 批改 共用一份配置；gen_model、review_model 留空就沿用 model）
-- 注意：这张表只在服务器上，导出与拉取都会把它清掉，密钥不进任何分析数据。
CREATE TABLE IF NOT EXISTS student_ai (
    student_id   TEXT PRIMARY KEY,
    base_url     TEXT NOT NULL DEFAULT '',
    api_key      TEXT NOT NULL DEFAULT '',
    model        TEXT NOT NULL DEFAULT '',
    gen_model    TEXT NOT NULL DEFAULT '',
    review_model TEXT NOT NULL DEFAULT '',
    updated_at   REAL NOT NULL
);
-- 教师端出题用模型（平台级一份：当前没有教师登录；scope 预留给以后按教师账号分）
CREATE TABLE IF NOT EXISTS teacher_ai (
    scope        TEXT PRIMARY KEY,
    base_url     TEXT NOT NULL DEFAULT '',
    api_key      TEXT NOT NULL DEFAULT '',
    model        TEXT NOT NULL DEFAULT '',
    gen_model    TEXT NOT NULL DEFAULT '',
    review_model TEXT NOT NULL DEFAULT '',
    updated_at   REAL NOT NULL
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


_grade_db = ContextVar("grade_db", default=None)


@contextmanager
def grade_snapshot():
    """Reuse a single read-only snapshot while deriving a list of scores. Never share between requests."""
    if _grade_db.get() is not None:
        yield
        return
    with closing(conn()) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        token = _grade_db.set(db)
        try:
            yield
        finally:
            _grade_db.reset(token)


def _grade_read():
    db = _grade_db.get()
    return nullcontext(db) if db is not None else closing(conn())


def init() -> None:
    with closing(conn()) as c:
        c.executescript(SCHEMA)
        if os.environ.get("MATH_SSO_CLIENT_SECRET"):
            c.executescript(FEDERATION_SCHEMA)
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
        sncols = {r[1] for r in c.execute("PRAGMA table_info(snapshots)").fetchall()}
        if "anchors" not in sncols:
            # 历史快照没有 anchors；补空对象，读取时前端保持原样，不把旧值当 0。
            c.execute("ALTER TABLE snapshots ADD COLUMN anchors TEXT NOT NULL DEFAULT '{}'")
        rcols = {r[1] for r in c.execute("PRAGMA table_info(ai_reviews)").fetchall()}
        if "anchor_score" not in rcols:
            c.execute("ALTER TABLE ai_reviews ADD COLUMN anchor_score REAL")
        if "answer_score" not in rcols:
            c.execute("ALTER TABLE ai_reviews ADD COLUMN answer_score REAL")
        if "revision_id" not in rcols:
            c.execute("ALTER TABLE ai_reviews ADD COLUMN revision_id TEXT NOT NULL DEFAULT ''")
        if "status" not in rcols:
            c.execute("ALTER TABLE ai_reviews ADD COLUMN status TEXT NOT NULL DEFAULT ''")
        scols = {r[1] for r in c.execute("PRAGMA table_info(submissions)").fetchall()}
        if "revision_id" not in scols:
            c.execute("ALTER TABLE submissions ADD COLUMN revision_id TEXT NOT NULL DEFAULT ''")
        if "revision_id" not in gcols:
            c.execute("ALTER TABLE grades ADD COLUMN revision_id TEXT NOT NULL DEFAULT ''")
        runcols = {r[1] for r in c.execute("PRAGMA table_info(ai_review_runs)").fetchall()}
        if "job_id" not in runcols:
            c.execute("ALTER TABLE ai_review_runs ADD COLUMN job_id TEXT NOT NULL DEFAULT ''")
        if "lease_token" not in runcols:
            c.execute("ALTER TABLE ai_review_runs ADD COLUMN lease_token TEXT NOT NULL DEFAULT ''")
        if "accepted" not in runcols:
            c.execute("ALTER TABLE ai_review_runs ADD COLUMN accepted INTEGER NOT NULL DEFAULT 0")
        acols = {r[1] for r in c.execute("PRAGMA table_info(attempts)").fetchall()}
        if "assignment_id" not in acols:
            c.execute("ALTER TABLE attempts ADD COLUMN assignment_id TEXT NOT NULL DEFAULT ''")
            c.execute("UPDATE attempts SET assignment_id = COALESCE(paper_id, '')")
        c.execute("CREATE INDEX IF NOT EXISTS ix_attempt_scope"
                  " ON attempts(student_id, assignment_id, question_id)")
        c.execute("UPDATE attempts SET locked=1 WHERE locked=0 AND assignment_id<>''"
                  " AND student_id NOT GLOB '__tryout__:*'"
                  " AND EXISTS (SELECT 1 FROM assignment_items i"
                  " WHERE i.assignment_id=attempts.assignment_id AND i.question_id=attempts.question_id)"
                  " AND EXISTS (SELECT 1 FROM submissions s WHERE s.attempt_id=attempts.id)")
        # 作业复核：教师对 AI 判定的复核结论（作答分可改）
        if "answer_points" not in gcols:
            c.execute("ALTER TABLE grades ADD COLUMN answer_points REAL")
        if "review_status" not in gcols:
            c.execute("ALTER TABLE grades ADD COLUMN review_status TEXT NOT NULL DEFAULT ''")
        if "review_comment" not in gcols:
            c.execute("ALTER TABLE grades ADD COLUMN review_comment TEXT NOT NULL DEFAULT ''")
        c.commit()
    # 学生端“错题与复盘”只新增自己的表，幂等；不影响既有评分/提交 schema。
    try:
        import review_store
        review_store.init()
    except Exception as exc:
        print("review_store init failed:", exc)


def anon_of(student_id: str) -> str:
    return hashlib.sha256(student_id.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- 学生 / attempt
def ensure_student(external_id: str) -> dict:
    external_id = (external_id or "").strip()[:32]
    if not external_id:
        raise ValueError("empty student id")
    with closing(conn()) as c:
        c.execute("BEGIN IMMEDIATE")
        student = _ensure_student(c, external_id)
        c.commit()
        return dict(student)


def _ensure_student(c, external_id):
    student = c.execute("SELECT * FROM students WHERE external_id=?", (external_id,)).fetchone()
    if student:
        return student
    sid = _id("stu")
    c.execute("INSERT INTO students(id, external_id, anon, created_at) VALUES(?,?,?,?)",
              (sid, external_id, anon_of(sid), now()))
    return c.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()


def authenticate_student(external_id: str, password: str, demo: bool = False) -> dict | None:
    with closing(conn()) as c:
        row = c.execute("SELECT s.id, s.external_id, p.password_hash, p.session_key FROM students s"
                        " LEFT JOIN student_credentials p ON p.student_id=s.id WHERE s.external_id=?",
                        (external_id,)).fetchone()
        if row and row["password_hash"]:
            if password and check_password_hash(row["password_hash"], password):
                return {key: row[key] for key in ("id", "external_id", "session_key")}
            return None
        if not demo:
            return None
        # Recheck after obtaining the write lock, in case a password was just issued.
        c.execute("BEGIN IMMEDIATE")
        student = _ensure_student(c, external_id)
        if c.execute("SELECT 1 FROM student_credentials WHERE student_id=?", (student["id"],)).fetchone():
            return None
        c.commit()
        return {"id": student["id"], "external_id": student["external_id"], "session_key": ""}


def valid_student_session(student_id: str, session_key: str, demo: bool) -> bool:
    with closing(conn()) as c:
        row = c.execute("SELECT p.session_key FROM students s LEFT JOIN student_credentials p ON p.student_id=s.id"
                        " WHERE s.id=?", (student_id,)).fetchone()
        if not row:
            return False
        if row["session_key"]:
            return row["session_key"] == session_key
        return demo and not session_key


def issue_student_credentials(password_hashes: dict[str, str], *, reset=False) -> None:
    """Provision against existing student identities and invalidate sessions on reset."""
    with closing(conn()) as c:
        c.execute("BEGIN IMMEDIATE")
        for external_id, password_hash in password_hashes.items():
            student = _ensure_student(c, external_id)
            sid = student["id"]
            exists = c.execute("SELECT 1 FROM student_credentials WHERE student_id=?", (sid,)).fetchone()
            if bool(exists) != reset:
                raise ValueError(f"{external_id}: " + ("no credential to reset" if reset else "already provisioned"))
            c.execute("INSERT INTO student_credentials(student_id, password_hash, session_key) VALUES(?,?,?)"
                      " ON CONFLICT(student_id) DO UPDATE SET password_hash=excluded.password_hash,"
                      " session_key=excluded.session_key", (sid, password_hash, uuid.uuid4().hex))
        c.commit()


def get_student(sid: str) -> dict | None:
    with closing(conn()) as c:
        r = c.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
        return dict(r) if r else None


# ---------------------------------------------------------------- 教师账号
def create_teacher(username: str, password: str, display_name: str = "") -> dict:
    """建一个教师账号；用户名重复时报错，不覆盖已有密码。"""
    username = (username or "").strip().lower()
    password = password or ""
    if not username or not password:
        raise ValueError("empty teacher username/password")
    with closing(conn()) as c:
        tid = _id("tea")
        c.execute("INSERT INTO teachers(id, username, password_hash, display_name, created_at)"
                  " VALUES(?,?,?,?,?)",
                  (tid, username, generate_password_hash(password),
                   (display_name or "").strip(), now()))
        c.commit()
        return dict(c.execute("SELECT id, username, display_name, created_at"
                              " FROM teachers WHERE id=?", (tid,)).fetchone())


def ensure_default_teacher(username: str = "teacher1", *, password: str) -> dict:
    """首次启动建 teacher1；已有账号时绝不再写密码。"""
    username = (username or "").strip().lower()
    with closing(conn()) as c:
        r = c.execute("SELECT id, username, display_name, created_at"
                      " FROM teachers WHERE username=?", (username,)).fetchone()
    if r:
        return dict(r)
    try:
        return create_teacher(username, password, username)
    except sqlite3.IntegrityError:
        # 另一个进程刚好建过了
        with closing(conn()) as c:
            r = c.execute("SELECT id, username, display_name, created_at"
                          " FROM teachers WHERE username=?", (username,)).fetchone()
            return dict(r) if r else {}


def authenticate_teacher(username: str, password: str) -> dict | None:
    """用户名 + 密码；成功时更新 last_login_at。"""
    username = (username or "").strip().lower()
    if not username or not password:
        return None
    with closing(conn()) as c:
        r = c.execute("SELECT * FROM teachers WHERE username=?", (username,)).fetchone()
        if not r or not check_password_hash(r["password_hash"], password):
            return None
        c.execute("UPDATE teachers SET last_login_at=? WHERE id=?", (now(), r["id"]))
        c.commit()
        return {k: r[k] for k in ("id", "username", "display_name", "created_at")}


def get_teacher_by_username(username: str) -> dict | None:
    with closing(conn()) as c:
        r = c.execute("SELECT id, username, display_name, created_at, last_login_at"
                      " FROM teachers WHERE username=?", ((username or "").strip().lower(),)).fetchone()
        return dict(r) if r else None


class PublicationClosed(RuntimeError):
    pass


def _require_publication(db, attempt):
    from library_store import allowed
    if not attempt or not allowed(attempt["question_id"], attempt["assignment_id"],
                                  attempt["student_id"], db=db):
        raise PublicationClosed()


def get_student_by_id(student_id: str) -> dict | None:
    with closing(conn()) as c:
        row = c.execute(
            "SELECT s.id, s.external_id, p.session_key FROM students s "
            "LEFT JOIN student_credentials p ON p.student_id=s.id WHERE s.id=?",
            (student_id,),
        ).fetchone()
        return dict(row) if row else None


def get_teacher_by_id(teacher_id: str) -> dict | None:
    with closing(conn()) as c:
        row = c.execute(
            "SELECT id, username, display_name, created_at, last_login_at FROM teachers WHERE id=?",
            (teacher_id,),
        ).fetchone()
        return dict(row) if row else None


def bind_federated_identity(issuer: str, identity_id: str, role: str, local_account_id: str,
                            *, provision_sso_session: bool = False) -> bool:
    """Bind a trusted shared identity to one existing Math account; never creates/merges accounts."""
    issuer, identity_id = (issuer or "").strip(), (identity_id or "").strip()
    local_account_id = (local_account_id or "").strip()
    if not issuer or not identity_id or not local_account_id or role not in {"student", "teacher"} \
            or (provision_sso_session and role != "student"):
        return False
    c = conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        table = "students" if role == "student" else "teachers"
        if not c.execute(f"SELECT 1 FROM {table} WHERE id=?", (local_account_id,)).fetchone():
            c.rollback()
            return False
        existing = c.execute(
            "SELECT local_account_id FROM federation_identity_map WHERE issuer=? AND identity_id=? AND role=?",
            (issuer, identity_id, role),
        ).fetchone()
        if existing and existing["local_account_id"] != local_account_id:
            c.rollback()
            return False
        if not existing:
            c.execute(
                "INSERT INTO federation_identity_map VALUES (?,?,?,?,?)",
                (issuer, identity_id, role, local_account_id, now()),
            )
        if provision_sso_session and not c.execute(
                "SELECT 1 FROM student_credentials WHERE student_id=?", (local_account_id,)).fetchone():
            # Only generate a key for an existing account; no usable local password is shared.
            c.execute("INSERT INTO student_credentials(student_id,password_hash,session_key) VALUES(?,?,?)",
                      (local_account_id, generate_password_hash(secrets.token_urlsafe(32)), uuid.uuid4().hex))
        c.commit()
        return True
    except sqlite3.IntegrityError:
        c.rollback()
        return False
    finally:
        c.close()


def federated_account(issuer: str, identity_id: str, role: str) -> str | None:
    with closing(conn()) as c:
        row = c.execute(
            "SELECT local_account_id FROM federation_identity_map WHERE issuer=? AND identity_id=? AND role=?",
            ((issuer or "").strip(), (identity_id or "").strip(), role),
        ).fetchone()
        return row["local_account_id"] if row else None


def open_attempt(student_id: str, assignment_id: str, question_id: str, *,
                 publication_required=False) -> dict:
    """复用同一作业内的草稿，空作业 ID 表示独立练习。"""
    with closing(conn()) as c:
        c.execute("BEGIN IMMEDIATE")
        if publication_required:
            _require_publication(c, {"question_id": question_id, "assignment_id": assignment_id,
                                     "student_id": student_id})
        r = c.execute(
            "SELECT * FROM attempts WHERE student_id=? AND assignment_id=? AND question_id=?"
            " ORDER BY submitted_at IS NOT NULL DESC, started_at DESC LIMIT 1",
            (student_id, assignment_id, question_id)).fetchone()
        if r:
            return dict(r)
        aid = _id("at")
        c.execute("INSERT INTO attempts(id, student_id, paper_id, assignment_id, question_id,"
                  " started_at, status) VALUES(?,?,'',?,?,?, 'open')",
                  (aid, student_id, assignment_id, question_id, now()))
        c.commit()
        a = dict(c.execute("SELECT * FROM attempts WHERE id=?", (aid,)).fetchone())
    log_event(aid, "START_TASK", {"assignment": assignment_id, "question": question_id})
    return a


def get_attempt(aid: str) -> dict | None:
    with _grade_read() as c:
        r = c.execute("SELECT * FROM attempts WHERE id=?", (aid,)).fetchone()
        return dict(r) if r else None


def attempt_states(student_id: str, question_ids: list[str], assignment_id: str = "") -> dict:
    """学生在若干题上的状态：{qid: {attempt_id, status, submitted_at}}（作业页用）。"""
    if not question_ids:
        return {}
    with closing(conn()) as c:
        marks = ",".join("?" * len(question_ids))
        rows = c.execute(
            f"SELECT id, question_id, status, submitted_at, locked FROM attempts"
            f" WHERE student_id=? AND assignment_id=? AND question_id IN ({marks})"
            " ORDER BY submitted_at IS NOT NULL, started_at", (student_id, assignment_id, *question_ids)).fetchall()
        return {r["question_id"]: {"attempt_id": r["id"], "status": r["status"],
                                   "submitted_at": r["submitted_at"], "locked": r["locked"]}
                for r in rows}


def paper_attempts(paper_id: str) -> list[dict]:
    with closing(conn()) as c:
        rows = c.execute(
            "SELECT a.*, s.external_id, s.anon FROM attempts a JOIN students s ON s.id=a.student_id"
            " WHERE a.paper_id=? ORDER BY a.started_at", (paper_id,)).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------- 事件
def log_event(attempt_id: str, etype: str, payload: dict | None = None, version: str = "") -> str:
    with closing(conn()) as c:
        row = _insert_event(c, attempt_id, etype, payload, version)
        c.commit()
    _mirror_event(row)
    return row["event_id"]


def _insert_event(c, attempt_id, etype, payload, version=""):
    row = {"event_id": _id("ev"), "attempt_id": attempt_id, "ts": now(), "type": etype,
           "payload": json.dumps(payload or {}, ensure_ascii=False), "version": version}
    c.execute("INSERT INTO events(event_id, attempt_id, ts, type, payload, version)"
              " VALUES(:event_id, :attempt_id, :ts, :type, :payload, :version)", row)
    return row


def _mirror_event(row):
    try:
        EVENTS_JSONL.parent.mkdir(parents=True, exist_ok=True)
        with EVENTS_JSONL.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------- 快照
def _snapshot_view(row) -> dict:
    """内部存 TEXT；API/前端统一拿到对象，历史 JSON 字符串也在这里兼容。"""
    d = dict(row)
    for key in ("blocks", "anchors"):
        value = d.get(key)
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except Exception:
                value = {}
        if not isinstance(value, dict):
            value = {}
        d[key] = value
    return d


def last_snapshot(attempt_id: str) -> dict | None:
    with closing(conn()) as c:
        r = c.execute("SELECT * FROM snapshots WHERE attempt_id=? AND kind != 'after_ai' ORDER BY id DESC LIMIT 1",
                      (attempt_id,)).fetchone()
        return _snapshot_view(r) if r else None


def first_snapshot(attempt_id: str, kind: str) -> dict | None:
    """某类快照的第一条（例如第一次提问前的稿子）。"""
    with closing(conn()) as c:
        r = c.execute("SELECT * FROM snapshots WHERE attempt_id=? AND kind=? ORDER BY id LIMIT 1",
                      (attempt_id, kind)).fetchone()
        return _snapshot_view(r) if r else None


def snapshots_of(attempt_id: str) -> list[dict]:
    with closing(conn()) as c:
        return [dict(r) for r in c.execute(
            "SELECT id, ts, kind, text FROM snapshots WHERE attempt_id=? ORDER BY id",
            (attempt_id,))]


def add_snapshot(attempt_id: str, kind: str, blocks: dict, text: str,
                 force: bool = False, *, anchors: dict | None = None, respect_lock: bool = False,
                 publication_required=False) -> int | None:
    """保存快照。

    第 5 个位置参数仍是 force，保持旧调用语义；anchors 只能按关键字传。
    """
    with closing(conn()) as c:
        c.execute("BEGIN IMMEDIATE")
        if publication_required:
            _require_publication(c, c.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone())
        if respect_lock and c.execute("SELECT 1 FROM attempts WHERE id=? AND locked=1", (attempt_id,)).fetchone():
            raise AlreadySubmitted(attempt_id)
        sid = _insert_snapshot(c, attempt_id, kind, blocks, text, anchors, force)
        c.commit()
        return sid


def _insert_snapshot(c, attempt_id, kind, blocks, text, anchors, force=False):
    if isinstance(blocks, str):
        try:
            blocks = json.loads(blocks)
        except Exception:
            blocks = {}
    if isinstance(anchors, str):
        try:
            anchors = json.loads(anchors)
        except Exception:
            anchors = {}
    blocks = blocks if isinstance(blocks, dict) else {}
    anchors = anchors if isinstance(anchors, dict) else {}
    raw = json.dumps(blocks, ensure_ascii=False, sort_keys=True)
    anchors_raw = json.dumps(anchors, ensure_ascii=False, sort_keys=True)
    # 锚点变化也算一次新稿；只改锚点不能被去重吞掉。
    sha = hashlib.sha256((raw + "\n" + anchors_raw).encode("utf-8")).hexdigest()[:16]
    if not force:
        prev = c.execute("SELECT sha, text FROM snapshots WHERE attempt_id=? AND kind != 'after_ai' "
                         "ORDER BY id DESC LIMIT 1",
                         (attempt_id,)).fetchone()
        if prev and prev["sha"] == sha and prev["text"] == text:
            return None
    cur = c.execute("INSERT INTO snapshots(attempt_id, ts, kind, blocks, anchors, text, sha, chars)"
                    " VALUES(?,?,?,?,?,?,?,?)",
                    (attempt_id, now(), kind, raw, anchors_raw, text, sha, len(text)))
    return int(cur.lastrowid)


def snapshot_count(attempt_id: str) -> int:
    with closing(conn()) as c:
        return int(c.execute("SELECT COUNT(*) FROM snapshots WHERE attempt_id=?", (attempt_id,)).fetchone()[0])


# ---------------------------------------------------------------- 对话
def add_message(attempt_id: str, role: str, content: str, meta: dict | None = None) -> int:
    with closing(conn()) as c:
        mid = _insert_message(c, attempt_id, role, content, meta or {})
        c.commit()
        return mid


def _insert_message(c, attempt_id, role, content, meta):
    cur = c.execute(
        "INSERT INTO messages(attempt_id, seq, ts, role, content, level, model, prompt_version,"
        " context_hash, injected_chars, latency_ms)"
        " VALUES(?,(SELECT COALESCE(MAX(seq),0)+1 FROM messages WHERE attempt_id=?),?,?,?,?,?,?,?,?,?)",
        (attempt_id, attempt_id, now(), role, content, meta.get("level"),
         meta.get("model", ""), meta.get("prompt_version", ""),
         meta.get("context_hash", ""), int(meta.get("injected_chars", 0)),
         int(meta.get("latency_ms", 0))))
    return int(cur.lastrowid)


def record_tutor_ask(attempt_id, message, blocks, text, anchors, scope, limit, after_reply, *,
                     publication_required=False):
    """Bind each accepted question to its exact draft in the same write."""
    with closing(conn()) as c:
        c.execute("BEGIN IMMEDIATE")
        history = [dict(r) for r in c.execute(
            "SELECT * FROM messages WHERE attempt_id=? ORDER BY seq", (attempt_id,))]
        asked = sum(m["role"] == "user" for m in history)
        row = c.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
        if publication_required:
            _require_publication(c, row)
        if not row or row["locked"]:
            raise RevisionConflict("attempt is locked")
        if asked >= limit:
            return asked, None, history
        snid = _insert_snapshot(c, attempt_id, "before_ai", blocks, text, anchors, force=True)
        mid = _insert_message(c, attempt_id, "user", message, {})
        event = _insert_event(c, attempt_id, "ASK_AI", {
            "chars": len(message), "round": asked + 1, "user_message_id": mid,
            "snapshot_id": snid, "scope": scope, "after_reply_id": after_reply,
        })
        c.commit()
    _mirror_event(event)
    return asked + 1, mid, history


def record_tutor_reply(attempt_id, user_message_id, result):
    with closing(conn()) as c:
        mid = _insert_message(c, attempt_id, "assistant", result["text"], result)
        event = _insert_event(c, attempt_id, "AI_REPLY", {
            "level": result["level"], "model": result["model"],
            "prompt_version": result["prompt_version"], "message_id": mid,
            "user_message_id": user_message_id, "mode": result["mode"],
            "error": result.get("error") or "", "stub": bool(result.get("stub")),
        })
        c.commit()
    _mirror_event(event)
    return mid


def record_tutor_seen(attempt_id, reply_id, blocks, text, anchors, after_reply):
    """Save the draft when this reply was first displayed in the work page."""
    with closing(conn()) as c:
        c.execute("BEGIN IMMEDIATE")
        reply = c.execute("SELECT id FROM messages WHERE attempt_id=? AND id=? AND role='assistant'",
                          (attempt_id, reply_id)).fetchone()
        if not reply:
            return None
        for row in c.execute("SELECT payload FROM events WHERE attempt_id=? AND type='AI_SEEN'",
                             (attempt_id,)):
            payload = json.loads(row["payload"])
            if payload.get("message_id") == reply_id:
                return payload["snapshot_id"]
        snid = _insert_snapshot(c, attempt_id, "after_ai", blocks, text, anchors, force=True)
        event = _insert_event(c, attempt_id, "AI_SEEN", {
            "message_id": reply_id, "snapshot_id": snid, "after_reply_id": after_reply,
        })
        c.commit()
    _mirror_event(event)
    return snid


def tutor_visibility(attempt_id: str) -> dict:
    """Restore the most recent visible and still-unobserved reply on page reload."""
    with closing(conn()) as c:
        seen = set()
        last_seen = None
        latest_reply = None
        for row in c.execute("SELECT type, payload FROM events WHERE attempt_id=?"
                             " AND type IN ('AI_SEEN','AI_REPLY') ORDER BY seq", (attempt_id,)):
            payload = json.loads(row["payload"])
            if row["type"] == "AI_SEEN":
                last_seen = payload["message_id"]
                seen.add(last_seen)
            else:
                latest_reply = payload
        pending = (latest_reply.get("message_id") if latest_reply and latest_reply.get("user_message_id")
                   and not latest_reply.get("stub") and not latest_reply.get("error") else None)
        return {"last_seen_reply": last_seen,
                "pending_reply": pending if pending not in seen else None}


def tutor_references(attempt_id: str) -> list[dict]:
    """Read student-facing references from the existing Tutor round events."""
    from tutor_evidence import selection_reference

    with closing(conn()) as c:
        asks, out = {}, []
        for row in c.execute("SELECT type, payload FROM events WHERE attempt_id=?"
                             " AND type IN ('ASK_AI','AI_REPLY') ORDER BY seq", (attempt_id,)):
            event = json.loads(row["payload"])
            if row["type"] == "ASK_AI":
                if (event.get("scope") or {}).get("kind") == "selection":
                    asks[event["user_message_id"]] = event
                continue
            ask = asks.get(event.get("user_message_id"))
            if not ask:
                continue
            draft = c.execute("SELECT text FROM snapshots WHERE attempt_id=? AND id=?",
                              (attempt_id, ask["snapshot_id"])).fetchone()
            if draft:
                reference = selection_reference(ask["scope"], draft["text"], event["message_id"], ask["round"])
                if reference:
                    out.append(reference)
        return out


def messages(attempt_id: str) -> list[dict]:
    with closing(conn()) as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM messages WHERE attempt_id=? ORDER BY seq", (attempt_id,)).fetchall()]


def last_tutor_hint_level(attempt_id: str, message: dict) -> int | None:
    """Only a previous hint can raise the next hint's disclosure level."""
    with closing(conn()) as c:
        row = c.execute(
            "SELECT payload FROM events WHERE attempt_id=? AND type='AI_REPLY' ORDER BY seq DESC LIMIT 1",
            (attempt_id,)).fetchone()
    if not row:
        return None
    event = json.loads(row["payload"])
    level = message.get("level")
    if event.get("message_id") == message["id"] and event.get("mode") == "hint" and level in (0, 1, 2, 3):
        return level
    return None


# ---------------------------------------------------------------- 提交
class AlreadySubmitted(Exception):
    pass


def save_submission(attempt_id: str, blocks: dict, anchors: dict, text: str,
                    verdict: dict, missing: list[str], auto_score: float = 0,
                    lock: bool = True, question: dict | None = None,
                    rubric: dict | None = None, rubric_version: str = "",
                    rubric_hash: str = "", checks: dict | None = None,
                    policy: dict | None = None, *, with_snapshot: bool = False,
                    publication_required=False) -> str | tuple[str, int]:
    """交卷并冻结一份 revision。返回 revision id。

    重交不会覆盖旧 revision；旧批改任务标记 stale，旧教师分因 revision 不符自然失效。
    """
    q = question or {}
    blocks = blocks or {}
    anchors = anchors or {}
    checks = checks or {}
    content_raw = json.dumps({"blocks": blocks, "anchors": anchors, "text": text,
                              "verdict": verdict, "missing": missing,
                              "checks": checks}, ensure_ascii=False, sort_keys=True)
    content_hash = hashlib.sha256(content_raw.encode("utf-8")).hexdigest()[:16]
    q_raw = json.dumps(q, ensure_ascii=False, sort_keys=True)
    q_hash = hashlib.sha256(("question:" + q_raw).encode("utf-8")).hexdigest()[:16]
    rev_id = _id("rev")
    ts = now()
    c = conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        attempt = c.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
        if publication_required:
            _require_publication(c, attempt)
        if not attempt or attempt["locked"] or (
            lock and attempt["assignment_id"] and c.execute(
                "SELECT 1 FROM attempts a JOIN submissions s ON s.attempt_id=a.id"
                " WHERE a.student_id=? AND a.assignment_id=? AND a.question_id=?",
                (attempt["student_id"], attempt["assignment_id"], attempt["question_id"])).fetchone()
        ):
            raise AlreadySubmitted(attempt_id)
        snapshot_id = _insert_snapshot(c, attempt_id, "final", blocks, text, anchors, True) if with_snapshot else None
        seq = int(c.execute("SELECT COALESCE(MAX(seq),0)+1 FROM submission_revisions"
                            " WHERE attempt_id=?", (attempt_id,)).fetchone()[0])
        c.execute(
            "INSERT INTO submission_revisions(id, attempt_id, seq, created_at, question_id,"
            " question_code, question_hash, content_hash, rubric_version, rubric_hash,"
            " rubric_json, policy_json, question_json, blocks_json, anchors_json, text,"
            " verdict_json, missing_json, checks_json, auto_score)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rev_id, attempt_id, seq, ts, q.get("id") or "", q.get("code") or "",
             q_hash, content_hash, rubric_version or "", rubric_hash or "",
             json.dumps(rubric or {}, ensure_ascii=False),
             json.dumps(policy or {}, ensure_ascii=False),
             json.dumps(q or {}, ensure_ascii=False),
             json.dumps(blocks, ensure_ascii=False),
             json.dumps(anchors, ensure_ascii=False), text,
             json.dumps(verdict, ensure_ascii=False),
             json.dumps(missing, ensure_ascii=False),
             json.dumps(checks, ensure_ascii=False), float(auto_score)))
        # 同一 attempt 的旧任务不能覆盖新 revision。
        c.execute("UPDATE grading_jobs SET status='stale', updated_at=?, error=?"
                  " WHERE attempt_id=? AND status IN ('pending','running')",
                  (ts, "提交已更新", attempt_id))
        c.execute("INSERT OR REPLACE INTO submissions(attempt_id, ts, blocks, anchors, text,"
                  " verdict, missing, auto_score, revision_id) VALUES(?,?,?,?,?,?,?,?,?)",
                  (attempt_id, ts, json.dumps(blocks, ensure_ascii=False),
                   json.dumps(anchors, ensure_ascii=False), text,
                   json.dumps(verdict, ensure_ascii=False),
                   json.dumps(missing, ensure_ascii=False), float(auto_score), rev_id))
        c.execute("UPDATE attempts SET submitted_at=?, status='submitted', locked=? WHERE id=?",
                  (ts, 1 if lock else 0, attempt_id))
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
    return (rev_id, snapshot_id) if with_snapshot else rev_id


def get_submission(attempt_id: str) -> dict | None:
    with _grade_read() as c:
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


def latest_revision(attempt_id: str) -> dict | None:
    with _grade_read() as c:
        r = c.execute("SELECT * FROM submission_revisions WHERE attempt_id=?"
                      " ORDER BY seq DESC LIMIT 1", (attempt_id,)).fetchone()
        return dict(r) if r else None


def get_revision(rev_id: str) -> dict | None:
    if not rev_id:
        return None
    with _grade_read() as c:
        r = c.execute("SELECT * FROM submission_revisions WHERE id=?", (rev_id,)).fetchone()
        return dict(r) if r else None


def ensure_revision(attempt_id: str, question: dict | None = None,
                    rubric: dict | None = None, rubric_version: str = "",
                    rubric_hash: str = "", policy: dict | None = None) -> str:
    """旧数据在教师重跑时补一份 revision；不改提交时间、不覆盖任何内容。"""
    old = latest_revision(attempt_id)
    if old:
        return old["id"]
    sub = get_submission(attempt_id)
    if not sub:
        return ""
    q = question or {}
    blocks = sub.get("blocks") or {}
    anchors = sub.get("anchors") or {}
    verdict = sub.get("verdict") or {}
    missing = sub.get("missing") or []
    checks = check_summary(attempt_id)
    content_raw = json.dumps({"blocks": blocks, "anchors": anchors, "text": sub.get("text") or "",
                              "verdict": verdict, "missing": missing, "checks": checks},
                             ensure_ascii=False, sort_keys=True)
    content_hash = hashlib.sha256(content_raw.encode("utf-8")).hexdigest()[:16]
    q_raw = json.dumps(q, ensure_ascii=False, sort_keys=True)
    q_hash = hashlib.sha256(("question:" + q_raw).encode("utf-8")).hexdigest()[:16]
    rid = _id("rev")
    with closing(conn()) as c:
        c.execute(
            "INSERT INTO submission_revisions(id, attempt_id, seq, created_at, question_id,"
            " question_code, question_hash, content_hash, rubric_version, rubric_hash,"
            " rubric_json, policy_json, question_json, blocks_json, anchors_json, text,"
            " verdict_json, missing_json, checks_json, auto_score)"
            " VALUES(?,?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, attempt_id, sub.get("ts") or now(), q.get("id") or "", q.get("code") or "",
             q_hash, content_hash, rubric_version or "", rubric_hash or "",
             json.dumps(rubric or {}, ensure_ascii=False),
             json.dumps(policy or {}, ensure_ascii=False),
             json.dumps(q or {}, ensure_ascii=False),
             json.dumps(blocks, ensure_ascii=False),
             json.dumps(anchors, ensure_ascii=False), sub.get("text") or "",
             json.dumps(verdict, ensure_ascii=False),
             json.dumps(missing, ensure_ascii=False),
             json.dumps(checks, ensure_ascii=False), float(sub.get("auto_score") or 0)))
        c.execute("UPDATE submissions SET revision_id=? WHERE attempt_id=?", (rid, attempt_id))
        c.commit()
    return rid


def add_ai_run(attempt_id: str, revision_id: str, status: str, items: list,
               body_score, summary: str, raw: str, error: str, model: str,
               prompt_version: str, rubric_version: str = "",
               rubric_hash: str = "", job_id: str = "", lease_token: str = "",
               accepted: bool = True) -> str:
    """追加一条 AI 结果；绝不覆盖历史。队列发布走 accepted=True 的原子函数。"""
    rid = _id("airun")
    with closing(conn()) as c:
        c.execute(
            "INSERT INTO ai_review_runs(id, attempt_id, revision_id, created_at, status, model,"
            " prompt_version, rubric_version, rubric_hash, body_score, summary, items_json, raw, error,"
            " job_id, lease_token, accepted) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, attempt_id, revision_id, now(), status, model or "", prompt_version or "",
             rubric_version or "", rubric_hash or "", body_score,
             (summary or "")[:500], json.dumps(items or [], ensure_ascii=False),
             (raw or "")[:12000], (error or "")[:1000], job_id or "", lease_token or "",
             1 if accepted else 0))
        c.commit()
    return rid


def latest_ai_run(revision_id: str, *, accepted_only: bool = False) -> dict | None:
    """Default includes rejected runs for the teacher audit. Filter only on explicit request."""
    if not revision_id:
        return None
    with _grade_read() as c:
        where = " AND accepted=1" if accepted_only else ""
        r = c.execute("SELECT * FROM ai_review_runs WHERE revision_id=?" + where +
                      " ORDER BY created_at DESC, rowid DESC LIMIT 1", (revision_id,)).fetchone()
        return dict(r) if r else None


def ai_runs(revision_id: str) -> list[dict]:
    with closing(conn()) as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM ai_review_runs WHERE revision_id=? ORDER BY created_at",
            (revision_id,)).fetchall()]


def item_grade_map(revision_id: str, kinds: tuple[str, ...] = ("answer", "manual")) -> dict[str, dict]:
    if not revision_id:
        return {}
    with _grade_read() as c:
        rows = c.execute("SELECT * FROM item_grades WHERE revision_id=?",
                         (revision_id,)).fetchall()
        return {str(r["item_id"]): dict(r) for r in rows if r["kind"] in kinds}


def set_item_grade(revision_id: str, kind: str, item_id: str, verdict: str,
                   reason: str, grader: str, expected_revision_id=None) -> None:
    c = conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        attempt = c.execute("SELECT attempt_id FROM submission_revisions WHERE id=?",
                            (revision_id,)).fetchone()
        if not attempt:
            raise RevisionConflict("revision 不存在")
        current = _check_expected_revision(
            c, attempt["attempt_id"],
            expected_revision_id if expected_revision_id is not None else revision_id)
        if current != revision_id:
            raise RevisionConflict("提交已更新")
        c.execute(
            "INSERT INTO item_grades(revision_id, kind, item_id, verdict, reason, grader, ts)"
            " VALUES(?,?,?,?,?,?,?) ON CONFLICT(revision_id, kind, item_id) DO UPDATE SET"
            " verdict=excluded.verdict, reason=excluded.reason, grader=excluded.grader, ts=excluded.ts",
            (revision_id, kind, item_id, verdict, (reason or "")[:300], grader or "", now()))
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def clear_item_grade(revision_id: str, kind: str, item_id: str) -> None:
    with closing(conn()) as c:
        c.execute("DELETE FROM item_grades WHERE revision_id=? AND kind=? AND item_id=?",
                  (revision_id, kind, item_id))
        c.commit()


def get_teacher_review(revision_id: str) -> dict | None:
    if not revision_id:
        return None
    with _grade_read() as c:
        r = c.execute("SELECT * FROM teacher_reviews WHERE revision_id=?",
                      (revision_id,)).fetchone()
        return dict(r) if r else None


def set_teacher_review(revision_id: str, status: str, comment: str,
                       answer_points, grader: str, superseded: int = 0) -> None:
    with closing(conn()) as c:
        c.execute(
            "INSERT INTO teacher_reviews(revision_id, status, comment, answer_points, grader, ts, superseded)"
            " VALUES(?,?,?,?,?,?,?) ON CONFLICT(revision_id) DO UPDATE SET status=excluded.status,"
            " comment=excluded.comment, answer_points=excluded.answer_points,"
            " grader=excluded.grader, ts=excluded.ts, superseded=excluded.superseded",
            (revision_id, status, (comment or "")[:500], answer_points, grader or "",
             now(), int(superseded)))
        c.commit()


def invalidate_review_confirmation(attempt_id: str) -> None:
    """AI 重跑后旧「判得准」确认失效；教师逐项改判保留。"""
    rev = latest_revision(attempt_id) or {}
    rid = rev.get("id") or ""
    if rid:
        with closing(conn()) as c:
            c.execute("UPDATE teacher_reviews SET status='', superseded=1, ts=? WHERE revision_id=?",
                      (now(), rid))
            c.execute("UPDATE grades SET review_status='' WHERE attempt_id=? AND"
                      " (revision_id=? OR revision_id='')", (attempt_id, rid))
            c.commit()


def latest_job_for_revision(revision_id: str) -> dict | None:
    if not revision_id:
        return None
    with _grade_read() as c:
        r = c.execute("SELECT * FROM grading_jobs WHERE revision_id=?"
                      " ORDER BY created_at DESC, rowid DESC LIMIT 1", (revision_id,)).fetchone()
        return dict(r) if r else None


# ---------------------------------------------------------------- 学生核对助教回复
# A check note is a student's interpretation, never a grade or a helpfulness vote.
def tutor_notes(attempt_id, *, as_of=None):
    with closing(conn()) as c:
        return _tutor_notes(c, attempt_id, as_of)


def _tutor_notes(c, aid, as_of=None):
    notes = {}
    for row in c.execute("SELECT event_id, ts, payload FROM events"
                         " WHERE attempt_id=? AND type='TUTOR_CHECK_NOTE' ORDER BY seq", (aid,)):
        if as_of is not None and row["ts"] > as_of:
            continue
        data = json.loads(row["payload"])
        notes[data["message_id"]] = dict(data, version=row["event_id"], ts=row["ts"])
    return notes


def save_tutor_note(aid, mid, judgment, reason, run_id, version, *, publication_required):
    """Pin only explicitly saved evidence. Serialize with submit and reject stale tabs."""
    with closing(conn()) as c:
        c.execute("BEGIN IMMEDIATE")
        attempt = c.execute("SELECT * FROM attempts WHERE id=?", (aid,)).fetchone()
        if publication_required:
            _require_publication(c, attempt)
        if not attempt or attempt["locked"]:
            raise AlreadySubmitted(aid)
        reply = c.execute("SELECT model FROM messages WHERE attempt_id=? AND id=? AND role='assistant'",
                          (aid, mid)).fetchone()
        if not reply or reply["model"] == "stub" or "(error)" in (reply["model"] or ""):
            raise ValueError("reply")
        for row in c.execute("SELECT payload FROM events WHERE attempt_id=? AND type='AI_REPLY'", (aid,)):
            meta = json.loads(row["payload"])
            if meta.get("message_id") == mid and (meta.get("error") or meta.get("stub")):
                raise ValueError("reply")
        run = None
        if run_id is not None:
            # Use the exact historical run, including failed attempts. Never rerun a graded card here.
            record = c.execute("SELECT id, check_id, ts, ok, detail FROM check_runs"
                               " WHERE attempt_id=? AND id=?", (aid, run_id)).fetchone()
            if record is None:
                raise ValueError("run")
            run = dict(record)
        note = dict(message_id=mid, judgment=judgment, reason=reason, run=run)
        old = _tutor_notes(c, aid).get(mid, {})
        if old and all(old[k] == v for k, v in note.items()):
            return old  # idempotent retry after a lost response
        if old.get("version", "") != version:
            raise RevisionConflict("stale check note")
        event = _insert_event(c, aid, "TUTOR_CHECK_NOTE", note)
        c.commit()
    _mirror_event(event)
    return dict(note, version=event["event_id"], ts=event["ts"])


# ---------------------------------------------------------------- 回复处置（B 层）
def set_disposition(attempt_id: str, message_id: int, action: str) -> None:
    with closing(conn()) as c:
        c.execute("INSERT INTO dispositions(attempt_id, message_id, action, ts) VALUES(?,?,?,?)"
                  " ON CONFLICT(attempt_id, message_id) DO UPDATE SET action=excluded.action,"
                  " ts=excluded.ts", (attempt_id, int(message_id), action, now()))
        c.commit()


def dispositions(attempt_id: str) -> dict:
    with closing(conn()) as c:
        return {int(r["message_id"]): r["action"] for r in c.execute(
            "SELECT message_id, action FROM dispositions WHERE attempt_id=?", (attempt_id,))}


def message_belongs(attempt_id: str, message_id: int) -> dict | None:
    with closing(conn()) as c:
        r = c.execute("SELECT * FROM messages WHERE id=? AND attempt_id=?",
                      (int(message_id), attempt_id)).fetchone()
        return dict(r) if r else None


# ---------------------------------------------------------------- 学生自接模型
def get_ai(student_id: str) -> dict:
    with closing(conn()) as c:
        r = c.execute("SELECT * FROM student_ai WHERE student_id=?", (student_id,)).fetchone()
        return dict(r) if r else {}


def set_ai(student_id: str, base_url: str, api_key: str, model: str,
           gen_model: str = "", review_model: str = "") -> None:
    with closing(conn()) as c:
        c.execute("INSERT INTO student_ai(student_id, base_url, api_key, model, gen_model,"
                  " review_model, updated_at) VALUES(?,?,?,?,?,?,?)"
                  " ON CONFLICT(student_id) DO UPDATE SET base_url=excluded.base_url,"
                  " api_key=excluded.api_key, model=excluded.model, gen_model=excluded.gen_model,"
                  " review_model=excluded.review_model, updated_at=excluded.updated_at",
                  (student_id, base_url.strip(), api_key.strip(), model.strip(),
                   gen_model.strip(), review_model.strip(), now()))
        c.commit()


def clear_ai(student_id: str) -> None:
    with closing(conn()) as c:
        c.execute("DELETE FROM student_ai WHERE student_id=?", (student_id,))
        c.commit()


# ---------------------------------------------------------------- 教师出题模型
def get_teacher_ai(scope: str = "default") -> dict:
    with closing(conn()) as c:
        r = c.execute("SELECT * FROM teacher_ai WHERE scope=?", (scope or "default",)).fetchone()
        return dict(r) if r else {}


def set_teacher_ai(base_url: str, api_key: str, model: str,
                   gen_model: str = "", review_model: str = "",
                   scope: str = "default") -> None:
    with closing(conn()) as c:
        c.execute("INSERT INTO teacher_ai(scope, base_url, api_key, model, gen_model,"
                  " review_model, updated_at) VALUES(?,?,?,?,?,?,?)"
                  " ON CONFLICT(scope) DO UPDATE SET base_url=excluded.base_url,"
                  " api_key=excluded.api_key, model=excluded.model, gen_model=excluded.gen_model,"
                  " review_model=excluded.review_model, updated_at=excluded.updated_at",
                  (scope or "default", base_url.strip(), api_key.strip(), model.strip(),
                   gen_model.strip(), review_model.strip(), now()))
        c.commit()


def clear_teacher_ai(scope: str = "default") -> None:
    with closing(conn()) as c:
        c.execute("DELETE FROM teacher_ai WHERE scope=?", (scope or "default",))
        c.commit()


# ---------------------------------------------------------------- 教师端
def set_grade(attempt_id: str, points, comment: str = "", grader: str = "") -> None:
    with closing(conn()) as c:
        c.execute("INSERT INTO grades(attempt_id, points, comment, grader, ts) VALUES(?,?,?,?,?)"
                  " ON CONFLICT(attempt_id) DO UPDATE SET points=excluded.points,"
                  " comment=excluded.comment, grader=excluded.grader, ts=excluded.ts",
                  (attempt_id, points, comment, grader, now()))
        c.commit()


def get_grade(attempt_id: str):
    with _grade_read() as c:
        r = c.execute("SELECT * FROM grades WHERE attempt_id=?", (attempt_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        try:
            d["interaction_tags"] = json.loads(d.get("interaction_tags") or "[]")
        except Exception:
            d["interaction_tags"] = []
        return d


def _current_revision_id(c, attempt_id: str) -> str:
    r = c.execute("SELECT id FROM submission_revisions WHERE attempt_id=?"
                  " ORDER BY seq DESC LIMIT 1", (attempt_id,)).fetchone()
    return r["id"] if r else ""


def _check_expected_revision(c, attempt_id: str, expected_revision_id):
    current = _current_revision_id(c, attempt_id)
    if expected_revision_id is not None and str(expected_revision_id) != current:
        raise RevisionConflict("提交已更新")
    return current


def set_answer_review(attempt_id: str, status: str, comment: str = "",
                      answer_points=None, grader: str = "",
                      expected_revision_id=None) -> None:
    """教师整份复核；事务内校验 revision，换 revision 时清理旧交互分块。"""
    c = conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        rid = _check_expected_revision(c, attempt_id, expected_revision_id)
        old = c.execute("SELECT revision_id FROM grades WHERE attempt_id=?",
                        (attempt_id,)).fetchone()
        old_rev = old["revision_id"] if old else ""
        if old_rev != rid:
            c.execute("UPDATE grades SET interaction_points=NULL, interaction_comment='',"
                      " interaction_tags='[]' WHERE attempt_id=?", (attempt_id,))
        c.execute(
            "INSERT INTO grades(attempt_id, points, comment, grader, ts, review_status,"
            " review_comment, answer_points, revision_id) VALUES(?,NULL,'',?,?,?,?,?,?)"
            " ON CONFLICT(attempt_id) DO UPDATE SET review_status=excluded.review_status,"
            " review_comment=excluded.review_comment, answer_points=excluded.answer_points,"
            " revision_id=excluded.revision_id,"
            " grader=CASE WHEN excluded.grader<>'' THEN excluded.grader ELSE grades.grader END,"
            " ts=excluded.ts",
            (attempt_id, grader, now(), status, comment, answer_points, rid))
        if rid:
            c.execute(
                "INSERT INTO teacher_reviews(revision_id, status, comment, answer_points, grader,"
                " ts, superseded) VALUES(?,?,?,?,?,?,0)"
                " ON CONFLICT(revision_id) DO UPDATE SET status=excluded.status,"
                " comment=excluded.comment, answer_points=excluded.answer_points,"
                " grader=excluded.grader, ts=excluded.ts, superseded=0",
                (rid, status, (comment or "")[:500], answer_points, grader or "", now()))
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def set_interaction_grade(attempt_id: str, points, comment: str = "",
                          tags: list | None = None, grader: str = "",
                          expected_revision_id=None) -> None:
    c = conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        rid = _check_expected_revision(c, attempt_id, expected_revision_id)
        old = c.execute("SELECT revision_id FROM grades WHERE attempt_id=?",
                        (attempt_id,)).fetchone()
        old_rev = old["revision_id"] if old else ""
        if old_rev != rid:
            c.execute("UPDATE grades SET review_status='', review_comment='', answer_points=NULL"
                      " WHERE attempt_id=?", (attempt_id,))
        c.execute(
            "INSERT INTO grades(attempt_id, points, comment, grader, ts, interaction_points,"
            " interaction_comment, interaction_tags, revision_id)"
            " VALUES(?,NULL,'',?,?,?,?,?,?)"
            " ON CONFLICT(attempt_id) DO UPDATE SET interaction_points=excluded.interaction_points,"
            " interaction_comment=excluded.interaction_comment, interaction_tags=excluded.interaction_tags,"
            " revision_id=excluded.revision_id,"
            " grader=CASE WHEN excluded.grader<>'' THEN excluded.grader ELSE grades.grader END,"
            " ts=excluded.ts",
            (attempt_id, grader, now(), points, comment,
             json.dumps(tags or [], ensure_ascii=False), rid))
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def set_ai_review(attempt_id: str, score, verdict: dict, model: str, prompt_version: str,
                  raw: str = "", error: str = "", anchor_score=None, answer_score=None,
                  revision_id: str = "", status: str = "") -> None:
    rev = latest_revision(attempt_id) or {}
    rid = revision_id or rev.get("id") or ""
    with closing(conn()) as c:
        c.execute(
            "INSERT INTO ai_reviews(attempt_id, ts, model, prompt_version, score, verdict, raw, error,"
            " anchor_score, answer_score, revision_id, status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(attempt_id) DO UPDATE SET ts=excluded.ts, model=excluded.model,"
            " prompt_version=excluded.prompt_version, score=excluded.score, verdict=excluded.verdict,"
            " raw=excluded.raw, error=excluded.error, anchor_score=excluded.anchor_score,"
            " answer_score=excluded.answer_score, revision_id=excluded.revision_id,"
            " status=excluded.status",
            (attempt_id, now(), model, prompt_version, score,
             json.dumps(verdict or {}, ensure_ascii=False), raw[:6000], error[:500],
             anchor_score, answer_score, rid, status or ""))
        c.commit()


def get_ai_review(attempt_id: str):
    with closing(conn()) as c:
        r = c.execute("SELECT * FROM ai_reviews WHERE attempt_id=?", (attempt_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        try:
            d["verdict"] = json.loads(d["verdict"] or "{}")
        except Exception:
            d["verdict"] = {}
        return d


def question_submissions(question_id: str) -> list[dict]:
    """一道题的全部作答（不分套题/散题）。"""
    with closing(conn()) as c:
        rows = c.execute(
            """SELECT a.id AS attempt_id, a.status, a.started_at, a.submitted_at, a.locked,
                      a.assignment_id, a.paper_id, s.external_id, s.anon, q.code, q.title, q.points,
                      sub.ts AS sub_ts, sub.missing, sub.verdict, sub.auto_score,
                      sub.text AS sub_text,
                      sub.revision_id AS revision_id,
                      g.interaction_points AS interaction_points,
                      r.score AS ai_score, r.anchor_score AS anchor_score, r.answer_score AS answer_score
               FROM attempts a
               JOIN students s ON s.id = a.student_id
               JOIN questions q ON q.id = a.question_id
               LEFT JOIN submissions sub ON sub.attempt_id = a.id
               LEFT JOIN grades g ON g.attempt_id = a.id
               LEFT JOIN ai_reviews r ON r.attempt_id = a.id
               WHERE a.question_id = ? ORDER BY a.started_at DESC""", (question_id,)).fetchall()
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


def _submissions_where(where: str, args: tuple) -> list[dict]:
    with closing(conn()) as c:
        rows = c.execute(
            """SELECT a.id AS attempt_id, a.status, a.started_at, a.submitted_at, a.locked,
                      a.student_id, a.assignment_id, a.paper_id, a.question_id,
                      s.external_id, s.anon, q.code, q.title, q.points, q.chapter,
                      q.anchor_points AS q_anchor_points, q.answer_points AS q_answer_points,
                      q.interaction_points AS q_interaction_points,
                      sub.ts AS sub_ts, sub.missing, sub.verdict, sub.auto_score,
                      sub.revision_id AS revision_id,
                      g.points AS grade_points, g.comment AS grade_comment,
                      g.interaction_points AS interaction_points,
                      g.interaction_comment AS interaction_comment,
                      g.answer_points AS grade_answer_points, g.review_status AS review_status,
                      g.review_comment AS review_comment, g.revision_id AS grade_revision_id,
                      r.score AS ai_score, r.error AS ai_error, r.ts AS ai_ts,
                      r.revision_id AS ai_revision_id, r.status AS ai_status,
                      r.anchor_score AS anchor_score, r.answer_score AS answer_score
               FROM attempts a
               JOIN students s ON s.id = a.student_id
               JOIN questions q ON q.id = a.question_id
               LEFT JOIN submissions sub ON sub.attempt_id = a.id
               LEFT JOIN grades g ON g.attempt_id = a.id
               LEFT JOIN ai_reviews r ON r.attempt_id = a.id
               WHERE """ + where + """ ORDER BY a.started_at DESC""", args).fetchall()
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


def assignment_submissions(aid: str) -> list[dict]:
    return _submissions_where("a.assignment_id = ?", (aid,))


def demo_submission_id(external_id: str, question_code: str) -> str | None:
    with closing(conn()) as c:
        row = c.execute(
            "SELECT a.id FROM attempts a JOIN students s ON s.id=a.student_id"
            " JOIN questions q ON q.id=a.question_id JOIN submissions sub ON sub.attempt_id=a.id"
            " WHERE s.external_id=? AND q.code=? AND a.assignment_id=''"
            " ORDER BY sub.ts DESC, a.id LIMIT 1", (external_id, question_code)).fetchone()
        return row["id"] if row else None


def paper_submissions(paper_id: str) -> list[dict]:
    """老套题的批改列表（套题已经取消，只留着读旧数据）。"""
    return _submissions_where("a.paper_id = ?", (paper_id,))


def events_of(attempt_id: str) -> list[dict]:
    with closing(conn()) as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM events WHERE attempt_id=? ORDER BY seq", (attempt_id,)).fetchall()]


def memory_for(student_id: str, limit: int = 20) -> list[dict]:
    with closing(conn()) as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM memory WHERE student_id=? AND active=1 ORDER BY id DESC LIMIT ?",
            (student_id, limit)).fetchall()]



# ---------------------------------------------------------------- 三步校验运行记录
def add_check_run(attempt_id: str, check_id: str, inputs: dict, ok, detail: str = "",
                  evaluator: str = "") -> int:
    """一次「验证」一行，不覆盖；重试就是多行。ok: True / False / None(需复核)。"""
    with closing(conn()) as c:
        cur = c.execute(
            "INSERT INTO check_runs(attempt_id, check_id, ts, inputs, ok, detail, evaluator)"
            " VALUES(?,?,?,?,?,?,?)",
            (attempt_id, check_id, now(), json.dumps(inputs or {}, ensure_ascii=False),
             None if ok is None else (1 if ok else 0), (detail or "")[:500], evaluator or ""))
        c.commit()
        return cur.lastrowid


def check_runs(attempt_id: str) -> list[dict]:
    """全部运行记录（按时间正序）。"""
    with closing(conn()) as c:
        rows = c.execute("SELECT * FROM check_runs WHERE attempt_id=? ORDER BY id",
                         (attempt_id,)).fetchall()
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


def check_summary(attempt_id: str, *, include_run_id=False) -> dict:
    """{check_id: {ok, detail, ts, n}} —— 取最后一次结果 + 跑了几次。"""
    out: dict[str, dict] = {}
    for r in check_runs(attempt_id):
        cur = out.setdefault(r["check_id"], {"ok": None, "detail": "", "ts": 0, "n": 0})
        cur.update(ok=r["ok"], detail=r["detail"], ts=r["ts"], n=cur["n"] + 1)
        if include_run_id:
            cur["run_id"] = r["id"]
    return out

def memory_add(student_id: str, statement: str, source_kind: str, source_event_id: str = "",
               node: str = "", confidence: float = 0.6) -> int:
    with closing(conn()) as c:
        cur = c.execute(
            "INSERT INTO memory(student_id, node, statement, source_kind, source_event_id, confidence,"
            " active, created_at) VALUES(?,?,?,?,?,?,1,?)",
            (student_id, node, statement[:500], source_kind, source_event_id, confidence, now()))
        c.commit()
        return int(cur.lastrowid)
