# -*- coding: utf-8 -*-
"""题目库自检：页面 + AI 出题（stub）+ 保存/启用/删除。"""
from __future__ import annotations

import html as html_lib
import io
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
# The smoke suite creates and edits synthetic homework. Never use the application DB.
work = APP_DIR.parent / "work"
work.mkdir(exist_ok=True)
fixture = Path(tempfile.mkdtemp(prefix="smoke-", dir=work))
os.environ.update(MATH_DATA=str(fixture), MATH_DB=str(fixture / "question_bank.db"),
                  MATH_GRADING_WORKER="0", MATH_AI="stub", MATH_STUDENT_DEMO="1",
                  MATH_BOOTSTRAP_TEACHER_PASSWORD="12345678", MATH_URL_PREFIX="")


from i18n import EN, t as T   # noqa: E402  界面语言：断言跟着当前语言走
import ai_presets        # noqa: E402
import app as A          # noqa: E402
import pipeline          # noqa: E402
import store             # noqa: E402
import work_store        # noqa: E402

FAIL: list[str] = []


def check(label: str, cond: bool, detail: str = "") -> None:
    print(("  ✓ " if cond else "  ✗ ") + label + (("  [" + detail + "]") if detail and not cond else ""))
    if not cond:
        FAIL.append(label)


def main() -> int:
    A.app.config.update(TESTING=True)
    c = A.app.test_client()
    tc = A.app.test_client()          # 教师端
    sc = A.app.test_client()          # 学生端
    sc2 = A.app.test_client()         # 另一个学生，用来验作答归属

    print("== 0. 登录与角色边界 ==")
    r = c.get("/")
    check("未登录访问首页 → 登录页", r.status_code == 302
          and "/login" in (r.headers.get("Location") or ""), str(r.status_code))
    r = c.get("/login")
    body = r.get_data(as_text=True)
    check("登录页 200", r.status_code == 200)
    check("登录页可选学生 / 老师", "login-tab" in body and T("学生登录") in body)
    r = c.post("/api/attempt", json={})
    check("未登录 API → 401 JSON", r.status_code == 401 and (r.get_json() or {}).get("need_login"))
    r = c.post("/login/student", data={"student_id": "1234567"})
    check("7 位学号被拒", r.status_code == 400)
    r = c.post("/login/teacher", data={"username": "teacher1", "password": "wrong"})
    check("教师错误密码被拒", r.status_code == 401)
    r = tc.post("/login/teacher", data={"username": "teacher1", "password": "12345678"})
    check("teacher1 登录成功", r.status_code == 302, str(r.status_code))
    check("教师界面语言切换", tc.post("/teacher/language", json={"language": "en" if EN else "zh"}).status_code == 204)
    sid8 = "9%07d" % (int(time.time()) % 10_000_000)
    r = sc.post("/login/student", data={"student_id": sid8})
    check("8 位学号登录成功", r.status_code == 302, str(r.status_code))
    sid8_2 = "8%07d" % (int(time.time()) % 10_000_000)
    r = sc2.post("/login/student", data={"student_id": sid8_2})
    check("第二个学生登录成功", r.status_code == 302)
    r = sc.get("/grading")
    check("学生打不开教师批改页（404）", r.status_code == 404, str(r.status_code))
    r = sc.post("/api/gen/draft", json={})
    check("学生调不了出题 API", r.status_code == 403, str(r.status_code))
    q0 = store.list_by_chapter("L01")[0]
    r = tc.post("/api/attempt", json={"question_id": q0["id"]})
    tj = r.get_json() or {}
    tryout_aid = (tj.get("attempt") or {}).get("id", "")
    check("教师试做接口进入沙盒", r.status_code == 200 and tj.get("tryout") and tryout_aid, str(tj))
    if tryout_aid:
        r = sc.post("/api/attempts/" + tryout_aid + "/save", json={"text": "x"})
        check("学生不能访问教师试做", r.status_code == 404, str(r.status_code))
        cdb = work_store.conn()
        cdb.execute("DELETE FROM attempts WHERE id=?", (tryout_aid,))
        cdb.commit()
        cdb.close()
    r = tc.post("/api/student/ai", json={})
    check("教师调不了学生 AI API", r.status_code == 403, str(r.status_code))
    r = sc2.post("/api/attempt", json={"question_id": q0["id"]})
    other_aid = ((r.get_json() or {}).get("attempt") or {}).get("id", "")
    r = sc.post("/api/attempts/" + other_aid + "/save", json={"text": "越权"})
    check("学生打不开别人的作答", r.status_code == 404 and other_aid, str(r.status_code))
    r = tc.get("/mode/student")
    check("旧角色切换入口已删除", r.status_code == 404)
    r = tc.get("/dev/as/" + sid8)
    check("旧开发者冒充入口已删除", r.status_code == 404)

    print("== 1. health ==")
    h = c.get("/api/health").get_json()
    check("九讲 + 综合都在", h["chapters"] == ["L01", "L02", "L03", "L04", "L05", "L06",
                                      "L07", "L08", "L09", "MIX"], str(h))
    check("有题目（种子）", sum(v["total"] for v in h["questions"].values()) >= 6, str(h["questions"]))

    print("== 2. 首页 / 章节页 ==")
    r = tc.get("/")
    check("教师首页有章节卡", r.status_code == 200 and "L01" in r.get_data(as_text=True))
    r = sc.get("/")
    check("学生首页是学习路径", r.status_code == 200 and "student-home" in r.get_data(as_text=True) and "chapter-path" in r.get_data(as_text=True))
    check("两边导航不出现角色切换", "教师版" not in r.get_data(as_text=True)
          and "学生版" not in r.get_data(as_text=True))
    for code in ("L01", "L04", "L06", "L09", "MIX"):
        r = tc.get("/chapters/" + code)
        check(code + " 章节页 200", r.status_code == 200)

    print("== 2a. 作答页不下发判定参数 ==")
    q_work = next((x for x in store.list_by_chapter("L01") if x.get("checks")), None)
    if q_work:
        r = sc.get("/q/" + q_work["id"])
        raw = r.get_data(as_text=True)
        check("作答页 200", r.status_code == 200)
        ma = re.search(r'data-anchors="([^"]*)"', raw)
        mc = re.search(r'data-checks="([^"]*)"', raw)
        anchors = json.loads(html_lib.unescape(ma.group(1))) if ma else []
        checks = json.loads(html_lib.unescape(mc.group(1))) if mc else []
        check("作答页仍带锚点 label/hint",
              bool(anchors) and all({"key", "type", "label"} <= set(a) for a in anchors)
              and any(a.get("hint") for a in anchors))
        check("作答页仍带校验 prompt", bool(checks) and all({"id", "prompt"} <= set(c) for c in checks))
        check("作答页不夹带判定参数",
              all(not ({"reference", "validator"} & set(a)) for a in anchors)
              and all(not ({"evaluator", "reference_inputs"} & set(c)) for c in checks))

    print("== 2a2. 学生自接模型预设 ==")
    check("预设只有四家", [p["id"] for p in ai_presets.PROVIDERS]
          == ["deepseek", "kimi", "qwen", "openai"], str([p["id"] for p in ai_presets.PROVIDERS]))
    preset_bad = ai_presets.validate()
    check("预设数据自检", not preset_bad, "；".join(preset_bad))
    stu = work_store.ensure_student(sid8)
    sid = stu["id"]
    r = sc.get("/student/ai")
    body = r.get_data(as_text=True)
    check("我的 AI 页 200", r.status_code == 200)
    check("四张服务商卡 + 自定义", body.count("data-preset=") == 5, str(body.count("data-preset=")))
    for pid in ("deepseek", "kimi", "qwen", "openai", "custom"):
        check(pid + " 卡在", f'data-preset="{pid}"' in body)
    old = ("zhipu", "siliconflow", "ark", "minimax", "hunyuan",
           "anthropic", "gemini", "openrouter")
    check("不再有旧预设", not any(f'data-preset="{x}"' in body for x in old))
    r = sc.post("/api/student/ai", json={
        "base_url": "https://api.deepseek.com/v1", "api_key": "sk-smoke-1234",
        "model": "deepseek-flash", "gen_model": "deepseek-flash",
        "review_model": "deepseek-flash"})
    check("保存 DeepSeek 预设", r.status_code == 200 and (r.get_json() or {}).get("ok"), str(r.get_json()))
    cfg = work_store.get_ai(sid) if sid else {}
    check("配置落到 student_ai",
          cfg.get("base_url") == "https://api.deepseek.com/v1"
          and cfg.get("api_key") == "sk-smoke-1234", str(cfg))
    r = sc.get("/student/ai")
    body = r.get_data(as_text=True)
    check("页面只显示掩码", "••••1234" in body and "sk-smoke-1234" not in body)
    r = sc.post("/api/student/ai", json={
        "base_url": "https://api.moonshot.cn/v1", "api_key": "",
        "model": "kimi-k2-0905-preview"})
    check("换服务商必须重填 Key",
          r.status_code == 400
          and (r.get_json() or {}).get("error") == T("换了接口地址，请重新填写密钥"),
          str(r.get_json()))
    r = sc.post("/api/student/ai", json={"clear": True})
    check("清空回平台", r.status_code == 200 and not work_store.get_ai(sid))

    print("== 2b. 作业 ==")
    test_qid = store.list_by_chapter("L02")[0]["id"]
    store.save_assignment("smoke", "Homework 1", [(test_qid, "required")], seq=0)
    assigns = [a for a in store.list_assignments() if a["id"] == "smoke"]
    check("有一份作业", len(assigns) >= 1, str(len(assigns)))
    if assigns:
        a = assigns[0]
        r = sc.get("/assignments/" + a["id"])
        body = r.get_data(as_text=True)
        check("作业页 200", r.status_code == 200)
        check("作业页含题", a["count"] >= 1, str(a["count"]))
        check("作业页不含评分依据", T("评分依据") not in body)
        r = tc.get("/grading")
        check("批改入口 200", r.status_code == 200)
        r = tc.get("/grading/" + a["id"])
        check("批改列表 200", r.status_code == 200)
        check("批改列表有复核列", T("复核") in r.get_data(as_text=True))
        qs = store.assignment_questions(a["id"])
        check("作业题目齐全", len(qs) == a["count"])

    print("== 3. 题目页 ==")
    qs = store.list_by_chapter("L02")
    check("L02 有题", len(qs) >= 1, str(len(qs)))
    # 对照页：左右两栏都在
    r = tc.get("/questions/" + qs[0]["id"])
    body = r.get_data(as_text=True)
    check("对照页 200", r.status_code == 200)
    check("对照页含学生栏", T("学生视图") in body and T("交付") in body)
    check("对照页含教师栏及实际评分表", "compare-label" in body and "actual-rubric" in body)
    check("对照页含标准解答", T("标准解答") in body)
    # 纯学生页：不能出现教师内容
    r = tc.get("/questions/" + qs[0]["id"] + "/student")
    sbody = r.get_data(as_text=True)
    check("学生视图 200", r.status_code == 200)
    check("学生视图不含评分依据", "actual-rubric" not in sbody and T("评分依据") not in sbody)
    check("学生视图不含标准解答", T("标准解答") not in sbody)
    check("学生视图含题面与交付", T("题面") in sbody and T("交付") in sbody)
    # 纯教师页
    r = tc.get("/questions/" + qs[0]["id"] + "/teacher")
    tbody = r.get_data(as_text=True)
    check("教师视图 200", r.status_code == 200)
    check("教师视图含评分依据", "actual-rubric" in tbody)
    check("教师视图含标准解答", T("标准解答") in tbody)

    print("== 4. 出题页 ==")
    r = tc.get("/generate")
    check("出题页 200", r.status_code == 200)
    body = r.get_data(as_text=True)
    check("出题页有表单", "gen-form" in body)
    for code in ("L04", "L05", "L06"):
        check("出题向导可选 " + code, f'value="{code}"' in body)
    r = tc.get("/generate?chapter=L04")
    check("出题页可按章节预选", r.status_code == 200
          and 'id="gen-preselect" type="application/json">"L04"<' in r.get_data(as_text=True))
    r = tc.get("/")
    _home = r.get_data(as_text=True)
    check("教师主页有课程章节和教学工具", "teach-chapters" in _home and "teach-tools" in _home and "/chapters/L01" in _home)

    print("== 4a. 出题编辑器 / 锚点同步 ==")
    r = tc.post("/api/gen/render", json={"texts": ["**bold** $a^2$"]})
    hs = (r.get_json() or {}).get("htmls") or []
    check("出题预览接口返回 HTML", r.status_code == 200 and hs and "<strong>bold</strong>" in hs[0], str(r.status_code))
    _a = [{"key": "k1", "type": "matrix", "label": "x", "hint": "",
           "validator": {"name": "matrix_equal", "params": {"expected": [[1, 2], [3, 4]]}},
           "reference": [[1, 2], [3, 4]]}]
    pipeline.normalize_anchors(_a)
    check("锚点矩阵形状自动补齐", _a[0].get("rows") == 2 and _a[0].get("cols") == 2, str(_a[0]))
    _old = "给定矩阵 A=[[1,2],[3,4]]，请判断它是否可逆并说明理由。"
    check("题面轻改写→minor", pipeline.statement_change_kind(_old, _old.replace("请判断它是否可逆", "请判断该矩阵是否可逆")) == "minor")
    check("题面改数值→major", pipeline.statement_change_kind(_old, _old.replace("[[1,2],[3,4]]", "[[1,2],[3,5]]")) == "major")

    print("== 4a2. 助教问答限制 ==")
    check("助教 15 轮硬上限", A.ASK_LIMIT == 15 and A.ASK_WARN_AT == 10)
    check("助教约束保留离题处理，轮数由页面显示", "redirect" in A.ai_helper.SYSTEM
          and "提醒剩余轮数" in A.ai_helper.SYSTEM)
    _h = [{"role": "user" if i % 2 == 0 else "assistant", "content": "m%d" % i} for i in range(14)]
    _ctx = A.ai_helper.build_context({"statement": "题面", "delivery": "", "anchors": []},
                                     "", {}, _h)
    check("助教上下文只带最近 10 条消息", "m4" in _ctx and "m0" not in _ctx)
    check("助教上下文不带轮数进度", "第 10 / 15 轮" not in _ctx)

    print("== 4b. 草稿暂存 / 续出 ==")
    check("出题页有「继续上次」容器", 'id="gen-drafts"' in body)
    check("出题页有「暂存并返回」按钮", 'id="gen-stash"' in body)
    q_smoke = {"title": "自检草稿：续出", "statement": "这是一段自检用的题面。",
               "solution": "", "delivery": "", "anchors": [], "checks": []}
    did = pipeline.new_draft({"mode": "single", "chapter": "L01", "nodes": ["subspace"],
                              "intent": "自检续出", "rules": [], "lang": "zh",
                              "question": q_smoke})
    r = tc.get("/api/gen/drafts")
    js = r.get_json() or {}
    check("草稿列表包含新草稿", any(x.get("id") == did for x in js.get("drafts") or []))
    r = tc.get("/api/gen/draft/" + did + "/resume")
    jr = r.get_json() or {}
    check("续出接口 200 且返回题面", r.status_code == 200 and jr.get("id") == did
          and (jr.get("question") or {}).get("statement") == "这是一段自检用的题面。")
    check("续出阶段为 A（题面）", jr.get("stage") == "A", str(jr.get("stage")))
    check("续出返回原表单输入", (jr.get("brief") or {}).get("nodes") == ["subspace"])

    q_c = dict(q_smoke)
    q_c["anchors"] = [{"key": "k1", "type": "number", "label": "自检数", "hint": "1",
                       "validator": {"name": "number_in_range", "params": {"min": 1, "max": 1}}}]
    q_c["checks"] = []
    did_c = pipeline.new_draft({"mode": "single", "chapter": "L01", "nodes": ["subspace"],
                                "intent": "自检续出 C", "rules": [], "lang": "zh",
                                "question": q_c})
    r = tc.get("/api/gen/draft/" + did_c + "/resume")
    jc = r.get_json() or {}
    check("续出阶段为 C（校验）", r.status_code == 200 and jc.get("stage") == "C", str(r.status_code))

    r = tc.post("/api/gen/draft/" + did + "/close")
    check("结束草稿成功", r.status_code == 200 and (r.get_json() or {}).get("ok"))
    r = tc.get("/api/gen/drafts")
    check("结束后不在续出列表",
          all(x.get("id") != did for x in (r.get_json() or {}).get("drafts") or []))
    r = tc.get("/api/gen/draft/" + did + "/resume")
    check("结束后不能再续出（410）", r.status_code == 410, str(r.status_code))
    print("== 5. 分步出题接口（不调模型，只验参数与状态） ==")
    r = tc.post("/api/gen/draft", json={"chapter": "L02", "nodes": [], "intent": "随便"})
    check("没勾知识点 → 400", r.status_code == 400, str(r.status_code))
    r = tc.post("/api/gen/draft", json={"chapter": "L02", "nodes": ["norm"], "intent": ""})
    check("没写意图 → 400", r.status_code == 400, str(r.status_code))
    r = tc.post("/api/gen/draft/dNOTEXIST/anchors")
    check("草稿不存在 → 404", r.status_code == 404, str(r.status_code))
    r = tc.post("/api/gen/draft/dNOTEXIST/save")
    check("保存不存在的草稿 → 404", r.status_code == 404, str(r.status_code))

    print("== 6. 保存草稿 → 启用 → 删除 ==")
    draft = {"title": "测试题：自检用草稿", "statement": "设 $A$ 给定，请说明它是否正定。",
             "delivery": "提交结论与依据。", "requirements": ["结论", "依据"],
             "design": {"judgment": "过程", "cognitive": "分析"}}
    r = tc.post("/api/questions", json={"chapter": "L02", "question": draft,
                                       "source": "ai", "model": "self-test"})
    j2 = r.get_json()
    check("保存成功", r.status_code == 200 and j2.get("id"), str(j2))
    qid = j2["id"]
    check("库里有这道题", store.get(qid) is not None)
    r = tc.post("/api/questions/" + qid + "/status", json={"status": "active"})
    check("未审核草稿不能直接启用", r.status_code == 422 and store.get(qid)["status"] == "draft")
    r = tc.post("/api/questions/" + qid + "/delete")
    check("删除成功", r.status_code == 200 and store.get(qid) is None)

    print("== 7. 手动新建 ==")
    r = tc.post("/questions/new", data={"chapter": "L01", "title": "测试题：手动录入",
                                       "statement": "这是一道手动录入的题。", "requirements": "结论\n理由"},
               follow_redirects=False)
    check("手动新建成功", r.status_code in (302, 303), str(r.status_code))

    print("== 8. 设计文档入口已下线 ==")
    r = tc.get("/docs")
    check("文档页已删除（404）", r.status_code == 404, str(r.status_code))

    print()
    if FAIL:
        print("✗ 失败：" + "；".join(FAIL))
        return 1
    print("✓ 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
