# -*- coding: utf-8 -*-
"""出题产线：分步生成、每步过闸门（web 与 CLI 共用）。

  A 题面 + 标准解答 + 可机器验证的断言   → 正确性 / 干净度 / 去重 / 约束
  B 锚点                                 → validator 存在、参考值跑得通
  C 三步校验                             → 角度不能和锚点重复、参考输入跑得通
  D 评分依据 + 界面 + 元数据              → 映射完整

每一步都能单独重来；校验可以整条删掉，锚点不能为空。
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import re
import time
import uuid
from difflib import SequenceMatcher
from pathlib import Path

import ai_helper
import chapters
import similarity
import store
import validators

ROOT = Path(__file__).resolve().parent.parent
# 与 store.DATA 保持一致：MATH_DATA 隔离测试时出题草稿也不写正式 data/。
DRAFT_DIR = store.DATA / "gen_drafts"
# 教师端出题用的模型配置（base_url/api_key/model）；空 = 用平台自己的
_AI_CFG: contextvars.ContextVar = contextvars.ContextVar("gen_ai_cfg", default=None)
_LANG: contextvars.ContextVar = contextvars.ContextVar("gen_lang", default=None)
PROGRESS = contextvars.ContextVar("gen_progress", default=None)


def report_progress(stage: str, percentage: int) -> None:
    callback = PROGRESS.get()
    if callback:
        callback(stage, percentage)


def set_ai_cfg(cfg: dict | None) -> None:
    _AI_CFG.set(cfg or None)


def current_ai_cfg() -> dict:
    return _AI_CFG.get() or {}


def current_model() -> str:
    return (current_ai_cfg().get("model") or "").strip() or ai_helper.MODEL


def set_lang(lang: str | None) -> None:
    v = (lang or "").strip().lower()
    _LANG.set(v if v in ("en", "zh") else None)


def current_lang() -> str | None:
    return _LANG.get()


def _len_rule(long: bool = False) -> str:
    if current_lang() == "en":
        return "80–280 words" if long else "60–230 words"
    return "120–800 字" if long else "80–600 字"
PROMPT_VERSION = "gen-v5"
# v3：同一轮里按新要求重出（带上一版 + 改动），做不到就明说；v2：综合题模式；v1：初版。
# 改了提示词就把这个号加一。


class Impossible(Exception):
    """模型说这条要求做不到（和数学事实或要求自身矛盾）。"""

BLACKLIST = ["核", "秩", "零空间", "行空间", "列空间", "正交化", "投影公式",
             "Gram", "Schmidt"]
DIRTY = ["等等", "算错了", "重新找", "刚才", "抱歉", "订正", "口误"]

# 老师可以勾选的可验证约束：key → (显示文案, 对模型的要求)
RULES = {
    "numbers": ("题面必须含具体数值或矩阵",
                "题面里必须出现具体数值或矩阵，不能只有符号"),
    "counterexample": ("结论是否定的，且给出具体反例",
                       "题目的正确结论必须是否定的。标准解答给出具体反例；至少一条可机器验证的断言须说明该反例验证了什么，并明确标注「反例」或 counterexample。expect 由校验判定语义决定，可以是 true 或 false。"),
    "no_recipe": ("题面不得出现解法步骤词（先求 / 先算 / 第一步）",
                  "题面里不能出现先求 / 先算 / 第一步 这类解法提示"),
}
RULES_EN = {
    "numbers": "The statement must contain concrete numbers or a matrix",
    "counterexample": "The correct answer must be negative, with a concrete counterexample",
    "no_recipe": "The statement must not contain solution-step phrases (first find / first compute / step 1)",
}
STUDENT_ACTIONS = {
    "choose_method": ("选择方法并说明适用条件", "Choose a method and justify its conditions",
                      "提交所选方法、适用条件，以及这些条件在本题中成立的依据。"),
    "verify_claim": ("审查结论并给出核验依据", "Audit a claim and provide verification",
                     "提交对具体结论的判断，并用计算或推理说明依据。"),
    "counterexample": ("反驳结论并提交反例", "Refute a claim with a counterexample",
                       "提交反例，说明它满足原命题的前提，并核验它如何推翻结论。"),
    "construct_check": ("构造对象并验证性质", "Construct an object and verify its properties",
                        "提交构造结果，并用可检查的量或推理核验指定性质。"),
}


def _authoring_requirements(action: str, rules: list[str] | tuple[str, ...], *, review: bool = False) -> str:
    lines = []
    if action in STUDENT_ACTIONS:
        zh, _, evidence = STUDENT_ACTIONS[action]
        lines.append(f"学生主要任务（action:{action}）：{zh}。作答证据：{evidence}")
        if review:
            lines.append("根据题面和公开交付要求，指出学生实际需要提交哪项证据。"
                         "若任务未要求该证据，将缺失项写入 problems。把证据或缺失项摘要写入 action_evidence。")
    if "counterexample" in rules:
        lines.append(RULES["counterexample"][1])
        if review:
            lines.append("核对反例满足原命题前提且推翻结论，并核对标注的断言确实检验该反例或对应结论。有问题写入 problems。")
    return "\n" + "\n".join(lines) + "\n" if lines else ""


def _draft_options(rules: list[str] | tuple[str, ...], judgment: str, cognitive: str, action: str) -> str:
    extra = _authoring_requirements(action, rules)
    for key in ("numbers", "no_recipe"):
        if key in rules:
            extra += "\n必须满足：" + RULES[key][1]
    if judgment:
        extra += "\n老师选的学生判断类型：" + judgment
    if cognitive:
        extra += "\n老师选的目标认知活动：" + cognitive
    return extra

# 锚点类型和校验器必须对得上：number_in_range 不能拿来判向量
NUMERIC_VALIDATORS = {"number_in_range", "int_list_equal", "quadratic_form",
                      "solution_dim", "text_has_number", "determinant",
                      "eigenvalue", "singular_value"}
# 断言里点了名的量，目录里必须真有能算它的校验器；没有就别拿别的凑
CLAIM_NEEDS = {"行列式": "determinant", "特征值": "eigenvalue", "特征向量": "eigenvector",
               "奇异值": "singular_value", "Cholesky": "cholesky_factor",
               "迹": None, "逆矩阵": None}
VECTOR_VALIDATORS = {"matvec", "affine_map", "in_kernel", "orthonormal", "projection_check", "residual_check",
                     "path_compare", "linear_combo", "closest_point_witness", "pair_difference",
                     "orthogonal_to", "in_span", "matrix_equal", "quadratic_form",
                     "affine_projection", "affine_closest_witness", "distortion_witness",
                     "vector_equal", "eigenvector", "cholesky_factor",
                     "negative_quadratic_witness"}

CORE = """你是《人工智能中的数学》(Mathematics for AI) 课程的出题产线。课程覆盖：
仿射空间与线性映射、范数/内积/正定、投影、矩阵分解（特征分解/SVD/低秩/Cholesky）、
微分与梯度（Jacobian/泰勒展开）、反向传播与自动微分。
你每次只做被要求的那一步，不要提前设计别的部分。
只输出一个 JSON 对象：不要 markdown 代码块、不要任何解释文字。"""

CATALOG = """校验器目录（name: params）：
matvec {W, y, min?}         x 代入 Wx，与 y 比对
in_kernel {W, nonzero?, tol?} 向量满足 Wx=0
orthonormal {count?, dim?, orthogonal_to?} 两两正交、单位长
projection_check {B, x}     p 是否等于 B(BᵀB)⁻¹Bᵀx
residual_check {B, x, projection_key}  r = x − p 且 Bᵀr = 0
matrix_equal {expected, tol?}     矩阵逐项相等
path_compare {A, A_hat, nonzero_z?}  [z, 路径一, 路径二]
number_in_range {min?, max?, abs_lt?}
linear_combo {B, target_key}  λ 使 Bλ 等于某锚点
closest_point_witness {B, x, projection_key} 另取一点，验证不比 p 更近
pair_difference {source_key} 两个锚点向量之差
int_list_equal {values}
orthogonal_to {v, nonzero?}
in_span {basis}             向量是否在给定向量组张成里
outside_span {basis}        向量是否不在张成里（找反例用）
affine_projection {B, x0, y}  y 在 x0+span(B) 上的最近点
affine_closest_witness {B, x0, y, projection_key} 在集合里另取一点，验证不比 p 更近
distortion_witness {A}       这对点被 A 拉伸/压缩了（用来否定「保距」）
quadratic_form {M, expect?} xᵀMx 是否等于期望值
determinant {expect?, tol?}  方阵的行列式是否等于期望值
affine_map {A, b, y}       仿射映射 T(x)=Ax+b 的值（answer 填输入 x）
positive_definite {}        对称矩阵是否正定
vector_equal {expected}     向量与期望值逐项相等
eigenvalue {A, expect?}     数是不是 A 的特征值（det(A−λI)=0）
eigenvector {A, expect_lambda?} 非零向量 v 是否满足 Av=λv
singular_value {A, expect?} 数是不是 A 的奇异值（σ² 是 AᵀA 的特征值）
cholesky_factor {A}         正对角下三角 L 是否满足 LLᵀ=A
negative_quadratic_witness {M} 非零向量 q 使 qᵀMq<0（否定半正定用）
solution_dim {A, b, extra?} 线性方程组解集维数（无解 −1）
text_contains {any_of}      文本含关键词（any_of 是二维数组）
manual {}                   只存档，教师复核（只能给 text 类型锚点用）"""


# 这些校验器要读同题别的对象，第 A 步（还没有锚点）本来就不许用，目录也别给它
_CTX_PREFIXES = ("residual_check", "linear_combo", "pair_difference",
                 "closest_point_witness", "quadratic_form_norm")


def _catalog_for_claims() -> str:
    lines = CATALOG.splitlines()
    head, rest = lines[0], lines[1:]
    keep = [ln for ln in rest if not ln.startswith(_CTX_PREFIXES)]
    return "\n".join([head] + keep)


CATALOG_CLAIMS = _catalog_for_claims()


def ask(prompt: str, max_tokens: int = 2600, thinking: bool | None = None) -> str:
    """出题用的一次调用。

    thinking=None（默认）：跟着 MATH_GEN_THINKING 走，服务器上开着。
    开思考时输出预算自动抬到 32768——思维链和正文共用 max_tokens：
    实测一道题一次生成会花 11000 tokens（约 21000 字符推理 + 2700 字符正文），
    给 8192 就会被截断、正文为空；给 32768 能正常收尾（finish=stop）。
    上限是我们自己传的 max_tokens，不是模型的硬上限（实测 API 接受 262144）。
    """
    lang = current_lang()
    if lang == "en":
        prompt = ("【输出语言】请把所有给人看的文字用英文写：题面、交付要求、标准解答、integration、"
                  "anchors 的 label/hint、checks 的 title/prompt、brief/design/requirements 全部英文；"
                  "JSON 的键名保持原样，数学公式不变。\n\n" + prompt)
    elif lang == "zh":
        prompt = ("【输出语言】请把所有给人看的文字用中文写；JSON 的键名保持原样，数学公式不变。\n\n"
                  + prompt)
    cfg = current_ai_cfg()
    base = (cfg.get("base_url") or "").strip()
    key = (cfg.get("api_key") or "").strip()
    own = bool(base and key)
    model = (cfg.get("model") or "").strip() or ai_helper.MODEL
    supports_thinking = (not own) or ("deepseek" in base.lower())
    on = ai_helper.thinking_enabled("MATH_GEN_THINKING") if thinking is None else bool(thinking)
    on = bool(on and supports_thinking)
    token_key, use_temp = ai_helper._model_opts(model)
    payload = {
        "model": model,
        token_key: max(max_tokens, 32768) if supports_thinking else max(max_tokens, 6000),
        "messages": [{"role": "system", "content": CORE},
                     {"role": "user", "content": prompt}],
    }
    if supports_thinking:
        payload["thinking"] = {"type": "enabled" if on else "disabled"}
    if use_temp:
        payload["temperature"] = 0.3
    data = ai_helper._post(payload, timeout=300,
                           url=ai_helper.chat_url(base) if own else None,
                           key=key if own else None)
    ch = (data.get("choices") or [{}])[0]
    text = (ch.get("message") or {}).get("content") or ""
    if not text.strip():
        raise RuntimeError("模型这一版没写出正文（finish_reason=%s，输出预算 %s）"
                           % (ch.get("finish_reason"), payload["max_tokens"]))
    return text


def jparse(text: str) -> dict:
    t = (text or "").strip().strip("'").strip()
    if "{" in t:
        t = t[t.index("{"): t.rindex("}") + 1]
    return json.loads(t)


def node_brief(chapter: str, nodes: list[str]) -> str:
    """把知识图谱里这几个节点的东西（关键词、学生常犯的错、子目标）拼给人看。"""
    ch = chapters.get(chapter)
    if not ch:
        raise ValueError("章节不存在：" + str(chapter))
    known = {n["id"]: n for n in ch.get("nodes") or []}
    missing = [n for n in nodes if n not in known]
    if missing:
        raise ValueError("知识点不存在：" + "、".join(missing))
    out: list[str] = []
    for nid in nodes:
        n = known[nid]
        out.append(f"- {n['title']}")
        kw = n.get("keywords") or []
        if kw:
            out.append("  这节课的关键词：" + "、".join(str(k) for k in kw[:8]))
        mc = n.get("misconceptions") or []
        if mc:
            out.append("  学生常犯的错：")
            for i, m in enumerate(mc[:4], 1):
                out.append(f"    {i}) {m}")
        sub = n.get("subgoals") or []
        if sub:
            out.append("  这一步的子目标：" + "；".join(str(s) for s in sub[:4]))
    return "\n".join(out)


def node_titles(chapter: str, nodes: list[str]) -> dict:
    ch = chapters.get(chapter)
    if not ch:
        raise ValueError("章节不存在：" + str(chapter))
    known = {n["id"]: n for n in ch.get("nodes") or []}
    missing = [n for n in nodes if n not in known]
    if missing:
        raise ValueError("知识点不存在：" + "、".join(missing))
    return {n: known[n]["title"] for n in nodes}


# ---------------------------------------------------------------- 跨讲综合题
CROSS_PATH = ROOT / "data" / "graph" / "mathforai-cross.json"
EDGE_CN = {"prerequisite": "前置", "application": "应用", "generalization": "推广",
            "special_case": "特例", "contrast": "对照", "analogy": "类比"}
_cross_cache: dict | None = None


def cross_graph() -> dict:
    global _cross_cache
    if _cross_cache is None:
        if not CROSS_PATH.exists():
            raise ValueError("跨讲图不存在：先跑 python scripts/build_math_graph.py --build")
        _cross_cache = json.loads(CROSS_PATH.read_text(encoding="utf-8"))
    return _cross_cache


def themes() -> list[dict]:
    return list(cross_graph().get("themes") or [])


def theme(theme_id: str) -> dict:
    if (theme_id or "").strip() == "custom":
        return {"id": "custom", "title": "自定义组合",
                "goal": "老师自己选 2–4 个节点，串成一道跨讲综合题",
                "path": [], "hooks": []}
    for t in themes():
        if t.get("id") == theme_id:
            return t
    raise ValueError("主线不存在：" + str(theme_id))


def qkey(pair) -> str:
    return f"{pair[0]}:{pair[1]}"


def parse_nodes(nodes: list[str]) -> list[list[str]]:
    out = []
    for n in nodes:
        s = str(n).strip()
        if ":" in s:
            a, b = s.split(":", 1)
            out.append([a.strip().upper(), b.strip()])
        else:
            raise ValueError("综合题的节点要写成 讲:节点（例如 L04:svd），收到：" + s)
    return out


def theme_node_pairs(theme_id: str) -> list[list[str]]:
    return [list(p) for p in (theme(theme_id).get("path") or [])]


def node_brief_cross(pairs: list[list[str]]) -> str:
    """跨讲节点的导读：每讲各一段，带上常犯的错和子目标（与单讲版同源）。"""
    out: list[str] = []
    for lec, nid in pairs:
        n = chapters.node(lec, nid)
        if not n:
            raise ValueError(f"知识点不存在：{lec}:{nid}")
        out.append(f"- [{lec}] {n['title']}")
        kw = n.get("keywords") or []
        if kw:
            out.append("    关键词：" + "、".join(str(k) for k in kw[:8]))
        mc = n.get("misconceptions") or []
        if mc:
            out.append("    学生常犯的错：")
            for i, m in enumerate(mc[:3], 1):
                out.append(f"      {i}) {m}")
        sub = n.get("subgoals") or []
        if sub:
            out.append("    步骤：" + "；".join(str(s) for s in sub[:4]))
    return "\n".join(out)


def cross_brief(pairs: list[list[str]]) -> str:
    """把所选节点之间**已有的跨讲边**列出来，模型只能从这些关系里挑桥。"""
    want = {tuple(p) for p in pairs}
    lines = []
    for e in cross_graph().get("edges") or []:
        a, b = tuple(e["from"]), tuple(e["to"])
        if a in want and b in want:
            kind = EDGE_CN.get(e["type"], e["type"])
            lines.append(f"- {qkey(a)} → {qkey(b)}（{kind}）：{e.get('why')}")
    for a, b in selection_links(pairs):
        if a[0] == b[0]:
            lines.append(f"- {qkey(a)} ↔ {qkey(b)}（讲内图关系）")
    return "\n".join(lines)


def selection_links(pairs=None) -> list[tuple]:
    """出题用的节点邻接，亦提供给教师选点界面。"""
    links = [(tuple(e["from"]), tuple(e["to"])) for e in cross_graph()["edges"]]
    for chapter in chapters.CHAPTERS:
        lec = chapter["code"]
        for node in chapter["nodes"]:
            for other in [*node["prerequisites"], *node["contrast"], node["broader"]]:
                if other:
                    links.append(((lec, node["id"]), (lec, other)))
    if pairs is None:
        return links
    selected = {tuple(p) for p in pairs}
    return [(a, b) for a, b in links if a in selected and b in selected]


def _check_theme_selection(theme_id: str, pairs: list[list[str]], *,
                           require_connected: bool = True) -> list[str]:
    bad = []
    is_custom = (theme_id or "").strip() == "custom"
    t = theme(theme_id)
    path = {tuple(p) for p in t.get("path") or []}
    if not (2 <= len(pairs) <= 4):
        bad.append(f"综合题要选 2–4 个节点（现在 {len(pairs)} 个）")
    if not is_custom:
        for p in pairs:
            if tuple(p) not in path:
                bad.append(f"{qkey(p)} 不在主线「{t.get('title')}」的路径上——综合题只能沿一条主线选节点")
    for p in pairs:
        if not chapters.node(p[0], p[1]):
            bad.append(f"知识点不存在：{qkey(p)}")
    lecs = {p[0] for p in pairs}
    if len(lecs) < 2:
        bad.append("只选了一讲里的节点：综合题必须跨至少两讲")
    if len(set(tuple(p) for p in pairs)) != len(pairs):
        bad.append("节点重复选了")
    # 必须有至少一条跨讲边把两讲接上（否则「综合」没有依据）
    links = selection_links(pairs)
    want = {tuple(p) for p in pairs}
    if not any(a[0] != b[0] for a, b in links):
        bad.append("所选节点之间没有跨讲边：换一条主线，或换成有真实跨讲关系的节点")
    elif require_connected:
        reached = {tuple(pairs[0])}
        for _ in range(len(want) - 1):
            for a, b in links:
                if a in reached or b in reached:
                    reached.update((a, b))
        if reached != want:
            bad.append("所选节点未连为同一组，请调整：" + "、".join(map(qkey, sorted(want - reached))))
    return bad


def stage_draft_composite(theme_id: str, pairs: list[list[str]], intent: str,
                          rules: list[str] | None = None, ref: str = "",
                          prev: dict | None = None, history: list[str] | None = None,
                          note: str = "", judgment: str = "", cognitive: str = "",
                          action: str = "") -> dict:
    rules = rules or []
    t = theme(theme_id)
    bad = _check_theme_selection(theme_id, pairs)
    if bad:
        raise ValueError("；".join(bad))
    extra = _draft_options(rules, judgment, cognitive, action)
    is_custom = (theme_id or "").strip() == "custom"
    path_pairs = pairs if is_custom else (t.get("path") or [])
    path_txt = "\n".join(
        f"{i}. [{p[0]}] {qkey(p)} {((chapters.node(p[0], p[1]) or {}).get('title') or '')}"
        for i, p in enumerate(path_pairs, 1))
    path_intro = ("老师自选的节点组合（必须全部用上，节点间必须靠下面已有的跨讲关系桥接，不要自己发明关系）："
                  if is_custom else
                  "整条主线的路径（只能从这里选，且只能选下面勾中的节点）：")
    base = (f"这是**跨讲综合题**，不是单讲题。复习主线：{t.get('title')}\n"
            f"主线目标：{t.get('goal')}\n\n"
            f"{path_intro}\n{path_txt}\n\n"
            f"老师勾中的节点（必须全部用上，跨 {len({p[0] for p in pairs})} 讲）：\n"
            + node_brief_cross(pairs)
            + "\n\n所选节点之间的课程关系（至少用一条跨讲关系桥接）：\n"
            + cross_brief(pairs)
            + f"\n\n老师想要什么：{intent}\n\n"
            "先只产出【题面 + 标准解答 + 可机器验证的断言 + 综合说明（integration）】，"
            "不要设计锚点、校验、界面。\n"
            "JSON 结构：\n"
            '{"brief": {"scenario": "...", "deliverable": "...", "points": ["..."], "forbidden": ["..."], "risks": ["..."]},\n'
                        ' "alignment": [{"choice": "constraint:numbers", "where": "题面里哪一句/哪一段", "how": "它怎样体现这条选择"}],\n'
' "title": "...", "statement": "...", "delivery": "...", "solution": "...",\n'
            ' "integration": {"bridge": "一句话说清这道题靠哪个跨讲关系把两讲接起来",\n'
            '                 "uses": [{"node": "L04:svd", "how": "这道题里它具体用来做什么"}],\n'
            '                 "remove_test": "如果删掉其中一个知识点，这道题会坏在哪"},\n'
            ' "solution_claims": [{"text": "解答里的原话", "validator": {"name": "...", "params": {}},\n'
            '                      "input": <喂给校验器的值>, "expect": true}]}\n\n'
            "硬规则：\n"
            "- **一道题，不是两道题**：一个情境、一次交付；题面里不许出现「第一问 / 第二问 / 问题一 / 任务一 / (1)(2)」这类分栏；\n"
            "- alignment 逐条定位主要任务、约束和高级标签：choice 用 action:key / constraint:key / judgment:xxx / cognitive:xxx；"
            "where 引用题面或公开交付要求，how 说明对应的作答证据。无选择时填 []。\n"
            "- **题面至少分 3 个自然段**（背景 / 数据条件 / 任务），用空行分隔；不要用标题或编号小问。\n"
            "- **必须有一个桥接步骤**：标准解答里要出现「A 的结果喂给 B」的那一步（例如先用 SVD 得到 σ、再算投影；"
            "先用 Cholesky 得到 A、再生成样本）；把这一步写进 integration.bridge；\n"
            "- **删一个就塌**：integration.remove_test 要能说清「没有这个节点，题会变成什么样子」（变简单/做不出/条件不够）；\n"
            "- integration.uses 必须逐个覆盖老师勾中的节点，node 写成 讲:节点；\n"
            "- 题面 markdown + LaTeX，" + _len_rule(True) + "，任务式陈述；读题仍要有建模过程（情境必须先于公式）；\n"
            "- **要打到两讲各自的常见错上**：题面要能暴露勾中节点里至少两条「学生常犯的错」，标准解答里要把错示范出来；\n"
            "- 标准解答必须是最终稿（不许「等等 / 算错了」），且长度要撑得起两个知识点；\n"
            "- 具体数值断言 ≥4 条，写进 solution_claims，必须能独立验证（不要用 residual_check / linear_combo / "
            "pair_difference / closest_point_witness 这类要引用同题别的对象的判法）；\n"
            "- 行列式用 determinant；特征值 / 迹 / 逆矩阵没有校验器，别写成断言；\n"
            "- 校验器只能从下面的目录里选：\n" + CATALOG_CLAIMS + extra)
    if (ref or "").strip():
        base += ("\n\n老师给了一份参考题目 / 素材（**只借考点和难度**，不许复制情境、数值、设问结构）：\n"
                 + ref.strip())
    base += _regen_ctx(prev, history, note)
    q = {}
    last_err = ""
    for i in range(3):
        try:
            q = jparse(ask(base, 3200))
            if isinstance(q, dict) and q.get("impossible"):
                raise Impossible(str(q["impossible"])[:200])
        except Impossible:
            raise
        except Exception as exc:
            base += ("\n\n【上一版不是合法 JSON（多半被截断了），按上面的结构重新完整输出一次】\n"
                     + str(exc)[:160])
            continue
        issues = (check_draft(q, lo=120, hi=800) + check_rules(q, rules)
                  + check_composite(q, theme_id, pairs))
        if not issues:
            return q
        base = base.split("\n\n【上一版的问题")[0] + (
            "\n\n【上一版的问题，逐条改掉，其余保持】\n" + "\n".join("- " + x for x in issues)
            + "\n\n上一版：\n" + json.dumps(q, ensure_ascii=False))
    if isinstance(q, dict) and q.get("statement") and q.get("solution"):
        return q      # 闸门没过但题目是完整的：交给复核去修，别在这里丢掉
    raise ValueError("模型这次没给出完整题目" + ("（" + last_err + "）" if last_err else "") +
                     "，再点一次；连续几次都这样就看服务器上的 app.log")


def check_composite(q: dict, theme_id: str, pairs: list[list[str]], *,
                    require_connected: bool = True) -> list[str]:
    """综合题专用闸门：跨讲、桥接、非拼接、覆盖、可判。"""
    bad = _check_theme_selection(theme_id, pairs, require_connected=require_connected)
    st = (q.get("statement") or "").strip()
    sol = q.get("solution") or ""
    if len(st) < 120:
        bad.append(f"题面只有 {len(st)} 字；综合题要有情境、条件和交付，至少 120 字")
    for w in ("第一问", "第二问", "第三问", "问题一", "问题二", "任务一", "任务二",
              "第1问", "第2问", "(1)", "（1）", "1）", "2）"):
        if w in st:
            bad.append(f"题面出现「{w}」——这是把一道题拆成两问，综合题要一次交付")
    if len(sol) < 300:
        bad.append(f"标准解答只有 {len(sol)} 字：两个知识点串起来通常写得更长，"
                   "要么题不够综合，要么解答把桥接步骤省了")
    claims = q.get("solution_claims") or []
    if len(claims) < 4:
        bad.append(f"综合题的可验证断言只有 {len(claims)} 条（要 ≥4）：跨两讲至少各留两处可验数值")
    integ = q.get("integration") or {}
    bridge = str(integ.get("bridge") or "").strip()
    if len(bridge) < 15:
        bad.append("integration.bridge 没写清桥接关系（≥15 字）")
    remove = str(integ.get("remove_test") or "").strip()
    if len(remove) < 10:
        bad.append("integration.remove_test 没写「删掉一个知识点题会怎么坏」")
    uses = integ.get("uses") or []
    if not isinstance(uses, list) or not uses:
        bad.append("integration.uses 为空：要逐条说明每个节点在题里做什么")
    else:
        used, hows = [], []
        for u in uses:
            if not isinstance(u, dict):
                bad.append("integration.uses 的每一项要是对象（node / how）")
                continue
            used.append(str(u.get("node") or "").strip())
            hows.append(str(u.get("how") or "").strip())
        want = {qkey(p) for p in pairs}
        miss = sorted(want - set(used))
        extra = sorted(set(used) - want)
        if miss:
            bad.append("integration.uses 没覆盖：" + "、".join(miss))
        if extra:
            bad.append("integration.uses 出现了没勾的节点：" + "、".join(extra))
        for i, h in enumerate(hows, 1):
            if len(h) < 8:
                bad.append(f"integration.uses 第 {i} 条没写「具体用来做什么」")
    return bad


def _request_review(prompt: str, *, max_tokens: int = 6000, retry: bool = True,
                    composite: bool = False, problem_limit: int = 5,
                    text_limit: int = 120, action: str = "") -> dict:
    if action in STUDENT_ACTIONS:
        prompt += '\n在同一个 JSON 对象中额外返回 "action_evidence": "学生须提交的证据或具体缺失项"。'
    attempts = [(max_tokens, None)] + ([(1400, False)] if retry else [])
    for budget, thinking in attempts:
        try:
            got = jparse(ask(prompt, budget, thinking=thinking))
        except Exception:
            continue
        if not isinstance(got, dict):
            continue
        problems, note = got.get("problems"), got.get("scenario_note")
        if not isinstance(problems, list) or any(
                not isinstance(p, str) or not p.strip() for p in problems
        ) or not isinstance(note, str):
            continue
        result = {"status": "completed", "problems": [p.strip()[:text_limit]
                  for p in problems[:problem_limit]], "scenario_note": note.strip()[:text_limit]}
        if composite:
            judgment, reason = got.get("composite"), got.get("why_not")
            if not isinstance(judgment, bool) or not isinstance(reason, str):
                continue
            result.update(composite=judgment, why_not=reason.strip()[:160])
        if action in STUDENT_ACTIONS:
            evidence = got.get("action_evidence")
            if not isinstance(evidence, str) or not evidence.strip():
                continue
            result["action_evidence"] = evidence.strip()[:240]
        return result
    result = {"status": "incomplete", "problems": [], "scenario_note": ""}
    if composite:
        result.update(composite=None, why_not="")
    return result


_COMPOSITE_REVIEW_RULE = (
    "综合判断：这些节点是否都为同一个任务所必需？删掉一个节点是否会改变任务？"
    "若只是 A、B 两道小题拼在一起，composite 填 false，why_not 说清哪里拼接。\n")


def _composite_review_context(q: dict, theme_id: str, pairs: list[list[str]]) -> str:
    t = theme(theme_id)
    nodes_txt = "、".join(f"[{lec}] {qkey([lec, nid])} {(chapters.node(lec, nid) or {}).get('title', '')}"
                          for lec, nid in pairs)
    return (f"综合主线「{t.get('title')}」，要求使用的节点：\n{nodes_txt}\n\n"
            f"课程关系：\n{cross_brief(pairs)}\n\n"
            f"综合说明：\n{json.dumps(q.get('integration'), ensure_ascii=False)}\n\n")


def _review_options(q: dict, action: str, rules: list[str]) -> str:
    extra = _authoring_requirements(action, rules, review=True)
    if extra:
        extra += f"公开交付要求：\n{q.get('delivery') or ''}\n\n"
    if "counterexample" in rules:
        extra += "可验证断言：" + json.dumps(q.get("solution_claims") or [], ensure_ascii=False) + "\n\n"
    return extra


def critique_composite(q: dict, theme_id: str, pairs: list[list[str]], *,
                       action: str = "", rules: tuple = ()) -> dict:
    """复核综合题的数学正确性及跨讲整合。"""
    prompt = ("你是综合题复核人。\n" + _composite_review_context(q, theme_id, pairs) +
              f"题面：\n{q.get('statement')}\n\n标准解答：\n{q.get('solution')}\n\n"
              + _review_options(q, action, rules) + "检查：\n"
              "① 数学：每个数值、每个反例是否成立？推理有没有跳步或矛盾？有问题写进 problems（必须改）。\n"
              + _COMPOSITE_REVIEW_RULE +
              "③ 情境：如果只是「设 A=…，求…」的纯计算题，或者情境不影响条件，在 scenario_note 写一句怎么补。\n"
              '只输出 JSON：{"problems": ["..."], "composite": true/false, "why_not": "", "scenario_note": ""}')
    return _request_review(prompt, max_tokens=1600, retry=False, composite=True, action=action)


def review_problems(review: dict) -> list[str]:
    problems = list(review["problems"])
    if review.get("composite") is False:
        problems.append(f"复核认为这还是拼接题：{review['why_not'] or '没说明'}")
    return problems


def revise_composite(q: dict, theme_id: str, pairs: list[list[str]], problems: list[str], *,
                     action: str = "", rules: tuple = ()) -> dict:
    t = theme(theme_id)
    fix = ("复核人对下面这道**跨讲综合题**提了意见。请改题面/解答/断言/综合说明，把问题真正解决掉。\n"
           f"主线：{t.get('title')}\n必须用上的节点：{', '.join(qkey(p) for p in pairs)}\n"
           + cross_brief(pairs) + _draft_options(rules, "", "", action)
           + "\n意见：\n" + "\n".join("- " + x for x in problems)
           + "\n\n题面：\n" + (q.get("statement") or "")
           + "\n\n解答：\n" + (q.get("solution") or "")
           + "\n\n断言：" + json.dumps(q.get("solution_claims"), ensure_ascii=False)
           + "\n\n现在综合说明：" + json.dumps(q.get("integration"), ensure_ascii=False)
           + f"\n\n原交付要求：{q.get('delivery') or ''}"
           + '\n\n只输出 JSON：{"statement": "...", "delivery": "...", "solution": "...", "solution_claims": [...],'
           ' "integration": {"bridge": "...", "uses": [...], "remove_test": "..."}}')
    new = jparse(ask(fix, 3200))
    for k in ("statement", "delivery", "solution", "solution_claims", "integration"):
        if new.get(k):
            q[k] = new[k]
    return q


def self_review_composite(q: dict, theme_id: str, pairs: list[list[str]],
                          rules: list[str] | None = None, rounds: int = 3, *, action: str = ""):
    """返回题、该版本的 AI 复核结果和机器检查问题。"""
    rules = rules or []
    report_progress("review", 38)
    c = critique_composite(q, theme_id, pairs, action=action, rules=rules)
    issues = check_draft(q, lo=120, hi=800) + check_rules(q, rules) + check_composite(q, theme_id, pairs)
    for index in range(rounds):
        if c["status"] != "completed":
            break
        note = c["scenario_note"]
        todo = review_problems(c) + issues + ([f"情境建议：{note}"] if note else [])
        if not todo:
            break
        report_progress("revise", 47 + index * 7)
        q = revise_composite(q, theme_id, pairs, todo, action=action, rules=rules)
        report_progress("review", 52 + index * 7)
        c = critique_composite(q, theme_id, pairs, action=action, rules=rules)
        issues = check_draft(q, lo=120, hi=800) + check_rules(q, rules) + check_composite(q, theme_id, pairs)
    return q, c, issues



def _regen_ctx(prev: dict | None, history: list[str] | None, note: str) -> str:
    """同一轮里重出：把「上一版 + 改了什么 + 之前提过什么」塞进提示词。"""
    if not prev and not history and not note:
        return ""
    out = ["\n\n【这是同一道题的又一轮，不是一道新课】"]
    if note:
        out.append(note)
    if history:
        out.append("老师这一轮提过的修改意见（按时间，越靠后越优先）：\n" +
                   "\n".join("- " + str(h)[:160] for h in history[-8:]))
    if prev:
        out.append("上一版题目（**不要原样照抄**：和新要求冲突的地方必须改掉，"
                   "不冲突的设定可以保留，省得每次从零编）：\n" +
                   json.dumps({"title": prev.get("title"), "statement": prev.get("statement")},
                              ensure_ascii=False))
    out.append("如果新要求怎么做都做不到（和数学事实矛盾，或者几条要求自己互相打架），"
               '不要硬编：直接输出 {"impossible": "一句话说明卡在哪"}，别的字段可以省略。')
    return "\n".join(out)


def _brief_note(d: dict, brief: dict) -> str:
    """把「老师这次改了什么」写成几句人话，喂给提示词。"""
    out = []
    if brief.get("mode") and brief.get("mode") != d.get("mode"):
        out.append("老师切换了出题模式（单讲 / 综合）。")
    if brief.get("chapter") and brief.get("chapter") != d.get("chapter"):
        out.append("老师把章节换成了 " + str(brief["chapter"]) + "。")
    if brief.get("nodes") and brief.get("nodes") != d.get("nodes"):
        out.append("老师重新勾了知识点：" + "、".join(map(str, brief["nodes"])))
    old_intent = (d.get("intent") or "").strip()
    new_intent = (brief.get("intent") or "").strip()
    if new_intent and new_intent != old_intent:
        out.append("老师把「想要什么」从「" + (old_intent or "（没写）") + "」改成了「" +
                   new_intent + "」，以新的为准。")
    old_rules = set(d.get("rules") or [])
    new_rules = set(brief.get("rules", d.get("rules")) or [])
    if new_rules != old_rules:
        add = [RULES[r][0] for r in sorted(new_rules - old_rules) if r in RULES]
        rem = [RULES[r][0] for r in sorted(old_rules - new_rules) if r in RULES]
        if add:
            out.append("新加的约束：" + "、".join(add))
        if rem:
            out.append("去掉的约束（别再照它写）：" + "、".join(rem))
    if "action" in brief and brief["action"] != (d.get("action") or ""):
        action = STUDENT_ACTIONS.get(brief["action"])
        out.append("老师更改了学生主要任务：" + (action[0] if action else "按当前出题意图决定"))
    return "\n".join("- " + x for x in out)


def redraft(d: dict, brief: dict) -> dict:
    """同一轮里按新要求重出题面（老师改了知识点 / 要求 / 约束之后走这里）。

    brief 里没给的字段沿用草稿原来的；给了就以新的为准。
    做不到时抛 Impossible。
    """
    mode = (brief.get("mode") or d.get("mode") or "single").strip()
    intent = (brief.get("intent") if brief.get("intent") is not None else d.get("intent") or "").strip()
    options = {key: brief.get(key, d.get(key)) or "" for key in ("judgment", "cognitive", "action")}
    if not intent and not options["action"]:
        raise ValueError("先写一句：想让学生判断什么")
    rules = [r for r in (brief.get("rules") if brief.get("rules") is not None
                         else d.get("rules") or []) if r in RULES]
    ref = (brief.get("ref") if brief.get("ref") is not None else d.get("ref") or "")
    note = _brief_note(d, brief)
    prev = d.get("question") or None
    hist = list(d.get("revisions") or [])
    if mode == "composite":
        theme_id = (brief.get("theme") or d.get("theme") or "").strip()
        pairs = parse_nodes(brief.get("nodes") or d.get("nodes") or [])
        return stage_draft_composite(theme_id, pairs, intent, rules, ref,
                                     prev=prev, history=hist, note=note,
                                     **options)
    chapter = (brief.get("chapter") or d.get("chapter") or "").strip()
    nodes = brief.get("nodes") or d.get("nodes") or []
    if not chapter or not nodes:
        raise ValueError("章节和知识点都要选")
    titles = node_titles(chapter, nodes)
    return stage_draft(chapter, nodes, intent, titles, rules, ref,
                       prev=prev, history=hist, note=note,
                       **options)


def stage_draft(chapter: str, nodes: list[str], intent: str, titles: dict,
                rules: list[str] | None = None, ref: str = "",
                prev: dict | None = None, history: list[str] | None = None,
                note: str = "", judgment: str = "", cognitive: str = "",
                action: str = "") -> dict:
    rules = rules or []
    extra = _draft_options(rules, judgment, cognitive, action)
    base = (f"章节：{chapter}\n知识点：\n"
            + node_brief(chapter, nodes)
            + f"\n\n老师想要什么：{intent}\n\n"
            "先只产出【题面 + 标准解答 + 可机器验证的断言】，不要设计锚点、校验、界面。\n"
            "JSON 结构：\n"
            '{"brief": {"scenario": "...", "deliverable": "...", "points": ["..."], "forbidden": ["..."], "risks": ["..."]},\n'
                        ' "alignment": [{"choice": "constraint:numbers", "where": "题面里哪一句/哪一段", "how": "它怎样体现这条选择"}],\n'
' "title": "...", "statement": "...", "delivery": "...", "solution": "...",\n'
            ' "solution_claims": [{"text": "解答里的原话", "validator": {"name": "...", "params": {}},\n'
            '                      "input": <喂给校验器的值>, "expect": true}]}\n\n'
            "硬规则：\n"
            "- 题面 markdown + LaTeX（行内 $...$，独立 $$...$$），" + _len_rule() + "，不出现连续小问；\n"
            "- alignment 逐条定位主要任务、约束和高级标签：choice 用 action:key / constraint:key / judgment:xxx / cognitive:xxx；"
            "where 引用题面或公开交付要求，how 说明对应的作答证据。无选择时填 []。\n"
            "- **题面至少分 3 个自然段**（背景 / 数据条件 / 任务），用空行分隔；不要用标题或编号小问。\n"
            "- **读题要有一个建模过程**：老师没给情境时，你自己设计一个合理的情境（数据压缩、图像/信号处理、"
            "传感器标定、最优化、推荐系统、误差评估……），把矩阵/向量放进这个情境里，学生要先看懂"
            "「谁要解决什么问题」，再把情境翻译成数学；\n"
            "- **禁止退化成纯计算题**：「给定矩阵 A，求 Av」「判断下列向量是否线性无关」这种没人问、"
            "没有约束的说法不行——情境不是开场白，它必须决定题目的条件和学生要判的东西；\n"
            "- **要打到学生常犯的错上**：上面列了这节课的「学生常犯的错」，题面情境必须能真的暴露其中"
            "至少一条（不是点到名字就算），标准解答里也要把这条错示范出来；\n"
            "- **标准解答必须是最终稿**：分步、结论明确，不许出现「等等 / 算错了 / 重新找」这类草稿痕迹；\n"
            "- 解答里每一个具体数值断言（反例、维数、某个点是否满足条件）都要写进 solution_claims，至少 3 条；\n"
            "- 断言必须**能独立验证**：不要用 residual_check / linear_combo / pair_difference / "
            "closest_point_witness 这类要引用同题别的对象的判法（这时还没有别的对象）；\n"
            "- claims 的 text 从解答原话里摘；否定性断言用 \"expect\": false；\n"
            "- 行列式用 determinant 判；向量对期望值用 vector_equal；特征值 / 特征向量 / 奇异值 / "
            "Cholesky 因子分别用 eigenvalue / eigenvector / singular_value / cholesky_factor；"
            "迹 / 逆矩阵 目前没有校验器，别写成断言；\n"
            "- 校验器只能从下面的目录里选：\n" + CATALOG_CLAIMS + extra)
    if (ref or "").strip():
        base += ("\n\n老师给了一份参考题目 / 素材（**只借考点和难度**，绝对不许复制它的情境、数值、设问结构）：\n"
                 + ref.strip())
    base += _regen_ctx(prev, history, note)
    q = {}
    last_err = ""
    for i in range(3):
        try:
            q = jparse(ask(base))
            if isinstance(q, dict) and q.get("impossible"):
                raise Impossible(str(q["impossible"])[:200])
        except Impossible:
            raise
        except Exception as exc:
            last_err = str(exc)[:160]
            base += ("\n\n【上一版不是合法 JSON（多半是被截断了），按上面的结构重新完整输出一次】\n"
                     + str(exc)[:160])
            continue
        issues = check_draft(q) + check_rules(q, rules)
        if not issues:
            return q
        base = base.split("\n\n【上一版的问题")[0] + (
            "\n\n【上一版的问题，逐条改掉，其余保持】\n" + "\n".join("- " + x for x in issues)
            + "\n\n上一版：\n" + json.dumps(q, ensure_ascii=False))
    if isinstance(q, dict) and q.get("statement") and q.get("solution"):
        return q      # 闸门没过但题目是完整的：交给复核去修，别在这里丢掉
    raise ValueError("模型这次没给出完整题目" + ("（" + last_err + "）" if last_err else "") +
                     "，再点一次；连续几次都这样就看服务器上的 app.log")


_TEX_WORDS = {"\\det": "det", "\\cdot": "·", "\\neq": "≠", "\\ne": "≠", "\\in": "∈",
              "\\top": "ᵀ", "\\mathbf{T}": "ᵀ", "\\mathsf{T}": "ᵀ", "\\times": "×",
              "\\lambda": "λ", "\\rho": "ρ", "\\theta": "θ", "\\alpha": "α", "\\beta": "β"}


def _plain(t: str, n: int = 30) -> str:
    """报错用：把断言原话里的 LaTeX 摘成一句人话，别把 \\begin{pmatrix} 甩给老师。"""
    s = t or ""
    s = re.sub(r"\\begin{[a-z]+}.*?\\end{[a-z]+}", "(矩阵)", s, flags=re.S)
    s = re.sub(r"\\frac{([^{}]*)}{([^{}]*)}", r"\1/\2", s)
    for k, v in _TEX_WORDS.items():
        s = s.replace(k, v)
    s = re.sub(r"\\[a-zA-Z]+\s*", "", s)
    s = s.replace("{", "").replace("}", "").replace("$", "").replace("\\", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s[:n] + ("…" if len(s) > n else "")


def check_draft(q: dict, ctx: dict | None = None, lo: int = 80, hi: int = 600) -> list[str]:
    """ctx=None 表示还没有锚点：需要锚点上下文的断言先跳过，入库前再用 ctx 复验一遍。"""
    if current_lang() == "en":
        # 英文按字符数会比中文长；上限放宽，避免把 110 词的正常题面判成超长。
        hi = 1800 if hi >= 800 else 1500
    bad = []
    st = (q.get("statement") or "").strip()
    sol = q.get("solution") or ""
    if not (lo <= len(st) <= hi):
        bad.append(f"题面 {len(st)} 字（要 {lo}–{hi}）")
    sub = [ln for ln in st.splitlines()
           if re.match(r"^\s*(\d+[.、)]|[(（]\d+[)）]|[①②③④⑤])", ln)]
    if len(sub) >= 2:
        bad.append(f"题面有 {len(sub)} 条编号小问（要改成任务式陈述）")
    for w in DIRTY:
        if w in sol:
            bad.append(f"标准解答里有草稿痕迹「{w}」")
    claims = q.get("solution_claims") or []
    if len(claims) < 3:
        bad.append(f"断言只有 {len(claims)} 条（要 ≥3）")
    nb = similarity.nearest(st, similarity.bank_statements(store.DB))
    if nb and nb["score"] >= 0.6:
        why = "用了和它同一个矩阵" if nb.get("same_matrix") else f"相似度 {nb['score']}"
        bad.append(f"和题库里的 {nb['code']}《{nb['title']}》太像（{why}）——换情境、换数据、换设问")
    for i, c in enumerate(claims):
        try:
            validators.validate_spec(c.get("validator"))
        except Exception as exc:
            bad.append(f"第 {i + 1} 条断言配置不对：{exc}")
            continue
        name = (c.get("validator") or {}).get("name")
        txt = c.get("text") or ""
        lack = [w for w, need in CLAIM_NEEDS.items() if w in txt and need != name]
        if lack:
            bad.append(f"第 {i + 1} 条断言说的是「{lack[0]}」，而判法用的是 {name}——目录里"
                       + ("要用 determinant 判行列式" if lack[0] == "行列式"
                          else f"没有能验{lack[0]}的校验器，换个能机器验的说法")
                       + "；不要拿别的校验器凑")
        if ctx is None and (validators.REGISTRY.get(name) or {}).get("context"):
            bad.append(f"第 {i + 1} 条断言用了「{name}」，它要引用同题别的对象；断言必须能独立验证——"
                       "换成自查的判法（matvec / matrix_equal / orthogonal_to / number_in_range 等）")
            continue
        try:
            r = validators.check(c.get("validator"), c.get("input"), ctx or {})
        except Exception as exc:
            if ctx is None:
                continue          # 用到别的断言/锚点，等有锚点再验
            bad.append(f"第 {i + 1} 条断言跑不通（{name}）：{exc}")
            continue
        if r.get("ok") is None:
            continue          # manual：只存档供教师复核，不算"没对上"
        if bool(r.get("ok")) is not bool(c.get("expect", True)):
            want = "成立" if c.get("expect", True) else "不成立"
            got = "成立" if r.get("ok") else "不成立"
            bad.append(f"第 {i + 1} 条断言写的是「{_plain(c.get('text'))}」（应{want}），"
                       f"机器算出来{got}：{r.get('detail')}")
    return bad


_COUNTEREXAMPLE_MARKER = re.compile(r"反例|\bcounter[ -]?examples?\b", re.I)
_SOLUTION_STEPS = re.compile(
    r"先求|先算|第一步|首先求|直接用公式|"
    r"\bfirst\s*[,，]?\s*(?:find|compute|calculate|solve|derive|multiply|apply|take|use|determine|evaluate)\b|"
    r"\bstep[ -]*(?:1|one)\b", re.I)


def check_rules(q: dict, rules: list[str], *, legacy_counterexample: bool = False) -> list[str]:
    """检查中英文题面的可检结构；反例的数学含义由 AI 与教师复核。"""
    bad = []
    st = q.get("statement") or ""
    claims = q.get("solution_claims") or []
    if "numbers" in rules:
        has_matrix = any(w in st for w in ("bmatrix", "pmatrix", "matrix}", "[["))
        nums = re.findall(r"(?<![\\A-Za-z])\d+(?:\.\d+)?", st)
        if not has_matrix and len(nums) < 2:
            bad.append("约束「含具体数值或矩阵」没满足：题面里没有矩阵，数字也不到 2 个")
    if "counterexample" in rules:
        if not any(_COUNTEREXAMPLE_MARKER.search(str(c.get("text") or ""))
                   or (legacy_counterexample and c.get("expect") is False)
                   for c in claims if isinstance(c, dict)):
            bad.append("请在可验证断言中用「反例」或 counterexample 标出具体反例及其验证内容")
    if "no_recipe" in rules:
        leaks = _SOLUTION_STEPS.findall(st)
        if leaks:
            bad.append("约束「不出现解法步骤词」没满足：题面里有「" + "、".join(leaks) + "」")
    return bad


def critique(q: dict, *, action: str = "", rules: tuple = ()) -> dict:
    """复核。返回 {"problems": [数学错误，必须改], "scenario_note": "情境不够好的一句话建议"}。"""
    prompt = ("你是复核人。检查两件事：① 数学正确性与自洽性；② 这道题有没有真情境。不评价文风。\n\n"
              f"题面：\n{q.get('statement')}\n\n标准解答：\n{q.get('solution')}\n\n"
              + _review_options(q, action, rules) +
              "① 逐条检查：每个具体数值、每个反例是否真的成立？推理有没有跳步、前后矛盾、条件用错？"
              "有问题才写进 problems（这是必须改的）。\n"
              "② 如果题面只是「设 A = ……，求/判断 ……」这种没有情境的纯计算题，或者情境只是开场白、"
              "不影响条件，就在 scenario_note 里写一句怎么补；觉得可以就留空。\n"
              '只输出 JSON：{"problems": ["..."], "scenario_note": ""}')
    return _request_review(prompt, action=action)


def review_teacher(q: dict, changes: list[dict] | None = None, *,
                   theme_id: str = "", pairs: list[list[str]] | None = None,
                   action: str = "", rules: tuple = ()) -> dict:
    """老师手改后的复核：只找硬问题，不挑刺；老师的改法是最终意图。

    返回 {"problems": [...], "scenario_note": ""}；不自动改稿。
    """
    notes = []
    for c in (changes or [])[-8:]:
        f = str(c.get("field") or "")
        before = str(c.get("before") or "")[:240]
        after = str(c.get("after") or "")[:240]
        notes.append(f"- {f}：{before!r} → {after!r}")
    change_txt = "\n".join(notes) if notes else "（没有记录到具体字段差异；按当前稿复核）"
    prompt = ("你是出题复核人。老师刚手动改了下面这道题；**老师的改动是最终意图，优先于你的偏好**。\n"
              "不要为了提建议而提建议，不要评论文风、措辞、难度高低、情境好坏。\n"
              "只有在以下情况才写进 problems：① 数学上有错；② 题面与标准解答自相矛盾；"
              "③ 老师的改动让题面、解答、锚点、校验之间对不上；④ 改动使要求无法从题面推出。\n"
              "没有硬问题就返回空数组，不要硬找。\n\n"
              f"老师这次的改动：\n{change_txt}\n\n"
              f"题面：\n{q.get('statement')}\n\n标准解答：\n{q.get('solution')}\n\n"
              f"公开交付要求：\n{q.get('delivery') or ''}\n\n"
              f"锚点：{json.dumps(q.get('anchors') or [], ensure_ascii=False)}\n\n"
              f"校验：{json.dumps(q.get('checks') or [], ensure_ascii=False)}\n\n")
    prompt += _review_options(q, action, rules)
    if theme_id:
        prompt += _composite_review_context(q, theme_id, pairs or []) + _COMPOSITE_REVIEW_RULE
        prompt += '只输出 JSON：{"problems": ["..."], "scenario_note": "", "composite": true/false, "why_not": ""}'
    else:
        prompt += '只输出 JSON：{"problems": ["..."], "scenario_note": ""}'
    return _request_review(prompt, composite=bool(theme_id), problem_limit=4, text_limit=200, action=action)


def self_review(q: dict, rules: list[str] | None = None,
                rounds: int = 3, *, action: str = "") -> tuple[dict, dict, list[str]]:
    """复核 + 闸门 → 有问题就自己改，改到都过了或用完轮数。

    返回题、该版本的 AI 复核结果和机器检查问题。
    """
    rules = rules or []
    report_progress("review", 38)
    c = critique(q, action=action, rules=rules)
    probs, note = c["problems"], c["scenario_note"]
    issues = check_draft(q) + check_rules(q, rules)
    for index in range(rounds):
        if c["status"] != "completed" or (not probs and not issues and not note):
            break
        todo = probs + issues + (["情境建议：" + note] if note else [])
        try:
            report_progress("revise", 47 + index * 7)
            q = revise(q, todo, action=action, rules=rules)
        except Exception:
            break            # 改稿这一步炸了（模型输出残缺），保留现在这版，别把整次生成打成 500
        report_progress("review", 52 + index * 7)
        c = critique(q, action=action, rules=rules)
        probs, note = c["problems"], c["scenario_note"]
        issues = check_draft(q) + check_rules(q, rules)
    return q, c, issues


def revise_by_instruction(q: dict, instruction: str, rules: list[str] | None = None, *,
                          action: str = "") -> tuple[dict, list[str]]:
    """老师对初稿提一条意见，就在这稿上改——不是重出。返回 (改后的题, 闸门问题)。"""
    rules = rules or []
    base = ("老师看了下面这道题的初稿，提了修改意见。请**在这稿上改**，其余部分尽量保持原样。\n\n"
            f"题面：\n{q.get('statement')}\n\n标准解答：\n{q.get('solution')}\n\n"
            f"断言：{json.dumps(q.get('solution_claims'), ensure_ascii=False)}\n\n"
            f"老师的意见：{instruction.strip()}\n\n"
            + _draft_options(rules, "", "", action) + "\n"
            "硬规则：\n"
            "- 只改意见涉及的地方，没提到的保持原样；\n"
            "- 改了数值 / 条件，标准解答和 solution_claims 必须同步改，断言仍要能独立验证（≥3 条）；\n"
            "- 题面仍是任务式陈述，" + _len_rule() + "，不出现编号小问；\n"
            "- 输出 JSON：{\"title\": \"...\", \"statement\": \"...\", \"delivery\": \"...\", \"solution\": \"...\","
            " \"solution_claims\": [...]}")
    for i in range(2):
        try:
            new = jparse(ask(base, 2600))
        except Exception as exc:
            return q, [f"改稿没返回可解析的 JSON：{exc}"]
        cand = dict(q)
        for k in ("title", "statement", "solution", "solution_claims"):
            if new.get(k):
                cand[k] = new[k]
        if new.get("delivery"):
            cand["delivery"] = new["delivery"]
        issues = check_draft(cand) + check_rules(cand, rules)
        if not issues:
            return cand, []
        base += ("\n\n【这一版还有问题，改掉但保留老师的意见】\n" + "\n".join("- " + x for x in issues)
                 + "\n\n这一版：\n" + json.dumps(cand, ensure_ascii=False))
    return cand, issues


def revise(q: dict, problems: list[str], *, action: str = "", rules: tuple = ()) -> dict:
    # 模型偶尔会漏字段（"solution": null），这里一律兜底成空串，别让一道题把整次生成打成 500
    fix = ("复核人对下面这道题提了意见。请**改题面和/或解答与断言**，把问题真正解决掉。\n意见：\n"
           + "\n".join("- " + x for x in problems)
           + "\n\n题面：\n" + (q.get("statement") or "")
           + "\n\n原交付要求：\n" + (q.get("delivery") or "")
           + "\n\n解答：\n" + (q.get("solution") or "")
           + "\n\n断言：" + json.dumps(q.get("solution_claims") or [], ensure_ascii=False)
           + _draft_options(rules, "", "", action)
           + '\n\n只输出 JSON：{"statement": "...", "delivery": "...", "solution": "...", "solution_claims": [...]}')
    new = jparse(ask(fix))
    for k in ("statement", "delivery", "solution", "solution_claims"):
        if new.get(k):
            q[k] = new[k]
    return q


# ---------------------------------------------------------------- B 锚点
def stage_anchors(q: dict) -> list[dict]:
    base = ("下面是**已经通过正确性检查**的题目和标准解答。请只为它设计锚点（学生必须交出的具体对象）。\n\n"
            f"题面：\n{q.get('statement')}\n\n公开交付要求：\n{q.get('delivery') or ''}\n\n标准解答：\n{q.get('solution')}\n\n"
            '输出 JSON：{"anchors": [{"key": "k1", "type": "vectors|vector|matrix|number|numbers|ints|text",'
            ' "label": "...", "hint": "...", "dim": 3, "count": 3, "rows": 3, "cols": 2, "min": 2, "max": 4,'
            ' "validator": {"name": "...", "params": {}}, "reference": <能通过的值>}]}\n\n'
            "硬规则：\n"
            "- 1–4 条；每条只放一个学生必须交出的对象；label 用**题面语言**，禁止方法名"
            "（核、秩、零空间、行空间、列空间、正交化、投影公式、Gram、Schmidt）；\n"
            "- input 的 hint 只说填什么，不说怎么算；\n"
            "- 输入形状必须写全：vector 给 dim，matrix 给 rows/cols，numbers/ints 给 count，"
            "并且和 reference 的形状一致（作答页靠这些画输入框）；\n"
            "- validator 只能从目录里选，reference 必须真的能通过它（自己先代进去算一遍）；\n"
            "- text 类型的锚点只能用 manual；number 类型的锚点判法要收一个数"
            "（number_in_range / int_list_equal / quadratic_form / solution_dim / eigenvalue / singular_value），"
            "vector 类型不能用 number_in_range，向量判法用 vector_equal / matvec 等；\n" + CATALOG)
    anchors = []
    for i in range(3):
        try:
            anchors = normalize_anchors(jparse(ask(base)).get("anchors") or [])
        except Exception:
            continue
        issues = check_anchors(anchors)
        if not issues:
            return anchors
        base = base.split("\n\n【上一版的问题")[0] + (
            "\n\n【上一版的问题，逐条改掉】\n" + "\n".join("- " + x for x in issues)
            + "\n\n上一版：\n" + json.dumps(anchors, ensure_ascii=False))
    return anchors


def _expected_value(validator: dict | None):
    params = (validator or {}).get("params") or {}
    for k in ("expected", "values"):
        if isinstance(params.get(k), list):
            return params[k]
    return None


def _matrix_shape(value):
    if not isinstance(value, (list, tuple)) or not value:
        return None
    if not all(isinstance(r, (list, tuple)) for r in value):
        return None
    cols = len(value[0])
    if cols and all(len(r) == cols for r in value):
        return len(value), cols
    return None


def _num_list(value):
    return (isinstance(value, (list, tuple)) and bool(value)
            and all(isinstance(x, (int, float)) for x in value))


def normalize_anchors(anchors: list[dict]) -> list[dict]:
    """Fill missing input-shape metadata from reference / validator expected."""
    for a in anchors or []:
        if not isinstance(a, dict):
            continue
        t = a.get("type")
        ref = a.get("reference")
        exp = _expected_value(a.get("validator"))
        if t == "matrix":
            shape = _matrix_shape(ref) or _matrix_shape(exp)
            if shape:
                a["rows"], a["cols"] = shape
            if not isinstance(ref, list) and exp is not None:
                a["reference"] = exp
        elif t == "vector":
            val = ref if _num_list(ref) else (exp if _num_list(exp) else None)
            if val:
                a["dim"] = len(val)
            if not _num_list(ref) and val is not None:
                a["reference"] = val
        elif t == "vectors":
            if isinstance(ref, (list, tuple)) and ref and all(isinstance(r, (list, tuple)) for r in ref):
                a["dim"] = len(ref[0])
                a.setdefault("min", 1)
                a.setdefault("max", len(ref))
            elif isinstance(exp, (list, tuple)) and exp and all(isinstance(r, (list, tuple)) for r in exp):
                a["dim"] = len(exp[0])
                a.setdefault("reference", exp)
        elif t in ("numbers", "ints"):
            val = ref if isinstance(ref, list) else (exp if isinstance(exp, list) else None)
            if isinstance(val, list):
                a["count"] = len(val)
            if val is not None and not isinstance(ref, list):
                a["reference"] = val
        elif t == "number" and ref is None:
            params = (a.get("validator") or {}).get("params") or {}
            if isinstance(params.get("min"), (int, float)):
                a["reference"] = params["min"]
            elif isinstance(params.get("max"), (int, float)):
                a["reference"] = params["max"]
    return anchors


def normalize_checks(checks: list[dict]) -> list[dict]:
    """Fill missing input-shape metadata from reference_inputs."""
    for c in checks or []:
        if not isinstance(c, dict):
            continue
        refs = c.get("reference_inputs") or {}
        for inp in c.get("inputs") or []:
            if not isinstance(inp, dict):
                continue
            t = inp.get("type")
            val = refs.get(inp.get("key"))
            if t == "matrix":
                shape = _matrix_shape(val)
                if shape:
                    inp["rows"], inp["cols"] = shape
            elif t == "vector":
                if _num_list(val):
                    inp["dim"] = len(val)
            elif t == "vectors":
                if isinstance(val, (list, tuple)) and val and all(isinstance(r, (list, tuple)) for r in val):
                    inp["dim"] = len(val[0])
                    inp.setdefault("min", 1)
                    inp.setdefault("max", len(val))
            elif t in ("numbers", "ints"):
                if isinstance(val, list):
                    inp["count"] = len(val)
    return checks


def normalize_question_shapes(q: dict) -> bool:
    before = json.dumps({"a": q.get("anchors") or [], "c": q.get("checks") or []},
                        ensure_ascii=False, sort_keys=True)
    normalize_anchors(q.get("anchors") or [])
    normalize_checks(q.get("checks") or [])
    after = json.dumps({"a": q.get("anchors") or [], "c": q.get("checks") or []},
                       ensure_ascii=False, sort_keys=True)
    return before != after


def statement_change_kind(old: str, new: str) -> str:
    """Classify a statement edit as same / minor (wording) / major (math or rewrite)."""
    a = (old or "").strip()
    b = (new or "").strip()
    if a == b:
        return "same"
    na = re.findall(r"-?\d+(?:\.\d+)?", a)
    nb = re.findall(r"-?\d+(?:\.\d+)?", b)
    if sorted(na) != sorted(nb):
        return "major"
    import difflib
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    return "minor" if ratio >= 0.90 else "major"


def _lbl(item: dict) -> str:
    """报错时指着人看得懂的东西：优先标题/标签，不行再用 prompt 片段，最后才编号。"""
    for f in ("label", "title"):
        if (item.get(f) or "").strip():
            return "「" + item[f].strip()[:20] + "」"
    if (item.get("prompt") or "").strip():
        return "「" + item["prompt"].strip()[:16] + "…」"
    return "（没标题的那条）"


def check_anchors(anchors: list[dict]) -> list[str]:
    bad = []
    if not (1 <= len(anchors) <= 4):
        bad.append(f"锚点 {len(anchors)} 条（要 1–4）")
    ctx = {a.get("key"): a.get("reference") for a in anchors}
    for a in anchors:
        v = a.get("validator") or {}
        nm = _lbl(a)
        for w in BLACKLIST:
            if w in (a.get("label") or ""):
                bad.append(f"锚点{nm}的名字里有方法名「{w}」——只用题面里的话")
        try:
            validators.validate_spec(v)
        except Exception as exc:
            bad.append(f"锚点{nm}的判法配置不对：{exc}")
            continue
        if a.get("type") == "text" and v.get("name") != "manual":
            bad.append(f"锚点{nm}是文字，只能人工复核")
        t, name = a.get("type"), v.get("name")
        if t == "number" and name not in NUMERIC_VALIDATORS | {"manual"}:
            bad.append(f"锚点{nm}要填一个数，判法 {name} 不判数")
        if t in ("vector", "vectors", "matrix") and name not in VECTOR_VALIDATORS | {"manual"}:
            bad.append(f"锚点{nm}要填向量/矩阵，判法 {name} 判不了")
        ref = a.get("reference")
        if t in ("vector", "vectors"):
            dim = a.get("dim")
            if not isinstance(dim, int) or dim < 1:
                bad.append(f"锚点{nm}缺 dim（作答页靠它画输入框）")
            elif t == "vector" and isinstance(ref, list) and len(ref) != dim:
                bad.append(f"锚点{nm}的 dim={dim} 和 reference 的维数对不上")
        elif t == "matrix":
            rows, cols = a.get("rows"), a.get("cols")
            if not isinstance(rows, int) or not isinstance(cols, int) or rows < 1 or cols < 1:
                bad.append(f"锚点{nm}缺 rows/cols（作答页靠它画矩阵输入框）")
            elif isinstance(ref, list) and (len(ref) != rows or any(len(r) != cols for r in ref)):
                bad.append(f"锚点{nm}的 rows/cols 和 reference 的形状对不上")
        elif t in ("numbers", "ints"):
            count = a.get("count")
            if not isinstance(count, int) or count < 1:
                bad.append(f"锚点{nm}缺 count（作答页靠它画输入框）")
            elif isinstance(ref, list) and len(ref) != count:
                bad.append(f"锚点{nm}的 count={count} 和 reference 的个数对不上")
        elif t == "number" and not isinstance(ref, (int, float)):
            bad.append(f"锚点{nm}是 number，reference 必须是一个数")
        try:
            r = validators.check(v, a.get("reference"), ctx)
        except Exception as exc:
            bad.append(f"锚点{nm}的参考值跑不通：{exc}")
            continue
        if r.get("ok") is not True and not (v.get("name") == "manual" and r.get("ok") is None):
            bad.append(f"锚点{nm}的参考值没过：{r.get('detail')}")
    if anchors and all((a.get("validator") or {}).get("name") == "manual" for a in anchors):
        bad.append("全部锚点都要人工判——这道题没有机器能判的部分，锚点分就没法自动给；"
                   "至少一条要能被校验器自动验（换个能机器验的交付物）")
    return bad


# ---------------------------------------------------------------- C 校验
def stage_checks(q: dict, anchors: list[dict], composite: bool = False) -> list[dict]:
    base = ("下面是已经定稿的题目、标准解答和锚点。请为它设计**三步校验**（0–2 条）。\n\n"
            f"题面：\n{q.get('statement')}\n\n标准解答：\n{q.get('solution')}\n\n"
            f"锚点：\n{json.dumps(anchors, ensure_ascii=False)}\n\n"
            '输出 JSON：{"checks": [{"id": "c1", "kind": "substitute|cross_path|property|counterexample",'
            ' "title": "...", "prompt": "...", "inputs": [{"key": "q", "type": "vector", "dim": 3,'
            ' "rows": 3, "cols": 2, "count": 3, "label": "q"}],'
            ' "evaluator": {"name": "...", "params": {}}, "reference_inputs": {"q": [...]}}]}\n\n'
            "硬规则（不满足就不配，宁可 0 条）：\n"
            "1) 必须验证**另一个 claim**（最小性、唯一性、反例存在……）；只是把锚点的对象换个方式再算一遍的，不要；\n"
            "2) prompt 只说「验证什么」，不说为什么、不说怎么算；**不要在 prompt 里写出期望数值/矩阵**；\n"
            "3) 每条只能有 1 个 input；input 的形状写全（vector 给 dim，matrix 给 rows/cols，"
            "numbers/ints 给 count），reference_inputs 必须能通过 evaluator——**写之前自己先代进去算一遍**；\n"
            "4) evaluator 的 name+params 不能和任何一条锚点完全相同；\n"
            "5) text 类型不做校验；\n"
            "6) 不要用 matrix_equal 去表达「这个对象不合法 / 不是某类矩阵」——matrix_equal 只判相等；"
            "要否定就交一个具体反例，配能判它的判法；\n"
            "7) 前提类风险不要配成校验：条件是否满足不是机器能判的对象。本题的关键风险如果是"
            "「前提没核对」，把条件写进锚点（文字锚点，教师复核）或在题面里要求写出来，"
            "由助教在交互里引导；不要造一条 precondition 校验。\n" + CATALOG)
    if composite:
        base += "\n这道题是**跨讲综合题**：至少留一条校验真正跨两讲（把一讲算出的对象代回另一讲的条件），" \
                "不能只把锚点换个算法重算；参考输入必须是题目里的具体对象。\n"
    checks = []
    for i in range(3):
        try:
            checks = normalize_checks(jparse(ask(base)).get("checks") or [])
        except Exception:
            continue
        issues = check_checks(checks, anchors)
        if not issues:
            return checks
        base = base.split("\n\n【上一版的问题")[0] + (
            "\n\n【上一版的问题，逐条改掉】\n" + "\n".join("- " + x for x in issues)
            + "\n\n上一版：\n" + json.dumps(checks, ensure_ascii=False))
    return checks


def revise_anchors(q: dict, anchors: list[dict], instruction: str) -> tuple[list[dict], list[str]]:
    """老师对锚点提一条意见，只改锚点，题面不动。"""
    base = ("下面是已经定稿的题目和它现在的锚点。老师对**锚点**提了修改意见，请只改锚点（题面不要动），"
            "没提到的锚点尽量原样保留。\n\n"
            f"题面：\n{q.get('statement')}\n\n标准解答：\n{q.get('solution')}\n\n"
            f"当前锚点：\n{json.dumps(anchors, ensure_ascii=False)}\n\n"
            f"老师的意见：{instruction.strip()}\n\n"
            "硬规则：\n"
            "- 1–4 条；key 仍是 k1、k2…；label 用题面语言，不要方法名；\n"
            "- 每条只放学生必须交出的一个对象；reference 必须真的能通过它的 validator；\n"
            "- text 只能用 manual；要填数的锚点用 number_in_range / quadratic_form / determinant / affine_map；\n"
            "- 输出 JSON：{\"anchors\": [...]}\n" + CATALOG)
    out = anchors
    issues = check_anchors(out)
    for _ in range(2):
        try:
            got = normalize_anchors(jparse(ask(base)).get("anchors") or [])
        except Exception as exc:
            return out, issues + [f"改锚点没返回可解析的 JSON：{exc}"]
        out = got
        issues = check_anchors(out)
        if not issues:
            return out, []
        base += ("\n\n【这一版还有问题，改掉但保留老师的意见】\n" + "\n".join("- " + x for x in issues)
                 + "\n\n这一版：\n" + json.dumps(out, ensure_ascii=False))
    return out, issues


def revise_checks(q: dict, anchors: list[dict], checks: list[dict],
                  instruction: str, composite: bool = False) -> tuple[list[dict], list[str]]:
    """老师对校验提一条意见，只改校验，题面和锚点不动。"""
    base = ("下面是已经定稿的题目、锚点和现在的三步校验。老师对**校验**提了修改意见，请只改校验"
            "（题面、锚点都不要动）。\n\n"
            f"题面：\n{q.get('statement')}\n\n"
            f"锚点：\n{json.dumps(anchors, ensure_ascii=False)}\n\n"
            f"当前校验：\n{json.dumps(checks, ensure_ascii=False)}\n\n"
            f"老师的意见：{instruction.strip()}\n\n"
            "硬规则：\n"
            "- 0–2 条；id 仍是 c1、c2…；title 写人话（老师要看得懂）；\n"
            "- prompt 只说验证什么，不说为什么、不说怎么算；每条只有 1 个 input；\n"
            "- reference_inputs 必须真的能通过 evaluator（自己先代进去算一遍）；判定角度不能和锚点重复；\n"
            "- 不要用 matrix_equal 表达「不合法 / 不是某类矩阵」；要否定就给具体反例；\n"
            "- 前提类风险不配校验（条件是否满足交给文字锚点与交互）；\n"
            "- 输出 JSON：{\"checks\": [...]}\n" + CATALOG)
    if composite:
        base += "\n这是跨讲综合题：校验里至少有一条要真正跨两讲（把一讲的对象代回另一讲的条件）。\n"
    out = checks
    issues = check_checks(out, anchors)
    for _ in range(2):
        try:
            got = normalize_checks(jparse(ask(base)).get("checks") or [])
        except Exception as exc:
            return out, issues + [f"改校验没返回可解析的 JSON：{exc}"]
        out = got
        issues = check_checks(out, anchors)
        if not issues:
            return out, []
        base += ("\n\n【这一版还有问题，改掉但保留老师的意见】\n" + "\n".join("- " + x for x in issues)
                 + "\n\n这一版：\n" + json.dumps(out, ensure_ascii=False))
    return out, issues


def revise_one_anchor(q: dict, anchors: list[dict], idx: int,
                      instruction: str) -> tuple[list[dict], list[str]]:
    """只重写第 idx 条锚点，别的锚点原样保留（老师逐条改）。"""
    if not (0 <= idx < len(anchors)):
        return anchors, ["没有这条锚点"]
    target = anchors[idx]
    key = target.get("key") or f"k{idx + 1}"
    base = ("下面是定稿的题目、标准解答和现在的全部锚点。老师只想改其中一条，其它锚点必须原样保留。\n\n"
            f"题面：\n{q.get('statement')}\n\n标准解答：\n{q.get('solution')}\n\n"
            f"现在全部锚点：\n{json.dumps(anchors, ensure_ascii=False)}\n\n"
            f"要改的是第 {idx + 1} 条（key={key}）：\n{json.dumps(target, ensure_ascii=False)}\n\n"
            f"老师的意见：{instruction.strip()}\n\n"
            "输出 JSON：{\"anchors\": [<新的这一条>]}——数组里只放一条，key 仍然写 "
            f"{key}。\n硬规则：\n"
            "- 只改这一条，别动别的锚点；label 用题面语言，不出现方法名；一条只放一个学生要交出的对象；\n"
            "- reference 必须真的能通过它自己的 validator；\n" + CATALOG)
    issues = check_anchors(anchors)
    for _ in range(2):
        try:
            got = normalize_anchors(jparse(ask(base)).get("anchors") or [])
        except Exception as exc:
            return anchors, [f"改这条锚点没返回可解析的 JSON：{exc}"]
        if len(got) != 1:
            base += "\n\n【上一次返回的不是一条：只能给一条】"
            continue
        new = dict(got[0])
        new["key"] = key
        cand = [dict(a) for a in anchors]
        cand[idx] = new
        issues = check_anchors(cand)
        if not issues:
            return cand, []
        base += ("\n\n【这一版还有问题，改掉但保留老师的意见】\n" + "\n".join("- " + x for x in issues)
                 + "\n\n这一版：\n" + json.dumps(new, ensure_ascii=False))
    return anchors, issues


def revise_one_check(q: dict, anchors: list[dict], checks: list[dict], cid: str,
                     instruction: str) -> tuple[list[dict], list[str]]:
    """只重写 id=cid 的那条校验，别的校验原样保留。"""
    idx = next((i for i, c in enumerate(checks) if c.get("id") == cid), -1)
    if idx < 0:
        return checks, ["没有这条校验"]
    target = checks[idx]
    base = ("下面是定稿的题目、锚点和现在的三步校验。老师只想改其中一条校验，其它校验原样保留。\n\n"
            f"题面：\n{q.get('statement')}\n\n锚点：\n{json.dumps(anchors, ensure_ascii=False)}\n\n"
            f"现在全部校验：\n{json.dumps(checks, ensure_ascii=False)}\n\n"
            f"要改的是这一条（id={cid}）：\n{json.dumps(target, ensure_ascii=False)}\n\n"
            f"老师的意见：{instruction.strip()}\n\n"
            "输出 JSON：{\"checks\": [<新的这一条>]}——数组里只放一条，id 仍然写 "
            f"{cid}。\n硬规则：\n"
            "- 只改这一条；prompt 只说验证什么，不说为什么、不说怎么算；每条只有 1 个 input；\n"
            "- reference_inputs 必须真的能通过 evaluator；判定角度不能和锚点重复；\n" + CATALOG)
    issues = check_checks(checks, anchors)
    for _ in range(2):
        try:
            got = normalize_checks(jparse(ask(base)).get("checks") or [])
        except Exception as exc:
            return checks, [f"改这条校验没返回可解析的 JSON：{exc}"]
        if len(got) != 1:
            base += "\n\n【上一次返回的不是一条：只能给一条】"
            continue
        new = dict(got[0])
        new["id"] = cid
        cand = [dict(c) for c in checks]
        cand[idx] = new
        issues = check_checks(cand, anchors)
        if not issues:
            return cand, []
        base += ("\n\n【这一版还有问题，改掉但保留老师的意见】\n" + "\n".join("- " + x for x in issues)
                 + "\n\n这一版：\n" + json.dumps(new, ensure_ascii=False))
    return checks, issues


def drop_anchor(anchors: list[dict], checks: list[dict],
                key: str) -> tuple[list[dict], list[dict], list[str]]:
    """删掉一条锚点：剩下的重新编号；有校验引用它就不让删。"""
    if len(anchors) <= 1:
        return anchors, checks, ["至少要留一条锚点"]
    if not any(a.get("key") == key for a in anchors):
        return anchors, checks, ["没有这条锚点"]
    for c in checks:
        params = (c.get("evaluator") or {}).get("params") or {}
        if any(v == key for v in params.values()):
            return anchors, checks, [f"「{c.get('title') or c.get('id')}」这条校验用的是 {key}，"
                                     "先把那条校验删掉，再删这个锚点"]
    kept = [a for a in anchors if a.get("key") != key]
    mapping = {a.get("key"): f"k{i + 1}" for i, a in enumerate(kept)}
    out = []
    for a in kept:
        item = dict(a)
        item["key"] = mapping.get(a.get("key"), a.get("key"))
        out.append(item)
    for c in checks:
        params = (c.get("evaluator") or {}).get("params") or {}
        for k, v in list(params.items()):
            if isinstance(v, str) and v in mapping:
                params[k] = mapping[v]
    return out, checks, []


KINDS = ("substitute", "cross_path", "property", "counterexample")


def check_checks(checks: list[dict], anchors: list[dict]) -> list[str]:
    bad = []
    ctx = {a.get("key"): a.get("reference") for a in anchors}
    anchor_sigs = {json.dumps(a.get("validator"), ensure_ascii=False, sort_keys=True) for a in anchors}
    if len(checks) > 2:
        bad.append(f"校验 {len(checks)} 条（要 ≤2）")
    for c in checks:
        nm = _lbl(c)
        for f in ("id", "kind", "title", "prompt", "inputs", "evaluator"):
            if not c.get(f):
                bad.append(f"校验{nm}缺 {f}")
        if c.get("kind") not in KINDS:
            bad.append(f"校验{nm}的 kind「{c.get('kind')}」不在词表里（{' / '.join(KINDS)}）")
        ins = c.get("inputs") or []
        if len(ins) != 1:
            bad.append(f"校验{nm}有 {len(ins)} 个输入（现在只支持 1 个）")
            continue
        inp = ins[0]
        it = inp.get("type") or "number"
        if it in ("vector", "vectors") and not inp.get("dim"):
            bad.append(f"校验{nm}的输入缺 dim（作答页靠它画输入框）")
        elif it == "matrix" and not (inp.get("rows") and inp.get("cols")):
            bad.append(f"校验{nm}的输入缺 rows/cols（作答页靠它画矩阵输入框）")
        elif it in ("numbers", "ints") and not inp.get("count"):
            bad.append(f"校验{nm}的输入缺 count（作答页靠它画输入框）")
        v = c.get("evaluator") or {}
        if json.dumps(v, ensure_ascii=False, sort_keys=True) in anchor_sigs:
            bad.append(f"校验{nm}和某条锚点用的是同一个判法，等于把锚点又算了一遍")
        for a in anchors:
            sim = SequenceMatcher(None, c.get("prompt") or "", a.get("label") or "").ratio()
            if sim >= 0.62:
                bad.append(f"校验{nm}问的和锚点{_lbl(a)}是同一个判定角度——换一个 claim 验证，或者不配这条")
        try:
            validators.validate_spec(v)
            r = validators.check(v, (c.get("reference_inputs") or {}).get(ins[0].get("key")), ctx)
        except Exception as exc:
            bad.append(f"校验{nm}的参考输入跑不通：{exc}")
            continue
        if r.get("ok") is not True:
            bad.append(f"校验{nm}的参考输入没过：{r.get('detail')}")
    return bad


# ---------------------------------------------------------------- D 评分/界面
def stage_meta(q: dict, anchors: list[dict], checks: list[dict], chapter: str, nodes: list[str], *,
               action: str = "") -> dict:
    base = ("题目已定稿。请补齐评分依据、作答界面配置、元数据和设计依据。\n\n"
            f"章节代码：{chapter}；meta.nodes 必须原样包含：{json.dumps(nodes, ensure_ascii=False)}\n\n"
            f"题面：\n{q.get('statement')}\n\n公开交付要求：\n{q.get('delivery') or ''}\n\n"
            + _authoring_requirements(action, []) +
            f"锚点：\n{json.dumps(anchors, ensure_ascii=False)}\n"
            f"校验：\n{json.dumps(checks, ensure_ascii=False)}\n\n"
            '输出 JSON：{"requirements": [{"text": "...", "maps_to": "k1", "points": 2}],'
            ' "ui": {"hint": "一句话，不说方法"}, "meta": {"chapter": "L01", "nodes": ["..."], "difficulty": "basic"},'
            ' "design": {"capability": "...", "knowledge_type": "事实性|概念性|程序性|元认知",'
            ' "ai_help": "...", "student_judgment": "...", "evidence": "...", "risks": "...",'
            ' "shortcut_audit": "...", "hidden_test": "..."}}\n'
            "规则：评分依据 3–5 条，每条 maps_to 必须是某个锚点 key 或校验 id；"
            "每条 points 是 0–10 的整数建议分值，3–5 条合计 10；ui.hint 只提示填什么；"
            "design 里写学生必须独立做的那一个判断和它的证据。")
    got = {}
    for i in range(3):
        try:
            got = jparse(ask(base, 1600))
        except Exception:
            continue
        issues = check_meta(got, anchors, checks, chapter, nodes)
        if not issues:
            return got
        base = base.split("\n\n【上一版的问题")[0] + (
            "\n\n【上一版的问题，逐条改掉】\n" + "\n".join("- " + x for x in issues)
            + "\n\n上一版：\n" + json.dumps(got, ensure_ascii=False))
    return got


def check_meta(got: dict, anchors: list[dict], checks: list[dict], chapter: str, nodes: list[str]) -> list[str]:
    bad = []
    reqs = got.get("requirements") or []
    if not (3 <= len(reqs) <= 5):
        bad.append(f"评分依据 {len(reqs)} 条（要 3–5）")
    keys = {a.get("key") for a in anchors} | {c.get("id") for c in checks}
    for i, r in enumerate(reqs):
        if (r or {}).get("maps_to") not in keys:
            bad.append(f"评分依据第 {i + 1} 条「{((r or {}).get('text') or '')[:16]}」指向的那条交付物"
                       "不存在（对不上锚点或校验），重新挂一次")
        pts = (r or {}).get("points")
        if pts is not None:
            try:
                pv = float(pts)
            except (TypeError, ValueError):
                bad.append(f"评分依据第 {i + 1} 条的 points 不是数字")
            else:
                if pv < 0 or pv > 10:
                    bad.append(f"评分依据第 {i + 1} 条的 points 要在 0–10")
    meta = got.get("meta") or {}
    if meta.get("chapter") != chapter:
        bad.append(f"meta.chapter 应为 {chapter}")
    if not set(nodes) <= set(meta.get("nodes") or []):
        bad.append(f"meta.nodes 没覆盖 {sorted(set(nodes) - set(meta.get('nodes') or []))}")
    hint = (got.get("ui") or {}).get("hint") or ""
    for w in BLACKLIST:
        if w in hint:
            bad.append(f"ui.hint 含方法名「{w}」")
    return bad


FOLLOWUP_PROMPT_VERSION = "followup-v2"


def suggest_followup(parent: dict, feedback: str = "") -> list[dict]:
    prompt = ("为下面的父题提出三组教师可选择的纸面子题设计。只提出设计，不写题面或答案。"
              "relation 只能是 follow_up（保留核心判断并改变一个结构性条件）或 similar（同流程换数据）。"
              "relationship 具体解释保留什么、改变什么；capability 写学生要展现的一项可观察能力。"
              "至少两组是具有实质差异的 follow_up。学生看不到原题，最多增加一个同章已学知识点，不引入新定理。\n"
              f"父题：{parent.get('title') or ''}\n{parent.get('statement') or ''}\n"
              f"公开交付：{parent.get('delivery') or ''}\n"
              f"已审解答：{(parent.get('solution') or '')[:5000]}\n教师意见：{feedback}\n"
              '只输出 JSON：{"options":[{"relation":"follow_up","relationship":"...","capability":"..."}]}')
    for _ in range(2):
        try:
            options = jparse(ask(prompt, max_tokens=3600)).get("options")
            if not isinstance(options, list):
                continue
            result = []
            for row in options[:3]:
                if not isinstance(row, dict) or row.get("relation") not in ("similar", "follow_up"):
                    continue
                relationship, capability = row.get("relationship"), row.get("capability")
                if all(isinstance(value, str) and value.strip() for value in (relationship, capability)):
                    result.append({"relation": row["relation"], "relationship": relationship.strip()[:700],
                                   "capability": capability.strip()[:700]})
            distinct = {row["relationship"] for row in result}
            if len(distinct) == len(result) and sum(row["relation"] == "follow_up" for row in result) >= 2:
                return result
        except (ValueError, RuntimeError, AttributeError, TypeError, OSError):
            continue
    raise ValueError("未能生成可用的子题建议；可以重试或由教师直接填写。")


def check_followup(got: dict, parent: dict, relation: str) -> list[str]:
    """纸面 Follow-up 的机器可查部分；数学正确性仍由教师最终负责。"""
    bad = []
    if not isinstance(got, dict):
        return ["输出不是 JSON 对象"]
    title = (got.get("title") or "").strip()
    stmt = (got.get("statement") or "").strip()
    delivery = (got.get("delivery") or "").strip()
    sol = (got.get("solution") or "").strip()
    if not title:
        bad.append("缺标题")
    if not (80 <= len(stmt) <= 3000):
        bad.append(f"题面 {len(stmt)} 字（建议 80–3000）")
    if not delivery:
        bad.append("缺作答要求")
    if not (80 <= len(sol) <= 6000):
        bad.append(f"标准答案 {len(sol)} 字（建议 80–6000）")
    if re.search(r"\bAI\b|assistant|tutor", stmt, re.I):
        bad.append("纸面题面不能出现 AI/assistant/tutor")
    rubric = got.get("rubric")
    if not isinstance(rubric, list) or not (3 <= len(rubric) <= 5):
        bad.append("rubric 要 3–5 条")
    else:
        total = 0.0
        for i, r in enumerate(rubric):
            if not isinstance(r, dict) or not (r.get("criterion") or "").strip():
                bad.append(f"rubric 第 {i + 1} 条缺 criterion")
                continue
            try:
                pts = float(r.get("points"))
            except (TypeError, ValueError):
                bad.append(f"rubric 第 {i + 1} 条 points 不是数字")
                continue
            if pts <= 0:
                bad.append(f"rubric 第 {i + 1} 条 points 必须为正")
            total += pts
        if abs(total - 10.0) > 0.01:
            bad.append(f"rubric 合计 {total:g} 分（要 10 分）")
    design = got.get("design") or {}
    if not isinstance(design, dict):
        bad.append("design 不是对象")
        design = {}
    for k in ("preserved_core", "changed_dimension", "why_parent_needed", "anti_copy"):
        if not (design.get(k) or "").strip():
            bad.append("design 缺 " + k)
    new_nodes = design.get("new_nodes") or []
    if not isinstance(new_nodes, list) or len(new_nodes) > 1:
        bad.append("new_nodes 最多 1 个（本项目 v1 默认 0 个）")
    else:
        ch = chapters.get(parent.get("chapter") or "")
        known = {n.get("id") for n in (ch.get("nodes") if ch else [])}
        for n in new_nodes:
            if n not in known:
                bad.append(f"新节点 {n} 不在父题同章知识点里")
    if design.get("new_theorems"):
        bad.append("v1 不允许引入新定理")
    try:
        delta = float(design.get("difficulty_delta"))
    except (TypeError, ValueError):
        bad.append("design.difficulty_delta 不是数字")
    else:
        if delta < 0 or delta > 1.0:
            bad.append("difficulty_delta 要在 0–1")
    try:
        mins = int(design.get("estimated_minutes"))
    except (TypeError, ValueError):
        bad.append("design.estimated_minutes 不是整数")
    else:
        if not 8 <= mins <= 25:
            bad.append("estimated_minutes 建议 8–25 分钟")
    if (got.get("statement") or "").strip() == (parent.get("statement") or "").strip():
        bad.append("新题不能和原题题面完全相同")
    return bad


def stage_followup(parent: dict, relation: str = "follow_up", focus: str = "", *,
                   relationship: str = "", opinion: str = "") -> dict:
    """从已入库的交互题生成一道纸面小测 Follow-up（v1 规则）。"""
    relation = "similar" if (relation or "").strip().lower() == "similar" else "follow_up"
    parent_code = (parent.get("code") or "").strip()
    chapter = (parent.get("chapter") or "").strip()
    pdesign = parent.get("design") or {}
    focus = (focus or "").strip()
    rel_text = ("Similar Question：保留原题的任务模式和解法流程，只改变对象/参数/具体数值"
                if relation == "similar"
                else "Follow-up Question：保留原题的核心数学原则和核心判断，改变一个结构性条件/对象/问题方向")
    prompt = (
        "你是《人工智能中的数学》课程的出题老师。下面是一道已经入库的交互题；"
        "请为它生成一道纸面小测用的 " + ("Similar" if relation == "similar" else "Follow-up") + " 题。\n\n"
        "【已确认的 v1 规则】\n"
        "- 纸面考试题：没有 AI 交互、没有锚点、没有校验输入框；\n"
        "- 小测时学生看不到原题，只能看到 parent code；题面要自足，但不要复述原题全文或原题答案；\n"
        "- 保留原题的核心数学原则与核心判断；只改变一个结构性维度；\n"
        f"- {rel_text}；\n"
        "- 最多引入 1 个同章知识点；不引入新定理；\n"
        "- 允许简短证明（约 4–5 步以内）；\n"
        "- 10 分，rubric 3–5 条，合计正好 10 分；\n"
        "- 按教师选择的输出语言写作；不要求 AI 判分。\n\n"
        "【父题】\n"
        f"code: {parent_code}\nchapter: {chapter}\ntitle: {parent.get('title') or ''}\n"
        f"题面：\n{(parent.get('statement') or '')[:5000]}\n\n"
        f"标准解答：\n{(parent.get('solution') or '')[:5000]}\n\n"
        f"评分依据：\n{json.dumps(parent.get('requirements') or [], ensure_ascii=False)[:3000]}\n\n"
        "【父题设计信息（只作参考）】\n"
        f"{json.dumps({k: pdesign.get(k) for k in ('capability','cognitive','knowledge_type','judgment','ai_help','student_judgment','risks','shortcut_audit','hidden_test') if pdesign.get(k)}, ensure_ascii=False)[:4000]}\n"
        + f"【教师选定的父子关系】\n{relationship}\n【进一步考察的能力】\n{focus}\n【总体意见】\n{opinion}\n"
        + "\n请输出 JSON（不要输出其他文字）：\n"
        '{"title": "...", "statement": "...", "delivery": "...", "solution": "...", '
        '"rubric": [{"criterion": "...", "points": 3}], '
        '"design": {"preserved_core": "...", "changed_dimension": "...", '
        '"new_nodes": [], "new_theorems": [], "why_parent_needed": "...", '
        '"anti_copy": "...", "difficulty_delta": 0.5, "estimated_minutes": 12}}'
    )
    issues: list[str] = []
    last = {}
    for _ in range(2):
        try:
            last = jparse(ask(prompt, max_tokens=6000))
        except Exception as exc:
            issues = ["没有解析出 JSON：" + str(exc)[:120]]
        else:
            report_progress("paper_check", 69)
            issues = check_followup(last, parent, relation)
            if not issues:
                return last
        prompt = prompt.split("\n\n【上一版的问题")[0] + (
            "\n\n【上一版的问题，逐条改掉】\n" + "\n".join("- " + x for x in issues)
            + "\n\n上一版：\n" + json.dumps(last, ensure_ascii=False)[:5000])
    raise ValueError("生成 Follow-up 没过规则检查：" + "；".join(issues[:4]))


def anchor_ctx(anchors: list[dict]) -> dict:
    return {a.get("key"): a.get("reference") for a in anchors}


def final_gates(q: dict, chapter: str, nodes: list[str], rules: list[str] | None = None) -> list[tuple]:
    out = []
    a = check_draft(q, anchor_ctx(q.get("anchors") or []))
    out.append(("A 正确性", not a, "；".join(a)))
    r = check_rules(q, rules or [])
    out.append(("A 约束", not r, "；".join(r)))
    b = check_anchors(q.get("anchors") or [])
    out.append(("B 锚点", not b, "；".join(b)))
    c = check_checks(q.get("checks") or [], q.get("anchors") or [])
    out.append(("C 校验", not c, "；".join(c)))
    d = check_meta(q, q.get("anchors") or [], q.get("checks") or [], chapter, nodes)
    out.append(("D 评分/界面", not d, "；".join(d)))
    st = q.get("statement") or ""
    leaks = _SOLUTION_STEPS.findall(st)
    out.append(("E 不泄题", not leaks, "、".join(leaks)))
    return out


# ---------------------------------------------------------------- 草稿暂存
def content_sha(q: dict) -> str:
    """入库去重用的内容指纹：同一份内容点了两次不应该出两道题。"""
    blob = json.dumps({k: q.get(k) for k in ("statement", "solution", "anchors", "checks")},
                      ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def new_draft(data: dict) -> str:
    did = "d" + time.strftime("%m%d%H%M%S") + uuid.uuid4().hex[:4]
    save_draft(did, data)
    return did


def save_draft(did: str, data: dict) -> None:
    DRAFT_DIR.mkdir(parents=True, exist_ok=True)
    path = DRAFT_DIR / (re.sub(r"[^0-9A-Za-z_]", "", did) + ".json")
    data["ts"] = time.time()
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_draft(did: str) -> dict | None:
    if not re.fullmatch(r"[0-9A-Za-z_]+", did or ""):
        return None
    path = DRAFT_DIR / (did + ".json")
    if not path.exists():
        return None
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        set_lang((d or {}).get("lang"))
        return d
    except Exception:
        return None


def list_open_drafts(limit: int = 20) -> list[tuple[str, dict]]:
    """列出还没结束、还没入库的出题草稿，最近保存的在前。

    只做读盘与过滤，不跑机器检查（续出接口才跑）；坏文件直接跳过。
    """
    DRAFT_DIR.mkdir(parents=True, exist_ok=True)
    out: list[tuple[str, dict]] = []
    for path in DRAFT_DIR.glob("*.json"):
        did = path.stem
        if not re.fullmatch(r"[0-9A-Za-z_]+", did):
            continue
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            mtime = path.stat().st_mtime
        except Exception:
            continue
        if not isinstance(d, dict) or not d.get("question"):
            continue
        if d.get("closed") or (d.get("imported") or {}).get("qid"):
            continue
        d["_mtime"] = mtime
        out.append((did, d))
    out.sort(key=lambda kv: float(kv[1].get("ts") or kv[1].get("_mtime") or 0), reverse=True)
    for _, d in out:
        d.pop("_mtime", None)
    return out[:limit]
