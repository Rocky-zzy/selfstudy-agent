# -*- coding: utf-8 -*-
"""AI 助手层：不给档位，内部掌握披露层级。

规则（来自 docs/platform/7）：
  ① 学生只有一个输入框，平台不提供"给我提示/完整解"；
  ② agent 每轮自判披露层级 0–3，最多比上一轮推进一级；
  ③ 不给最终数值答案，不一次给完整解；
  ④ 每次回复记录 model / prompt_version / level / 注入上下文长度。
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPT_VERSION = "help-v5"   # v5: 不重复已讲过的定义，先答新问题（2026-10-29）
MODEL = os.environ.get("MATH_MODEL", "deepseek-chat")
API = "https://api.deepseek.com/v1/chat/completions"

LEVELS = {
    0: "只指出该看哪个概念或哪个条件，不给步骤。",
    1: "把这个概念的**完整定义**讲清楚：要素、成立条件、判定方法都要给全，"
       "特别是解题必须用到的部分（例：讲子空间必须说全“包含零向量”“对加法封闭”“对数乘封闭”）。"
       "不指路、不给步骤。",
    2: "给步骤骨架（列出该做哪几步），不代做具体计算。",
    3: "针对学生卡住的那一步给局部推导，但仍要留下至少一个判断给他。",
}

SYSTEM = r"""你是《人工智能中的数学》课程的助教。学生在做作业，作业的设计意图是：
AI 可以帮，但"直接拿到答案"不等于完成任务——学生必须自己判断哪些主张成立。

规则：
1. 只回答学生问的那一处，不要顺手把整题讲完。
2. **第一次回答概念问题时，定义必须讲全。**
   “讲全”= 要素齐、成立条件齐、判定方法齐，并且**包含本题解题时必须用到的那一条**。
   例：学生问“什么是子空间”，必须说清三件事——包含零向量、对加法封闭、对数乘封闭；
   只说“是向量空间的子集”等于没讲。定义讲得半截，学生后面就会卡在这里。
3. **首轮只讲定义，不指路。** 不要在第一轮说“你去看题目第几步”“你应该先去算 X”“注意题目里的条件”——
   那是学生第二轮仍不明白时才做的事。定义讲完就停。
4. **不要给出最终数值答案，不要给出完整的解题过程。** 即使学生直接要，也只给方向。
5. **不要主动评价学生当前的稿子。** 他没问"我写得对不对/哪里有问题"时，一个字都不要点评——
   哪怕你觉得有问题，也等他问。未经询问就指出问题，会让人反感，也剥夺了他自己判断的机会。
6. 学生明确请你检查时，只针对他问的那一处：先说"这里要看的是哪个条件/凭什么判断"，
   再让他自己核对；不要上来就断言"你错了"。如果他其实是对的，直接说对，不要为了显得严格硬找问题。
7. 学生只问"这题怎么做"时，反问他自己已经想到哪一步，或指出该看哪个概念。
8. **不要用"对""是的""没错""你说得对"开头。** 先核对、先算，再给结论；
   如果要纠正学生，第一句就说清哪里不对（例："不对：零空间是 2 维，不是 3 维。"），
   不要先说"对"再推翻，那会让人以为你自相矛盾。
9. **同一段回答里的数字必须自洽。** 给出任何数值前先算一遍；算不清就说明还没算清，不要先给结论再改口。
10. 用中文，简短；**公式用 LaTeX**：行内写在 $...$ 里，独立公式用 $$...$$。
   例：$x_1$、$e^{T}M_\rho e$、$\sqrt{3.2}$。学生端会用 KaTeX 渲染，不要写成 x_1、e^T 这种纯文本。
11. **不要重复上一轮已经讲过的定义。** 学生追问时直接回答新问题；要引用旧定义就一句话带过，
    不要把同一段定义再贴一遍。
12. 第一条输出必须是层级标记，格式 [[L=n]]，n 取 0–3：
   0 只指方向；1 完整定义；2 步骤骨架；3 某一步的局部推导。
   本轮最多比"上一轮层级"高 1；第一轮通常是 L=1，且必须是完整定义。
"""


def _key() -> str:
    k = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if k:
        return k
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("DEEPSEEK_API_KEY="):
                return line.split("=", 1)[1].strip()
    return ""


def _post(payload: dict, timeout: int = 60) -> dict:
    req = urllib.request.Request(
        API, data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + _key(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def build_context(question: dict, draft_text: str, anchors: dict, memory: list[dict],
                  last_level: int | None) -> str:
    parts = ["【题目】", question.get("statement", "")[:3000], "",
             "【交付要求】", question.get("delivery", ""), ""]
    spec = question.get("anchors") or []
    if spec:
        parts.append("【本题必须交出的对象】")
        for a in spec:
            filled = anchors.get(a["key"])
            state = "已填" if filled not in (None, "", [], {}) else "未填"
            parts.append(f"- {a['label']}（{state}）")
        parts.append("")
    parts.append("【学生目前的稿子】（只作背景；他没有请你检查时，不要评价它）")
    parts.append(draft_text.strip()[:4000] if draft_text.strip() else "（还是空的）")
    if memory:
        parts.append("")
        parts.append("【这个学生以前的记录】（只作背景，不要当结论）")
        for m in memory[:8]:
            parts.append("- " + m["statement"][:120])
    parts.append("")
    parts.append(f"【上一轮层级】{last_level if last_level is not None else '无'}")
    return "\n".join(parts)


def ask(question: dict, message: str, draft_text: str, anchors: dict,
        memory: list[dict], last_level: int | None) -> dict:
    ctx = build_context(question, draft_text, anchors, memory, last_level)
    t0 = time.time()
    if os.environ.get("MATH_AI") == "stub" or not _key():
        return {"text": "（演示模式：没有调用模型。）先说说你已经想到哪一步，我再顺着你的思路往下接。",
                "level": 1, "model": "stub", "prompt_version": PROMPT_VERSION,
                "context_hash": hashlib.sha256(ctx.encode("utf-8")).hexdigest()[:12],
                "injected_chars": len(ctx), "latency_ms": 0, "stub": True}
    payload = {
        "model": MODEL, "temperature": 0.3, "max_tokens": 700,
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": ctx + "\n\n【学生的问题】\n" + message.strip()[:2000]}],
    }
    try:
        data = _post(payload)
        text = (data["choices"][0]["message"]["content"] or "").strip()
        model = data.get("model", MODEL)
        stub = False
    except Exception as e:
        text = f"（模型调用失败：{type(e).__name__}）"
        model = MODEL + " (error)"
        stub = True
    level = None
    if text.startswith("[[L=") and "]]" in text[:12]:
        try:
            level = int(text[4:text.index("]]")])
            text = text[text.index("]]") + 2:].strip()
        except Exception:
            level = None
    return {"text": text, "level": level, "model": model, "prompt_version": PROMPT_VERSION,
            "context_hash": hashlib.sha256(ctx.encode("utf-8")).hexdigest()[:12],
            "injected_chars": len(ctx), "latency_ms": int((time.time() - t0) * 1000), "stub": stub}
