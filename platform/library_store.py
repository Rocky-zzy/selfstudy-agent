"""Teacher review, versioned releases and the question catalog."""
from contextlib import nullcontext
from datetime import date
import hashlib
import json
import math
import time
import uuid

import course_store as course
import learning_links
import rubrics
import store

SCHEMA = """
CREATE TABLE IF NOT EXISTS library_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS library_reviews(
    question_id TEXT NOT NULL, version TEXT NOT NULL, snapshot TEXT NOT NULL,
    uses TEXT NOT NULL, teacher TEXT NOT NULL, reviewed_at REAL NOT NULL,
    PRIMARY KEY(question_id,version)
);
CREATE TABLE IF NOT EXISTS library_releases(
    assignment_id TEXT NOT NULL, question_id TEXT NOT NULL, snapshot TEXT NOT NULL,
    active INTEGER NOT NULL, PRIMARY KEY(assignment_id,question_id)
);
CREATE TABLE IF NOT EXISTS library_practice_versions(
    attempt_id TEXT PRIMARY KEY, snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS library_usage(
    question_id TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL,
    class_codes TEXT NOT NULL, used_at REAL
);
CREATE TABLE IF NOT EXISTS library_managed_assignments(assignment_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS library_imports(
    id TEXT PRIMARY KEY, filename TEXT NOT NULL, content BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS library_assessment_reviews(
    assignment_id TEXT NOT NULL, student_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
    status TEXT NOT NULL, lease_until REAL NOT NULL DEFAULT 0,
    initial TEXT NOT NULL, result TEXT NOT NULL DEFAULT '{}', updated_at REAL NOT NULL,
    PRIMARY KEY(assignment_id,student_id)
);
"""

TYPES = {
    "interactive": "AI 交互", "choice": "选择", "fill": "填空",
    "short": "简答", "paper": "纸面题", "follow_up": "Follow-up", "similar": "Similar",
}
BANKS = {
    "public": "已公开题库", "interactive": "AI 交互题库",
    "homework": "作业备选库", "paper": "纸质测试题库", "draft": "草稿箱",
}


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def init():
    with course.connection() as db:
        db.executescript(SCHEMA)


def question(db, qid):
    row = db.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
    if row:
        return store._row(row)
    row = db.execute("SELECT * FROM followups WHERE id=?", (qid,)).fetchone()
    return store._followup_row(row) if row else None


def kind(q):
    return q.get("relation_type") or q.get("design", {}).get("traditional", {}).get("kind", "interactive")


def snapshot(q):
    return {k: v for k, v in q.items() if k not in ("status", "updated_at", "item_role", "position")}


def fingerprint(q):
    return hashlib.sha256(encode(snapshot(q)).encode()).hexdigest()


def current_review(db, q):
    row = db.execute("SELECT * FROM library_reviews WHERE question_id=? AND version=?",
                     (q["id"], fingerprint(q))).fetchone()
    return dict(row, uses=json.loads(row["uses"])) if row else None


def binding(q):
    if q.get("library_binding"):
        return q["library_binding"]
    local = q.get("design", {}).get("library_rubric")
    if not local:
        return rubrics.find_for_question(q)
    version = "teacher-" + fingerprint(q)[:16]
    table = dict(local, code=local.get("code") or q.get("code") or "")
    return {"ok": True, "rubric": table, "version": version,
            "hash": rubrics.rubric_hash(table, version), "policy": {}}


def frozen(db, q, review=None):
    result = json.loads(review["snapshot"]) if review else snapshot(q)
    if kind(q) == "interactive" and not result.get("library_binding"):
        result["library_binding"] = binding(q)
    return result


def points(value):
    try:
        amount = float(value)
    except (ValueError, TypeError, OverflowError):
        raise ValueError("分值须为正数") from None
    if isinstance(value, bool) or not math.isfinite(amount) or not 0 < amount <= 1000:
        raise ValueError("分值须大于 0 且不超过 1000")
    return amount


def rubric_items(raw, total=None):
    if not isinstance(raw, list) or not raw or len(raw) > 30:
        raise ValueError("请至少填写一条评分标准，最多 30 条")
    result = []
    ids = set()
    for index, row in enumerate(raw, 1):
        if not isinstance(row, dict) or not str(row.get("label") or row.get("criterion") or "").strip():
            raise ValueError(f"评分点 {index} 缺少描述")
        label = str(row.get("label") or row["criterion"]).strip()
        item_id = str(row.get("id") or f"r{index}")
        if len(item_id) > 80 or item_id in ids:
            raise ValueError("Each rubric item needs a unique ID.")
        ids.add(item_id)
        result.append({"id": item_id, "label": label,
                       "points": points(row.get("points")),
                       "correct": str(row.get("correct") or label),
                       "partial": str(row.get("partial") or "按明确写出的有效步骤给部分分")})
    if total is not None and abs(sum(x["points"] for x in result) - total) > 1e-7:
        raise ValueError("评分点合计须等于题目满分")
    return result


def approve(qid, teacher, uses, version, *, links=None):
    with course.connection(write=True) as db:
        q = question(db, qid)
        if not q or fingerprint(q) != version:
            raise ValueError("题目已更新，请重新核对当前版本")
        if not q["title"].strip() or not q["statement"].strip() or not q["solution"].strip():
            raise ValueError("请补齐标题、题面和参考答案")
        if q.get("design", {}).get("rubric_needs_review"):
            raise ValueError("Review and confirm the rubric for the edited question first.")
        qkind = kind(q)
        uses = sorted(set(uses))
        if not set(uses) <= {"homework", "paper"}:
            raise ValueError("用途无效")
        if qkind == "interactive":
            if uses:
                raise ValueError("交互题自动按已审核父子关系入库")
            if not binding(q)["ok"]:
                raise ValueError("交互题缺少与当前题面匹配的评分标准")
        elif qkind in ("follow_up", "similar", "paper"):
            uses = ["paper"]
            rubric_items(q["rubric"] if "rubric" in q else q["design"]["traditional"].get("rubric"),
                         q["points"] if qkind == "paper" else 10)
        else:
            if not uses:
                raise ValueError("请选择作业或纸测用途")
            from library_answers import validate
            validate(q["design"]["traditional"], q["points"])
        approved = frozen(db, q)
        if qkind == "interactive":
            learning_links.attach(approved, current_review(db, q), links)
        db.execute("INSERT OR REPLACE INTO library_reviews VALUES(?,?,?,?,?,?)",
                   (qid, version, encode(approved), encode(uses), teacher, time.time()))


def enabled(db):
    return bool(db.execute("SELECT 1 FROM library_settings WHERE key='migrated'").fetchone())


def allowed(qid, aid="", student="", db=None):
    with (course.connection() if db is None else nullcontext(db)) as conn:
        release = conn.execute("SELECT active FROM library_releases WHERE assignment_id=? AND question_id=?",
                               (aid, qid)).fetchone()
        if aid:
            assignment = conn.execute("SELECT status FROM assignments WHERE id=?", (aid,)).fetchone()
            if not assignment or assignment["status"] != "open":
                return False
            if not conn.execute("SELECT 1 FROM assignment_items WHERE assignment_id=? AND question_id=?",
                                (aid, qid)).fetchone():
                return False
            if student and conn.execute(
                    "SELECT 1 FROM course_assignment_classes WHERE assignment_id=?", (aid,)).fetchone():
                if not conn.execute("SELECT 1 FROM course_participants WHERE kind='assignment'"
                                    " AND assessment_id=? AND student_id=?", (aid, student)).fetchone():
                    return False
        if release:
            return bool(release["active"])
        if enabled(conn):
            return False
        q = conn.execute("SELECT status FROM questions WHERE id=?", (qid,)).fetchone()
        return bool(q and (aid or q["status"] == "active"))


def released(qid, aid=""):
    with course.connection() as db:
        row = db.execute("SELECT snapshot FROM library_releases WHERE assignment_id=? AND question_id=?",
                         (aid, qid)).fetchone()
        return json.loads(row["snapshot"]) if row else question(db, qid)


def practice_question(qid, student=None, attempt=None):
    if student or attempt:
        with course.connection() as db:
            row = db.execute(
                "SELECT p.snapshot FROM library_practice_versions p JOIN attempts a ON a.id=p.attempt_id"
                " WHERE a.assignment_id='' AND a.question_id=? AND (a.id=? OR a.student_id=?)"
                " ORDER BY a.started_at DESC LIMIT 1", (qid, attempt, student)).fetchone()
            if row:
                return json.loads(row["snapshot"])
    return released(qid)


def pin_practice(attempt, q):
    with course.connection(write=True) as db:
        db.execute("INSERT OR IGNORE INTO library_practice_versions VALUES(?,?)",
                   (attempt, encode(snapshot(q))))


def history(db, qid):
    rows = [dict(r) for r in db.execute("SELECT * FROM library_usage WHERE question_id=? ORDER BY used_at", (qid,))]
    for row in db.execute("SELECT q.title,q.day,q.classes FROM course_quiz_items i JOIN course_quizzes q"
                          " ON q.id=i.quiz_id WHERE json_extract(i.snapshot,'$.id')=?", (qid,)):
        rows.append({"kind": "paper", "label": row["title"], "class_codes": row["classes"],
                     "used_at": row["day"]})
    return [{"label": row["label"], "kind": row["kind"],
             "classes": json.loads(row["class_codes"]),
             "date": date.fromtimestamp(row["used_at"]).isoformat() if isinstance(row["used_at"], (int, float))
             else row["used_at"] or "日期未记录"} for row in rows]


def _record(db, qid, kind_, label, classes, when):
    fields = (qid, kind_, label, encode(classes), when)
    if when is None:
        db.execute("INSERT INTO library_usage SELECT ?,?,?,?,? WHERE NOT EXISTS"
                   " (SELECT 1 FROM library_usage WHERE question_id=? AND kind=? AND label=?"
                   " AND class_codes=? AND used_at IS ?)", fields + fields)
    else:
        db.execute("INSERT INTO library_usage VALUES(?,?,?,?,?)", fields)


def publish_practice(qid, action):
    with course.connection(write=True) as db:
        if action == "pause":
            db.execute("UPDATE library_releases SET active=0 WHERE assignment_id='' AND question_id=?", (qid,))
            db.execute("UPDATE questions SET status='draft' WHERE id=?", (qid,))
            return
        q = question(db, qid)
        review = current_review(db, q) if q else None
        if not review or kind(q) in ("paper", "follow_up", "similar"):
            raise ValueError("请先审核可在线作答的题目")
        db.execute("INSERT OR REPLACE INTO library_releases VALUES('',?,?,1)", (qid, review["snapshot"]))
        db.execute("UPDATE questions SET status='active' WHERE id=?", (qid,))
        _record(db, qid, "practice", "公开练习", [], time.time())


def assignment_action(aid, action):
    with course.connection(write=True) as db:
        a = db.execute("SELECT * FROM assignments WHERE id=?", (aid,)).fetchone()
        if not a:
            raise ValueError("作业不存在")
        if action == "pause":
            db.execute("UPDATE assignments SET status='paused' WHERE id=?", (aid,))
            return
        rows = db.execute("SELECT question_id FROM assignment_items WHERE assignment_id=?", (aid,)).fetchall()
        if not rows:
            raise ValueError("作业没有题目")
        classes = [r[0] for r in db.execute("SELECT class_code FROM course_assignment_classes WHERE assignment_id=?", (aid,))]
        for row in rows:
            q = question(db, row[0])
            review = current_review(db, q) if q else None
            saved = db.execute("SELECT snapshot FROM library_releases WHERE assignment_id=? AND question_id=?",
                               (aid, row[0])).fetchone()
            if not review:
                raise ValueError("请先审核作业中的所有题目")
            if saved and fingerprint(json.loads(saved[0]) | {"library_binding": None}) != fingerprint(
                    json.loads(review["snapshot"]) | {"library_binding": None}):
                raise ValueError("题目内容已变更。请用当前版本新建作业，原作业保留其历史版本")
            db.execute("INSERT OR REPLACE INTO library_releases VALUES(?,?,?,1)",
                       (aid, q["id"], saved[0] if saved else review["snapshot"]))
            _record(db, q["id"], "assignment", a["title"], classes, time.time())
        db.execute("UPDATE assignments SET status='open' WHERE id=?", (aid,))


def create_assignment(title, classes, ids):
    if not title or len(title) > 100 or not ids or len(ids) > 50 or len(set(ids)) != len(ids):
        raise ValueError("请输入作业名称，并选 1–50 道不重复的题")
    aid = "hw_" + uuid.uuid4().hex[:16]
    classes = list(dict.fromkeys(classes))
    with course.connection(write=True) as db:
        course._validate_classes(db, classes)
        selections = []
        for qid in ids:
            q = question(db, qid)
            review = current_review(db, q) if q else None
            if not review or not (kind(q) == "interactive" or "homework" in review["uses"]):
                raise ValueError("选题已变更，请重新选择审核通过且可作作业的题")
            selections.append((q, review))
        db.execute("INSERT INTO assignments(id,title,seq,chapters,description,status,due_at,created_at)"
                   " VALUES(?,?,(SELECT COALESCE(MAX(seq),0)+1 FROM assignments),?,'','open',?,?)",
                   (aid, title, encode(sorted({q["chapter"] for q, _ in selections})), None, time.time()))
        for i, (q, review) in enumerate(selections, 1):
            db.execute("INSERT INTO assignment_items(assignment_id,question_id,position,role) VALUES(?,?,?,?)",
                       (aid, q["id"], i, q["chapter"].lower()))
            db.execute("INSERT INTO library_releases VALUES(?,?,?,1)", (aid, q["id"], review["snapshot"]))
            _record(db, q["id"], "assignment", title, classes, time.time())
        db.executemany("INSERT INTO course_assignment_classes VALUES(?,?)", [(aid, code) for code in classes])
        course._freeze_participants(db, "assignment", aid, classes)
        db.execute("INSERT INTO library_managed_assignments VALUES(?)", (aid,))
    return aid


def migration(db, apply=False):
    counts = {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
              for table in ("questions", "followups", "assignments", "assignment_items",
                            "attempts", "submissions", "course_quizzes", "course_participants")}
    counts["already_migrated"] = enabled(db)
    if not apply or counts["already_migrated"]:
        return counts
    for row in db.execute("SELECT * FROM questions"):
        q = store._row(row)
        if row["status"] == "active":
            _record(db, q["id"], "practice", "旧练习公开记录", [], None)
            db.execute("INSERT OR IGNORE INTO library_releases VALUES('',?,?,0)", (q["id"], encode(frozen(db, q))))
            db.execute("INSERT OR IGNORE INTO library_practice_versions SELECT id,? FROM attempts"
                       " WHERE question_id=? AND assignment_id=''", (encode(frozen(db, q)), q["id"]))
    for row in db.execute("SELECT i.*,a.status,a.title FROM assignment_items i"
                          " JOIN assignments a ON a.id=i.assignment_id"):
        q = question(db, row["question_id"])
        if q:
            db.execute("INSERT OR IGNORE INTO library_releases VALUES(?,?,?,0)",
                       (row["assignment_id"], q["id"], encode(frozen(db, q))))
            classes = [r[0] for r in db.execute("SELECT class_code FROM course_assignment_classes"
                                               " WHERE assignment_id=?", (row["assignment_id"],))]
            _record(db, q["id"], "assignment", "旧作业 · " + row["title"], classes, None)
    db.execute("UPDATE questions SET status='draft'")
    db.execute("UPDATE followups SET status='draft'")
    db.execute("UPDATE assignments SET status='paused' WHERE status='open'")
    db.execute("UPDATE library_releases SET active=0")
    db.execute("UPDATE library_reviews SET version='pre-migration:' || version WHERE version NOT LIKE 'pre-migration:%'")
    db.execute("INSERT INTO library_settings VALUES('migrated','1')")
    return counts


def catalog():
    with course.connection() as db:
        records = [store._row(r) for r in db.execute("SELECT * FROM questions ORDER BY chapter,code,id")]
        records += [store._followup_row(r) for r in db.execute("SELECT * FROM followups ORDER BY chapter,parent_code,id")]
        reviews = {q["id"]: current_review(db, q) for q in records}
        children = {}
        for q in records:
            if q.get("relation_type") == "follow_up" and q.get("parent_question_id"):
                children.setdefault(q["parent_question_id"], []).append(q)
        output = []
        for q in records:
            qkind = kind(q)
            review = reviews[q["id"]]
            practice = qkind not in ("paper", "follow_up", "similar") and allowed(q["id"], db=db)
            assignments = [
                dict(a, classes=[x[0] for x in db.execute(
                    "SELECT class_code FROM course_assignment_classes WHERE assignment_id=?", (a["id"],))])
                for a in db.execute("SELECT a.id,a.title,a.status FROM assignments a JOIN assignment_items i"
                                    " ON i.assignment_id=a.id WHERE i.question_id=? ORDER BY a.seq", (q["id"],))
                if allowed(q["id"], a["id"], db=db)]
            banks = []
            if practice or assignments:
                banks.append("public")
            if not review:
                banks.append("draft")
            else:
                if qkind == "interactive" and "public" not in banks:
                    banks.append("homework" if any(reviews[c["id"]] for c in children.get(q["id"], []))
                                 else "interactive")
                if "homework" in review["uses"] and "public" not in banks:
                    banks.append("homework")
                if "paper" in review["uses"]:
                    banks.append("paper")
            output.append(dict(q, kind=qkind, banks=banks, review=review,
                               practice=practice, releases=assignments, usage=history(db, q["id"]),
                               children=children.get(q["id"], [])))
        return output


def paper_item(db, qid, preview=False):
    q = question(db, qid)
    review = current_review(db, q) if q else None
    if (not q or kind(q) == "interactive" or
            (not preview and (not review or "paper" not in review["uses"]))):
        raise ValueError("试卷只能使用已审核且允许纸测的题目")
    q = q if preview else json.loads(review["snapshot"])
    config = q.get("design", {}).get("traditional", {})
    result = {key: q.get(key, "") for key in ("id", "title", "statement", "delivery", "solution",
                                          "parent_question_id", "parent_code")}
    result["parent_code"] = result["parent_code"] or q.get("code", "")
    if kind(q) == "choice":
        result["statement"] += "\n\n" + "\n".join(
            f"{index}. {option}" for index, option in enumerate(config["options"], 1))
    if kind(q) == "fill" and len(config["blanks"]) > 1:
        result["delivery"] += "\n\n" + "\n\n".join(row["label"] for row in config["blanks"])
    result["rubric"] = q.get("rubric") or config.get("rubric") or []
    if not result["rubric"] and kind(q) in ("choice", "fill") and (
            not preview or config.get("correct") or config.get("blanks")):
        from library_answers import paper_rubric
        result["rubric"] = paper_rubric(config, q["points"])
    result["version"] = review["version"] if review else fingerprint(q)
    return result
