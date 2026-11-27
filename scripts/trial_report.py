# -*- coding: utf-8 -*-
"""试用数据报告：一次作业里「全体」和「某个学生」的直观数据。

默认读 data/trial 下最新的快照，跟 baseline-* 比出新增部分，输出一份自包含 HTML。

    python scripts/trial_report.py                      # 最新快照，全体 + 提问最多的那位
    python scripts/trial_report.py --student 50026377   # 指定学生
    python scripts/trial_report.py --db data/trial/xxx/question_bank.db --out report.html
"""
from __future__ import annotations

import argparse
import html
import re
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRIAL = ROOT / "data" / "trial"


# ---------------------------------------------------------------- 读数据
def _con(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(str(path))
    c.row_factory = sqlite3.Row
    return c


def _table_exists(c: sqlite3.Connection, name: str) -> bool:
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _latest_snapshot() -> Path | None:
    """最新一次拉取的快照（不算 _before_reset 和 baseline-*）。"""
    cands = [p for p in TRIAL.glob("*/question_bank.db")
             if not p.parent.name.startswith("_") and not p.parent.name.startswith("baseline-")]
    return max(cands, key=lambda p: p.stat().st_mtime) if cands else None


def _latest_baseline() -> Path | None:
    cands = sorted(TRIAL.glob("baseline-*/question_bank.db"))
    return cands[-1] if cands else None


def load(db: Path) -> dict:
    c = _con(db)
    try:
        attempts = []
        if _table_exists(c, "attempts"):
            rows = c.execute(
                "SELECT a.id, a.student_id, a.assignment_id, a.question_id, a.started_at,"
                "       a.submitted_at, a.status, s.external_id, s.name,"
                "       q.code, q.title, q.checks"
                "  FROM attempts a"
                "  LEFT JOIN students s ON s.id = a.student_id"
                "  LEFT JOIN questions q ON q.id = a.question_id"
                " ORDER BY a.started_at").fetchall()
            for r in rows:
                attempts.append(dict(r))
        by_id = {a["id"]: a for a in attempts}

        def bucket(table: str, key: str = "attempt_id") -> dict:
            if not _table_exists(c, table):
                return {}
            out: dict = {}
            for r in c.execute(f"SELECT {key}, COUNT(*) n FROM {table} GROUP BY {key}"):
                out[r[0]] = r[1]
            return out

        n_ask = {}
        if _table_exists(c, "messages"):
            for r in c.execute("SELECT attempt_id, COUNT(*) n FROM messages"
                               " WHERE role='user' GROUP BY attempt_id"):
                n_ask[r[0]] = r[1]
        n_msg = bucket("messages")
        n_check = bucket("check_runs")
        n_edit = bucket("snapshots")
        last_event = {}
        if _table_exists(c, "events"):
            for r in c.execute("SELECT attempt_id, MAX(ts) t FROM events GROUP BY attempt_id"):
                last_event[r[0]] = r[1]

        subs = {}
        if _table_exists(c, "submissions"):
            for r in c.execute("SELECT * FROM submissions"):
                subs[r["attempt_id"]] = dict(r)

        reviews = {}
        if _table_exists(c, "ai_reviews"):
            for r in c.execute("SELECT * FROM ai_reviews"):
                reviews[r["attempt_id"]] = dict(r)

        grades = {}
        if _table_exists(c, "grades"):
            for r in c.execute("SELECT * FROM grades"):
                grades[r["attempt_id"]] = dict(r)

        dispositions = {}
        if _table_exists(c, "dispositions"):
            for r in c.execute("SELECT attempt_id, action, COUNT(*) n FROM dispositions GROUP BY attempt_id, action"):
                dispositions.setdefault(r["attempt_id"], {})[r["action"]] = r["n"]

        checks_cfg = {}
        if _table_exists(c, "questions"):
            for r in c.execute("SELECT id, checks FROM questions"):
                try:
                    checks_cfg[r["id"]] = len(__import__("json").loads(r["checks"] or "[]"))
                except Exception:
                    checks_cfg[r["id"]] = 0

        questions = {}
        if _table_exists(c, "questions"):
            for r in c.execute("SELECT id, code, title, chapter FROM questions"):
                questions[r["id"]] = dict(r)

        papers = {}
        if _table_exists(c, "papers"):
            for r in c.execute("SELECT * FROM papers"):
                papers[r["id"]] = dict(r)

        msgs = []
        if _table_exists(c, "messages"):
            for r in c.execute("SELECT attempt_id, seq, ts, role, content FROM messages"
                               " ORDER BY attempt_id, seq"):
                msgs.append(dict(r))
        users = [m for m in msgs if m["role"] == "user"]

        check_rows = []
        if _table_exists(c, "check_runs"):
            for r in c.execute("SELECT attempt_id, check_id, ts, ok FROM check_runs ORDER BY ts"):
                check_rows.append(dict(r))

        return {"attempts": attempts, "submissions": subs, "reviews": reviews, "grades": grades,
                "n_ask": n_ask, "n_msg": n_msg, "n_check": n_check, "n_edit": n_edit,
                "last_event": last_event, "dispositions": dispositions, "checks_cfg": checks_cfg,
                "questions": questions, "papers": papers, "users": users, "msgs": msgs,
                "check_rows": check_rows}
    finally:
        c.close()


def ids_in(db: Path) -> set:
    if not db or not db.exists():
        return set()
    c = _con(db)
    try:
        if not _table_exists(c, "attempts"):
            return set()
        return {r[0] for r in c.execute("SELECT id FROM attempts")}
    except Exception:
        return set()
    finally:
        c.close()


# ---------------------------------------------------------------- 拼指标
def enrich(d: dict) -> list[dict]:
    out = []
    for a in d["attempts"]:
        aid = a["id"]
        sub = d["submissions"].get(aid) or {}
        rev = d["reviews"].get(aid) or {}
        gr = d["grades"].get(aid) or {}
        disp = d["dispositions"].get(aid) or {}
        end = a["submitted_at"] or d["last_event"].get(aid) or a["started_at"]
        row = dict(a)
        row.update({
            "submitted": bool(a["submitted_at"]),
            "ask": d["n_ask"].get(aid, 0),
            "msg": d["n_msg"].get(aid, 0),
            "check": d["n_check"].get(aid, 0),
            "edits": d["n_edit"].get(aid, 0),
            "checks_total": d["checks_cfg"].get(a["question_id"], 0),
            "minutes": max(0.0, (end - a["started_at"]) / 60.0) if end else 0.0,
            "cross_day": ((end - a["started_at"]) / 3600.0 > 4.0) if end else False,
            "anchor": rev.get("anchor_score"),
            "answer": rev.get("answer_score"),
            "interaction": gr.get("interaction_points"),
            "auto": sub.get("auto_score"),
            "helpful": disp.get("helpful", 0),
            "unhelpful": disp.get("not_helpful", 0),
            "tags": gr.get("interaction_tags") or "[]",
        })
        parts = [row["anchor"], row["answer"], row["interaction"]]
        row["total"] = round(sum(x for x in parts if x is not None), 1) if any(x is not None for x in parts) else None
        out.append(row)
    return out


def _fmt_ts(ts) -> str:
    if not ts:
        return "—"
    return datetime.fromtimestamp(float(ts)).strftime("%m-%d %H:%M")


def clean_md(t: str) -> str:
    """把 LaTeX / 粗体标记去掉，只留能读的字。"""
    t = re.sub(r"\$\$?", "", t or "")
    t = t.replace("**", "").replace("`", "")
    t = re.sub(r"\\[a-zA-Z]+\{([^{}]*)\}", r"\1", t)
    t = re.sub(r"\\[a-zA-Z]+", "", t)
    return " ".join(t.split())


def _avg(xs) -> str:
    xs = [x for x in xs if x is not None]
    return f"{sum(xs) / len(xs):.1f}" if xs else "—"


def _dur(r: dict) -> str:
    return "跨天" if r.get("cross_day") else f"{r['minutes']:.0f}′"


# ---------------------------------------------------------------- HTML
CSS = """
:root{--ink:#1b1d22;--ink2:#454a54;--muted:#7b8290;--line:#e6e8ec;--bg:#fbfbfa;
--accent:#0f766e;--warn:#b45309;--danger:#b91c1c;--card:#fff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1040px;margin:0 auto;padding:32px 24px 80px}
h1{font-size:24px;margin:0 0 6px;letter-spacing:.01em}
h2{font-size:18px;margin:36px 0 12px;padding-bottom:8px;border-bottom:1px solid var(--line)}
h3{font-size:14px;margin:22px 0 8px;color:var(--ink2);letter-spacing:.03em}
.sub{color:var(--muted);font-size:13px;margin:0 0 4px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:18px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.card .n{font-size:26px;font-weight:600;line-height:1.2;font-variant-numeric:tabular-nums}
.card .k{font-size:12.5px;color:var(--muted);margin-top:2px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);
border-radius:12px;overflow:hidden;font-size:13.5px}
th,td{padding:9px 12px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}
th{background:#f6f7f8;font-weight:600;font-size:12.5px;color:var(--ink2);white-space:nowrap}
tr:last-child td{border-bottom:0}
td.num{font-variant-numeric:tabular-nums;text-align:right}
.bar{display:grid;grid-template-columns:120px 1fr 48px;gap:10px;align-items:center;margin:5px 0;font-size:13px}
.bar .track{background:#eceef1;border-radius:6px;height:16px;overflow:hidden}
.bar .fill{display:block;height:100%;background:var(--accent);border-radius:6px}
.bar .v{text-align:right;color:var(--muted);font-variant-numeric:tabular-nums}
.muted{color:var(--muted)}
.tag{display:inline-block;padding:1px 7px;border-radius:999px;border:1px solid var(--line);
font-size:12px;color:var(--ink2);background:#fff;margin-right:4px}
.timeline{list-style:none;padding:0;margin:8px 0;border-left:2px solid var(--line)}
.timeline li{position:relative;padding:5px 0 5px 16px;font-size:13.5px}
.timeline li:before{content:"";position:absolute;left:-5px;top:13px;width:8px;height:8px;
border-radius:50%;background:var(--accent)}
.timeline .t{color:var(--muted);font-variant-numeric:tabular-nums;margin-right:8px}
.qa{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:2px 16px;margin:10px 0}
.qa .q{padding:12px 0 8px;border-bottom:1px dashed var(--line)}
.qa .q:last-child{border-bottom:0}
.qa .ask{font-weight:500}
.qa .rep{color:var(--ink2);font-size:13.5px;margin-top:4px}
.empty{padding:22px;border:1px dashed var(--line);border-radius:12px;color:var(--muted);text-align:center}
.bad{color:var(--danger)}
a{color:var(--accent);text-decoration:none}
"""


def esc(x) -> str:
    return html.escape("" if x is None else str(x))


def bars(rows: list[tuple[str, float]], unit: str = "") -> str:
    mx = max([v for _, v in rows] + [1])
    out = []
    for label, v in rows:
        w = 0 if not v else max(2, round(100 * v / mx))
        out.append(f"<div class='bar'><span>{esc(label)}</span>"
                   f"<span class='track'><span class='fill' style='width:{w}%'></span></span>"
                   f"<span class='v'>{v:g}{unit}</span></div>")
    return "".join(out)


def hist(values: list[float], groups: list[tuple[str, float | None, float | None]],
         unit: str = " 人") -> str:
    rows = [(label, sum(1 for v in values
                        if (lo is None or v >= lo) and (hi is None or v < hi)))
            for label, lo, hi in groups]
    return bars(rows, unit)


def render_class(rows: list[dict], meta: dict) -> str:
    n_attempts = len(rows)
    n_sub = sum(1 for r in rows if r["submitted"])
    students = {r["student_id"] for r in rows}
    totals = [r["total"] for r in rows if r["total"] is not None]
    chk_cov = sum(1 for r in rows if r["check"] > 0)
    h = [
        "<h2 id='class'>全体</h2>",
        "<div class='cards'>",
        f"<div class='card'><div class='n'>{len(students)}</div><div class='k'>参与学生</div></div>",
        f"<div class='card'><div class='n'>{n_attempts}</div><div class='k'>作答（题·人）</div></div>",
        f"<div class='card'><div class='n'>{n_sub}</div><div class='k'>已提交</div></div>",
        f"<div class='card'><div class='n'>{n_sub / n_attempts * 100:.0f}%</div><div class='k'>提交率</div></div>",
        f"<div class='card'><div class='n'>{_avg(totals)}</div><div class='k'>平均总分 /10</div></div>",
        f"<div class='card'><div class='n'>{chk_cov / n_attempts * 100:.0f}%</div><div class='k'>跑过校验的作答</div></div>",
        "</div>",
    ]

    # 逐题
    by_q: dict[str, list[dict]] = {}
    for r in rows:
        by_q.setdefault(r["question_id"], []).append(r)
    h.append("<h3>每题</h3><table><thead><tr><th>题号</th><th>标题</th><th class='num'>做的人</th>"
             "<th class='num'>提交</th><th class='num'>锚点 /4</th><th class='num'>作答 /3</th>"
             "<th class='num'>交互 /3</th><th class='num'>平均提问</th><th class='num'>平均校验</th></tr></thead><tbody>")
    for qid, rs in by_q.items():
        code = rs[0].get("code") or qid
        title = (rs[0].get("title") or "")[:26]
        h.append(f"<tr><td>{esc(code)}</td><td>{esc(title)}</td><td class='num'>{len(rs)}</td>"
                 f"<td class='num'>{sum(1 for r in rs if r['submitted'])}</td>"
                 f"<td class='num'>{_avg([r['anchor'] for r in rs])}</td>"
                 f"<td class='num'>{_avg([r['answer'] for r in rs])}</td>"
                 f"<td class='num'>{_avg([r['interaction'] for r in rs])}</td>"
                 f"<td class='num'>{_avg([r['ask'] for r in rs])}</td>"
                 f"<td class='num'>{_avg([r['check'] for r in rs])}</td></tr>")
    h.append("</tbody></table>")

    # 分布
    h.append("<h3>提问轮数（每个作答）</h3>" + hist(
        [r["ask"] for r in rows],
        [("0 次", 0, 1), ("1–2 次", 1, 3), ("3–5 次", 3, 6), ("6 次以上", 6, None)]))
    h.append("<h3>校验次数（每个作答）</h3>" + hist(
        [r["check"] for r in rows], [("0 次", 0, 1), ("1–2 次", 1, 3), ("3 次以上", 3, None)]))
    h.append("<h3>用时（到提交或最后一次操作，分钟；跨天的不算）</h3>" + hist(
        [r["minutes"] for r in rows if not r["cross_day"]],
        [("10 以内", 0, 10), ("10–30", 10, 30), ("30–60", 30, 60), ("60 以上", 60, None)]))

    # 待关注
    not_sub = [r for r in rows if not r["submitted"]]
    no_ask = [r for r in rows if r["submitted"] and r["ask"] == 0]
    ask_no_sub = [r for r in rows if (not r["submitted"]) and r["ask"] >= 3]
    h.append("<h3>值得看一眼</h3><table><thead><tr><th>情况</th><th class='num'>数量</th><th>是谁</th></tr></thead><tbody>")

    def who(items, n=12):
        s = "、".join(sorted({(x.get('external_id') or '?') for x in items})[:n])
        return s + ("…" if len(items) > n else "")

    h.append(f"<tr><td>进了题但没提交</td><td class='num'>{len(not_sub)}</td><td>{esc(who(not_sub)) or '—'}</td></tr>")
    h.append(f"<tr><td>交了但一次没问</td><td class='num'>{len(no_ask)}</td><td>{esc(who(no_ask)) or '—'}</td></tr>")
    h.append(f"<tr><td>问了 3 轮以上还是没交</td><td class='num'>{len(ask_no_sub)}</td>"
             f"<td>{esc(who(ask_no_sub)) or '—'}</td></tr>")
    h.append("</tbody></table>")
    return "".join(h)


def render_student(sid: str, rows: list[dict], d: dict, auto: bool) -> str:
    mine = [r for r in rows if (r.get("external_id") or "") == sid or r["student_id"] == sid]
    if not mine:
        return f"<h2 id='student'>{esc(sid)}</h2><div class='empty'>这次作业里没有这个学生的数据。</div>"
    head = mine[0]
    ask = sum(r["ask"] for r in mine)
    chk = sum(r["check"] for r in mine)
    subs = sum(1 for r in mine if r["submitted"])
    mins = sum(r["minutes"] for r in mine if not r["cross_day"])
    note = "（没指定学生，自动选了提问最多的一位）" if auto else ""
    h = [f"<h2 id='student'>{esc(sid)}{esc(' ' + (head.get('name') or ''))}"
         f"<span class='sub'> {note}</span></h2>",
         "<div class='cards'>",
         f"<div class='card'><div class='n'>{len(mine)}</div><div class='k'>作答</div></div>",
         f"<div class='card'><div class='n'>{subs}</div><div class='k'>已提交</div></div>",
         f"<div class='card'><div class='n'>{ask}</div><div class='k'>提问轮数</div></div>",
         f"<div class='card'><div class='n'>{chk}</div><div class='k'>校验次数</div></div>",
         f"<div class='card'><div class='n'>{mins:.0f}</div><div class='k'>总用时（分钟，不含跨天）</div></div>",
         "</div>",
         "<h3>每题</h3><table><thead><tr><th>题号</th><th>状态</th><th class='num'>提问</th>"
         "<th class='num'>校验</th><th class='num'>改稿</th><th class='num'>用时</th>"
         "<th class='num'>锚点 /4</th><th class='num'>作答 /3</th><th class='num'>交互 /3</th></tr></thead><tbody>"]
    for r in mine:
        st = "已提交" if r["submitted"] else ("草稿" if r["ask"] or r["edits"] else "刚打开")
        h.append(f"<tr><td>{esc(r.get('code') or '')}</td><td>{st}</td>"
                 f"<td class='num'>{r['ask']}</td><td class='num'>{r['check']}"
                 f"<span class='muted'>/{r['checks_total']}</span></td>"
                 f"<td class='num'>{r['edits']}</td><td class='num'>{_dur(r)}</td>"
                 f"<td class='num'>{'—' if r['anchor'] is None else round(r['anchor'], 1)}</td>"
                 f"<td class='num'>{'—' if r['answer'] is None else round(r['answer'], 1)}</td>"
                 f"<td class='num'>{'—' if r['interaction'] is None else round(r['interaction'], 1)}</td></tr>")
    h.append("</tbody></table>")

    # 时间线
    ids = {r["id"] for r in mine}
    h.append("<h3>时间线</h3><ul class='timeline'>")
    for r in mine:
        items = [(r["started_at"], "打开 " + (r.get("code") or "") + "（" + (r.get("title") or "")[:18] + "）")]
        for m in d["users"]:
            if m["attempt_id"] == r["id"]:
                items.append((m["ts"], "问：" + (m["content"] or "").replace("\n", " ")[:48]))
        for c in d.get("check_rows") or []:
            if c["attempt_id"] == r["id"]:
                mark = "对上了" if c["ok"] == 1 else ("没过" if c["ok"] == 0 else "待复核")
                items.append((c["ts"], "校验 " + str(c["check_id"]) + "：" + mark))
        if r["submitted"]:
            items.append((r["submitted_at"], "提交"))
        for ts, text in sorted(items, key=lambda x: x[0]):
            h.append(f"<li><span class='t'>{_fmt_ts(ts)}</span>{esc(text)}</li>")
    h.append("</ul>")

    # 对话：问题 + 助教那一段的头两行
    asks = [m for m in d["msgs"] if m["attempt_id"] in ids and m["role"] == "user"]
    if asks:
        by_key = {(m["attempt_id"], m["seq"]): m for m in d["msgs"]}
        h.append("<h3>他问了什么，助教怎么答的</h3><div class='qa'>")
        for m in asks:
            rep = by_key.get((m["attempt_id"], m["seq"] + 1))
            body = ""
            if rep and rep["role"] == "assistant":
                flat = " ".join((rep["content"] or "").split())
                flat = clean_md(flat)
                body = f"<div class='rep'>{esc(flat[:160])}{'…' if len(flat) > 160 else ''}</div>"
            h.append(f"<div class='q'><div class='ask'>{_fmt_ts(m['ts'])} · {esc(m['content'][:120])}</div>"
                     f"{body}</div>")
        h.append("</div>")
    return "".join(h)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="", help="快照里的 question_bank.db（默认 data/trial 下最新）")
    ap.add_argument("--baseline", default="", help="基线库（默认 baseline-* 里最新）")
    ap.add_argument("--student", default="", help="学号，逗号分隔；不给就选提问最多的一位")
    ap.add_argument("--assignment", default="", help="只看某次作业")
    ap.add_argument("--out", default="", help="输出的 html 路径")
    args = ap.parse_args()

    db = Path(args.db) if args.db else _latest_snapshot()
    if not db or not db.exists():
        print("找不到快照库：先用 scripts/pull_remote_data.py 拉一次，或 --db 指定", file=sys.stderr)
        return 2
    baseline = Path(args.baseline) if args.baseline else _latest_baseline()

    d = load(db)
    old = ids_in(baseline) if baseline else set()
    rows = enrich(d)
    if args.assignment:
        rows = [r for r in rows if r.get("assignment_id") == args.assignment]
    new_rows = [r for r in rows if r["id"] not in old]

    meta = {"db": str(db), "baseline": str(baseline) if baseline else "",
            "old": len(old), "new": len(new_rows), "all": len(rows)}

    # 学生
    students = sorted({r.get("external_id") or r["student_id"] for r in new_rows})
    if args.student:
        picks = [s.strip() for s in args.student.split(",") if s.strip()]
        auto = False
    else:
        best = max(new_rows, key=lambda r: r["ask"], default=None)
        picks = [best.get("external_id") or best["student_id"]] if best else []
        auto = True

    parts = [
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>试用数据 · {esc(db.parent.name)}</title><style>{CSS}</style></head><body><div class='wrap'>",
        "<h1>试用数据</h1>",
        f"<p class='sub'>数据源：{esc(db)}　生成于 {datetime.now().strftime('%Y-%m-%d %H:%M')}</p>",
        f"<p class='sub'>基线：{esc(baseline.parent.name if baseline else '（没有基线，全部算新增）')}"
        f"　新增作答 {meta['new']} 份（库里共 {meta['all']} 份）</p>",
    ]
    if not new_rows:
        parts.append("<div class='empty'>这次没有新增数据（相对基线）。</div>")
    else:
        parts.append(render_class(new_rows, meta))
        for sid in picks:
            parts.append(render_student(sid, new_rows, d, auto))
    parts.append("</div></body></html>")

    out = Path(args.out) if args.out else (TRIAL / "reports" /
                                           f"{datetime.now().strftime('%Y%m%d-%H%M')}-{db.parent.name}.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(parts), encoding="utf-8")

    # 命令行摘要
    print(f"库：{db}")
    print(f"基线新增作答：{meta['new']} 份，学生 {len(students)} 人")
    for r in new_rows:
        print(f"  {r.get('external_id') or '?'} · {r.get('code') or ''} · "
              f"{'已交' if r['submitted'] else '未交'} · 问 {r['ask']} · 校验 {r['check']}"
              f" · {r['minutes']:.0f} 分钟")
    print(f"\n报告：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
