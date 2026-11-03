# -*- coding: utf-8 -*-
"""作答层自检：走一遍 学生 → 作答 → 问 AI → 提交 → 落库。"""
from __future__ import annotations

import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:5055"
sys.path.insert(0, "platform")
import work_store  # noqa: E402


def call(path, body=None, cookie=None):
    data = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    if cookie:
        req.add_header("Cookie", cookie)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.loads(r.read().decode("utf-8")), r.headers.get("Set-Cookie")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8")), None


def main() -> int:
    ok = True

    def check(name, cond, extra=""):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name + ("  " + str(extra) if extra else ""))
        if not cond:
            ok = False

    st, j, ck = call("/api/enter", {"external_id": "smoke_%d" % int(time.time())})
    check("enter", st == 200 and j.get("ok"), j.get("student", {}).get("anon"))
    cookie = (ck or "").split(";")[0]

    import store
    q = [x for x in store.paper_questions("paper_l01_l03_01") if x["code"] == "P4"][0]
    st, j, _ = call("/api/attempt", {"paper_id": "paper_l01_l03_01", "question_id": q["id"]}, cookie)
    check("attempt", st == 200 and j.get("ok"))
    aid = j["attempt"]["id"]

    st, j, _ = call("/api/attempts/%s/save" % aid,
                    {"blocks": {"v": 1, "blocks": [{"t": "p", "kids": [
                        {"t": "text", "s": "先取 e=(1,-1)，算 e^T M e。"}]}]},
                     "text": "先取 e=(1,-1)，算 e^T M e。"}, cookie)
    check("save", st == 200 and j.get("snapshot") is not None)

    st, j, _ = call("/api/attempts/%s/ask" % aid,
                    {"message": "我取了 e=(1,-1)，为什么这能说明 rho=1 不行？",
                     "text": "先取 e=(1,-1)，算 e^T M e。", "blocks": {},
                     "anchors": {"k1": [1, -1], "k2": 0.6}}, cookie)
    check("ask", st == 200 and j.get("ok") and j.get("reply"), "st=%s model=%s" % (st, j.get("model")))
    print("   reply:", (j.get("reply") or "")[:120].replace("\n", " "), "| level:", j.get("level"))

    st, j, _ = call("/api/attempts/%s/submit" % aid,
                    {"blocks": {"v": 1, "blocks": []}, "text": "答案",
                     "anchors": {"k1": [1, -1], "k2": 0.6, "k3": [1.789, 1.5]}}, cookie)
    check("submit", st == 200 and j.get("ok"))
    check("verdict ok", all(v.get("ok") is True for v in (j.get("verdict") or {}).values()),
          j.get("verdict"))
    check("no missing", not j.get("missing"), j.get("missing"))

    sub = work_store.get_submission(aid)
    check("db submission", bool(sub) and sub["verdict"])
    msgs = work_store.messages(aid)
    check("db messages", len(msgs) == 2 and msgs[1]["model"] and msgs[1]["level"] is not None,
          [(m["role"], m["model"], m["level"]) for m in msgs])
    c = work_store.conn()
    n_ev = c.execute("SELECT COUNT(*) FROM events WHERE attempt_id=?", (aid,)).fetchone()[0]
    n_sn = c.execute("SELECT COUNT(*) FROM snapshots WHERE attempt_id=?", (aid,)).fetchone()[0]
    c.close()
    check("db events", n_ev >= 4, n_ev)
    check("db snapshots", n_sn >= 3, n_sn)

    st, j, _ = call("/api/attempts/%s/submit" % aid, {"blocks": {}, "text": "x", "anchors": {}}, cookie)
    check("locked", j.get("ok") is False, j.get("error"))
    print("\nRESULT:", "ALL PASS" if ok else "HAS FAILURES")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
