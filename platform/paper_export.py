"""In-memory teacher exports for paper grading results."""

from __future__ import annotations

from collections import Counter
import csv
import io
import math
import re
import unicodedata
import zipfile


_HEADERS = {
    "Summary": (
        "Assessment", "Assessment Policy Version", "Student Number", "Class Code", "Status",
        "Total Score", "Maximum Score", "Score Rate",
    ),
    "Questions": (
        "Assessment", "Student Number", "Class Code", "Question ID", "Question Label", "Policy Version",
        "Status", "Question Score", "Maximum Score", "Score Rate",
    ),
    "Criteria": (
        "Assessment", "Student Number", "Class Code", "Question ID", "Question Label", "Criterion ID",
        "Policy Version", "Criterion Score", "Maximum Score", "AI Suggested Score", "Score Rate",
    ),
    "Review": (
        "Assessment", "Student Number", "Class Code", "Question ID", "Question Label", "Policy Version",
        "Decision", "AI Suggested Score", "Independent Suggested Score", "Final Score", "Teacher Score",
        "Teacher Adjustment vs AI", "Reason",
    ),
    "Statistics": (
        "Assessment", "Assessment Policy Version", "Question ID", "Question Label", "Record Type",
        "Roster Count", "Absent Count", "Unrecorded Count", "Graded Count", "Maximum Score",
        "Mean Score", "Mean Score Rate", "Students With Deduction", "Total Points Deducted",
        "Distribution Score", "Students At Score", "Share of Graded",
    ),
}
_STATUSES = ("graded", "absent", "unrecorded")
_DECISIONS = ("manual", "standard", "independent")
_CSV_PREFIX = re.compile(r"[\s\x00-\x1f\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]*")


def _text(value):
    return value if isinstance(value, str) else None


def _number(value):
    if type(value) not in {int, float}:
        return None
    try:
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def _version(value, fallback=None):
    return value if type(value) is int and value >= 0 else fallback


def _status(row):
    status = row.get("status")
    return status if status in _STATUSES else "unrecorded"


def _rate(score, possible):
    return score / possible if score is not None and possible else None


def _summary(data):
    title = _text(data.get("title"))
    version = _version(data.get("version"))
    maximum = _number(data.get("total"))
    rows = []
    for student in data["rows"]:
        status = _status(student)
        score = _number(student.get("score")) if status == "graded" else None
        rows.append((
            title, version, _text(student.get("number")), _text(student.get("class_code")), status,
            score, maximum, _rate(score, maximum),
        ))
    return rows


def _by_id(rows):
    return {row["id"]: row for row in rows if _text(row.get("id"))}


def _statistics(title, version, roster_count, absent_count, questions, distributions):
    for question_id, question in questions.items():
        label = _text(question.get("label"))
        maximum = _number(question.get("points"))
        distribution = distributions[question_id]
        graded_count = distribution.total()
        unrecorded_count = roster_count - absent_count - graded_count
        mean = math.fsum(score * (count / graded_count) for score, count in distribution.items()) if graded_count else None
        deductions = {score: count for score, count in distribution.items() if maximum is not None and score < maximum}
        prefix = title, version, question_id, label
        yield (
            *prefix, "question_summary", roster_count, absent_count, unrecorded_count, graded_count,
            maximum, mean, _rate(mean, maximum), sum(deductions.values()) if maximum is not None else None,
            math.fsum((maximum - score) * count for score, count in deductions.items()) if maximum is not None else None,
            None, None, None,
        )
        for score, count in sorted(distribution.items()):
            yield (
                *prefix, "score_distribution", None, None, None, graded_count, maximum,
                None, None, None, None, score, count, count / graded_count,
            )


def _details(data, summary):
    title, version = _text(data.get("title")), _version(data.get("version"))
    questions = _by_id(data["questions"])
    criterion_definitions = {qid: _by_id(question.get("criteria", ())) for qid, question in questions.items()}
    distributions = {qid: Counter() for qid in questions}
    tables = {name: [] for name in _HEADERS}
    tables["Summary"] = summary
    for student in data["rows"]:
        status = _status(student)
        identity = title, _text(student.get("number")), _text(student.get("class_code"))
        answers = _by_id(student.get("questions", ())) if status != "absent" else {}
        for qid, question in questions.items():
            answer = answers.get(qid, {})
            label = _text(question.get("label"))
            possible = _number(question.get("points"))
            answer_version = _version(answer.get("version"), version)
            prefix = *identity, qid, label
            score = _number(answer.get("score"))
            item_status = "graded" if score is not None else ("absent" if status == "absent" else "unrecorded")
            tables["Questions"].append((*prefix, answer_version, item_status, score, possible, _rate(score, possible)))
            if score is not None:
                distributions[qid][score] += 1

            for cid, item in _by_id(answer.get("items", ())).items():
                definition = criterion_definitions[qid].get(cid, {})
                criterion_possible = _number(definition.get("points"))
                criterion_score = _number(item.get("score"))
                tables["Criteria"].append((
                    *prefix, cid, _version(item.get("version"), answer_version),
                    criterion_score, criterion_possible, _number(item.get("ai_score")),
                    _rate(criterion_score, criterion_possible),
                ))

            decision = answer.get("choice")
            decision = decision if decision in _DECISIONS else None
            ai_score = _number(answer.get("ai_score"))
            independent_score = _number(answer.get("independent_score"))
            reason = _text(answer.get("reason"))
            if any(value is not None for value in (decision, ai_score, independent_score, reason)):
                teacher_score = score if decision == "manual" else None
                adjustment = teacher_score - ai_score if teacher_score is not None and ai_score is not None else None
                tables["Review"].append((
                    *prefix, answer_version, decision, ai_score, independent_score, score, teacher_score,
                    adjustment, reason,
                ))

    tables["Statistics"] = list(_statistics(
        title, version, len(summary), sum(row[4] == "absent" for row in summary), questions, distributions,
    ))
    return tables


def _csv_cell(value):
    if isinstance(value, str):
        first = _CSV_PREFIX.match(value).end()
        lead = unicodedata.normalize("NFKC", value[first:first + 1])
        if value.startswith(("\t", "\r", "\n")) or lead in ("=", "+", "-", "@"):
            return "'" + value
    return value


def _csv_bytes(headers, rows):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(headers)
    writer.writerows([_csv_cell(value) for value in row] for row in rows)
    return buffer.getvalue().encode("utf-8-sig")


def _xlsx_bytes(tables):
    import xlsxwriter

    buffer = io.BytesIO()
    with xlsxwriter.Workbook(buffer, {
        "in_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
    }) as book:
        header_style = book.add_format({"bold": True, "bg_color": "#E8EDF7", "text_wrap": True})
        percent_style = book.add_format({"num_format": "0.0%"})
        for name, headers in _HEADERS.items():
            sheet = book.add_worksheet(name)
            for column, header in enumerate(headers):
                width = 52 if header == "Reason" else max(14, len(header) + 2)
                sheet.set_column(column, column, width)
                sheet.write_string(0, column, header, header_style)
            for index, row in enumerate(tables[name], 1):
                for column, value in enumerate(row):
                    if isinstance(value, str):
                        sheet.write_string(index, column, value)
                    elif value is not None:
                        percent = headers[column].endswith("Rate") or headers[column] == "Share of Graded"
                        sheet.write_number(index, column, value, percent_style if percent else None)
            sheet.autofilter(0, 0, len(tables[name]), len(headers) - 1)
            sheet.freeze_panes(1, 0)
    return buffer.getvalue()


def export_results(data: dict, fmt: str) -> bytes:
    """Return Summary CSV, a five-table CSV ZIP, or a five-sheet XLSX file."""
    if fmt not in ("xlsx", "csv", "zip"):
        raise ValueError("Unsupported paper results export format")
    summary = _summary(data)
    if fmt == "csv":
        return _csv_bytes(_HEADERS["Summary"], summary)
    tables = _details(data, summary)
    if fmt == "xlsx":
        return _xlsx_bytes(tables)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, headers in _HEADERS.items():
            archive.writestr(f"{name}.csv", _csv_bytes(headers, tables[name]))
    return buffer.getvalue()
