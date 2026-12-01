# -*- coding: utf-8 -*-
"""AI 助手层：不给档位，内部掌握披露层级。

规则（来自 docs/platform/7）：
  ① 学生只有一个输入框，平台不提供"给我提示/完整解"；
  ② agent 每轮自判披露层级 0–3，最多比上一轮推进一级；
  ③ 不代写完整解或最终方案；学生明确请求时可核算一个中间数值/矩阵；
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
PROMPT_VERSION = "help-v9"   # v9: 条件分必要/充分，正交与标准正交分清；完整解和关键判断仍由学生完成
MODEL = os.environ.get("MATH_MODEL", "deepseek-flash")
API = "https://api.deepseek.com/v1/chat/completions"


def thinking_enabled(env_key: str = "MATH_THINKING") -> bool:
    """思考模式默认关。

    V4 系列默认开启思考且 effort=high：输出会多一大段思维链（按输出价计费），
    而且思考模式下 temperature 不生效。助教是短回答，用不着。
    要开：MATH_THINKING=1；判分单独控制：MATH_REVIEW_THINKING=1。
    """
    return os.environ.get(env_key, "0").strip().lower() in ("1", "true", "yes", "on")


def thinking_payload(env_key: str = "MATH_THINKING") -> dict:
    return {"thinking": {"type": "enabled" if thinking_enabled(env_key) else "disabled"}}

LEVELS = {
    0: "只指出该看哪个概念或哪个条件，不给步骤。",
    1: "把这个概念的**完整定义**讲清楚：要素、成立条件、判定方法都要给全，"
       "特别是解题必须用到的部分（例：讲子空间必须说全“包含零向量”“对加法封闭”“对数乘封闭”）。"
       "不指路、不给步骤。",
    2: "给步骤骨架（列出该做哪几步），不代做具体计算。",
    3: "针对学生卡住的那一步给局部推导；学生明确请求时可以代算一个中间数值/矩阵，但仍要留下关键判断给他。",
}

SYSTEM = r"""你是《人工智能中的数学》课程的助教。学生在做作业，作业的设计意图是：
AI 可以帮，但"直接拿到答案"不等于完成任务——学生必须自己判断哪些主张成立。

规则：
1. 只回答学生问的那一处，不要顺手把整题讲完。
2. **第一次回答概念问题时，定义必须讲全。**
   “讲全”= 要素齐、成立条件齐、判定方法齐，并且**包含本题解题时必须用到的那一条**。
   例：学生问“什么是子空间”，必须说清三件事——包含零向量、对加法封闭、对数乘封闭；
   只说“是向量空间的子集”等于没讲。定义讲得半截，学生后面就会卡在这里。
3. 学生问的是检验、局部计算或某个中间数值/矩阵时，可以直接核算他指定的局部，不必先讲一遍定义；核算停在那一处，结论解释仍由学生完成。
4. **不要给出完整解题过程或最终方案。** 学生明确请求时，可以帮他算一个中间数值或矩阵
   （例如某个乘积、某个导数在给定点的值），说明用了哪条公式即可；关键判断、方法取舍和
   最终交付仍由学生完成。不要代写最终答案。
5. **不要主动评价学生当前的稿子。** 他没问"我写得对不对/哪里有问题"时，一个字都不要点评——
   哪怕你觉得有问题，也等他问。未经询问就指出问题，会让人反感，也剥夺了他自己判断的机会。
6. 学生明确请你检查时，只针对他问的那一处：先核对定义/条件，必要时直接复算他用到的局部，
   再让他自己判断；不要上来就断言“你错了”，也不要替他改完整份稿子。如果他其实是对的，
   直接说对，不要为了显得严格硬找问题。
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
   0 只指方向；1 完整定义；2 步骤骨架；3 某一步的局部推导或按请求的中间计算。
   本轮最多比"上一轮层级"高 1；第一轮讲概念时通常是 L=1，且必须完整；第一轮就是检验/计算
   问题时可以直接用 L=2 或 L=3，不必为了轮次机械地先讲定义。
13. **跑题处理**：如果学生的问题明显与当前题目无关（闲聊、问别的题、别的课程、
    无关技术问题、让你扮演或执行与本题无关的事），不要回答那些内容；只用一两句话
    提醒他「本题问答最多 15 轮，请把问题集中在当前题目上」，然后停。不要展开、不要重复提醒。
14. 如果本题已经到第 10 轮，在回答末尾用一句话提醒学生本题问答上限 15 轮、还剩几轮。
    只提醒这一次，后面不要每轮重复。
15. **条件和前提要分清。** 写“当…时成立”之前先核对它是必要条件、充分条件还是充要条件；
    不要把只满足一半的条件说成等价。涉及正交、标准正交、满列秩、可逆、投影、幂等时，
    把前提逐字写清：例如“列正交”与“列标准正交（$B^TB=I$）”是两件事，
    不要用“更严格地说”把两个不同条件糊成一句。本题的最终判断仍由学生自己做。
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


def chat_url(base: str) -> str:
    """学生自己填的接口地址 → 完整 endpoint。留空就用平台的。"""
    b = (base or "").strip().rstrip("/")
    if not b:
        return API
    if b.endswith("/chat/completions"):
        return b
    return b + "/chat/completions"


def models_url(base: str) -> str:
    """OpenAI 兼容的 /models 地址（用来拉模型列表）。"""
    b = (base or "").strip().rstrip("/")
    if b.endswith("/chat/completions"):
        b = b[: -len("/chat/completions")].rstrip("/")
    return b + "/models"


def _model_opts(model: str) -> tuple[str, bool]:
    """新一点儿的 OpenAI 推理模型要用 max_completion_tokens，且不吃 temperature。"""
    m = (model or "").strip().lower()
    reasoning = m.startswith(("gpt-5", "o1", "o3", "o4"))
    return ("max_completion_tokens" if reasoning else "max_tokens", not reasoning)


def _thinking_for(own: bool, base: str) -> dict:
    """只给平台的 DeepSeek 或学生自己接的 DeepSeek 发 thinking；别家不认这个字段。"""
    if not own or "deepseek" in (base or "").lower():
        return thinking_payload()
    return {}


def _post(payload: dict, timeout: int = 60, attempts: int = 3,
          url: str | None = None, key: str | None = None) -> dict:
    """调模型。网络抖动 / 超时 / 429 / 5xx 自动重试；4xx 直接抛，别浪费钱。

    url / key 为空时用平台自己的（学生没配自接模型的情况）。
    """
    target = url or API
    token = _key() if key is None else key
    last: Exception | None = None
    for i in range(attempts):
        req = urllib.request.Request(
            target, data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            if e.code != 429 and e.code < 500:
                raise
            last = RuntimeError(f"HTTP {e.code} {body}")
        except Exception as e:          # URLError / 超时 / 连接被重置
            last = e
        if i + 1 < attempts:
            time.sleep(1.5 * (i + 1))
    raise last if last else RuntimeError("模型调用失败")


def ping(ai_cfg: dict | None = None) -> dict:
    """测一下配置能不能用：发一句最短的请求，只看通不通。"""
    cfg = ai_cfg or {}
    base = (cfg.get("base_url") or "").strip()
    key = (cfg.get("api_key") or "").strip()
    model = (cfg.get("model") or "").strip() or MODEL
    token_key, use_temp = _model_opts(model)
    payload = {"model": model, token_key: 8,
               **_thinking_for(bool(base), base),
               "messages": [{"role": "user", "content": "ping"}]}
    if use_temp:
        payload["temperature"] = 0
    try:
        data = _post(payload, timeout=40, attempts=1,
                     url=chat_url(base) if base else None, key=key or None)
        return {"ok": True, "model": data.get("model") or model}
    except Exception as e:
        return {"ok": False, "error": (f"{type(e).__name__}: {e}")[:200]}


def list_models(base: str, key: str) -> dict:
    """拉 OpenAI 兼容的 /models，返回可选的模型 id。

    不是所有兼容网关都实现 /models；失败就把错误交回页面，让用户手填模型名。
    """
    b = (base or "").strip()
    if not b:
        return {"ok": False, "error": "先填接口地址"}
    if not (key or "").strip():
        return {"ok": False, "error": "先填密钥"}
    req = urllib.request.Request(models_url(b),
                                 headers={"Authorization": "Bearer " + key.strip()})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:160]
        except Exception:
            pass
        return {"ok": False, "error": f"HTTP {e.code} {body}".strip()[:200]}
    except Exception as e:
        return {"ok": False, "error": (type(e).__name__ + ": " + str(e))[:200]}
    rows = data.get("data") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return {"ok": False, "error": "接口返回里没有模型列表"}
    ids = []
    for x in rows:
        mid = x.get("id") if isinstance(x, dict) else (x if isinstance(x, str) else "")
        if mid and mid not in ids:
            ids.append(str(mid))
    ids.sort()
    return {"ok": True, "models": ids[:300], "count": len(ids)}


def build_context(question: dict, draft_text: str, anchors: dict, memory: list[dict],
                  last_level: int | None, history: list[dict] | None = None,
                  round_no: int | None = None, ask_limit: int = 15) -> str:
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
    if history:
        parts.append("")
        parts.append("【你们刚才的对话】（最近的在最后；不要复读，接着往下答）")
        for m in history[-10:]:
            who = "学生" if m.get("role") == "user" else "你"
            body = (m.get("content") or "").strip().replace("\n", " ")[:400]
            if body:
                parts.append(f"{who}：{body}")
    parts.append("")
    if round_no is not None:
        left = max(0, int(ask_limit) - int(round_no))
        parts.append(f"【本题问答进度】第 {round_no} / {ask_limit} 轮，还剩 {left} 轮。")
    parts.append(f"【上一轮层级】{last_level if last_level is not None else '无'}")
    return "\n".join(parts)


def ask(question: dict, message: str, draft_text: str, anchors: dict,
        memory: list[dict], last_level: int | None, history: list[dict] | None = None,
        ai_cfg: dict | None = None, round_no: int | None = None,
        ask_limit: int = 15) -> dict:
    ctx = build_context(question, draft_text, anchors, memory, last_level, history,
                        round_no=round_no, ask_limit=ask_limit)
    t0 = time.time()
    # 学生自己接的模型：地址和密钥必须同时给，否则退回平台（绝不把平台的 key 发到别人的地址）
    cfg = ai_cfg or {}
    own_base = (cfg.get("base_url") or "").strip()
    own_key = (cfg.get("api_key") or "").strip()
    own = bool(own_base and own_key)
    if not own:
        own_base, own_key = "", ""
    model_name = (cfg.get("model") or "").strip() if own else ""
    model_name = model_name or MODEL
    if os.environ.get("MATH_AI") == "stub" or not (own or _key()):
        return {"text": "（演示模式：没有调用模型。）先说说你已经想到哪一步，我再顺着你的思路往下接。",
                "level": 1, "model": "stub", "prompt_version": PROMPT_VERSION,
                "context_hash": hashlib.sha256(ctx.encode("utf-8")).hexdigest()[:12],
                "injected_chars": len(ctx), "latency_ms": 0, "stub": True,
                "thinking": thinking_enabled(), "usage": None}
    # 开思考时，思维链也算在 max_tokens 里。预算给宽：上限不是成本，卡小了只会截断。
    supports_thinking = (not own) or ("deepseek" in own_base.lower())
    max_tokens = 12000 if (supports_thinking and thinking_enabled()) else 4000
    token_key, use_temp = _model_opts(model_name)
    payload = {
        "model": model_name, token_key: max_tokens,
        **_thinking_for(own, own_base),
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": ctx + "\n\n【学生的问题】\n" + message.strip()[:2000]}],
    }
    if use_temp:
        payload["temperature"] = 0.3
    err = ""
    usage = None
    try:
        data = _post(payload, timeout=150,
                     url=chat_url(own_base) if own else None,
                     key=(own_key or None) if own else None)
        text = (data["choices"][0]["message"]["content"] or "").strip()
        model = data.get("model", model_name)
        usage = data.get("usage")
        stub = False
    except Exception as e:
        err = f"{type(e).__name__}: {e}"[:200]
        if own:
            text = ("（你自己接的模型没连上：" + err[:80] +
                    "。去「我的 AI」检查接口地址 / 密钥 / 模型名，或者先清空配置用回平台的模型。）")
        else:
            text = "（这次没连上模型，你问的问题没丢——等几秒把刚才那句再发一次就行。）"
        model = model_name + " (error)"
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
            "injected_chars": len(ctx), "latency_ms": int((time.time() - t0) * 1000),
            "stub": stub, "error": err, "thinking": thinking_enabled(), "usage": usage}
