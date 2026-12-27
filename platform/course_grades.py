"""One score projection for the course gradebook and both export formats."""
from __future__ import annotations

from collections import defaultdict
import csv
from datetime import datetime
import io
import json
import zipfile

import course_store
import grading
import learning_tasks
import work_store


STATUS = {
    "graded": "已出分", "not_submitted": "未交", "partial": "未交齐", "pending": "待批",
    "unrecorded": "未录", "partial_marks": "未录齐", "absent": "缺考", "ambiguous": "待核对",
    "no_parent_assignment": "暂无对应作业成绩", "no_parent_record": "缺父题成绩",
    "pending_initial": "待初评", "audit_pending": "待整份复核", "audit_running": "整份复核中",
    "audit_disputed": "待教师裁决", "audit_failed": "复核待重试",
}
ASSESSMENT_KINDS = {
    "assignment": ("作业", "Homework"),
    "quiz": ("周测", "Quiz"),
    "midterm": ("期中考试", "Midterm"),
    "final": ("期末考试", "Final"),
    "other": ("其他考核", "Other assessment"),
}


def _result(score, possible, status, **fields):
    return {"score": score, "possible": possible, "rate": score / possible if score is not None and possible else None,
            "status": status, **fields}


def _assessment_day(timestamp):
    return datetime.fromtimestamp(timestamp).date().isoformat() if timestamp else ""


def catalog(db):
    assignments = [dict(r, kind="assignment", day=_assessment_day(r["due_at"] or r["created_at"])) for r in db.execute(
        "SELECT id,title,due_at,seq,created_at FROM assignments ORDER BY seq,id")]
    quizzes = [dict(r, kind="quiz") for r in db.execute("SELECT id,title,day,created_at FROM course_quizzes")]
    return assignments, quizzes


def _paper_archives(db, owner):
    # A database from before the paper-grading migration has no archives.
    tables = db.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('pg_assessments','pg_archives')"
    ).fetchone()[0]
    if tables != 2:
        return []
    entries = []
    for row in db.execute(
        "SELECT a.id,a.kind,a.day,a.created AS created_at,a.source_quiz,r.snapshot"
        " FROM pg_assessments a JOIN pg_archives r ON r.id=a.archive_id AND r.aid=a.id WHERE a.owner=?",
        (owner,),
    ):
        snapshot = json.loads(row["snapshot"])
        assessment = {key: row[key] for key in ("id", "kind", "day", "created_at", "source_quiz")}
        assessment.update(title=snapshot["title"], paper=True)
        entries.append((assessment, snapshot))
    return entries


def _paper_rows(assessment, snapshot, people, class_code, student_id):
    items = [
        {"id": question["id"], "title": question["label"], "points": question["points"],
         "code": f"Q{position}", "position": position}
        for position, question in enumerate(snapshot["questions"], 1)
    ]
    totals, details = [], []
    for saved in snapshot["rows"]:
        sid, recorded_class = saved["student_id"], saved["class_code"]
        if (class_code and recorded_class != class_code) or (student_id and sid != student_id):
            continue
        person = people.get(sid, {})
        member = {"student_id": sid, "assessment_id": assessment["id"], "number": saved["number"],
                  "class_code": recorded_class, "name": person.get("name", ""), "anon": person.get("anon"),
                  "kind": assessment["kind"], "paper": True}
        status = saved["status"]
        absent = status == "absent"
        grades = {question["id"]: question for question in saved["questions"]} if not absent else {}
        rows = []
        for item in items:
            grade = grades.get(item["id"], {})
            score = grade.get("score")
            item_status = "absent" if absent else "unrecorded" if score is None else "graded"
            rows.append({
                **member, **_result(score, item["points"], item_status, initial_score=grade.get("ai_score")),
                "item_id": item["id"], "position": item["position"], "item_title": item["title"],
                "item_code": item["code"],
            })
        details.extend(rows)
        total = saved["score"] if status == "graded" else None
        initial = (round(sum(row["initial_score"] for row in rows), 8)
                   if rows and all(row["initial_score"] is not None for row in rows) else None)
        totals.append({
            **member, **_result(total, snapshot["total"], status, initial_score=initial),
            "submitted": sum(row["score"] is not None for row in rows), "item_count": len(rows),
        })
    return items, totals, details


@work_store.grade_snapshot()
def records(class_code="", assessment_id="", student_id="", *, with_evidence=False, paper_owner=""):
    """Return only roster participants. Unallocated legacy work needs explicit scope."""
    with course_store.connection() as db:
        assignments, quizzes = catalog(db)
        archives = _paper_archives(db, paper_owner) if paper_owner and not with_evidence else []
        quizzes += [a for a, _ in archives if a["kind"] == "quiz"]
        exams = [a for a, _ in archives if a["kind"] != "quiz"]
        assessments = sorted(assignments + quizzes + exams,
                             key=lambda a: (a["day"], a.get("seq", 0), a["created_at"], a["id"]))
        visible = [a for a in assessments if not assessment_id or a["id"] == assessment_id]
        visible_ids = {a["id"] for a in visible}
        items = defaultdict(list)
        for row in db.execute(
            "SELECT i.assignment_id,i.position,q.id,q.code,q.title,q.points,q.anchor_points,"
            " q.answer_points,q.interaction_points FROM assignment_items i JOIN questions q ON q.id=i.question_id"
            " ORDER BY i.position"
        ):
            points = sum(row[key] if row[key] is not None else default for key, default in
                         (("anchor_points", 4), ("answer_points", 3), ("interaction_points", 3)))
            items[row["assignment_id"]].append(dict(row, points=points))
        for row in db.execute("SELECT * FROM course_quiz_items ORDER BY position"):
            items[row["quiz_id"]].append(dict(json.loads(row["snapshot"]), position=row["position"]))
        for row in db.execute("SELECT * FROM library_releases WHERE assignment_id<>''"):
            source = json.loads(row["snapshot"])
            item = next((it for it in items[row["assignment_id"]] if it["id"] == row["question_id"]), None)
            if item is not None:
                item.update(title=source["title"], code=source["code"])
                if source.get("design", {}).get("traditional"):
                    item["points"] = source["points"]
        managed = {r[0] for r in db.execute("SELECT assignment_id FROM library_managed_assignments")}
        audits = {}
        for row in db.execute("SELECT * FROM library_assessment_reviews"):
            audit = dict(row, result=json.loads(row["result"]), initial=json.loads(row["initial"]))
            audit["items"] = {i["question_id"]: i for i in audit["initial"]}
            audits[row["assignment_id"], row["student_id"]] = audit
        roster = [dict(r) for r in db.execute(
            "SELECT r.*,s.anon FROM course_roster r JOIN students s ON s.id=r.student_id ORDER BY r.class_code,r.number")]
        people = {r["student_id"]: r for r in roster}
        if any(saved["student_id"] not in people for a, archive in archives if a["id"] in visible_ids
               for saved in archive["rows"]):
            for row in db.execute("SELECT id,anon FROM students"):
                people.setdefault(row["id"], dict(row))
        participants = [dict(r) for r in db.execute(
            "SELECT p.*,r.number,r.name,s.anon FROM course_participants p"
            " JOIN course_roster r USING(student_id) JOIN students s ON s.id=p.student_id"
            " ORDER BY p.class_code,r.number")]
        attempts = defaultdict(list)
        for row in db.execute(
            "SELECT a.id,a.student_id,a.assignment_id,a.question_id,s.ts FROM attempts a"
            " JOIN submissions s ON s.attempt_id=a.id JOIN assignment_items i"
            " ON i.assignment_id=a.assignment_id AND i.question_id=a.question_id"
            " JOIN course_roster r ON r.student_id=a.student_id"
        ):
            attempts[row["assignment_id"], row["student_id"], row["question_id"]].append(row)
        marks = {(r["quiz_id"], r["student_id"], r["position"]): r["score"] for r in db.execute(
            "SELECT quiz_id,student_id,position,score FROM course_quiz_marks")}
        absences = {(r["quiz_id"], r["student_id"]) for r in db.execute("SELECT * FROM course_quiz_absences")}
        review_rows = [dict(r) for r in db.execute(
            "SELECT a.assignment_id, a.question_id, r.class_code, r.number, count(*) AS count,"
            " CASE WHEN i.question_id IS NULL THEN '题目与作业归属不一致'"
            " WHEN p.student_id IS NULL THEN '学生不在该次作业名单'"
            " ELSE '同题有多条正式作答' END AS reason"
            " FROM attempts a JOIN submissions s ON s.attempt_id=a.id JOIN course_roster r ON r.student_id=a.student_id"
            " LEFT JOIN assignment_items i ON i.assignment_id=a.assignment_id AND i.question_id=a.question_id"
            " LEFT JOIN course_participants p ON p.kind='assignment' AND p.assessment_id=a.assignment_id"
            " AND p.student_id=a.student_id WHERE a.assignment_id<>''"
            " GROUP BY a.assignment_id,a.question_id,a.student_id"
            " HAVING i.question_id IS NULL OR p.student_id IS NULL OR count(*)>1")]
    enrolled = {(row["assessment_id"], row["student_id"]) for row in participants}
    final_cache = {}

    def assignment_item(aid, sid, question):
        submissions = attempts[aid, sid, question["id"]]
        if len(submissions) != 1:
            return _result(None, question["points"], "ambiguous" if submissions else "not_submitted")
        attempt = submissions[0]
        if aid in managed:
            audit = audits.get((aid, sid), {})
            initial = audit.get("items", {}).get(question["id"])
            report = audit.get("result", {})
            if initial:
                decision = report.get("decisions", {}).get(str(initial["position"]), {})
                score = decision.get("score", initial["initial"]) if audit["status"] == "graded" else None
                content = initial.get("content_score")
                if decision and initial["kind"] == "interactive":
                    content = None  # A total-score override leaves no reliable content/interaction split.
                return _result(score, initial["possible"], "graded" if score is not None else "pending",
                               initial_score=initial["initial"], attempt_id=attempt["id"],
                               revision_id=initial["revision_id"], submitted_at=attempt["ts"],
                               content_score=content if score is not None else None,
                               content_possible=initial.get("content_possible"))
            return _result(None, question["points"], "pending", attempt_id=attempt["id"],
                           submitted_at=attempt["ts"])
        if attempt["id"] not in final_cache:
            final_cache[attempt["id"]] = grading.compute_final(attempt["id"], include_items=False)
        final = final_cache[attempt["id"]]
        anchor, body = final["anchor"], final["body"]
        points, maximum = grading.content_scores(final)
        content = points if (
            anchor.get("complete") and body.get("complete")
            and (final["complete"] or "ai_not_accepted" not in final.get("reasons", []))) else None
        return _result(final["total"], final["possible"], "graded" if final["complete"] else "pending",
                       attempt_id=attempt["id"], revision_id=final["revision_id"], submitted_at=attempt["ts"],
                       content_score=content, content_possible=maximum)

    totals, details, pairs = [], [], []
    display_roster = {r["student_id"]: r for r in roster if (
        not assessment_id and (not class_code or r["class_code"] == class_code)
        and (not student_id or r["student_id"] == student_id))}
    for member in participants:
        aid, sid = member["assessment_id"], member["student_id"]
        if aid not in visible_ids or (class_code and member["class_code"] != class_code) or (student_id and sid != student_id):
            continue
        display_roster.setdefault(sid, member)
        rows = []
        for item in items[aid]:
            if member["kind"] == "assignment":
                grade = assignment_item(aid, sid, item)
                if with_evidence and grade.get("revision_id") and grade.get("attempt_id"):
                    # Whole-paper decisions lack a reliable criterion breakdown. Keep the official
                    # score, but do not infer the original component verdicts from a changed total.
                    if aid not in managed or grade.get("content_score") is not None:
                        attempt_id = grade["attempt_id"]
                        final = final_cache.get(attempt_id) or grading.compute_final(attempt_id)
                        revision = work_store.get_revision(grade["revision_id"])
                        if revision and revision["attempt_id"] == attempt_id:
                            grade["observations"] = learning_tasks.observations(revision, final)
            else:
                score = marks.get((aid, sid, item["position"]))
                status = "absent" if (aid, sid) in absences else "unrecorded" if score is None else "graded"
                grade = _result(score, item["points"], status)
                parent_aid = item["assignment_id"]
                parent = next((q for q in items[parent_aid] if q["id"] == item["parent_question_id"]), None)
                parent_grade = assignment_item(parent_aid, sid, parent) if (
                    parent and (parent_aid, sid) in enrolled) else {}
                parent_score, parent_possible = parent_grade.get("content_score"), parent_grade.get("content_possible")
                if item["parent_question_id"] and parent_aid:
                    pairs.append({**member, "position": item["position"], "child_id": item["id"],
                              "parent_id": item["parent_question_id"], "parent_code": item["parent_code"],
                              "parent_assignment_id": parent_aid, "parent_score": parent_score,
                              "parent_possible": parent_possible, "parent_revision_id": parent_grade.get("revision_id"),
                              "parent_rate": parent_score / parent_possible if parent_score is not None and parent_possible else None,
                              "parent_status": "graded" if parent_score is not None else
                              "no_parent_assignment" if not parent_aid else parent_grade.get("status", "no_parent_record"),
                              "child_score": score, "child_possible": item["points"], "child_rate": grade["rate"],
                              "child_status": status})
            rows.append({**member, **grade, "item_id": item["id"], "position": item["position"],
                         "item_title": item["title"], "item_code": item.get("code") or f"Q{item['position']}"})
        details.extend(rows)
        known = sum(r["score"] is not None for r in rows)
        submitted = sum(r["status"] != "not_submitted" for r in rows) if member["kind"] == "assignment" else known
        score = round(sum(r["score"] for r in rows), 8) if rows and known == len(rows) else None
        status = "graded" if score is not None else _incomplete_status(member["kind"], rows, submitted)
        if aid in managed and score is None and status == "pending":
            audit = audits.get((aid, sid))
            status = ("audit_" + audit["status"]) if audit else "pending_initial"
        initial_scores = [r.get("initial_score") for r in rows]
        initial_total = (round(sum(initial_scores), 8) if initial_scores
                         and all(v is not None for v in initial_scores) else None)
        totals.append({**member, **_result(score, sum(r["possible"] or 0 for r in rows), status),
                       "initial_score": initial_total, "submitted": submitted, "item_count": len(rows),
                       "managed": aid in managed})
    for assessment, snapshot in archives:
        aid = assessment["id"]
        if aid not in visible_ids:
            continue
        items[aid], paper_totals, paper_details = _paper_rows(assessment, snapshot, people, class_code, student_id)
        for row in paper_totals:
            display_roster.setdefault(row["student_id"], {
                key: row[key] for key in ("student_id", "number", "name", "class_code", "anon")
            })
        totals.extend(paper_totals)
        details.extend(paper_details)
    if with_evidence and student_id:
        eligible = {m["assessment_id"] for m in participants if m["student_id"] == student_id
                    and (not class_code or m["class_code"] == class_code)}
        assignments = [a for a in assignments if a["id"] in eligible]
        quizzes = [a for a in quizzes if a["id"] in eligible]
        visible = [a for a in visible if a["id"] in eligible]
    return {"assessments": visible, "assignments": assignments, "quizzes": quizzes, "exams": exams,
            "students": sorted(display_roster.values(), key=lambda x: (x["class_code"], x["number"])),
            "totals": totals, "details": details, "pairs": pairs, "items": items, "review_rows": review_rows}


def _incomplete_status(kind, rows, submitted):
    if kind == "quiz":
        if rows and rows[0]["status"] == "absent":
            return "absent"
        return "partial_marks" if submitted else "unrecorded"
    if any(row["status"] == "ambiguous" for row in rows):
        return "ambiguous"
    if not submitted:
        return "not_submitted"
    return "partial" if submitted < len(rows) else "pending"


_TOTAL_COLUMNS = ("anon", "class_code", "kind", "assessment_id", "score", "possible", "rate", "status", "initial_score",
                  "submitted", "item_count", "paper")
_ITEM_COLUMNS = _TOTAL_COLUMNS[:4] + ("item_id", "position", "item_code", "item_title", "score", "possible",
                                      "rate", "status", "initial_score", "submitted_at", "revision_id",
                                      "content_score", "content_possible", "paper")
_PAIR_COLUMNS = _TOTAL_COLUMNS[:4] + (
    "position", "parent_id", "parent_code", "parent_assignment_id", "parent_revision_id", "child_id",
    "parent_score", "parent_possible", "parent_rate", "parent_status",
    "child_score", "child_possible", "child_rate", "child_status")


def analysis_zip(data):
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, rows, columns in (
            ("assessment_scores", data["totals"], _TOTAL_COLUMNS),
            ("item_scores", data["details"], _ITEM_COLUMNS),
            ("parent_followup_pairs", data["pairs"], _PAIR_COLUMNS),
        ):
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(columns)
            writer.writerows([_csv_cell(row.get(key)) for key in columns] for row in rows)
            archive.writestr(name + ".csv", buffer.getvalue().encode("utf-8-sig"))
        source_ids = {r["parent_assignment_id"] for r in data["pairs"] if r["parent_assignment_id"]}
        labels = {a["id"]: {"title": a["title"], "kind": a["kind"], "date": a["day"],
                              "paper": bool(a.get("paper"))}
                  for a in data["assessments"] + [a for a in data["assignments"] if a["id"] in source_ids]}
        archive.writestr("data_dictionary.json", json.dumps({
            "assessments": labels, "status": STATUS,
            "fields": {
                "anon": "Stable anonymous student identifier.",
                "class_code": "Class recorded when the assessment roster was saved.",
                "assessment_id": "Assignment, manual quiz, or archived paper assessment ID.",
                "paper": "True for grades from a confirmed paper-grading archive.",
                "item_id": "Question ID in the assignment or Follow-up bank ID used in the quiz.",
                "position": "Position in the assignment (zero-based) or printed quiz (one-based).",
                "revision_id": "Effective assignment submission revision. Blank for paper scores.",
                "parent_revision_id": "Assignment revision used to compute the parent content score.",
                "parent_assignment_id": "Source assignment selected at quiz creation.",
                "submitted": "Submitted assignment items or recorded quiz marks.",
                "item_count": "Number of items on the assessment.",
                "score": "Official total at the table's grain, blank until all required grades are available.",
                "possible": "Maximum possible score at the table's grain.",
                "rate": "Score divided by the possible score, as a fraction from 0 to 1.",
                "content_score": "Anchor plus written-answer score when both are resolved.",
                "content_possible": "Maximum anchor and written-answer score.",
                "parent_score": "Content score of the source assignment question.",
                "child_score": "Recorded score of the paper Follow-up item.",
                "status": "Use the status dictionary. For pairs, the parent and child have separate statuses.",
                "submitted_at": "Unix timestamp in seconds of the effective formal submission.",
            },
            "assessment_scores.csv": {"unit": "One enrolled student per assessment.", "columns": _TOTAL_COLUMNS},
            "item_scores.csv": {"unit": "One enrolled student per assessment item.", "columns": _ITEM_COLUMNS},
            "parent_followup_pairs.csv": {"unit": "One enrolled student per paper follow-up item.", "columns": _PAIR_COLUMNS},
            "denominators": "possible is the relevant maximum. Rates are fractions from 0 to 1. An assignment "
                            "item uses its submission grading maximum. The parent content maximum is anchor "
                            "plus written-answer maximum. The child maximum is the frozen paper item maximum.",
            "missing": "Blank is unavailable or not applicable. Zero is a recorded score.",
        }, ensure_ascii=False, indent=2))
    result.seek(0)
    return result


def _csv_cell(value):
    return "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value


def workbook(data):
    import xlsxwriter

    result = io.BytesIO()
    book = xlsxwriter.Workbook(result, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    title = book.add_format({"bold": True, "font_size": 14, "font_color": "#202735", "bottom": 1})
    header = book.add_format({"bold": True, "bg_color": "#E8EDF7", "font_color": "#202735", "text_wrap": True})
    pct = book.add_format({"num_format": "0.0%"})

    def table(name, headers, rows, percentage_cols=()):
        ws = book.add_worksheet(name)
        ws.set_column(0, 0, 2)
        ws.set_column(1, len(headers), 17)
        for index, label in enumerate(headers, 1):
            ws.write(1, index, name if index == 1 else "", title)
            ws.write(3, index, label, header)
        for ridx, row in enumerate(rows, 4):
            for cidx, value in enumerate(row, 1):
                if value is not None:
                    ws.write(ridx, cidx, value, pct if cidx - 1 in percentage_cols else None)
        ws.autofilter(3, 1, max(4, 3 + len(rows)), len(headers))
        ws.freeze_panes(4, 4)

    lookup = {(row["student_id"], row["assessment_id"]): row for row in data["totals"]}
    wide = []
    for student in data["students"]:
        cells = []
        for assessment in data["assessments"]:
            row = lookup.get((student["student_id"], assessment["id"]))
            cells.append(f'{row["score"]:g}/{row["possible"]:g}' if row and row["score"] is not None
                         else STATUS[row["status"]] if row else None)
        wide.append([student["number"], student["name"], student["class_code"], *cells])
    names = {}
    for a in data["assignments"] + data["quizzes"] + data.get("exams", []):
        title_text = a["title"]
        if a.get("paper"):
            title_text += " · " + ASSESSMENT_KINDS[a["kind"]][0] + "纸卷"
        elif a["kind"] == "quiz":
            title_text += " · 手工录分"
        names[a["id"]] = title_text
    table("总成绩", ["学号", "姓名", "当前班级"] + [names[a["id"]] for a in data["assessments"]], wide)
    kinds = {a["kind"] for a in data["assessments"]} | {"assignment", "quiz"}
    for kind, name in (("assignment", "作业逐题"), ("quiz", "周测逐题"), ("midterm", "期中逐题"),
                       ("final", "期末逐题"), ("other", "其他考核逐题")):
        if kind not in kinds:
            continue
        table(name, ["学号", "姓名", "考核班级", "考核", "题号", "初分", "得分", "满分", "得分率", "状态"], [
            [r["number"], r["name"], r["class_code"], names[r["assessment_id"]], r["item_code"],
             r.get("initial_score"), r["score"], r["possible"], r["rate"], STATUS[r["status"]]]
            for r in data["details"] if r["kind"] == kind], (8,))
    table("考核总分明细", ["学号", "姓名", "班级", "考核", "初分", "总分", "满分", "得分率", "状态", "考核类型"], [
        [r["number"], r["name"], r["class_code"], names[r["assessment_id"]], r.get("initial_score"),
         r["score"], r["possible"], r["rate"], STATUS[r["status"]], ASSESSMENT_KINDS[r["kind"]][0]]
        for r in data["totals"]], (7,))
    table("父子题对照", ["学号", "姓名", "周测班级", "周测", "子题", "来源作业", "父题", "父题内容分", "父题内容满分",
                    "父题内容得分率", "子题得分", "子题满分", "子题得分率", "父题状态", "子题状态"], [
        [r["number"], r["name"], r["class_code"], names[r["assessment_id"]], f'Q{r["position"]}',
         names.get(r["parent_assignment_id"]), r["parent_code"], r["parent_score"], r["parent_possible"],
         r["parent_rate"], r["child_score"], r["child_possible"], r["child_rate"],
         STATUS[r["parent_status"]], STATUS[r["child_status"]]] for r in data["pairs"]], (9, 12))
    book.close()
    result.seek(0)
    return result
