# -*- coding: utf-8 -*-
"""一键导出分析用数据集（tidy CSV + 宽表 + 字段说明）。

用法：
    python scripts/export_data.py                 # 全平台
    python scripts/export_data.py --paper paper_l01_l03_01
输出：exports/YYYYMMDD_HHMM/
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))
from store import DB  # noqa: E402

TZ = timezone(timedelta(hours=8))
COLS = {}


def iso(ts):
    if not ts:
        return ""
    return datetime.fromtimestamp(float(ts), TZ).isoformat(timespec="seconds")


def write_csv(path, rows, cols):
    COLS[path.name] = cols
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in cols})
    print("  {:<26} {:>5} 行".format(path.name, len(rows)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", default="", help="只导某张套题；默认全平台")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    stamp = datetime.now(TZ).strftime("%Y%m%d_%H%M")
    out = Path(args.out) if args.out else ROOT / "exports" / stamp
    out.mkdir(parents=True, exist_ok=True)

    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    where = "WHERE a.paper_id = ?" if args.paper else ""
    params = (args.paper,) if args.paper else ()
    attempts = [dict(r) for r in c.execute(
        """SELECT a.*, s.anon AS student_anon, s.external_id AS student_ext,
                  q.code AS qcode, q.title AS qtitle, q.chapter AS chapter,
                  q.points, q.anchor_points, q.answer_points, q.interaction_points
           FROM attempts a JOIN students s ON s.id=a.student_id
           JOIN questions q ON q.id=a.question_id
           %s ORDER BY a.started_at""" % where, params)]
    aids = [a["id"] for a in attempts]
    print("导出 {} 次作答 → {}".format(len(aids), out))

    def rows(sql):
        if not aids:
            return []
        qs = ",".join("?" * len(aids))
        return [dict(r) for r in c.execute(sql.format(ids=qs), aids)]

    students = {}
    for a in attempts:
        students[a["student_anon"]] = {"student_anon": a["student_anon"],
                                       "external_id": a["student_ext"]}
    write_csv(out / "01_students.csv", list(students.values()), ["student_anon", "external_id"])

    write_csv(out / "02_attempts.csv",
              [{"attempt_id": a["id"], "student_anon": a["student_anon"], "paper": a["paper_id"],
                "question_code": a["qcode"], "question_title": a["qtitle"], "chapter": a["chapter"],
                "started_at": iso(a["started_at"]), "submitted_at": iso(a["submitted_at"]),
                "duration_s": int((a["submitted_at"] or 0) - a["started_at"]) if a["submitted_at"] else "",
                "status": a["status"], "locked": a["locked"]} for a in attempts],
              ["attempt_id", "student_anon", "paper", "question_code", "question_title", "chapter",
               "started_at", "submitted_at", "duration_s", "status", "locked"])

    snaps = rows("SELECT * FROM snapshots WHERE attempt_id IN ({ids}) ORDER BY attempt_id, id")
    write_csv(out / "03_snapshots.csv",
              [{"attempt_id": s["attempt_id"], "snapshot_id": s["id"], "ts": iso(s["ts"]),
                "kind": s["kind"], "chars": len(s["text"] or ""), "text": s["text"]} for s in snaps],
              ["attempt_id", "snapshot_id", "ts", "kind", "chars", "text"])

    evs = rows("SELECT * FROM events WHERE attempt_id IN ({ids}) ORDER BY attempt_id, seq")
    write_csv(out / "04_events.csv",
              [{"attempt_id": e["attempt_id"], "seq": e["seq"], "ts": iso(e["ts"]),
                "type": e["type"], "payload": e["payload"], "version": e["version"]} for e in evs],
              ["attempt_id", "seq", "ts", "type", "payload", "version"])

    msgs = rows("SELECT * FROM messages WHERE attempt_id IN ({ids}) ORDER BY attempt_id, seq")
    write_csv(out / "05_messages.csv",
              [{"attempt_id": m["attempt_id"], "seq": m["seq"], "ts": iso(m["ts"]),
                "role": m["role"], "level": m["level"], "model": m["model"],
                "prompt_version": m["prompt_version"], "latency_ms": m["latency_ms"],
                "content": m["content"]} for m in msgs],
              ["attempt_id", "seq", "ts", "role", "level", "model", "prompt_version",
               "latency_ms", "content"])

    runs = rows("SELECT * FROM check_runs WHERE attempt_id IN ({ids}) ORDER BY attempt_id, id")
    write_csv(out / "06_check_runs.csv",
              [{"attempt_id": r["attempt_id"], "run_id": r["id"], "check_id": r["check_id"],
                "ts": iso(r["ts"]), "inputs": r["inputs"],
                "ok": "" if r["ok"] is None else int(r["ok"]), "detail": r["detail"],
                "evaluator": r["evaluator"]} for r in runs],
              ["attempt_id", "run_id", "check_id", "ts", "inputs", "ok", "detail", "evaluator"])

    subs = rows("SELECT * FROM submissions WHERE attempt_id IN ({ids}) ORDER BY attempt_id, ts")
    write_csv(out / "07_submissions.csv",
              [{"attempt_id": s["attempt_id"], "ts": iso(s["ts"]), "text": s["text"],
                "anchors": s["anchors"], "verdict": s["verdict"], "missing": s["missing"],
                "auto_score": s["auto_score"]} for s in subs],
              ["attempt_id", "ts", "text", "anchors", "verdict", "missing", "auto_score"])

    revs = rows("SELECT * FROM ai_reviews WHERE attempt_id IN ({ids})")
    write_csv(out / "08_ai_reviews.csv",
              [{"attempt_id": r["attempt_id"], "ts": iso(r["ts"]), "score": r["score"],
                "anchor_score": r["anchor_score"], "answer_score": r["answer_score"],
                "model": r["model"], "prompt_version": r["prompt_version"],
                "error": r["error"], "verdict": r["verdict"]} for r in revs],
              ["attempt_id", "ts", "score", "anchor_score", "answer_score", "model",
               "prompt_version", "error", "verdict"])

    gr = rows("SELECT * FROM grades WHERE attempt_id IN ({ids})")
    write_csv(out / "09_grades.csv",
              [{"attempt_id": g["attempt_id"], "points": g["points"], "comment": g["comment"],
                "interaction_points": g["interaction_points"],
                "interaction_comment": g["interaction_comment"],
                "interaction_tags": g["interaction_tags"], "grader": g["grader"],
                "ts": iso(g["ts"])} for g in gr],
              ["attempt_id", "points", "comment", "interaction_points", "interaction_comment",
               "interaction_tags", "grader", "ts"])

    qids = {a["question_id"] for a in attempts}
    qs = [dict(r) for r in c.execute(
        "SELECT * FROM questions WHERE id IN (%s)" % ",".join("?" * len(qids)), tuple(qids))] if qids else []
    write_csv(out / "10_questions.csv",
              [{"question_id": q["id"], "code": q["code"], "title": q["title"], "chapter": q["chapter"],
                "points": q["points"], "anchor_points": q["anchor_points"],
                "answer_points": q["answer_points"], "interaction_points": q["interaction_points"],
                "n_anchors": len(json.loads(q["anchors"] or "[]")),
                "n_checks": len(json.loads(q["checks"] or "[]")),
                "anchors": q["anchors"], "checks": q["checks"]} for q in qs],
              ["question_id", "code", "title", "chapter", "points", "anchor_points",
               "answer_points", "interaction_points", "n_anchors", "n_checks", "anchors", "checks"])

    by_aid = {}
    for m in msgs:
        by_aid.setdefault(m["attempt_id"], []).append(m)
    runs_by = {}
    for r in runs:
        runs_by.setdefault(r["attempt_id"], []).append(r)
    sub_by = {s["attempt_id"]: s for s in subs}
    rev_by = {r["attempt_id"]: r for r in revs}
    gr_by = {g["attempt_id"]: g for g in gr}
    snap_by = {}
    for s in snaps:
        snap_by.setdefault(s["attempt_id"], []).append(s)

    wide = []
    for a in attempts:
        aid = a["id"]
        ms = by_aid.get(aid, [])
        asks = [m for m in ms if m["role"] == "user"]
        ass = [m for m in ms if m["role"] == "assistant"]
        rs = runs_by.get(aid, [])
        sub = sub_by.get(aid) or {}
        rev = rev_by.get(aid) or {}
        g = gr_by.get(aid) or {}
        sn = snap_by.get(aid, [])
        first_ask = asks[0]["ts"] if asks else None
        after = [s for s in sn if first_ask and s["ts"] > first_ask]
        wide.append({
            "attempt_id": aid, "student_anon": a["student_anon"],
            "question_code": a["qcode"], "paper": a["paper_id"],
            "started_at": iso(a["started_at"]), "submitted_at": iso(a["submitted_at"]),
            "duration_s": int((a["submitted_at"] or 0) - a["started_at"]) if a["submitted_at"] else "",
            "submitted": int(bool(a["submitted_at"])),
            "n_snapshots": len(sn), "final_chars": len(sub.get("text") or ""),
            "n_ask": len(asks), "n_ai_replies": len(ass),
            "levels": "|".join(str(m["level"]) for m in ass if m["level"] is not None),
            "first_ask_delay_s": int(first_ask - a["started_at"]) if first_ask else "",
            "edits_after_first_ask": len(after),
            "n_check_runs": len(rs),
            "n_check_fail": sum(1 for r in rs if r["ok"] == 0),
            "check_all_pass": "" if not rs else int(all(r["ok"] == 1 for r in rs)),
            "anchor_score": rev.get("anchor_score", ""),
            "answer_score": rev.get("answer_score", ""),
            "ai_total": rev.get("score", ""),
            "interaction_points": g.get("interaction_points", ""),
            "interaction_tags": "|".join(json.loads(g.get("interaction_tags") or "[]"))
            if g.get("interaction_tags") else "",
            "grade_points": g.get("points", ""),
            "missing_n": len(json.loads(sub.get("missing") or "[]")) if sub else "",
        })
    write_csv(out / "11_attempts_wide.csv", wide,
              ["attempt_id", "student_anon", "question_code", "paper", "started_at", "submitted_at",
               "duration_s", "submitted", "n_snapshots", "final_chars", "n_ask", "n_ai_replies",
               "levels", "first_ask_delay_s", "edits_after_first_ask", "n_check_runs",
               "n_check_fail", "check_all_pass", "anchor_score", "answer_score", "ai_total",
               "interaction_points", "interaction_tags", "grade_points", "missing_n"])

    run_sum = {}
    for r in runs:
        k = (r["attempt_id"], r["check_id"])
        d = run_sum.setdefault(k, {"attempt_id": r["attempt_id"], "check_id": r["check_id"],
                                   "n_runs": 0, "n_pass": 0, "last_ok": "", "last_ts": ""})
        d["n_runs"] += 1
        d["n_pass"] += 1 if r["ok"] == 1 else 0
        d["last_ok"] = "" if r["ok"] is None else int(r["ok"])
        d["last_ts"] = iso(r["ts"])
    write_csv(out / "12_check_runs_1row.csv", list(run_sum.values()),
              ["attempt_id", "check_id", "n_runs", "n_pass", "last_ok", "last_ts"])

    (out / "00_README.md").write_text("""# 导出包 %s

范围：%s
作答：%d 次 · 学生 %d 人 · 题目 %d 道

## 文件

| 文件 | 一行是什么 |
|---|---|
| 01_students.csv | 一个学生（anon 是匿名 id，external_id 是学号） |
| 02_attempts.csv | 一次作答 |
| 03_snapshots.csv | 一次草稿快照（text 是当时全文） |
| 04_events.csv | 一个事件 |
| 05_messages.csv | 一条对话消息（学生 or 助教） |
| 06_check_runs.csv | 一次「验证」运行 |
| 07_submissions.csv | 一次提交（含原文与机器判定） |
| 08_ai_reviews.csv | 一次 AI 判分 |
| 09_grades.csv | 一次教师判分 |
| 10_questions.csv | 一道题的配置（锚点、校验、分值） |
| 11_attempts_wide.csv | 宽表：一次作答一行，分数 + 过程指标 |
| 12_check_runs_1row.csv | 每条校验按作答汇总 |

## 常用入口

- 学习过程：11_attempts_wide.csv（n_ask / levels / edits_after_first_ask / n_check_runs）
- 求助行为：05_messages.csv（role=user 的行）
- 验证行为：06_check_runs.csv、12_check_runs_1row.csv
- 分数：11 宽表里的 anchor_score / answer_score / ai_total / interaction_points
- 批注：08_ai_reviews.csv 的 verdict 字段（JSON，含 annotations）

## 坑

- 时间是 +08:00 的 ISO 字符串，可直接按字符串排序；
- verdict / anchors / payload 等列是 JSON 字符串，需要 json.loads；
- 同一个 attempt 的 AI 判定可能被重跑（08 里以 ts 最新的一条为准）；
- 学生的 external_id 是学号，属于个人信息，对外发表前要换成 anon。
""" % (stamp, ("套题 " + args.paper) if args.paper else "全平台",
       len(attempts), len(students), len(qs)), encoding="utf-8")

    (out / "00_codebook.md").write_text(
        "# 字段说明\n\n" + "\n".join(
            "## " + name + "\n" + "\n".join("- " + col for col in cols) + "\n"
            for name, cols in COLS.items()), encoding="utf-8")

    zip_path = out.with_suffix(".zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.glob("*")):
            z.write(p, p.name)
    print("\n完成：{}\n压缩包：{}".format(out, zip_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
