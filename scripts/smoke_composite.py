# -*- coding: utf-8 -*-
"""综合题（跨讲）自检：不调用模型，验证闸门与页面接线。

用法：
    python scripts/smoke_composite.py          # 只跑结构与接线检查（秒级）
    python scripts/smoke_composite.py --live   # 额外真跑一次生成（会调用模型，1–3 分钟）
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))
os.environ.setdefault("MATH_BOOTSTRAP_TEACHER_PASSWORD", "composite-fixture-password")

import app as appmod          # noqa: E402
import chapters               # noqa: E402
import pipeline               # noqa: E402

FAILS: list[str] = []


def ok(name: str) -> None:
    print("  PASS " + name)


def bad(name: str, detail: str = "") -> None:
    FAILS.append(name + ("：" + detail if detail else ""))
    print("  FAIL " + name + ("  " + detail if detail else ""))


def check(name: str, got, want) -> None:
    if got == want:
        ok(name)
    else:
        bad(name, f"得到 {got!r}，期望 {want!r}")


def good_q() -> dict:
    return {
        "title": "从因子到样本",
        "statement": "某传感器协方差矩阵为……" + "x" * 130,
        "solution": "先做 Cholesky 分解，再用因子生成样本……" + "y" * 320,
        "solution_claims": [{"text": "a"}, {"text": "b"}, {"text": "c"}, {"text": "d"}],
        "integration": {
            "bridge": "用 Cholesky 因子把标准正态变成目标高斯",
            "uses": [
                {"node": "L04:cholesky", "how": "求协方差的下三角因子"},
                {"node": "L08:gaussian_sampling", "how": "用因子把标准正态变成目标高斯"},
            ],
            "remove_test": "没有 Cholesky 就没有因子，采样步骤做不下去",
        },
    }


def structural() -> None:
    print("\n[1] 章节 / 跨讲图")
    check("ALL_CHAPTERS 是 9 讲", len(chapters.ALL_CHAPTERS), 9)
    check("站点章节 = 九讲 + MIX", [c["code"] for c in chapters.SITE_CHAPTERS],
          ["L01", "L02", "L03", "L04", "L05", "L06", "L07", "L08", "L09", "MIX"])
    check("MIX 在注册表里", (chapters.get("MIX") or {}).get("cn"), "跨讲综合")
    l04 = chapters.get("L04")
    check("L04 节点数", len((l04 or {}).get("nodes") or []), 25)
    cross = pipeline.cross_graph()
    check("跨讲主线数", len(cross.get("themes") or []), 8)

    print("\n[2] 主线选择闸门")
    T = "sampling_chain"
    pairs = [["L08", "gaussian_sampling"], ["L04", "cholesky"]]
    check("合法选择通过", pipeline._check_theme_selection(T, pairs), [])
    same = pipeline._check_theme_selection("sampling_chain",
                                          [["L08", "gaussian"], ["L08", "gaussian_sampling"]])
    check("同讲被拦住", any("跨至少两讲" in x for x in same), True)
    outside = pipeline._check_theme_selection(T, [["L08", "gaussian_sampling"], ["L04", "svd"]])
    check("不在主线上的节点被拦住", any("不在主线" in x for x in outside), True)
    for theme in pipeline.themes():
        for rec in theme["recommendations"]:
            check(theme["id"] + " 推荐组合有效", pipeline._check_theme_selection(theme["id"], rec["nodes"]), [])
            check(theme["id"] + " 推荐任务有效", rec["action"] in pipeline.STUDENT_ACTIONS, True)
    disconnected = pairs + [["L01", "group"]]
    check("孤立节点被拦住", any("未连为同一组" in x for x in
                             pipeline._check_theme_selection("custom", disconnected)), True)
    check("已存旧稿可按旧规则核查",
          pipeline._check_theme_selection("custom", disconnected, require_connected=False), [])
    for statement in ("First compute the inverse.", "Step 1: compute the inverse.", "先求逆矩阵。"):
        check("步骤词被拦住 " + statement, bool(pipeline.check_rules({"statement": statement}, ["no_recipe"])), True)
    for marker in ("反例 x=1", "The counterexample x=1"):
        check("接受明确标注的反例 " + marker, pipeline.check_rules(
            {"solution_claims": [{"text": marker, "expect": True}]}, ["counterexample"]), [])
    check("无关的 expect:false 不算反例", bool(pipeline.check_rules(
        {"solution_claims": [{"text": "Check the determinant", "expect": False}]}, ["counterexample"])), True)

    print("\n[3] 综合题闸门")
    q = good_q()
    check("合格草稿通过", pipeline.check_composite(q, T, pairs), [])
    no_bridge = good_q()
    no_bridge["integration"]["bridge"] = "短"
    check("缺桥接被拦住", any("bridge" in x for x in pipeline.check_composite(no_bridge, T, pairs)), True)
    no_use = good_q()
    no_use["integration"]["uses"] = no_use["integration"]["uses"][:1]
    check("uses 没覆盖被拦住", any("没覆盖" in x for x in pipeline.check_composite(no_use, T, pairs)), True)
    splice = good_q()
    splice["statement"] = "第一问：求因子。" + "x" * 140
    check("分栏小问被拦住", any("第一问" in x for x in pipeline.check_composite(splice, T, pairs)), True)
    few = good_q()
    few["solution_claims"] = few["solution_claims"][:3]
    check("断言不足 4 条被拦住", any("≥4" in x for x in pipeline.check_composite(few, T, pairs)), True)
    short = good_q()
    short["solution"] = "y" * 120
    check("解答太短被拦住", any("字" in x for x in pipeline.check_composite(short, T, pairs)), True)

    print("\n[4] 跨讲导读")
    brief = pipeline.cross_brief(pairs)
    check("导读里出现 Cholesky 边", "Cholesky" in brief, True)
    brief_nodes = pipeline.node_brief_cross(pairs)
    check("导读覆盖两个节点", "L04" in brief_nodes and "L08" in brief_nodes, True)


def wiring() -> None:
    print("\n[5] 页面与路由接线（不打模型）")
    c = appmod.app.test_client()
    c.post("/login/teacher", data={"username": "teacher1",
                                  "password": os.environ["MATH_BOOTSTRAP_TEACHER_PASSWORD"]})
    r = c.get("/generate")
    html = r.get_data(as_text=True)
    check("生成页 200", r.status_code, 200)
    check("页面有综合题入口", "综合题" in html, True)
    check("页面注入主线", "decomposition_chain" in html, True)

    from unittest import mock
    q = good_q()
    body = {"mode": "composite", "theme": "sampling_chain",
            "nodes": ["L04:cholesky", "L08:gaussian_sampling"],
            "intent": "", "rules": [], "action": "verify_claim"}
    with mock.patch.object(pipeline, "stage_draft_composite", return_value=dict(q)) as generate, \
         mock.patch.object(pipeline, "self_review_composite",
                           return_value=(dict(q), {"status": "completed", "problems": [],
                                                   "composite": True, "action_evidence": "Output covariance"}, [])), \
         mock.patch.object(pipeline, "new_draft", return_value="dtest") as save:
        r = c.post("/api/gen/draft", json=body)
    check("生成接收到所选任务", generate.call_args.kwargs["action"], "verify_claim")
    check("草稿保存该任务", save.call_args.args[0]["action"], "verify_claim")
    check("响应带作答证据", r.json["auto_review"]["action_evidence"], "Output covariance")
    j = r.get_json() or {}
    check("综合题接口 200", r.status_code, 200)
    check("响应带 mode", j.get("mode"), "composite")
    check("响应带主线", (j.get("theme") or {}).get("id"), "sampling_chain")
    check("响应带桥接", ((j.get("question") or {}).get("integration") or {}).get("bridge") is not None, True)

    with mock.patch.object(pipeline, "stage_draft_composite",
                           side_effect=ValueError("只选了一讲里的节点：综合题必须跨至少两讲")):
        r = c.post("/api/gen/draft", json=body)
    check("非法选择返回 400", r.status_code, 400)
    check("错误是人话", "跨至少两讲" in ((r.get_json() or {}).get("error") or ""), True)


def live() -> None:
    print("\n[6] 真实生成（会调用模型）")
    T, pairs = "sampling_chain", [["L04", "cholesky"], ["L08", "gaussian_sampling"]]
    intent = ("让学生把 Cholesky 分解和从标准正态生成目标高斯连起来：给定协方差矩阵，"
              "先求因子，再生成样本并说明协方差为什么对。不要直接给公式。")
    q = pipeline.stage_draft_composite(T, pairs, intent, rules=["numbers"])
    q, review, issues = pipeline.self_review_composite(q, T, pairs, rules=["numbers"])
    check("真实生成复核完成", review["status"], "completed")
    check("真实生成无复核遗留", pipeline.review_problems(review), [])
    check("真实生成无闸门遗留", issues, [])
    check("桥接非空", len(((q.get("integration") or {}).get("bridge") or "")) >= 15, True)
    print("  题面：" + (q.get("statement") or "")[:80].replace("\n", " ") + "…")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    structural()
    wiring()
    if "--live" in sys.argv:
        live()
    print("\n" + ("全部通过" if not FAILS else f"{len(FAILS)} 项失败"))
    for x in FAILS:
        print(" - " + x)
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
