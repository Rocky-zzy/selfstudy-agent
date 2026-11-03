# -*- coding: utf-8 -*-
"""AI 判分：只判“作答正文里、锚点之外”的部分，并在原文上做批注。

分工（2026-10-29 起）：
    锚点分     —— 机械判定算（correct / 需复核 / 错）
    作答分     —— AI 逐条判 + 原文批注
    交互分     —— 教师批
    三者相加 = 本题满分（默认 4 + 3 + 3）
"""
from __future__ import annotations

import json
import re

import ai_helper

PROMPT_VERSION = "review-v3"
MODEL = ai_helper.MODEL

SYSTEM = """你是《人工智能中的数学》作业的判分助手。
学生这道题的**锚点**（题面要求的具体对象）已经单独算分了，你不判它们。
你只判**正文里、锚点之外**的东西：推导、理由、条件说明、验证、结论的适用范围。

规则：
1. 不评价学生怎么用 AI、不问过程、不给学习建议。
2. 学生自选的参数（ρ、反例、特殊值、验证向量）按他自己的选择代入验证，不和标准答案的固定值比。
3. 与标准解答等价的另一种写法算对；漏关键步骤算 partial；写错算 wrong；完全没写算 missing。
4. **不要给总分**，只给逐条判定；总分由程序算。
5. 同时在学生原文上做批注（annotations），方便老师复核：
   - quote 必须是学生原文里**逐字出现**的一小段（不超过 60 字）；
   - verdict = correct → 这句话后面打勾；
   - verdict = wrong → 这句话标红并给更正；
   - verdict = missing → quote 留空字符串，correction 写应补的内容；
   - 最多 8 条，优先标最关键的。
6. 只输出 JSON。

输出格式：
{"summary": "<不超过 60 字>",
 "items": [{"key": "<评分点短语>", "verdict": "correct|partial|wrong|missing", "reason": "<不超过 40 字>"}],
 "annotations": [{"quote": "<逐字摘录或空串>", "verdict": "correct|wrong|missing", "correction": "<正确的说法；correct 时留空>"}]}
"""

WEIGHTS = {"correct": 1.0, "partial": 0.5, "wrong": 0.0, "missing": 0.0}


def _extract_json(text: str) -> dict | None:
    t = (text or "").strip()
    t = re.sub(r"^```(json)?", "", t).strip()
    t = re.sub(r"```$", "", t).strip()
    start = t.find("{")
    end = t.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(t[start:end + 1])
    except Exception:
        return None


def score_from_items(items: list, full: float):
    if not items:
        return None
    total = 0.0
    for it in items:
        if not isinstance(it, dict):
            continue
        total += WEIGHTS.get(str(it.get("verdict", "")).strip().lower(), 0.0)
    return round(full * total / len(items), 1)


def _context(question: dict, text: str, anchors: dict, mech: dict) -> str:
    reqs = question.get("requirements") or []
    spec = question.get("anchors") or []
    parts = ["【题面】", (question.get("statement") or "")[:3000], "",
             "【标准解答】", (question.get("solution") or "")[:4000], ""]
    if reqs:
        parts.append("【评分依据（逐条，供你组织 items）】")
        for i, r in enumerate(reqs, 1):
            parts.append("%d. %s" % (i, r))
        parts.append("")
    if spec:
        parts.append("【本题锚点（已单独算分，不要在这里重复判）】")
        for s in spec:
            val = anchors.get(s.get("key"))
            parts.append("- %s：学生填的是 %s" % (s.get("label"), json.dumps(val, ensure_ascii=False)))
        parts.append("")
    parts += ["【学生正文（只能批注这里的原文）】", (text or "（空）")[:5000], ""]
    if mech:
        parts.append("【机器对锚点的判定（参考）】")
        parts.append(json.dumps(mech, ensure_ascii=False)[:1500])
    return "\n".join(parts)


def review(question: dict, text: str, anchors: dict, mech: dict) -> dict:
    """返回 {ok, score, verdict, raw, error, model, prompt_version}。

    score 是“作答分”（不含锚点分）；满分取 question.answer_points。
    """
    full = float(question.get("answer_points") if question.get("answer_points") is not None else 3)
    ctx = _context(question, text, anchors, mech)
    if not ai_helper._key():
        return {"ok": False, "score": None, "verdict": {}, "raw": "", "error": "没有 API key",
                "model": "none", "prompt_version": PROMPT_VERSION}
    payload = {
        "model": MODEL, "temperature": 0.1, "max_tokens": 1400,
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": ctx}],
    }
    try:
        data = ai_helper._post(payload, timeout=120)
        raw = (data["choices"][0]["message"]["content"] or "").strip()
        model = data.get("model", MODEL)
    except Exception as e:
        return {"ok": False, "score": None, "verdict": {}, "raw": "",
                "error": "%s: %s" % (type(e).__name__, str(e)[:200]),
                "model": MODEL + " (error)", "prompt_version": PROMPT_VERSION}
    parsed = _extract_json(raw)
    if not parsed:
        return {"ok": False, "score": None, "verdict": {}, "raw": raw,
                "error": "无法解析模型输出", "model": model, "prompt_version": PROMPT_VERSION}
    items = parsed.get("items") or []
    anns = []
    for a in (parsed.get("annotations") or [])[:10]:
        if not isinstance(a, dict):
            continue
        v = str(a.get("verdict", "")).strip().lower()
        if v not in ("correct", "wrong", "missing"):
            continue
        anns.append({"quote": str(a.get("quote") or "")[:120], "verdict": v,
                     "correction": str(a.get("correction") or "")[:200]})
    verdict = {"summary": parsed.get("summary", ""), "items": items, "annotations": anns}
    return {"ok": True, "score": score_from_items(items, full), "verdict": verdict,
            "raw": raw, "error": "", "model": model, "prompt_version": PROMPT_VERSION}
