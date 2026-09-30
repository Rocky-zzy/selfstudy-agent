# -*- coding: utf-8 -*-
r"""阶段二策略层：EDF Decision 层的**规则版**最小实现。

依据与边界（先读，见 `docs/18_阶段二策略层_落地记录.md`）：
- 规则表 = `docs/02` §3.2（用户 2026-09-29 批准的"证据→教学意图→落地"重排版），
  每条规则在那张表里有行号和出处；
- **只做规则版**（先规则后 LLM，`docs/02` §六.3），不引入任何模型调用；
- **P3（可解释链落盘）保持搁置**（用户 2026-09-28）：策略决策只打服务端日志，
  不进 ratings.jsonl、不下发到前端（前端只看到"是否适配"与提示文案）；
- **适配效果本身未验证**——由用户满意度实测裁决（主指标），本模块不预设有效。

证据来源：**从 ratings.jsonl 派生**（单一真相源，不新建存储——P1 的结构化以此形态兑现，
用户 2026-09-28 搁置的是"现在就建字段"，开工条件"阶段二启动"由用户 2026-09-29 解除）。

冷启动守卫（`docs/00` M5：样本不足不下结论）：
- 无历史 → 完全不适配，返回 cold=True；
- 反馈驱动的规则要求 **≥2 条**同模式低分记录才触发（单条不触发）；
- 历史只看最近 10 条（旧反馈不再加权——用户偏好会变）。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# 明确困惑表述（`docs/17` §五 分问型信号表，用户 2026-09-29 校准：
# 没懂时最常说"你详细讲""我不明白"；追问大概率是没懂）
CONFUSION_RE = re.compile(r"我不明白|不明白|没懂|不懂|听不懂|没看懂|看不懂|再讲一遍")

# 反馈原因关键词 → 策略（出处：`docs/07` 用户原话 / `docs/02` §3.2 第 6–8 行）
GLOSS_KW = ("术语",)                                        # 第 6 行 GLOSS_MORE
COVERAGE_KW = ("没讲全", "不全", "漏", "砍", "只多不少", "完全包含")  # 第 7 行 EXPAND_COVERAGE
CODE_KW = ("代码",)                                          # 第 8 行 CODE_LINEWISE

LOW_SCORE = 2      # ≤2 分算低分
RECENT = 10        # 反馈模式只看最近 N 条
MIN_SIGNALS = 2    # 同模式低分 ≥2 条才触发（M5 守卫）
SYNTH_THRESHOLD = 3  # 同一节完成并评分 ≥3 轮 → OFFER_SYNTHESIS（§3.2 第 9 行）


@dataclass
class Policy:
    """一条被触发的策略。kind: prompt=进共用适配块；hint=只给界面提示。"""
    name: str
    kind: str
    text: str
    row: str  # docs/02 §3.2 的行号（可审计）


def load_history(ratings_path: Path, material: str, lecture: str | None) -> list[dict]:
    """从 ratings.jsonl 派生该素材（+节）的历史评分记录（排除自检行）。"""
    if not ratings_path.exists():
        return []
    rows: list[dict] = []
    for line in ratings_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "[smoke test]" in (r.get("reason") or "") + (r.get("question") or ""):
            continue  # 自检记录不是真实评分（docs/06 §六）
        if r.get("material") != material:
            continue
        if lecture and r.get("lecture") and r["lecture"] != lecture:
            continue
        if isinstance(r.get("score"), int):
            rows.append(r)
    return rows


def _hits(rows: list[dict], keywords: tuple[str, ...]) -> int:
    """最近 RECENT 条里，低分且原因命中关键词的条数。"""
    n = 0
    for r in rows[-RECENT:]:
        reason = r.get("reason") or ""
        if isinstance(r.get("score"), int) and r["score"] <= LOW_SCORE and \
                any(k in reason for k in keywords):
            n += 1
    return n


def decide(history: list[dict], material: str, lecture: str | None,
           teaching: str, question: str,
           synthesis_offered: bool = False) -> dict:
    """规则决策。返回 {policies, hints, cold, adaptation, question_type}。

    policies 里的 prompt 类会拼成共用适配块（两条件同拿——决策层不参与对照）；
    hints 只进界面提示。history 应已按素材/节过滤并按时间升序。
    """
    policies: list[Policy] = []
    hints: list[str] = []

    # 问题类型（docs/17 §五 分问型信号；只记录，供日志与后续规则用）
    if teaching == "followup" or (question or "").startswith("追问"):
        question_type = "followup"
    elif CONFUSION_RE.search(question or ""):
        question_type = "confusion"
    else:
        question_type = "new"

    if not history:
        return {"policies": [], "hints": [], "cold": True, "adaptation": "",
                "question_type": question_type}

    # —— 反馈驱动的三条（§3.2 第 6/7/8 行；MIN_SIGNALS 守卫）——
    if _hits(history, GLOSS_KW) >= MIN_SIGNALS:
        policies.append(Policy(
            "GLOSS_MORE", "prompt",
            "这位用户最近的反馈多次提到**术语阻力大**：本次术语第一次出现时的"
            "白话解释要比平时更细、更通俗，宁可用短句拆解，不要堆术语。", "第 6 行"))
    if _hits(history, COVERAGE_KW) >= MIN_SIGNALS:
        policies.append(Policy(
            "EXPAND_COVERAGE", "prompt",
            "这位用户最近的反馈多次提到**内容被砍/不全**：本次范围内该讲的知识点"
            "一个都不要漏，宁可长而全。", "第 7 行"))
    if _hits(history, CODE_KW) >= MIN_SIGNALS:
        policies.append(Policy(
            "CODE_LINEWISE", "prompt",
            "这位用户最近的反馈多次提到**代码讲解不足**：本次出现代码时逐行注释，"
            "并交代关键行执行到那里的状态。", "第 8 行"))

    # —— 交互历史驱动的两条（§3.2 第 9/10 行）——
    same_lecture = [r for r in history if lecture and r.get("lecture") == lecture]
    if len(same_lecture) >= SYNTH_THRESHOLD and not synthesis_offered:
        hints.append(f"这一节你们已经来回 {len(same_lecture)} 轮了——"
                     f"要不要讲法选「讲义」，把它重建成一份自足讲义当复习材料？")
        policies.append(Policy("OFFER_SYNTHESIS", "hint", "", "第 9 行"))

    if len(history) >= 2:
        a, b = history[-2], history[-1]
        if (a.get("teaching") == b.get("teaching")
                and isinstance(a.get("score"), int) and isinstance(b.get("score"), int)
                and a["score"] <= LOW_SCORE and b["score"] <= LOW_SCORE):
            hints.append(f"「{b.get('teaching')}」讲法连续两次低分——"
                         f"要不要换个讲法再试？（换讲法由你决定，系统不自动换）")
            policies.append(Policy("SWITCH_APPROACH", "hint", "", "第 10 行"))

    # —— 共用适配块（只含 prompt 类；两条件同拿，不参与对照）——
    prompt_policies = [p for p in policies if p.kind == "prompt"]
    adaptation = ""
    if prompt_policies:
        lines = [f"- {p.text}" for p in prompt_policies]
        adaptation = ("## 根据这位用户最近的反馈（自动适配）\n\n"
                      "以下不是通用要求，是**这位用户**的反馈指向的注意项：\n\n"
                      + "\n".join(lines))

    return {"policies": policies, "hints": hints,
            "cold": not policies, "adaptation": adaptation,
            "question_type": question_type}
