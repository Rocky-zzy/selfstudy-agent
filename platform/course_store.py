"""Course rosters and paper quizzes, alongside the existing assignment database."""
from __future__ import annotations

import csv
from contextlib import contextmanager
from datetime import date
import io
import hashlib
import json
import math
import re

import work_store


SCHEMA = """
CREATE TABLE IF NOT EXISTS course_classes(code TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS course_roster(
    student_id TEXT PRIMARY KEY REFERENCES students(id), class_code TEXT NOT NULL,
    number TEXT NOT NULL UNIQUE, name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS course_assignment_classes(
    assignment_id TEXT NOT NULL, class_code TEXT NOT NULL,
    PRIMARY KEY(assignment_id,class_code)
);
CREATE TABLE IF NOT EXISTS course_participants(
    kind TEXT NOT NULL, assessment_id TEXT NOT NULL, student_id TEXT NOT NULL,
    class_code TEXT NOT NULL, PRIMARY KEY(kind,assessment_id,student_id)
);
CREATE TABLE IF NOT EXISTS course_quizzes(
    id TEXT PRIMARY KEY, title TEXT NOT NULL, day TEXT NOT NULL, classes TEXT NOT NULL,
    previous_id TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS course_quiz_items(
    quiz_id TEXT NOT NULL, position INTEGER NOT NULL, snapshot TEXT NOT NULL,
    PRIMARY KEY(quiz_id,position)
);
CREATE TABLE IF NOT EXISTS course_quiz_marks(
    quiz_id TEXT NOT NULL, student_id TEXT NOT NULL, position INTEGER NOT NULL,
    score REAL, teacher TEXT NOT NULL, updated_at REAL NOT NULL,
    PRIMARY KEY(quiz_id,student_id,position)
);
CREATE TABLE IF NOT EXISTS course_quiz_absences(
    quiz_id TEXT NOT NULL, student_id TEXT NOT NULL, teacher TEXT NOT NULL, updated_at REAL NOT NULL,
    PRIMARY KEY(quiz_id,student_id)
);
"""


class StaleMarks(ValueError):
    pass


@contextmanager
def connection(write=False):
    db = work_store.conn()
    try:
        if write:
            db.execute("BEGIN IMMEDIATE")
        yield db
        if write:
            db.commit()
    finally:
        db.close()


def init():
    with connection() as db:
        db.executescript(SCHEMA)


def classes():
    with connection() as db:
        return [r["code"] for r in db.execute("SELECT code FROM course_classes ORDER BY code")]


def login_account(identifier):
    """The local login and the roster alias point to the same existing student."""
    if re.fullmatch(r"[0-9]{8}", identifier):
        where, values = "r.number=?", (identifier,)
    elif re.fullmatch(r"L[0-9]{2}-[0-9]{8}", identifier):
        where, values = "r.class_code=? AND r.number=?", tuple(identifier.split("-"))
    else:
        return None
    with connection() as db:
        row = db.execute("SELECT s.external_id FROM course_roster r JOIN students s ON s.id=r.student_id"
                         " WHERE " + where, values).fetchone()
    return row["external_id"] if row else (identifier if "-" not in identifier else None)


def _delimited(content):
    if len(content) > 500_000:
        raise ValueError("文件太大")
    content = content.lstrip("\ufeff")
    separator = "\t" if "\t" in content.splitlines()[0] else ","
    return [row for row in csv.reader(io.StringIO(content), delimiter=separator) if any(v.strip() for v in row)]


def roster_import(code, content, apply=False):
    if not re.fullmatch(r"L[0-9]{2}", code):
        raise ValueError("班级格式为 L 加两位数字")
    rows = _delimited(content) if content.strip() else []
    if rows and rows[0][0].strip().lower() in ("学号", "student_id", "number"):
        rows = rows[1:]
    if not rows:
        raise ValueError("请输入学号，每行一人，可另加姓名列")
    seen = set()
    results = []
    with connection(write=apply) as db:
        if apply:
            db.execute("INSERT OR IGNORE INTO course_classes VALUES(?)", (code,))
        for row in rows:
            number = row[0].strip()
            name = row[1].strip() if len(row) > 1 else ""
            if len(row) > 2 or len(name) > 100 or not re.fullmatch(r"[0-9]{8}", number):
                raise ValueError(f"学号必须是八位数字：{number}")
            if number in seen:
                raise ValueError(f"名单中学号重复：{number}")
            seen.add(number)
            existing = db.execute("SELECT * FROM course_roster WHERE number=?", (number,)).fetchone()
            accounts = {r["id"] for r in db.execute(
                "SELECT id FROM students WHERE external_id IN (?,?)", (number, f"{code}-{number}"))}
            if existing:
                accounts.add(existing["student_id"])
            if len(accounts) > 1:
                raise ValueError(f"学号 {number} 对应多个现有账号，请先核对登录身份")
            status = ("新加入" if not existing else
                      f"从 {existing['class_code']} 转班" if existing["class_code"] != code else
                      "已在班级")
            if apply:
                student_id = next(iter(accounts), None) or work_store._ensure_student(db, number)["id"]
                db.execute("INSERT INTO course_roster VALUES(?,?,?,?) ON CONFLICT(student_id)"
                           " DO UPDATE SET class_code=excluded.class_code,"
                           " name=CASE WHEN excluded.name<>'' THEN excluded.name ELSE course_roster.name END",
                           (student_id, code, number, name))
            results.append({"number": number, "name": name or (existing["name"] if existing else ""), "status": status})
    return results


def assignment_allowed(assignment_id, student_id):
    with connection() as db:
        assigned = db.execute("SELECT 1 FROM course_assignment_classes WHERE assignment_id=? LIMIT 1",
                              (assignment_id,)).fetchone()
        return not assigned or bool(db.execute(
            "SELECT 1 FROM course_participants WHERE kind='assignment' AND assessment_id=? AND student_id=?",
            (assignment_id, student_id)).fetchone())


def assignment_scope(assignment_id):
    with connection() as db:
        return [r["class_code"] for r in db.execute(
            "SELECT class_code FROM course_assignment_classes WHERE assignment_id=?", (assignment_id,))]


def _freeze_participants(db, kind, assessment_id, class_codes):
    for code in class_codes:
        db.execute("INSERT OR IGNORE INTO course_participants"
                   " SELECT ?,?,student_id,class_code FROM course_roster WHERE class_code=?",
                   (kind, assessment_id, code))


def _validate_classes(db, class_codes):
    available = {r["code"] for r in db.execute("SELECT code FROM course_classes")}
    if not class_codes or not set(class_codes) <= available:
        raise ValueError("请选择已导入名单的班级")


def set_assignment_scope(assignment_id, class_codes):
    with connection(write=True) as db:
        _validate_classes(db, class_codes)
        current = {r["class_code"] for r in db.execute(
            "SELECT class_code FROM course_assignment_classes WHERE assignment_id=?", (assignment_id,))}
        if current - set(class_codes):
            raise ValueError("已有参加名单。可加入班级或补录学生，历史名单继续保留。")
        db.executemany("INSERT OR IGNORE INTO course_assignment_classes VALUES(?,?)",
                       [(assignment_id, code) for code in class_codes])
        _freeze_participants(db, "assignment", assignment_id, class_codes)


def parent_assignments(question_id):
    with connection() as db:
        return [dict(row) for row in db.execute(
            "SELECT a.id,a.title FROM assignments a JOIN assignment_items i ON i.assignment_id=a.id"
            " WHERE i.question_id=? ORDER BY a.seq,a.id", (question_id,))]


def create_quiz(title, day, class_codes, choices, previous_id="", request_id=""):
    import library_store

    if not title or len(title) > 100:
        raise ValueError("请输入周测名称（最多 100 字）")
    date.fromisoformat(day)
    class_codes = list(dict.fromkeys(class_codes))
    if not 1 <= len(choices) <= 30 or len({item["id"] for item in choices}) != len(choices):
        raise ValueError("请选择 1 至 30 道不重复的题")
    quiz_id = f"quiz_{request_id}" if request_id else work_store._id("quiz")
    with connection(write=True) as db:
        if db.execute("SELECT 1 FROM course_quizzes WHERE id=?", (quiz_id,)).fetchone():
            return quiz_id
        _validate_classes(db, class_codes)
        if previous_id and not db.execute("SELECT 1 FROM course_quizzes WHERE id=?", (previous_id,)).fetchone():
            raise ValueError("来源试卷不存在")
        db.execute("INSERT INTO course_quizzes VALUES(?,?,?,?,?,?)",
                   (quiz_id, title, day, json.dumps(class_codes), previous_id, work_store.now()))
        for position, item in enumerate(choices, 1):
            record = library_store.paper_item(db, item["id"])
            points = sum(float(mark["points"]) for mark in record["rubric"])
            if not math.isfinite(points) or points <= 0:
                raise ValueError(f"{record['title']} 缺少有效分值")
            sources = [r["assignment_id"] for r in db.execute(
                "SELECT assignment_id FROM assignment_items WHERE question_id=?", (record["parent_question_id"],))]
            source = item.get("assignment") or (sources[0] if len(sources) == 1 else "")
            if (source and source not in sources) or (len(sources) > 1 and not source):
                raise ValueError(f"请为第 {position} 题选择对应的来源作业")
            snapshot = dict(record)
            snapshot.update(points=points, assignment_id=source)
            db.execute("INSERT INTO course_quiz_items VALUES(?,?,?)",
                       (quiz_id, position, json.dumps(snapshot, ensure_ascii=False)))
        _freeze_participants(db, "quiz", quiz_id, class_codes)
    return quiz_id


def quiz(quiz_id):
    with connection() as db:
        row = db.execute("SELECT * FROM course_quizzes WHERE id=?", (quiz_id,)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["classes"] = json.loads(row["classes"])
        result["items"] = [dict(json.loads(r["snapshot"]), position=r["position"]) for r in db.execute(
            "SELECT position,snapshot FROM course_quiz_items WHERE quiz_id=? ORDER BY position", (quiz_id,))]
        return result


def quizzes():
    with connection() as db:
        return [dict(r) for r in db.execute("SELECT id,title,day FROM course_quizzes ORDER BY day DESC,created_at DESC")]


def _marks_version(db, quiz_id, class_code):
    rows = []
    for table, value in (("course_quiz_marks", "position,score"), ("course_quiz_absences", "NULL,NULL")):
        rows.extend(tuple(r) for r in db.execute(
            f"SELECT m.student_id,m.updated_at,{value} FROM {table} m"
            " JOIN course_participants p ON p.kind='quiz' AND p.assessment_id=m.quiz_id"
            " AND p.student_id=m.student_id WHERE m.quiz_id=? AND p.class_code=? ORDER BY m.student_id,3",
            (quiz_id, class_code)))
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()


def marks_version(quiz_id, class_code):
    with connection() as db:
        return _marks_version(db, quiz_id, class_code)


def record_marks(quiz_record, class_code, content, teacher, apply=False, expected_version=None):
    if class_code not in quiz_record["classes"]:
        raise ValueError("该班不参加本次周测")
    items = quiz_record["items"]
    rows = _delimited(content) if content.strip() else []
    if rows and rows[0][0].strip().lower() in ("学号", "student_id"):
        columns = rows.pop(0)
        prefix = ["学号", "缺考"] if columns[0].strip() == "学号" else ["student_id", "absent"]
        required = prefix + [f"Q{it['position']}:{it['id']}" for it in items]
        if [value.strip() for value in columns] != required:
            raise ValueError("表头题号与当前试卷不一致，请下载本试卷的模板")
    if not rows:
        raise ValueError("请填写或粘贴成绩")
    with connection(write=apply) as db:
        if apply and expected_version is not None and expected_version != _marks_version(db, quiz_record["id"], class_code):
            raise StaleMarks("这份成绩已在其他窗口更新。请核对当前录分，再补录你的修改。")
        enrolled = {row["number"]: row["student_id"] for row in db.execute(
            "SELECT p.student_id,r.number FROM course_participants p JOIN course_roster r USING(student_id)"
            " WHERE p.kind='quiz' AND p.assessment_id=? AND p.class_code=?", (quiz_record["id"], class_code))}
        changes = []
        seen = set()
        for row in rows:
            number = row[0].strip()
            if number in seen or number not in enrolled or len(row) != len(items) + 2:
                raise ValueError(f"{number} 学号重复、班级不符或列数不符")
            seen.add(number)
            absent_value = row[1].strip().lower()
            if absent_value not in ("", "0", "1", "否", "是", "no", "yes"):
                raise ValueError(f"{number} 的缺考列请填是、否或留空")
            absent = absent_value in ("1", "是", "yes")
            marks = []
            for value, item in zip(row[2:], items):
                value = value.strip()
                try:
                    points = float(value) if value else None
                except ValueError:
                    raise ValueError(f"{number} 第 {item['position']} 题分数无效") from None
                if points is not None and (absent or not 0 <= points <= item["points"]):
                    raise ValueError(f"{number} 第 {item['position']} 题分数超限或与缺考冲突")
                marks.append(points)
            sid = enrolled[number]
            timestamp = work_store.now()
            if apply:
                if absent:
                    db.execute("INSERT OR REPLACE INTO course_quiz_absences VALUES(?,?,?,?)",
                               (quiz_record["id"], sid, teacher, timestamp))
                else:
                    db.execute("DELETE FROM course_quiz_absences WHERE quiz_id=? AND student_id=?",
                               (quiz_record["id"], sid))
                db.executemany("INSERT OR REPLACE INTO course_quiz_marks VALUES(?,?,?,?,?,?)", [
                    (quiz_record["id"], sid, it["position"], points, teacher, timestamp)
                    for it, points in zip(items, marks)])
            changes.append({"number": number, "absent": absent, "scores": marks,
                            "total": sum(marks) if all(v is not None for v in marks) else None})
    return changes
