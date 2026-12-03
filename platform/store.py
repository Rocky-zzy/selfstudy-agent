# -*- coding: utf-8 -*-
"""题目库存储：SQLite（单文件、可迁移）。章节定义在 chapters.py，题目存这里。"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# MATH_DATA 只给隔离测试用；正常运行不受影响。
DATA = Path(os.environ.get("MATH_DATA") or (ROOT / "data"))
DB = Path(os.environ.get("MATH_DB") or (DATA / "question_bank.db"))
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
    content_sha TEXT NOT NULL DEFAULT '',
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
-- 套题（papers）已经取消了：题目按章节走，作业（assignments）单独一组。
-- 老表保留不删，只是不再读写。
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
-- 作业：两章一次，一道 L01 + 一道 L02 + 一道融合题（role 记是哪种）
CREATE TABLE IF NOT EXISTS assignments (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    seq         INTEGER NOT NULL DEFAULT 0,
    chapters    TEXT NOT NULL DEFAULT '[]',
    description TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'open',
    due_at      REAL,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS assignment_items (
    assignment_id TEXT NOT NULL,
    question_id   TEXT NOT NULL,
    position      INTEGER NOT NULL,
    role          TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (assignment_id, question_id)
);
CREATE INDEX IF NOT EXISTS ix_q_chapter ON questions(chapter, status);

-- Follow-up 独立库：纸面小测题，不进入 questions 交互题库。
CREATE TABLE IF NOT EXISTS followups (
    id          TEXT PRIMARY KEY,
    parent_question_id TEXT NOT NULL,
    parent_code TEXT NOT NULL DEFAULT '',
    relation_type TEXT NOT NULL DEFAULT 'follow_up',
    chapter     TEXT NOT NULL,
    title       TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'draft',
    statement   TEXT NOT NULL,
    delivery    TEXT NOT NULL DEFAULT '',
    solution    TEXT NOT NULL DEFAULT '',
    rubric      TEXT NOT NULL DEFAULT '[]',
    design      TEXT NOT NULL DEFAULT '{}',
    source      TEXT NOT NULL DEFAULT 'followup_pipeline',
    model       TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_followup_parent ON followups(parent_question_id, created_at);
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
        if "content_sha" not in cols:
            c.execute("ALTER TABLE questions ADD COLUMN content_sha TEXT NOT NULL DEFAULT ''")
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


def get_by_code(code: str) -> dict | None:
    c = _conn()
    try:
        r = c.execute("SELECT * FROM questions WHERE code=? ORDER BY created_at LIMIT 1", (code,)).fetchone()
        return _row(r) if r else None
    finally:
        c.close()


def seed_if_empty() -> int:
    """首次启动：导入 seed 里的题（P1–P7）和作业一。"""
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
        for a in paper.get("assignments", []):
            c.execute("INSERT OR REPLACE INTO assignments(id, title, seq, chapters, description,"
                      " status, due_at, created_at) VALUES(?,?,?,?,?,?,?,?)",
                      (a["id"], a["title"], a.get("seq", 1),
                       json.dumps(a.get("chapters", []), ensure_ascii=False),
                       a.get("description", ""), a.get("status", "open"), None, now))
            for pos, pair in enumerate(a.get("items", [])):
                code, role = pair[0], (pair[1] if len(pair) > 1 else "")
                if code in ids:
                    c.execute("INSERT OR REPLACE INTO assignment_items"
                              "(assignment_id, question_id, position, role) VALUES(?,?,?,?)",
                              (a["id"], ids[code], pos, role))
        c.commit()
        return len(ids)
    finally:
        c.close()


def sync_seed_meta() -> int:
    """把种子里的 code / anchors / checks 同步进已有题目（按标题匹配，不动题面）。

    只同步“正文与解答仍完整等于种子”的行：避免旧题面配上新锚点，也避免覆盖
    教师改过的题。已应用修订的英文行不会因中文标题相同而被反转。
    """
    if not SEED.exists():
        return 0
    paper = json.loads(SEED.read_text(encoding="utf-8"))
    c = _conn()
    n = 0
    try:
        for q in paper.get("questions", []):
            row = c.execute(
                "SELECT anchors, checks FROM questions WHERE title=? AND statement=? AND solution=?",
                (q["title"], q.get("statement", ""), q.get("solution", ""))).fetchone()
            if row is None:
                continue
            try:
                same_anchors = json.loads(row["anchors"] or "[]") == (q.get("anchors") or [])
                same_checks = json.loads(row["checks"] or "[]") == (q.get("checks") or [])
            except (TypeError, ValueError):
                same_anchors = same_checks = False
            if not (same_anchors and same_checks):
                continue
            cur = c.execute("UPDATE questions SET code=?, anchors=?, checks=? WHERE title=?"
                            " AND statement=? AND solution=?",
                            (q.get("code", ""),
                             json.dumps(q.get("anchors", []), ensure_ascii=False),
                             json.dumps(q.get("checks", []), ensure_ascii=False),
                             q["title"], q.get("statement", ""), q.get("solution", "")))
            n += cur.rowcount
        c.commit()
        return n
    finally:
        c.close()


# ---------------------------------------------------------------- 作业
def list_assignments() -> list[dict]:
    c = _conn()
    try:
        rows = c.execute("SELECT * FROM assignments ORDER BY seq, created_at").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["chapters"] = json.loads(d.get("chapters") or "[]")
            except Exception:
                d["chapters"] = []
            d["count"] = c.execute("SELECT COUNT(*) FROM assignment_items WHERE assignment_id=?",
                                   (d["id"],)).fetchone()[0]
            out.append(d)
        return out
    finally:
        c.close()


def get_assignment(aid: str) -> dict | None:
    c = _conn()
    try:
        r = c.execute("SELECT * FROM assignments WHERE id=?", (aid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        try:
            d["chapters"] = json.loads(d.get("chapters") or "[]")
        except Exception:
            d["chapters"] = []
        return d
    finally:
        c.close()


def assignment_question_ids(status: str = "open") -> set[str]:
    """在作业里的题：练习区不再重复出现。"""
    c = _conn()
    try:
        rows = c.execute("SELECT i.question_id FROM assignment_items i JOIN assignments a"
                         " ON a.id = i.assignment_id WHERE a.status = ?", (status,)).fetchall()
        return {r[0] for r in rows}
    finally:
        c.close()


def assignment_questions(aid: str) -> list[dict]:
    """作业里的题，按顺序；每题带 item_role（l01 / l02 / fusion）。"""
    c = _conn()
    try:
        rows = c.execute(
            "SELECT q.*, i.position, i.role AS item_role FROM assignment_items i"
            " JOIN questions q ON q.id = i.question_id"
            " WHERE i.assignment_id=? ORDER BY i.position", (aid,)).fetchall()
        out = []
        for r in rows:
            d = _row(r)
            d["item_role"] = r["item_role"]
            d["position"] = r["position"]
            out.append(d)
        return out
    finally:
        c.close()


def save_assignment(aid: str, title: str, items: list[tuple[str, str]],
                    chapters: list[str] | None = None, description: str = "",
                    status: str = "open", seq: int | None = None,
                    due_at: float | None = None) -> str:
    """建或更新一次作业（幂等）：同 aid 覆盖标题/题目/状态。items = [(qid, role)]"""
    c = _conn()
    try:
        if seq is None:
            row = c.execute("SELECT MAX(seq) FROM assignments").fetchone()
            seq = (row[0] or 0) + 1
        now = time.time()
        exists = c.execute("SELECT 1 FROM assignments WHERE id=?", (aid,)).fetchone()
        if exists:
            c.execute("UPDATE assignments SET title=?, seq=?, chapters=?, description=?, status=?, due_at=?"
                      " WHERE id=?",
                      (title, seq, json.dumps(chapters or [], ensure_ascii=False), description,
                       status, due_at, aid))
        else:
            c.execute("INSERT INTO assignments(id, title, seq, chapters, description, status, due_at, created_at)"
                      " VALUES(?,?,?,?,?,?,?,?)",
                      (aid, title, seq, json.dumps(chapters or [], ensure_ascii=False), description,
                       status, due_at, now))
        c.execute("DELETE FROM assignment_items WHERE assignment_id=?", (aid,))
        for pos, (qid, role) in enumerate(items):
            c.execute("INSERT OR REPLACE INTO assignment_items(assignment_id, question_id, position, role)"
                      " VALUES(?,?,?,?)", (aid, qid, pos, role))
        c.commit()
        return aid
    finally:
        c.close()


def upsert_question(code: str, chapter: str, title: str, statement: str,
                    requirements: list[str], solution: str = "", design: dict | None = None,
                    delivery: str = "", anchors: list | None = None, checks: list | None = None,
                    ui: dict | None = None, status: str = "active") -> str:
    """按 code 建或更新一道手写题（P7 这种）；题库里按编号找，不重复建。"""
    c = _conn()
    try:
        r = c.execute("SELECT id FROM questions WHERE code=?", (code,)).fetchone()
    finally:
        c.close()
    if not r:
        return create(chapter=chapter, title=title, statement=statement, requirements=requirements,
                      solution=solution, design=design, source="manual", status=status,
                      delivery=delivery, anchors=anchors, checks=checks, ui=ui, code=code)
    c = _conn()
    try:
        c.execute("UPDATE questions SET chapter=?, title=?, statement=?, requirements=?, solution=?,"
                  " design=?, delivery=?, anchors=?, checks=?, ui=?, status=?, updated_at=?"
                  " WHERE id=?",
                  (chapter, title, statement, json.dumps(requirements, ensure_ascii=False), solution,
                   json.dumps(design or {}, ensure_ascii=False), delivery,
                   json.dumps(anchors or [], ensure_ascii=False),
                   json.dumps(checks or [], ensure_ascii=False),
                   json.dumps(ui or {}, ensure_ascii=False), status, time.time(), r["id"]))
        c.commit()
        return r["id"]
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


def list_by_chapter(chapter: str, include_drafts: bool = True, *,
                    include_followup_flag: bool = False) -> list[dict]:
    c = _conn()
    try:
        fields = "questions.*"
        if include_followup_flag:
            fields += (", EXISTS (SELECT 1 FROM followups"
                       " WHERE parent_question_id=questions.id) AS has_followups")
        sql = f"SELECT {fields} FROM questions WHERE chapter=?"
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
           ui: dict | None = None, code: str = "", content_sha: str = "") -> str:
    if not code:
        code = next_code_for_chapter(chapter)
    qid = "q_" + uuid.uuid4().hex[:10]
    now = time.time()
    c = _conn()
    try:
        c.execute(
            "INSERT INTO questions(id, chapter, title, status, statement, delivery, requirements,"
            " solution, design, source, model, created_at, updated_at, anchors, checks, ui, code,"
            " content_sha)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (qid, chapter, title, status, statement, delivery,
             json.dumps(requirements, ensure_ascii=False), solution,
             json.dumps(design or {}, ensure_ascii=False), source, model, now, now,
             json.dumps(anchors or [], ensure_ascii=False),
             json.dumps(checks or [], ensure_ascii=False),
             json.dumps(ui or {}, ensure_ascii=False), code, content_sha))
        c.commit()
    finally:
        c.close()
    return qid


def _followup_row(r: sqlite3.Row) -> dict:
    d = dict(r)
    for k in ("rubric", "design"):
        try:
            d[k] = json.loads(d[k])
        except Exception:
            d[k] = [] if k == "rubric" else {}
    return d


def create_followup(parent_question_id: str, parent_code: str, relation_type: str,
                    chapter: str, title: str, statement: str, delivery: str,
                    solution: str, rubric: list[dict], design: dict,
                    source: str = "followup_pipeline", model: str = "",
                    status: str = "draft", fid: str = "") -> str:
    fid = fid or ("fu_" + uuid.uuid4().hex[:10])
    now = time.time()
    c = _conn()
    try:
        c.execute(
            "INSERT INTO followups(id, parent_question_id, parent_code, relation_type, chapter,"
            " title, status, statement, delivery, solution, rubric, design, source, model,"
            " created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fid, parent_question_id, parent_code, relation_type, chapter, title, status,
             statement, delivery, solution, json.dumps(rubric, ensure_ascii=False),
             json.dumps(design, ensure_ascii=False), source, model, now, now))
        c.commit()
    finally:
        c.close()
    return fid


def get_followup(fid: str) -> dict | None:
    c = _conn()
    try:
        r = c.execute("SELECT * FROM followups WHERE id=?", (fid,)).fetchone()
        return _followup_row(r) if r else None
    finally:
        c.close()


def update_followup(fid: str, title: str, statement: str, delivery: str,
                   solution: str, rubric: list[dict]) -> bool:
    c = _conn()
    try:
        cur = c.execute(
            "UPDATE followups SET title=?, statement=?, delivery=?, solution=?, rubric=?,"
            " updated_at=? WHERE id=?",
            (title, statement, delivery, solution, json.dumps(rubric, ensure_ascii=False),
             time.time(), fid))
        c.commit()
        return cur.rowcount > 0
    finally:
        c.close()


def list_followups(parent_question_id: str = "", status: str = "") -> list[dict]:
    sql = "SELECT * FROM followups"
    vals = []
    where = []
    if parent_question_id:
        where.append("parent_question_id=?")
        vals.append(parent_question_id)
    if status:
        where.append("status=?")
        vals.append(status)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC"
    c = _conn()
    try:
        return [_followup_row(r) for r in c.execute(sql, vals).fetchall()]
    finally:
        c.close()


def find_by_sha(_sha: str) -> str | None:
    """同一份内容之前入过库？返回那道题的 id（入库去重用）。"""
    if not _sha:
        return None
    c = _conn()
    try:
        row = c.execute("SELECT id FROM questions WHERE content_sha=? LIMIT 1", (_sha,)).fetchone()
        return row["id"] if row else None
    finally:
        c.close()


def next_code_for_chapter(chapter: str) -> str:
    """Chapter-scoped question code: L01-P1, ..., cross-P1 for MIX."""
    prefix = "cross-P" if chapter == "MIX" else (chapter + "-P")
    c = _conn()
    try:
        rows = c.execute("SELECT code FROM questions WHERE code LIKE ?",
                         (prefix + "%",)).fetchall()
    finally:
        c.close()
    nums = []
    for r in rows:
        tail = (r["code"] or "")[len(prefix):]
        if tail.isdigit():
            nums.append(int(tail))
    return prefix + str((max(nums) + 1) if nums else 1)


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
