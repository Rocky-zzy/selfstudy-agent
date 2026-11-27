# -*- coding: utf-8 -*-
"""三步校验链路的自检：临时给 P1 配一条校验 → 跑错一次、对一次 → 核对库与教师页 → 还原配置。

用法：python scripts/smoke_checks.py（需要平台已在 5055 运行）
退出码 0 = 全过。
"""
from __future__ import annotations

import http.cookiejar
import json
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:5055"
DB = ROOT / "data" / "question_bank.db"

DEMO = [{"id": "c1", "kind": "substitute", "title": "代入验证原像",
         "prompt": "把你选的输入代进去，看 Wx 等不等于 (1,2)",
         "inputs": [{"key": "x", "type": "vector", "dim": 3, "label": "x"}],
         "evaluator": {"name": "matvec", "params": {"W": [[1, 2, 3], [2, 4, 6]], "y": [1, 2]}}}]

ok_all = True


def check(label: str, cond: bool, extra: str = "") -> None:
    global ok_all
    ok_all = ok_all and bool(cond)
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra else ""))


def main() -> int:
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    qid = c.execute("select id from questions where code='P1'").fetchone()[0]
    before = c.execute("select checks from questions where code='P1'").fetchone()[0]
    c.close()

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    tjar = http.cookiejar.CookieJar()
    topener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(tjar))

    def login_student():
        sid = "6%07d" % (int(time.time()) % 10_000_000)
        body = urllib.parse.urlencode({"student_id": sid}).encode("utf-8")
        req = urllib.request.Request(BASE + "/login/student", data=body,
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        with opener.open(req, timeout=30):
            pass

    def login_teacher():
        body = urllib.parse.urlencode({"username": "teacher1", "password": "12345678"}).encode("utf-8")
        req = urllib.request.Request(BASE + "/login/teacher", data=body,
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        with topener.open(req, timeout=30):
            pass

    def post(path, data):
        req = urllib.request.Request(BASE + path, data=json.dumps(data).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))

    try:
        c = sqlite3.connect(DB)
        c.execute("update questions set checks=? where code='P1'",
                  (json.dumps(DEMO, ensure_ascii=False),))
        c.commit(); c.close()

        login_student()
        boot = post("/api/attempt", {"assignment_id": "asg_l01_l02_01", "question_id": qid})
        check("开题", boot.get("ok") is True)
        aid = boot["attempt"]["id"]
        check("开题时没有历史校验", boot.get("checks") == {}, str(boot.get("checks")))

        r1 = post(f"/api/attempts/{aid}/check/c1", {"inputs": {"x": [1, 1, 0]}, "anchors": {}})
        check("错的输入被判错", r1.get("result", {}).get("ok") is False, r1.get("result", {}).get("detail", ""))
        r2 = post(f"/api/attempts/{aid}/check/c1", {"inputs": {"x": [1, 0, 0]}, "anchors": {}})
        check("对的输入被判对", r2.get("result", {}).get("ok") is True, r2.get("result", {}).get("detail", ""))
        check("重试计数 = 2", r2.get("runs") == 2, str(r2.get("runs")))

        c = sqlite3.connect(DB)
        rows = c.execute("select ok from check_runs where attempt_id=? order by id", (aid,)).fetchall()
        c.close()
        check("库里两行都留着", [r[0] for r in rows] == [0, 1], str([r[0] for r in rows]))

        login_teacher()
        page = topener.open(f"{BASE}/submissions/{aid}", timeout=30).read().decode("utf-8")
        check("教师页有三步校验块", "三步校验" in page)
        check("教师页有运行次数", "2 次运行" in page)
    finally:
        c = sqlite3.connect(DB)
        c.execute("update questions set checks=? where code='P1'", (before,))
        c.commit(); c.close()

    print("\nRESULT:", "ALL PASS" if ok_all else "FAILED")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
