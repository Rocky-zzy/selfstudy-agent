# -*- coding: utf-8 -*-
"""模拟学生跑一遍流程（给子代理做压测用，不是研究数据）。

用法：
  python scripts/sim_student.py --id sim_a1 --code P1 \
      --draft "先写两句" --ask "什么是子空间" --ask "那 x0+U 呢" \
      --anchors '{"k1": [[1,0,0],[3,-1,0]], "k2": "要求 x 属于行空间"}' --submit

  --no-submit 时只存草稿，用来模拟“半途而废”。
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))
import store  # noqa: E402

BASE = "http://127.0.0.1:5055"
JAR = http.cookiejar.CookieJar()
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(JAR))


def post(path, body):
    req = urllib.request.Request(BASE + path,
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    with OPENER.open(req, timeout=180) as r:
        return json.loads(r.read().decode("utf-8")), None


def login(sid):
    data = urllib.parse.urlencode({"student_id": sid}).encode("utf-8")
    req = urllib.request.Request(BASE + "/login/student", data=data,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with OPENER.open(req, timeout=30) as r:
        return r.status


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True, help="8 位学号；脚本会用它登录")
    ap.add_argument("--assignment", default="asg_l01_l02_01")
    ap.add_argument("--code", required=True, help="题目代号，如 P1")
    ap.add_argument("--draft", default="", help="初始草稿")
    ap.add_argument("--ask", action="append", default=[], help="向助教提问，可多次")
    ap.add_argument("--anchors", default="{}", help="锚点值 JSON")
    ap.add_argument("--revise", default="", help="问完之后改出来的第二版稿子")
    ap.add_argument("--check", action="append", default=[],
                    help="跑一条三步校验，格式：c1 '{\"q\": [..]}'，可多次")
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--no-submit", action="store_true")
    args = ap.parse_args()
    if not re.fullmatch(r"[0-9]{8}", args.id):
        print("学号必须是 8 位数字")
        return 2
    login(args.id)

    qs = [q for q in store.assignment_questions(args.assignment) if q["code"] == args.code]
    if not qs:
        print("找不到题目", args.code)
        return 1
    q = qs[0]

    j, _ = post("/api/attempt", {"assignment_id": args.assignment, "question_id": q["id"]})
    aid = j["attempt"]["id"]
    print("attempt:", aid, "| locked:", j["attempt"]["locked"])

    text = args.draft
    if text:
        blocks = {"v": 1, "blocks": [{"t": "p", "kids": [{"t": "text", "s": text}]}]}
        post("/api/attempts/%s/save" % aid, {"blocks": blocks, "text": text, "kind": "auto"})

    for qmsg in args.ask:
        res, _ = post("/api/attempts/%s/ask" % aid,
                      {"message": qmsg, "text": text, "anchors": json.loads(args.anchors)})
        print("Q:", qmsg)
        print("A(L%s):" % res.get("level"), (res.get("reply") or "")[:160].replace("\n", " "))

    if args.revise:
        text = args.revise
        blocks = {"v": 1, "blocks": [{"t": "p", "kids": [{"t": "text", "s": text}]}]}
        post("/api/attempts/%s/save" % aid, {"blocks": blocks, "text": text, "kind": "auto"})
        print("改写后存稿，长度", len(text))

    for spec in args.check:
        cid, _, payload = spec.partition(" ")
        try:
            inputs = json.loads(payload or "{}")
        except Exception:
            print("校验参数不是 JSON：", spec)
            continue
        res, _ = post("/api/attempts/%s/check/%s" % (aid, cid),
                      {"inputs": inputs, "anchors": json.loads(args.anchors)})
        print("check", cid, "->", res.get("result"), "| 第", res.get("runs"), "次")

    if args.submit and not args.no_submit:
        blocks = {"v": 1, "blocks": [{"t": "p", "kids": [{"t": "text", "s": text}]}]}
        res, _ = post("/api/attempts/%s/submit" % aid,
                      {"blocks": blocks, "text": text, "anchors": json.loads(args.anchors)})
        print("submit:", res.get("ok"), "| missing:", res.get("missing"))
    else:
        print("(未提交，只存了草稿)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
