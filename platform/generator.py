# -*- coding: utf-8 -*-
"""AI 出题：按章节 + 知识点 + 设计约束生成一道题的结构化草稿。

没有 API key 时退回「模板草稿」——仍然可用，但会明确标注未调用模型。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import chapters

ROOT = Path(__file__).resolve().parent.parent
MODEL = os.environ.get("MATH_MODEL", "deepseek-chat")

SYSTEM = """你是一门《人工智能中的数学》(Mathematics for AI) 课程的出题助手。
课程覆盖线性代数与解析几何：仿射空间、范数/内积/正定、投影。

出题必须遵守这些原则（缺一不可）：
1. AI 对这道题有真实的帮助价值，但「拿到 AI 的答案」不等于完成任务；
2. 学生必须自己做一个判断（方法、过程、结果、术语之一），这个判断不能靠抄；
3. 有一个具体的、可被数值或反例检验的验证点；
4. 存在一个 AI 常见、学生必须自己识别的错误；
5. **题面里不要列交付清单**：学生只看到任务和一句通用的交付要求（delivery）；
6. 逐项评分点放在 grading_points 里，只给教师看；
7. 给出完整、正确的标准解答；
8. 不要出只靠套公式或背诵就能做的题。

只输出一个 JSON 对象，不要任何解释文字、不要 markdown 代码块。字段：
{
  "title": "简短标题",
  "statement": "题面（可用 - 列表与缩进公式，不要用 markdown 表格；不要写交付清单）",
  "delivery": "一句通用的交付要求（学生可见），例如：提交一份完整、自洽的书面解答；没有给出依据或验证的结论，按不完整处理。",
  "grading_points": ["教师侧评分点 1（含形式）", "..."],
  "solution": "完整标准解答（分步，含关键计算）",
  "design": {
    "nodes": ["本章的知识节点 id"],
    "capability": "C1–C6 中的主要能力，可两个",
    "cognitive": "记忆/理解/应用/分析/评价/创造 之一",
    "knowledge_type": "事实性/概念性/程序性/元认知 之一",
    "judgment": "解释/方法/过程/结果 之一",
    "ai_help": "AI 能在哪一步真的有用，以及它常错在哪",
    "student_judgment": "学生必须独立完成的具体判断",
    "evidence": "什么产物能证明他做了这个判断",
    "risks": "预埋的典型错误",
    "shortcut_audit": "有没有不验证就能拿高分的捷径，如何堵住",
    "hidden_test": "一个隐藏测试题及预期答案"
  }
}"""


def _env_key() -> str:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if key:
        return key
    envp = ROOT / ".env"
    if envp.exists():
        for line in envp.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("DEEPSEEK_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    if not key or key.startswith("sk-your"):
        return ""
    return key


def _chapter_brief(code: str) -> str:
    ch = chapters.get(code)
    if not ch:
        return code
    nodes = "\n".join(f"- {n['id']}：{n['title']}" for n in ch["nodes"])
    return f"{ch['code']} {ch['en']}（{ch['cn']}）\n{ch['summary']}\n知识节点：\n{nodes}"


def _parse_json(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^" + chr(96) * 3 + r"(?:json)?\s*", "", text)
    text = re.sub(r"\s*" + chr(96) * 3 + r"$", "", text)
    i, j = text.find("{"), text.rfind("}")
    if i >= 0 and j > i:
        text = text[i:j + 1]
    return json.loads(text)


def _normalize(d: dict) -> dict:
    out = {
        "title": str(d.get("title") or "").strip()[:120],
        "statement": str(d.get("statement") or "").strip(),
        "delivery": str(d.get("delivery") or "提交一份完整、自洽的书面解答；没有给出依据或验证的结论，按不完整处理。").strip(),
        "requirements": [str(x).strip() for x in (d.get("grading_points") or d.get("requirements") or []) if str(x).strip()],
        "solution": str(d.get("solution") or "").strip(),
        "design": d.get("design") or {},
    }
    if isinstance(out["design"], list):
        out["design"] = {"raw": out["design"]}
    return out


def generate(chapter: str, topic: str, difficulty: str = "", judgment: str = "",
             cognitive: str = "", notes: str = "") -> dict:
    """返回 {question, model, stub, log}。"""
    ch = chapters.get(chapter)
    if not ch:
        raise ValueError("chapter not found")

    prompt = [
        "章节：" + _chapter_brief(chapter),
        "",
        "出题要求：",
        "- 主题 / 知识点：" + (topic or "自选本章一个核心节点"),
        "- 难度：" + (difficulty or "中等"),
        "- 希望学生做的判断类型：" + (judgment or "不作限制"),
        "- 目标认知活动：" + (cognitive or "不作限制"),
    ]
    if notes.strip():
        prompt += ["- 额外要求：" + notes.strip()]
    prompt += ["", "请严格按 JSON 输出。"]

    key = _env_key()
    if not key:
        return _stub(ch, topic, difficulty, judgment, cognitive, notes)

    try:
        from openai import OpenAI
        cli = OpenAI(api_key=key, base_url="https://api.deepseek.com")
        resp = cli.chat.completions.create(
            model=MODEL,
            messages=[{"role": "system", "content": SYSTEM},
                      {"role": "user", "content": "\n".join(prompt)}],
            temperature=0.7,
            max_tokens=2600,
        )
        raw = resp.choices[0].message.content or ""
        q = _normalize(_parse_json(raw))
        return {"question": q, "model": MODEL, "stub": False, "log": raw}
    except Exception as e:
        return {"question": _stub(ch, topic, difficulty, judgment, cognitive, notes)["question"],
                "model": MODEL + " (error)", "stub": True, "log": f"{type(e).__name__}: {e}"}


def _stub(ch: dict, topic: str, difficulty: str, judgment: str,
          cognitive: str, notes: str) -> dict:
    """没有模型时的结构化草稿：明确标注，不假装是生成结果。"""
    nodes = [n["id"] for n in ch["nodes"][:3]]
    title = (topic or ch["cn"] + "：一道判断题")[:60]
    statement = "\n".join([
        "（模板草稿：未调用模型，填入 API key 后会按同一套约束真正生成。）",
        "",
        "围绕「" + (topic or ch["cn"]) + "」设计一道需要判断的题：",
        "",
        "1. 给出一个具体的数学情境（含数值或矩阵），其中有一个容易出错的点；",
        "2. 要求学生对某个主张作出判断，并给出一个能改变判断的验证；",
        "3. 明确要求提交：结论、理由、验证产物。",
        "",
        "参考节点：" + "、".join(nodes),
        "难度：" + (difficulty or "中等") + "；判断类型：" + (judgment or "不限") +
        "；认知活动：" + (cognitive or "不限"),
        ("备注：" + notes) if notes else "",
    ]).strip()
    reqs = [
        "结论（一句话，明确判断）",
        "理由（说明依据的定义 / 定理 / 条件）",
        "至少一个验证产物（数值、反例或矩阵）",
    ]
    solution = "（模板草稿，标准解答待模型生成或人工补写。）"
    design = {
        "nodes": nodes,
        "capability": "C3 + C4",
        "cognitive": cognitive or "评价",
        "knowledge_type": "概念性",
        "judgment": judgment or "过程",
        "ai_help": "模型可解释概念与计算；需在题面中安排一个它容易算错的点。",
        "student_judgment": "学生必须自己判断该主张是否成立，并给出验证。",
        "evidence": "验证产物的具体数值 / 反例。",
        "risks": "把「看起来对」当成「成立」。",
        "shortcut_audit": "直接抄结论无法通过验证产物检查。",
        "hidden_test": "（待补）",
    }
    return {"question": {"title": title, "statement": statement, "delivery": "提交一份完整、自洽的书面解答；没有给出依据或验证的结论，按不完整处理。", "requirements": reqs,
                         "solution": solution, "design": design},
            "model": "stub", "stub": True, "log": "stub"}
