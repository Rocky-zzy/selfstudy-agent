# -*- coding: utf-8 -*-
"""题目库存储：SQLite（单文件、可迁移）。章节定义在 chapters.py，题目存这里。"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB = DATA / "question_bank.db"
SEED = Path(__file__).resolve().parent / "seed_paper.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (
    id          TEXT PRIMARY KEY,
    chapter     TEXT NOT NULL,
    code        TEXT NOT NULL DEFAULT '',
    title       TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'draft',
    statement   TEXT NOT NULL DEFAULT '',
    anchors     TEXT NOT NULL DEFAULT '[]',
    delivery    TEXT NOT NULL DEFAULT '',
    requirements TEXT NOT NULL DEFAULT '[]',
    solution    TEXT NOT NULL DEFAULT '',
    design      TEXT NOT NULL DEFAULT '{}',
    ui          TEXT NOT NULL DEFAULT '{}',
    checks      TEXT NOT NULL DEFAULT '[]',
    points      REAL NOT NULL DEFAULT 10,
    missing_penalty REAL NOT NULL DEFAULT 0.2,
    anchor_points REAL NOT NULL DEFAULT 4,
    answer_points REAL NOT NULL DEFAULT 3,
    interaction_points REAL NOT NULL DEFAULT 3,
    source      TEXT NOT NULL DEFAULT 'manual',
    model       TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS gen_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL NOT NULL,
    chapter     TEXT NOT NULL,
    prompt      TEXT NOT NULL,
    model       TEXT NOT NULL,
    ok          INTEGER NOT NULL DEFAULT 0,
    raw         TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS papers (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    subtitle    TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_items (
    paper_id    TEXT NOT NULL,
    question_id TEXT NOT NULL,
    position    INTEGER NOT NULL,
    section     TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (paper_id, question_id)
);
CREATE INDEX IF NOT EXISTS ix_q_chapter ON questions(chapter, status);
"""


def _conn() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def init() -> None:
    c = _conn()
    try:
        c.executescript(SCHEMA)
        # 旧库迁移：delivery 列是后加的
        cols = {r[1] for r in c.execute("PRAGMA table_info(questions)").fetchall()}
        if "delivery" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN delivery TEXT NOT NULL DEFAULT ''")
        if "code" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN code TEXT NOT NULL DEFAULT ''")
        if "anchors" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN anchors TEXT NOT NULL DEFAULT '[]'")
        if "points" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN points REAL NOT NULL DEFAULT 10")
        if "missing_penalty" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN missing_penalty REAL NOT NULL DEFAULT 0.2")
        if "anchor_points" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN anchor_points REAL NOT NULL DEFAULT 4")
        if "answer_points" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN answer_points REAL NOT NULL DEFAULT 3")
        if "interaction_points" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN interaction_points REAL NOT NULL DEFAULT 3")
        if "ui" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN ui TEXT NOT NULL DEFAULT '{}'")
        if "checks" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN checks TEXT NOT NULL DEFAULT '[]'")
        c.commit()
    finally:
        c.close()


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    for k in ("requirements", "design", "anchors", "ui", "checks"):
        try:
            d[k] = json.loads(d[k])
        except Exception:
            d[k] = [] if k in ("requirements", "checks") else {}
    return d


def seed_if_empty() -> int:
    """首次启动：导入一套题（6 道）并建成一张套题。"""
    c = _conn()
    try:
        n = c.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
        if n or not SEED.exists():
            return 0
        paper = json.loads(SEED.read_text(encoding="utf-8"))
        now = time.time()
        ids = {}
        for q in paper.get("questions", []):
            qid = "q_" + uuid.uuid4().hex[:10]
            ids[q["code"]] = qid
            c.execute(
                "INSERT INTO questions(id, chapter, title, status, statement, delivery, requirements,"
                " solution, design, source, model, created_at, updated_at, code, anchors, checks)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (qid, q["chapter"], q["title"], q.get("status", "draft"), q["statement"],
                 q.get("delivery", ""),
                 json.dumps(q.get("grading", []), ensure_ascii=False), q.get("solution", ""),
                 json.dumps(q.get("design", {}), ensure_ascii=False), "paper", "", now, now,
                 q.get("code", ""), json.dumps(q.get("anchors", []), ensure_ascii=False),
                 json.dumps(q.get("checks", []), ensure_ascii=False)))
        c.execute("INSERT OR REPLACE INTO papers(id, title, subtitle, description, created_at)"
                  " VALUES(?,?,?,?,?)",
                  (paper["id"], paper["title"], paper.get("subtitle", ""),
                   paper.get("description", ""), now))
        for pos, q in enumerate(paper.get("questions", []), 1):
            c.execute("INSERT OR REPLACE INTO paper_items(paper_id, question_id, position, section)"
                      " VALUES(?,?,?,?)",
                      (paper["id"], ids[q["code"]], pos, q.get("section", "")))
        c.commit()
        return len(ids)
    finally:
        c.close()


def sync_seed_meta() -> int:
    """把种子里的 code / anchors / checks 同步进已有题目（按标题匹配，不动题面）。"""
    if not SEED.exists():
        return 0
    paper = json.loads(SEED.read_text(encoding="utf-8"))
    c = _conn()
    n = 0
    try:
        for q in paper.get("questions", []):
            cur = c.execute("UPDATE questions SET code=?, anchors=?, checks=? WHERE title=?",
                            (q.get("code", ""),
                             json.dumps(q.get("anchors", []), ensure_ascii=False),
                             json.dumps(q.get("checks", []), ensure_ascii=False),
                             q["title"]))
            n += cur.rowcount
        c.commit()
        return n
    finally:
        c.close()


def list_papers() -> list[dict]:
    c = _conn()
    try:
        rows = c.execute("SELECT * FROM papers ORDER BY created_at").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["count"] = c.execute("SELECT COUNT(*) FROM paper_items WHERE paper_id=?",
                                   (d["id"],)).fetchone()[0]
            out.append(d)
        return out
    finally:
        c.close()


def get_paper(pid: str) -> dict | None:
    c = _conn()
    try:
        r = c.execute("SELECT * FROM papers WHERE id=?", (pid,)).fetchone()
        return dict(r) if r else None
    finally:
        c.close()


def paper_questions(pid: str) -> list[dict]:
    c = _conn()
    try:
        rows = c.execute(
            "SELECT q.*, i.position, i.section FROM paper_items i"
            " JOIN questions q ON q.id = i.question_id"
            " WHERE i.paper_id=? ORDER BY i.position", (pid,)).fetchall()
        out = []
        for r in rows:
            d = _row(r)
            d["position"] = r["position"]
            d["section"] = r["section"]
            out.append(d)
        return out
    finally:
        c.close()


def list_by_chapter(chapter: str, include_drafts: bool = True) -> list[dict]:
    c = _conn()
    try:
        sql = "SELECT * FROM questions WHERE chapter=?"
        if not include_drafts:
            sql += " AND status='active'"
        sql += " ORDER BY created_at"
        return [_row(r) for r in c.execute(sql, (chapter,)).fetchall()]
    finally:
        c.close()


def get(qid: str) -> dict | None:
    c = _conn()
    try:
        r = c.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
        return _row(r) if r else None
    finally:
        c.close()


def create(chapter: str, title: str, statement: str, requirements: list[str],
           solution: str = "", design: dict | None = None, source: str = "manual",
           model: str = "", status: str = "draft", delivery: str = "",
           anchors: list | None = None, checks: list | None = None,
           ui: dict | None = None, code: str = "") -> str:
    qid = "q_" + uuid.uuid4().hex[:10]
    now = time.time()
    c = _conn()
    try:
        c.execute(
            "INSERT INTO questions(id, chapter, title, status, statement, delivery, requirements,"
            " solution, design, source, model, created_at, updated_at, anchors, checks, ui, code)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (qid, chapter, title, status, statement, delivery,
             json.dumps(requirements, ensure_ascii=False), solution,
             json.dumps(design or {}, ensure_ascii=False), source, model, now, now,
             json.dumps(anchors or [], ensure_ascii=False),
             json.dumps(checks or [], ensure_ascii=False),
             json.dumps(ui or {}, ensure_ascii=False), code))
        c.commit()
    finally:
        c.close()
    return qid


def next_code(prefix: str = "G") -> str:
    """给产线新题编个号：G01、G02……（不和 P1–P6 混）。"""
    c = _conn()
    try:
        rows = c.execute("SELECT code FROM questions WHERE code LIKE ?", (prefix + "%",)).fetchall()
    finally:
        c.close()
    nums = []
    for r in rows:
        tail = (r["code"] or "")[len(prefix):]
        if tail.isdigit():
            nums.append(int(tail))
    return f"{prefix}{(max(nums) + 1) if nums else 1:02d}"


def set_status(qid: str, status: str) -> bool:
    if status not in ("draft", "active"):
        return False
    c = _conn()
    try:
        cur = c.execute("UPDATE questions SET status=?, updated_at=? WHERE id=?",
                        (status, time.time(), qid))
        c.commit()
        return cur.rowcount > 0
    finally:
        c.close()


def delete(qid: str) -> bool:
    c = _conn()
    try:
        cur = c.execute("DELETE FROM questions WHERE id=?", (qid,))
        c.commit()
        return cur.rowcount > 0
    finally:
        c.close()


def counts() -> dict[str, dict]:
    c = _conn()
    try:
        rows = c.execute("SELECT chapter, status, COUNT(*) n FROM questions GROUP BY chapter, status").fetchall()
        out: dict[str, dict] = {}
        for r in rows:
            d = out.setdefault(r["chapter"], {"active": 0, "draft": 0, "total": 0})
            d[r["status"]] = r["n"]
            d["total"] += r["n"]
        return out
    finally:
        c.close()


def log_gen(chapter: str, prompt: str, model: str, ok: bool, raw: str) -> None:
    c = _conn()
    try:
        c.execute("INSERT INTO gen_log(ts, chapter, prompt, model, ok, raw) VALUES(?,?,?,?,?,?)",
                  (time.time(), chapter, prompt[:2000], model, 1 if ok else 0, raw[:8000]))
        c.commit()
    finally:
        c.close()
