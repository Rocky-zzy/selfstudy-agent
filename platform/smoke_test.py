# -*- coding: utf-8 -*-
"""题目库自检：页面 + AI 出题（stub）+ 保存/启用/删除。"""
from __future__ import annotations

import io
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))

import app as A          # noqa: E402
import store             # noqa: E402

FAIL: list[str] = []


def check(label: str, cond: bool, detail: str = "") -> None:
    print(("  ✓ " if cond else "  ✗ ") + label + (("  [" + detail + "]") if detail and not cond else ""))
    if not cond:
        FAIL.append(label)


def main() -> int:
    A.app.config.update(TESTING=True)
    c = A.app.test_client()

    print("== 1. health ==")
    h = c.get("/api/health").get_json()
    check("三章都在", h["chapters"] == ["L01", "L02", "L03"], str(h))
    check("有题目（种子）", sum(v["total"] for v in h["questions"].values()) >= 6, str(h["questions"]))

    print("== 2. 首页 / 章节页 ==")
    r = c.get("/")
    check("首页 200", r.status_code == 200)
    check("首页有章节卡", "L01" in r.get_data(as_text=True))
    for code in ("L01", "L02", "L03"):
        r = c.get("/chapters/" + code)
        check(code + " 章节页 200", r.status_code == 200)

    print("== 2b. 套题 ==")
    r = c.get("/papers")
    check("套题列表 200", r.status_code == 200)
    paper = store.list_papers()[0] if store.list_papers() else None
    check("有一张套题", paper is not None)
    if paper:
        r = c.get("/papers/" + paper["id"])
        body = r.get_data(as_text=True)
        check("套题学生视图 200", r.status_code == 200)
        check("套题学生视图不含评分依据", "评分依据" not in body)
        check("套题学生视图含题目", "本卷共" in body)
        r = c.get("/papers/" + paper["id"] + "/teacher")
        tbody = r.get_data(as_text=True)
        check("套题教师视图 200", r.status_code == 200)
        check("套题教师视图含评分依据", "评分依据" in tbody)
        check("套题教师视图含标准解答", "标准解答" in tbody)

    print("== 3. 题目页 ==")
    qs = store.list_by_chapter("L02")
    check("L02 有题", len(qs) >= 1, str(len(qs)))
    # 对照页：左右两栏都在
    r = c.get("/questions/" + qs[0]["id"])
    body = r.get_data(as_text=True)
    check("对照页 200", r.status_code == 200)
    check("对照页含学生栏", "学生视图" in body and "交付" in body)
    check("对照页含教师栏", "教师视图" in body and "评分依据" in body)
    check("对照页含标准解答", "标准解答" in body)
    # 纯学生页：不能出现教师内容
    r = c.get("/questions/" + qs[0]["id"] + "/student")
    sbody = r.get_data(as_text=True)
    check("学生视图 200", r.status_code == 200)
    check("学生视图不含评分依据", "评分依据" not in sbody)
    check("学生视图不含标准解答", "标准解答" not in sbody)
    check("学生视图含题面与交付", "题面" in sbody and "交付" in sbody)
    # 纯教师页
    r = c.get("/questions/" + qs[0]["id"] + "/teacher")
    tbody = r.get_data(as_text=True)
    check("教师视图 200", r.status_code == 200)
    check("教师视图含评分依据", "评分依据" in tbody)
    check("教师视图含标准解答", "标准解答" in tbody)

    print("== 4. 出题页 ==")
    r = c.get("/generate")
    check("出题页 200", r.status_code == 200)
    check("出题页有表单", "gen-form" in r.get_data(as_text=True))

    print("== 5. AI 生成（无 key → stub） ==")
    r = c.post("/api/generate", json={"chapter": "L02", "topic": "正定矩阵与夹角",
                                      "difficulty": "偏难", "judgment": "过程", "cognitive": "评价"})
    j = r.get_json()
    check("生成 200", r.status_code == 200, str(r.status_code))
    # 有 API key 时会真的调用模型；没有则是 stub。两种都算通过。
    check("返回模型结果或 stub", bool(j.get("model")) or j.get("stub") is True, str(j)[:160])
    check("design 是对象", isinstance(j["question"].get("design"), dict))
    check("有 title / statement", bool(j["question"]["title"]) and bool(j["question"]["statement"]))
    check("有 delivery（学生可见的通用交付）", bool(j["question"].get("delivery")))
    check("有 grading points（教师侧）", len(j["question"]["requirements"]) >= 1)

    print("== 6. 保存草稿 → 启用 → 删除 ==")
    r = c.post("/api/questions", json={"chapter": "L02", "question": j["question"],
                                       "source": "ai", "model": j.get("model") or ""})
    j2 = r.get_json()
    check("保存成功", r.status_code == 200 and j2.get("id"), str(j2))
    qid = j2["id"]
    check("库里有这道题", store.get(qid) is not None)
    r = c.post("/api/questions/" + qid + "/status", json={"status": "active"})
    check("启用成功", r.status_code == 200 and store.get(qid)["status"] == "active")
    r = c.post("/api/questions/" + qid + "/delete")
    check("删除成功", r.status_code == 200 and store.get(qid) is None)

    print("== 7. 手动新建 ==")
    r = c.post("/questions/new", data={"chapter": "L01", "title": "测试题：手动录入",
                                       "statement": "这是一道手动录入的题。", "requirements": "结论\n理由"},
               follow_redirects=False)
    check("手动新建成功", r.status_code in (302, 303), str(r.status_code))

    print("== 8. 文档兜底 ==")
    r = c.get("/docs")
    check("文档页 200", r.status_code == 200)
    r = c.post("/docs", data={})
    check("文档页 POST 也 200", r.status_code == 200)

    # 自清理：删掉自检造的测试题，别污染题库
    for code in ("L01", "L02", "L03"):
        for qq in store.list_by_chapter(code):
            if qq["title"].startswith("测试题"):
                store.delete(qq["id"])

    print()
    if FAIL:
        print("✗ 失败：" + "；".join(FAIL))
        return 1
    print("✓ 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
