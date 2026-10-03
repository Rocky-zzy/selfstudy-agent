# -*- coding: utf-8 -*-
"""步骤 1 的冒烟测试：验证最小闭环真的通，而不是"看起来能跑"。

用法：
    python app/smoke_test.py            # 含一次真实模型调用（两条件各一次）
    python app/smoke_test.py --no-model # 只测检索与接口，不花钱

检查项（对应错题本里的坑）：
  读写同一份数据结构，先打印一条真实记录 -> 打印 citations / 首个评分行
  finish_reason == 'length' 截断检测     -> 断言未被静默截断
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
sys.path.insert(0, str(APP_DIR))

from demo_app import (  # noqa: E402
    DATA_DIR, RATINGS_PATH, SESSIONS_DIR, flask_app, load_dotenv,
)
from generator import GenConfig  # noqa: E402

OK, BAD = "  [OK] ", "  [!!] "
fails: list[str] = []


def check(cond: bool, msg: str) -> None:
    print((OK if cond else BAD) + msg)
    if not cond:
        fails.append(msg)


def main() -> int:
    no_model = "--no-model" in sys.argv
    load_dotenv(ROOT / ".env")
    cfg = GenConfig.from_env()

    print("=" * 72)
    print("1) 知识库与检索")
    from retrieval import build_context, load_chunks, search

    chunks = load_chunks()
    check(len(chunks) == 128, f"chunks.jsonl 读到 {len(chunks)} 条（期望 128）")
    q = "什么是仿射空间？它和向量空间差在哪？"

    # 回归：起步默认整讲直灌。L01 全讲必须含 p8 —— p8 是全讲唯一给出
    # 「仿射映射」定义的一页，纯词面检索命不中它（只有 282 字符、不含 "affine space"），
    # 于是"问了仿射空间、却漏掉讲仿射映射的那一页"。这条断言防止该问题无声复发。
    sel_whole = search(q, chunks, lecture="L01", whole_lecture=True)
    ids_whole = [c.chunk_id for c in sel_whole]
    check(len(sel_whole) == 8, f"整讲模式返回 {len(sel_whole)} 页（L01 共 8 页）")
    check("l01-p08" in ids_whole, "整讲模式包含 l01-p08（仿射映射定义所在页）")

    sel = search(q, chunks, lecture="L01", top_k=3)
    check(1 <= len(sel) <= 5, f"命中页模式返回 {len(sel)} 页（上限 top_k+2=5）")
    check(all(c.chunk_id.startswith("l01-") for c in sel), "返回的页全部属于 L01")
    ctx = build_context(sel)
    check(len(ctx) > 1000, f"拼出的课件原文 {len(ctx)} 字符")
    print("     命中页模式 citations:", [f"{c.chunk_id}(s={round(c.score,1)})" for c in sel])
    ctx_whole = build_context(sel_whole)
    # 直接验真正关心的不变量，不猜分隔符常数：
    #   ① 每一页的正文都完整在场（build_context 只加来源标记、不改写内容）
    #   ② 每一页都有来源标记（可追溯到文件+页码）
    missing = [c.chunk_id for c in sel_whole if c.text.strip() not in ctx_whole]
    check(not missing, f"整讲上下文包含全部 8 页正文（缺失：{missing or '无'}）")
    check(all(f"<<<PAGE {c.chunk_id}" in ctx_whole for c in sel_whole),
          "整讲上下文里每一页都有来源标记")
    check(len(ctx_whole) < 16000, f"整讲上下文 {len(ctx_whole)} 字符，没有异常膨胀")

    # 桥接机制：命中页之间的缺页要补上，命中页之外的页不要乱加
    bridge_sel = search("why is the kernel a subspace", chunks, lecture="L01", top_k=3)
    bpages = [c.page for c in bridge_sel]
    check(len(bpages) <= 5, f"桥接后页数 {bpages} 不超过 top_k+2")
    check(bpages == sorted(bpages), "返回页按页码有序")

    print("=" * 72)
    print("2) 提示词：差异只在条件专属约束；范围/格式/讲法三档两条件必须完全相同")
    from generator import DEFAULT_TEACHING, TEACHING_LABEL, TEACHING_MODES, system_prompt_for, user_prompt

    s_base = system_prompt_for("baseline")
    s_opt = system_prompt_for("optimized")
    check(s_base != s_opt, "baseline 与 optimized 的系统指令不同")
    # 用户 2026-09-17 要求：输出范围约束两条件共用，
    # 否则优化版可能仅因"写得短"而赢，分不出是讲得好还是讲得短。
    for kw in ("只回答学生问到的那个点", "不要分章节"):
        check(kw in s_base and kw in s_opt, f"范围约束两条件都在：「{kw}」")
    # 用户 2026-09-18 要求：格式约束也两条件共用（呈现层问题，不是教学质量）
    for kw in ("围栏代码块", "LaTeX"):
        check(kw in s_base and kw in s_opt, f"格式约束两条件都在：「{kw}」")
    # 用户 2026-09-19 要求：讲法三档，两条件共用（讲多全属于决策层，不参与对照）
    for t in TEACHING_MODES:
        b = system_prompt_for("baseline", teaching=t)
        o = system_prompt_for("optimized", teaching=t)
        label = TEACHING_LABEL[t]
        check(f"怎么讲：{label}" in b and f"怎么讲：{label}" in o,
              f"讲法「{label}」两条件都在（{t}）")
    check("2000 字以内" in system_prompt_for("optimized", teaching="brief"),
          "概览档保留 2000 字上限（2026-09-26 用户从 600–800 改的）")
    d_opt = system_prompt_for("optimized", teaching="detailed")
    for kw in ("范围内一个都不许漏", "只讲课件里有的", "代码逐行注释", "不设字数上限"):
        check(kw in d_opt, f"详细档含约束：「{kw}」")
    # 2026-09-22：详细档改为**教学骨架**。骨架部件必须在**两条件**里都在
    # （讲法两条件共用，基线也必须拿到同一套骨架，否则"讲多全"会变成变量）。
    SKELETON = ("是什么", "为什么需要它", "直觉", "形式表达", "怎么做",
                "例子", "算出来怎么看", "常见的坑", "什么时候用")
    d_base = system_prompt_for("baseline", teaching="detailed")
    for kw in SKELETON:
        check(kw in d_opt and kw in d_base, f"骨架部件两条件都在：「{kw}」")
    # 骨架取代了"设问"：实测抓到模板化设问会产生"问题与答案不一致"的段落
    # （CNF 那问；Rubrik 判 Coherence=No、MQI 判编码 13=1），所以详细档已移出设问约束。
    check("设问" not in d_opt,
          "详细档不再有「设问」约束（已由骨架的『为什么需要它』『每一步为什么』取代）")
    check("设问" in system_prompt_for("optimized", teaching="followup"),
          "追问档仍保留设问（追问场景没有骨架可依）")
    # 骨架的"逐段讲全"与专属约束的"不重复"必须能共存，否则两条会打架
    check("不冲突" in d_opt, "optimized 明确说明「骨架走一遍」与「不重复」不冲突")
    check("2000 字以内" not in d_opt, "详细档**不再有**字数上限（这是用户定义的核心）")
    # 约束编号必须**连续唯一**。曾经出过两个问题：拼起来有两个"13"（撞号）、
    # brief 档 11→22（断号）。现在各块只写 `- ` 占位符，由 number_constraints 统一编号，
    # 这条断言就是防止有人又把编号手写回去。
    import re as _re
    for _t in TEACHING_MODES:
        for _c in ("baseline", "optimized"):
            _s = system_prompt_for(_c, teaching=_t)
            _nums = [int(m) for m in _re.findall(r"^(\d+)\. ", _s, _re.M)]
            check(_nums == list(range(1, len(_nums) + 1)),
                  f"约束编号连续唯一（{_t}/{_c}：{len(_nums)} 条）")
    # 术语首现给白话：**两条件共用**（呈现层问题，只给一侧会变成"谁加注谁赢"）
    for _t in TEACHING_MODES:
        for _c in ("baseline", "optimized"):
            _s = system_prompt_for(_c, teaching=_t)
            check("第一次出现时落地" in _s, f"术语约束两条件都在（{_t}/{_c}）")
            check("课件此处疑有误" in _s, f"课件勘误标记约束两条件都在（{_t}/{_c}，docs/15 建议5）")
    check("构造（成分）" in d_opt or "constituent（成分）" in d_opt,
          "术语约束给了 `English（中文）` 的示例格式")
    check("讲 why" not in s_base and "讲 why" in s_opt, "「讲 why」只在 optimized（条件专属）")
    check("课件里真实存在的内容" in s_base,
          "追问推荐必须绑定课件（实测推荐过课件外的问题，见 docs/07 第 8 条）")
    check(DEFAULT_TEACHING in TEACHING_MODES, f"默认讲法合法（{DEFAULT_TEACHING}）")

    # L0 知识结构挂载（2026-09-23）。契约有三条，都要锁住：
    #   ① 问了某个知识点，**那个节点必须在注入里**（第一版按"页命中"选，曾把目标挤掉）；
    #   ② 注入内容两条件完全相同（它在 user prompt 的课件原文里，不参与对照）；
    #   ③ 命中不了目标就**不注入**，不要塞一堆无关节点。
    print("-" * 72)
    print("2b) L0 知识结构挂载")
    from graph_inject import GraphError, build_injection, load_graph, wrap
    try:
        _g = load_graph("L01")
        check(True, f"载入知识结构 L01（{len(_g['nodes'])} 个节点）")
        _inj, _ids = build_injection(
            _g, ["l01-p01", "l01-p02", "l01-p03", "l01-p04", "l01-p05", "l01-p06", "l01-p07", "l01-p08"],
            "基变换的矩阵 T^{-1}A_φS 是怎么推出来的？")
        check("basis_change" in _ids,
              f"问「基变换」时 basis_change 被注入（实际 {_ids[:3]}）")
        check(_ids and _ids[0] == "basis_change",
              "目标节点排在注入列表第一位")
        check("换到标准基" in _inj and "施加线性映射" in _inj and "换到目标基" in _inj,
              "子目标标签进入注入文本（Morrison 等 2020：给标签优于自己生成）")
        check("课件没交代" in _inj, "子目标的『课件没交代』提示进入注入文本")
        _inj2, _ids2 = build_injection(_g, ["l01-p03"], "你喜欢什么颜色？")
        check(not _ids2 or "basis_change" not in _ids2,
              "与知识结构无关的问题**不注入**目标节点")
        check(wrap("x").startswith("<<<KNOWLEDGE-STRUCTURE>>>"),
              "注入块有独立标记（便于事后核对）")
        # 主数据集（Rosen 第 1 章）：图必须按**素材**挂上，不能按"讲号像不像 L01"推。
        # 这条断言是防回归的：改之前按讲号推导，Rosen 的图**永远挂不上且不报错**。
        _r = load_graph("rosen-ch1")
        check(len(_r["nodes"]) >= 100, f"载入知识结构 rosen-ch1（{len(_r['nodes'])} 个节点）")
        _inj3, _ids3 = build_injection(
            _r, ["rosen-c1.7-pdf0113", "rosen-c1.7-pdf0114"], "怎么用反证法证明？")
        check(_ids3 and _ids3[0] == "s17__proof_by_contradiction",
              f"问「反证法」时命中 s17__proof_by_contradiction（实际 {_ids3[:2]}）")
        check("把待证命题的否定设为假设" in _inj3, "反证法的子目标标签进入注入文本")
        # 主干指定（2026-09-28，docs/16）：有目标必须**明示主干**，无目标必须**没有**主干行。
        # E 组教训：功能靠假设挂着、换数据后静默失效——"指定了没有"必须能看出来。
        check("本次讲解的主干知识点：" in _inj3,
              "有目标节点时注入块明示主干（步骤 4，docs/16）")
        check(_inj3.index("主干知识点") < _inj3.index("把待证命题的否定设为假设"),
              "主干行出现在子目标标签之前（先给主干、再给步骤）")
        _inj2b, _ids2b = build_injection(_g, ["l01-p03"], "你喜欢什么颜色？")
        check("主干知识点" not in _inj2b,
              "无目标节点时不得出现主干行（不许硬指主干）")
        check("<<<PAGE" not in _inj3, "注入块里没有混入课件原文页标记")
    except GraphError as e:
        check(False, f"知识结构加载失败：{e}")
    up = user_prompt(ctx, q)
    check("<<<COURSEWARE>>>" not in up and "<<<STUDENT QUESTION>>>" not in up,
          "占位符已被替换（无残留 <<<...>>>）")
    check(q in up, "学生问题已进入 user prompt")
    check(ctx[:200] in up, "课件原文已进入 user prompt（两条件共用）")
    check("不等于你这次要讲的范围" in up, "user prompt 明确区分「输入范围」与「输出范围」")
    for t in TEACHING_MODES:
        st = system_prompt_for("optimized", strip_opt_constraints=True, teaching=t)
        check(st == system_prompt_for("baseline", teaching=t),
              f"APP_STRIP_OPT 关掉优化约束后与 baseline 同指令（{t}）")
    try:
        system_prompt_for("baseline", teaching="nope")
        check(False, "非法讲法应当报错")
    except ValueError:
        check(True, "非法讲法被拒绝（不静默退回默认档）")

    print("=" * 72)
    print("3) Flask 接口（test client，不开端口）")
    flask_app.config["DRY_RUN"] = True
    cli = flask_app.test_client()
    r = cli.get("/")
    check(r.status_code == 200 and b"<title>" in r.data, f"GET / -> {r.status_code}")
    body = r.data.decode("utf-8")
    check("自由切换" in body, "首页含 A/B 自由切换的说明")
    check('id="tab-A"' in body and 'id="tab-B"' in body, "首页含 A/B 页签（可自由切换对比）")
    check("基线" not in body and "优化（" not in body,
          "首页 HTML 里不含条件名（盲测：不能从前端看出哪个是哪个）")

    # 2026-09-29：命中页退役（用户定"一次输入一整个封装好的课件"）——
    # whole_lecture=False 也被无视，一律整讲直灌。断言随之更新到新行为。
    r = cli.post("/api/ask", json={"question": q, "lecture": "L01", "top_k": 3, "whole_lecture": False, "material": "kb"})
    check(r.status_code == 200, f"POST /api/ask (dry-run, 传 False 也整讲) -> {r.status_code}")
    d = r.get_json() or {}
    check(bool(d.get("trace_id")), "返回 trace_id")
    check(d.get("mode") == "whole_lecture", f"命中页退役：mode 恒为 whole_lecture（{d.get('mode')}）")
    check(len(d.get("citations", [])) >= 8, f"整讲直灌：citations = 全讲页数（{len(d.get('citations', []))}）")
    check(d.get("downgrade") is None, "上限提到 200k 后 L01 不降级")
    check(d.get("dry_run") is True, "dry-run 标记正确")

    # 不传 whole_lecture 时必须是整讲（起步默认值，UI 依赖它）。
    # 这里显式 use_graph=False：这条断言只测"检索拼出的整讲上下文"，
    # 不该把知识结构注入的字数算进去（那是另一条断言的事）。
    r = cli.post("/api/ask", json={"question": q, "lecture": "L01", "material": "kb", "use_graph": False})
    d2 = r.get_json() or {}
    check(d2.get("mode") == "whole_lecture", f"默认走整讲（{d2.get('mode')}）")
    check(len(d2.get("citations", [])) == 8, f"默认整讲返回 {len(d2.get('citations', []))} 页")
    check(d2.get("ctx_chars") == len(ctx_whole), f"默认整讲上下文 {d2.get('ctx_chars')} 字符与本地一致")

    r = cli.post("/api/ask", json={"question": "   ", "material": "kb"})
    check(r.status_code == 400, f"空问题被拒 -> {r.status_code}")

    # 评分：trace 不匹配必须被拒（防止答非所问地把分记到上一次）
    r = cli.post("/api/rate", json={"trace_id": "deadbeef", "slot": "A", "score": 5})
    check(r.status_code == 409, f"过期 trace_id 被拒 -> {r.status_code}")

    r = cli.post("/api/rate", json={"trace_id": d.get("trace_id"), "slot": "Z", "score": 5})
    check(r.status_code == 400, f"非法 slot 被拒 -> {r.status_code}")

    r = cli.post("/api/rate", json={"trace_id": d.get("trace_id"), "slot": "A", "score": 9})
    check(r.status_code == 400, f"越界 score 被拒 -> {r.status_code}")

    r = cli.get("/api/stats")
    check(r.status_code == 200, f"GET /api/stats -> {r.status_code}")

    print("-" * 72)
    print("3b) 临时素材（Machine Learning I，**不得进 knowledge_base/**）")
    r = cli.get("/api/materials")
    mats = {m["key"]: m for m in (r.get_json() or {}).get("materials", [])}
    check("kb" in mats and "ml1" in mats, f"素材清单含 kb 与 ml1（{sorted(mats)}）")
    check(mats["ml1"]["temp"] is True, "ml1 被标为 temp（临时素材）")
    kb_path = (ROOT / "knowledge_base" / "chunks.jsonl")
    ml1_path = ROOT / "temp_material" / "ml1" / "chunks.jsonl"
    check(ml1_path.exists(), f"临时素材存在：{ml1_path.relative_to(ROOT)}")
    # 物理隔离：临时素材的 chunk 绝不能出现在知识库里
    kb_text = kb_path.read_text(encoding="utf-8")
    check("ml1-p" not in kb_text, "知识库里没有 ml1 的 chunk（临时素材未混入）")
    check("temp_material" not in kb_text, "知识库里没有指向 temp_material 的引用")
    check(len(mats["ml1"]["topics"]) == 5, f"ml1 登记了 {len(mats['ml1']['topics'])} 个分区")
    check(mats["ml1"]["lectures"] and mats["ml1"]["lectures"][0]["pages"] == 83,
          "ml1 登记为 83 页")

    for ti, t in enumerate(mats["ml1"]["topics"]):
        r = cli.post("/api/ask", json={
            "question": "什么是向量化？为什么它更快？", "material": "ml1",
            "topic": ti, "whole_lecture": True, "top_k": 4})
        dd = r.get_json() or {}
        check(r.status_code == 200, f"分区 {ti}（{t['title']}）-> {r.status_code}")
        check(dd.get("topic") == t["title"], f"分区 {ti} 回传了分区名")
        check(len(dd.get("citations", [])) == t["hi"] - t["lo"] + 1,
              f"分区 {ti} 命中 {len(dd.get('citations', []))} 页（应为 p{t['lo']}–p{t['hi']}）")
        check(dd.get("downgrade") is None,
              f"分区 {ti} 未被降级（{dd.get('ctx_chars')} 字符 < 上限）")
        print(f"     分区 {ti}: {t['title']}  p{t['lo']}–p{t['hi']}  "
              f"{len(dd.get('citations', []))} 页 / {dd.get('ctx_chars')} 字符")

    r = cli.post("/api/ask", json={"question": "x", "material": "ml1", "topic": 99})
    check(r.status_code == 400, f"越界 topic 被拒 -> {r.status_code}")
    r = cli.post("/api/ask", json={"question": "x", "material": "nope"})
    check(r.status_code == 400, f"未知素材被拒 -> {r.status_code}")

    print("-" * 72)
    print("3c) 第二份临时素材（AIAA 4051 L6；该 PDF 正文残缺、关键定义在图里）")
    mats = {m["key"]: m for m in (cli.get("/api/materials").get_json() or {}).get("materials", [])}
    check("nlp6" in mats, f"素材清单含 nlp6（{sorted(mats)}）")
    nlp_path = ROOT / "temp_material" / "nlp6" / "chunks.jsonl"
    check(nlp_path.exists(), f"nlp6 素材存在：{nlp_path.relative_to(ROOT)}")
    check("nlp6-p" not in kb_text, "知识库里没有 nlp6 的 chunk（隔离成立）")
    check(len(mats["nlp6"]["topics"]) == 4, f"nlp6 登记了 {len(mats['nlp6']['topics'])} 个分区")
    rows_nlp = [json.loads(x) for x in nlp_path.read_text(encoding="utf-8").splitlines() if x.strip()]
    check(len(rows_nlp) == 31, f"nlp6 共 {len(rows_nlp)} 页")
    # 核心回归：p7 的 CFG 定义**只存在于图里**，文本层是空的，必须靠转写补回
    p07 = next(x for x in rows_nlp if x["page"] == 7)
    for kw in ("non-terminal", "terminal symbols", "start symbol", "Derivations"):
        check(kw in p07["text"], f"nlp6 p07 含图内定义「{kw}」（文本层里没有）")
    # 去重回归：同一内容不许贴两遍（redundancy 有害，且会污染"全讲"判断）
    p21 = next(x for x in rows_nlp if x["page"] == 21)
    check(p21["text"].count("dynamic programming (DP) algorithm") == 1,
          "nlp6 p21 同一内容只出现一次（去重生效）")
    for ti, t in enumerate(mats["nlp6"]["topics"]):
        r = cli.post("/api/ask", json={
            "question": "什么是上下文无关文法？", "material": "nlp6",
            "topic": ti, "whole_lecture": True, "teaching": "detailed"})
        dd = r.get_json() or {}
        check(r.status_code == 200, f"nlp6 分区 {ti}（{t['title']}）-> {r.status_code}")
        check(dd.get("downgrade") is None,
              f"nlp6 分区 {ti} 未被降级（{dd.get('ctx_chars')} 字符）")

    print("-" * 72)
    print("3d) 主数据集（Rosen 第 1 章 逻辑与证明，**不进 knowledge_base/**）")
    mats = {m["key"]: m for m in (cli.get("/api/materials").get_json() or {}).get("materials", [])}
    check("rosen-ch1" in mats, f"素材清单含 rosen-ch1（{sorted(mats)}）")
    rosen_path = ROOT / "data" / "rosen" / "ch1" / "chunks.jsonl"
    check(rosen_path.exists(), f"主数据集存在：{rosen_path.relative_to(ROOT)}")
    check("rosen" not in kb_text, "知识库里没有 rosen 的 chunk（隔离成立）")
    rows_r = [json.loads(x) for x in rosen_path.read_text(encoding="utf-8").splitlines() if x.strip()]
    check(len(rows_r) == 120, f"rosen-ch1 共 {len(rows_r)} 页（1.1–1.8）")
    # 页号守恒：解析器曾因"左右页页眉不对称"漏掉整半本书（见 docs/00 M13），
    # 所以这里必须有守恒检查——数字对不上先怀疑解析器。
    # 注意两个页号不是一回事：page=PDF 页（24–143），printed_page=书上印的页（1–120）。
    check(sorted(x["printed_page"] for x in rows_r) == list(range(1, 121)),
          "rosen-ch1 书上页码连续 1–120")
    check(all(x["page"] == x["printed_page"] + 23 for x in rows_r),
          "rosen-ch1 全部满足 PDF 页 = 书上页 + 23")
    secs = {}
    for x in rows_r:
        secs[x["lecture"]] = secs.get(x["lecture"], 0) + 1
    check(len(secs) == 8, f"rosen-ch1 分 8 节（{sorted(secs)}）")
    check(all(v > 0 for v in secs.values()), f"每节都有页：{secs}")
    check(len(mats["rosen-ch1"]["lectures"]) == 8,
          f"rosen-ch1 登记了 {len(mats['rosen-ch1']['lectures'])} 节")
    # 该素材没有 topics 分区（每节 38k–93k 字符，靠 topic 切页区间没有意义），
    # 学习单位就是节：用 lecture 选节。
    check(len(mats["rosen-ch1"]["topics"]) == 0, "rosen-ch1 不登记 topics（按节选）")
    for lec in [l["lecture"] for l in mats["rosen-ch1"]["lectures"]]:
        r = cli.post("/api/ask", json={
            "question": "什么是命题？", "material": "rosen-ch1",
            "lecture": lec, "whole_lecture": True, "top_k": 4, "use_graph": False})
        dd = r.get_json() or {}
        check(r.status_code == 200, f"rosen {lec} -> {r.status_code}")
        check(dd.get("error") is None, f"rosen {lec} 无错误（{dd.get('error')}）")
        check(dd.get("lecture") == lec, f"rosen {lec} 回传了节号（{dd.get('lecture')}）")
        # 2026-09-29：上限提到 200k，整节直灌成为默认且唯一行为——
        # 各节 38k–95k 字符全部直接进上下文，永不降级（真超限才会明示截断，当前不存在）。
        check(dd.get("downgrade") is None and dd.get("ctx_chars", 0) > 20000,
              f"rosen {lec} 整节直灌且不降级（{dd.get('ctx_chars')} 字符）")
        print(f"     {lec}: 命中 {len(dd.get('citations', []))} 页 / "
              f"{dd.get('ctx_chars')} 字符 / 降级={bool(dd.get('downgrade'))}")

    # 讲义档的自检**不需要模型**（意图识别与确认契约都在生成之前拦截），
    # 所以必须在 --no-model 提前返回**之前**跑——放后面就永远轮不到（第一版就放错了）。
    print("-" * 72)
    print("3e) 讲义档（L1，用户 2026-09-28 拍板的交互：识别意图 → 确认 → 生成）")
    from generator import LECTURE_INTENT_RE, lecture_system_prompt  # noqa: E402
    _ls = lecture_system_prompt()
    check("自足" in _ls and "知识地图" in _ls and "Cheat Sheet" in _ls,
          "讲义 prompt 含 L7 案例的三要素（自足标准 / 知识地图 / Cheat Sheet）")
    check("课件此处疑有误" in _ls and "补充解释" in _ls,
          "讲义沿用共用约束（课件疑误标注 / 补充解释标注）")
    check(LECTURE_INTENT_RE.search("把 1.1 整理成讲义") is not None
          and LECTURE_INTENT_RE.search("帮我重建成一份自学讲义") is not None,
          "意图识别命中「整理成讲义」「重建成」")
    check(LECTURE_INTENT_RE.search("什么是命题？") is None
          and LECTURE_INTENT_RE.search("详细讲反证法") is None,
          "意图识别不误伤普通提问")
    # 确认契约：不带 confirm 不生成（这几条都不调模型——在生成前就被拦下）
    r = cli.post("/api/ask", json={"question": "把 1.1 整理成讲义", "material": "rosen-ch1",
                                   "lecture": "1.1", "teaching": "brief"})
    d = r.get_json() or {}
    check(d.get("needs_confirm") is True and d.get("lecture") == "1.1",
          "问题文本命中意图 → 返回确认请求（不生成）")
    check("answers" not in d, "确认阶段没有 answers（模型没被调用）")
    r = cli.post("/api/ask", json={"question": "什么是命题？", "material": "rosen-ch1",
                                   "lecture": "1.1", "teaching": "lecture"})
    d = r.get_json() or {}
    check(d.get("needs_confirm") is True,
          "讲法选「讲义」→ 返回确认请求（不生成）")
    r = cli.post("/api/ask", json={"question": "把这一节整理成讲义", "material": "rosen-ch1",
                                   "teaching": "brief"})
    check(r.status_code == 400 and "节" in (r.get_json() or {}).get("error", ""),
          "没选节就要求讲义 → 明确报错（不猜节号）")
    r = cli.post("/api/lecture", json={"material": "rosen-ch1", "lecture": "1.1"})
    d = r.get_json() or {}
    check(d.get("needs_confirm") is True,
          "/api/lecture 不带 confirm → 返回确认请求（不生成）")

    print("-" * 72)
    print("3f) 阶段二策略层（规则版；证据从 ratings.jsonl 派生，冷启动守卫）")
    import policy as policy_mod  # noqa: E402
    from generator import system_prompt_for as _spf  # noqa: E402
    # ① 冷启动守卫：无历史 → 完全不适配（M5：样本不足不下结论）
    d = policy_mod.decide(history=[], material="rosen-ch1", lecture="1.1",
                          teaching="detailed", question="什么是命题？")
    check(d["cold"] is True and d["policies"] == [] and d["adaptation"] == "",
          "无历史 → cold=True 且零策略（不硬适配）")
    # ② M5 守卫：单条术语低分不触发
    one = [{"material": "rosen-ch1", "lecture": "1.1", "teaching": "detailed",
            "score": 2, "reason": "术语太多读不下去"}]
    d = policy_mod.decide(history=one, material="rosen-ch1", lecture="1.1",
                          teaching="detailed", question="x")
    check(all(pl.name != "GLOSS_MORE" for pl in d["policies"]),
          "单条同模式低分不触发（≥2 才触发）")
    # ③ 两条术语低分 → GLOSS_MORE 进适配块
    two = one + [{"material": "rosen-ch1", "lecture": "1.3", "teaching": "brief",
                  "score": 1, "reason": "又是术语堆砌"}]
    d = policy_mod.decide(history=two, material="rosen-ch1", lecture=None,
                          teaching="detailed", question="x")
    check(any(pl.name == "GLOSS_MORE" for pl in d["policies"])
          and "术语" in d["adaptation"],
          "两条术语低分 → GLOSS_MORE 进共用适配块")
    # ④ 覆盖类反馈 → EXPAND_COVERAGE
    cov = {"material": "m", "lecture": "1.1", "teaching": "detailed", "score": 2,
           "reason": "既然要详细讲就应该完全包含课件里的内容，只多不少"}
    d = policy_mod.decide(history=[cov, dict(cov)], material="m", lecture=None,
                          teaching="detailed", question="x")
    check(any(pl.name == "EXPAND_COVERAGE" for pl in d["policies"]),
          "覆盖类反馈触发 EXPAND_COVERAGE")
    # ⑤ OFFER_SYNTHESIS：同节 ≥3 轮
    three = [{"material": "rosen-ch1", "lecture": "1.1", "teaching": "detailed",
              "score": 4, "reason": "ok"}] * 3
    d = policy_mod.decide(history=three, material="rosen-ch1", lecture="1.1",
                          teaching="detailed", question="x")
    check(any(pl.name == "OFFER_SYNTHESIS" for pl in d["policies"])
          and any("讲义" in h for h in d["hints"]),
          "同节 3 轮 → OFFER_SYNTHESIS 提示")
    # ⑥ SWITCH_APPROACH：同一讲法连续两次 ≤2 分（只提示不自动换）
    d = policy_mod.decide(history=one + [dict(one[0], reason="还是不行")],
                          material="rosen-ch1", lecture="1.1",
                          teaching="detailed", question="x")
    check(any(pl.name == "SWITCH_APPROACH" for pl in d["policies"])
          and any("换个讲法" in h for h in d["hints"]),
          "同讲法连续两次低分 → 换讲法提示（不自动换）")
    # ⑦ 问型识别（docs/17 分问型信号）
    d = policy_mod.decide(history=three, material="m", lecture="1.1",
                          teaching="brief", question="我不明白，为什么前件为假算真？")
    check(d["question_type"] == "confusion", "「我不明白」识别为 confusion 问型")
    # ⑧ 适配块两条件同拿、raw 不收
    _blk = "## 根据这位用户最近的反馈"
    _with = _blk + "\n- x"
    check(_blk in _spf("baseline", teaching="brief", extra=_with)
          and _blk in _spf("optimized", teaching="brief", extra=_with),
          "适配块 baseline/optimized 同拿（决策层不参与对照）")
    check(_blk not in _spf("raw"), "raw 不收适配块（裸 LLM 就是裸的）")
    # ⑨ 接口冒烟：dry-run 响应带策略字段（rosen-ch1 无历史 → cold）
    r = cli.post("/api/ask", json={"question": q, "material": "rosen-ch1",
                                   "lecture": "1.1", "whole_lecture": False,
                                   "use_policy": True})
    dd = r.get_json() or {}
    check(dd.get("policy_cold") is True and dd.get("policy_names") == [],
          f"dry-run 响应带策略字段且当前为冷启动（{dd.get('policy_cold')}）")

    print("-" * 72)
    print("3g) 对话模式（S1 会话存储 + 多轮 + /api/rate_turn 契约；dry-run 不调模型）")
    r = cli.post("/api/chat", json={"material": "rosen-ch1", "lecture": "1.1",
                                    "question": "1.1 的核心任务是什么？", "teaching": "brief"})
    d = r.get_json() or {}
    check(r.status_code == 200 and d.get("session_id"), f"第一轮建立会话（{d.get('session_id')}）")
    check(d.get("turns") == 0 and d.get("ctx_chars", 0) > 50000,
          f"dry-run 返回轮数与整节上下文（{d.get('turns')} 轮 / {d.get('ctx_chars')} 字符）")
    _sid = d.get("session_id")
    r = cli.post("/api/chat", json={"material": "rosen-ch1", "lecture": "1.1",
                                    "question": "接着说说条件语句", "teaching": "brief",
                                    "session_id": _sid})
    d2 = r.get_json() or {}
    check(d2.get("session_id") == _sid,
          "第二轮沿用同一会话（session_id 一致）")
    # dry-run 契约：**不落盘**——轮数不增长、历史块为空（写盘只发生在真实生成后）；
    # 历史组装的增长已由真实端到端验证（history_chars 453，docs/19）。
    check(d2.get("turns") == 0 and d2.get("history_chars") == 0,
          "dry-run 不写会话（轮数不增长、历史块为空——写盘只在真实生成后）")
    r = cli.post("/api/rate_turn", json={"session_id": _sid, "turn_id": "t99_x",
                                         "score": 5, "reason": ""})
    check(r.status_code == 409, "rate_turn 对不存在的 turn 报 409（不写脏数据）")
    r = cli.post("/api/chat", json={"material": "rosen-ch1", "lecture": "1.1",
                                    "question": "x", "teaching": "brief",
                                    "session_id": "sess_不存在的会话"})
    check(r.status_code == 409, "chat 对不存在的 session 报 409")
    # 自清理：dry-run 契约保存的是空骨架（不含轮次），测试后删掉——
    # 不然骨架会被画像 baseline 当成真实会话（n_sessions 虚高，静默污染）。
    _skel = SESSIONS_DIR / f"{_sid}.json"
    if _skel.exists():
        try:
            _skel_data = json.loads(_skel.read_text(encoding="utf-8"))
            if not _skel_data.get("turns"):
                _skel.unlink()
                check(True, "smoke 自清理：dry-run 空骨架已删（不污染真实 S1/baseline）")
        except (json.JSONDecodeError, OSError):
            pass

    print("=" * 72)
    print("3h) 画像 M0 骨架：派生视图 + 硬信号通道（docs/20 v3，无 LLM、不碰生成）")
    # 模块名避开 stdlib 的 profile（profiler）；app/ 在 sys.path 首位，仍防将来踩坑
    import student_profile as profile_mod

    # (1) schema：四区块 + baseline
    p0 = profile_mod.default_profile()
    check(all(k in p0 for k in ("preferences", "cognition", "process",
                                "metacognition", "baseline")),
          "画像 schema：preferences/cognition/process/metacognition/baseline 齐全")

    # (2)-(7) 在临时目录里造原始存储（S1 两会话 + S2 三行，其一为 smoke 行）
    import shutil
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="profile_smoke_"))
    try:
        sdir = tmp / "sessions"
        sdir.mkdir()
        (sdir / "sess_a.json").write_text(json.dumps({
            "session_id": "sess_a", "material": "rosen-ch1", "lecture": "1.1",
            "created": "2026-10-01T10:00:00",
            "turns": [
                {"turn_id": "t01", "question": "什么是命题的否定？",
                 "answer": "……", "teaching": "detailed"},
                {"turn_id": "t02", "question": "我还是不明白，再讲一遍量词的否定",
                 "answer": "……", "teaching": "detailed"},
            ]}, ensure_ascii=False), encoding="utf-8")
        (sdir / "sess_b.json").write_text(json.dumps({
            "session_id": "sess_b", "material": "rosen-ch1", "lecture": "1.2",
            "created": "2026-10-02T10:00:00",
            "turns": [
                {"turn_id": "t01", "question": "给个代码例子看看",
                 "answer": "……", "teaching": "brief"},
            ]}, ensure_ascii=False), encoding="utf-8")
        rpath = tmp / "ratings.jsonl"
        _rows = [
            {"ts": "2026-10-01T10:05:00", "trace_id": "tr1", "condition": "chat",
             "teaching": "detailed", "score": 4, "reason": "", "material": "rosen-ch1"},
            {"ts": "2026-10-01T10:06:00", "trace_id": "tr2", "condition": "chat",
             "teaching": "brief", "score": 2, "reason": "[smoke test] 应被排除",
             "material": "rosen-ch1"},
            {"ts": "2026-10-02T10:05:00", "trace_id": "tr3", "condition": "lecture",
             "teaching": "lecture", "score": 5, "reason": "术语讲得很清楚",
             "material": "rosen-ch1"},
        ]
        rpath.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in _rows),
            encoding="utf-8")

        p1 = profile_mod.rebuild(user_id="smoke", sessions_dir=sdir,
                                 ratings_path=rpath, corrections_path=tmp / "c.jsonl",
                                 s4_path=tmp / "s4.jsonl", save=False)
        # 幂等：同一份原始数据重建两次，结果完全一致（派生视图的铁律）
        p2 = profile_mod.rebuild(user_id="smoke", sessions_dir=sdir,
                                 ratings_path=rpath, corrections_path=tmp / "c.jsonl",
                                 s4_path=tmp / "s4.jsonl", save=False)
        check(p1 == p2, "重建幂等：两次结果完全一致（画像不含任何不可再生态）")

        tval = p1["preferences"]["teaching"]["value"]
        check(tval["counts"].get("detailed") == 1 and "brief" not in tval["counts"],
              f"P1 讲法分布只数真实评分行（{tval['counts']}；smoke 行与 lecture 行不进此口径）")
        check(p1["preferences"]["synthesis"]["value"].get("lecture_generated") == 1,
              "P3 综合件：讲义生成计数 1")
        check(p1["preferences"]["terminology"]["value"].get("term_friction") == 1,
              "P4 术语：原因栏命中 1 次")
        dirs = p1["preferences"]["followup_direction"]["value"]
        check(dirs["counts"].get("code") == 1 and dirs["counts"].get("example") == 1,
              f"P2 追问方向多标签计数（{dirs['counts']}）")
        check(p1["process"]["question_types"].get("confusion") == 1,
              "问型计数：confusion 1 次（与策略层同一规则源）")
        c11 = (p1["cognition"]["sections"].get("1.1") or {})
        c12 = (p1["cognition"]["sections"].get("1.2") or {})
        check(c11.get("hypothesis") == "证据提示困惑",
              f"节 1.1 接触假设 = 证据提示困惑（实际 {c11.get('hypothesis')!r}）")
        check(c12.get("hypothesis") == "接触未反应",
              f"节 1.2 接触假设 = 接触未反应（实际 {c12.get('hypothesis')!r}）")
        evs = [e for fam in p1["preferences"].values()
               for e in fam.get("evidence", [])]
        check(bool(evs) and all(e.get("src") in ("s1", "s2") for e in evs),
              f"偏好条目全部带 s1/s2 证据指针（共 {len(evs)} 条）")
        b = p1["baseline"]
        check(b["n_sessions"] == 2 and b["policy"] == "global",
              f"baseline：n_sessions={b['n_sessions']}，未攒够 N_PERSONAL → {b['policy']}")
        check(b["score_dist"].get("4") == 1 and b["score_dist"].get("5") == 1
              and b["score_dist"].get("2", 0) == 0,
              f"baseline 分数分布排除 smoke 行（{b['score_dist']}）")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # (8) 读接口：GET /api/profile 可用（M1 OLM 的地基；M0 只读）
    r = cli.get("/api/profile")
    check(r.status_code == 200, f"GET /api/profile -> {r.status_code}")
    pj = r.get_json() or {}
    check("preferences" in pj and "baseline" in pj,
          "/api/profile 返回画像（preferences/baseline 在场）")

    print("-" * 72)
    print("3i) 画像 M1-a：EDF 三元组聚合 / 跨章节晋升 / 21 天窗口 / OLM 纠错（docs/20 §3.3 §7.1）")
    tmp2 = Path(tempfile.mkdtemp(prefix="profile_m1_"))
    try:
        sdir2 = tmp2 / "sessions"
        sdir2.mkdir()
        rpath2 = tmp2 / "ratings.jsonl"
        cpath = tmp2 / "olm_corrections.jsonl"
        _rows2 = [
            # brief 两次低分（最近）
            {"ts": "2026-10-01T09:00:00", "trace_id": "m1", "condition": "chat",
             "teaching": "brief", "score": 2, "reason": "", "material": "m"},
            {"ts": "2026-10-02T09:00:00", "trace_id": "m2", "condition": "chat",
             "teaching": "brief", "score": 2, "reason": "", "material": "m"},
            # detailed 两次高分（最近）
            {"ts": "2026-10-01T10:00:00", "trace_id": "m3", "condition": "chat",
             "teaching": "detailed", "score": 5, "reason": "", "material": "m"},
            {"ts": "2026-10-02T10:00:00", "trace_id": "m4", "condition": "chat",
             "teaching": "detailed", "score": 4, "reason": "", "material": "m"},
            # 60 天前的 detailed：计入 counts、不进 21 天窗口（权重也近乎衰减光）
            {"ts": "2026-08-03T12:00:00", "trace_id": "m5", "condition": "baseline",
             "teaching": "detailed", "score": 4, "reason": "", "material": "m"},
        ]
        rpath2.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in _rows2),
            encoding="utf-8")
        # 三个不同章节都问过 code 方向 → 满足晋升门槛
        for _lec, _sid in (("1.1", "s1"), ("1.2", "s2"), ("1.3", "s3")):
            (sdir2 / f"{_sid}.json").write_text(json.dumps({
                "session_id": _sid, "material": "m", "lecture": _lec,
                "created": "2026-10-02T12:00:00",
                "turns": [{"turn_id": "t01", "question": "给个代码例子",
                           "answer": "……", "teaching": "brief"}]},
                ensure_ascii=False), encoding="utf-8")

        pA = profile_mod.rebuild(user_id="m1", sessions_dir=sdir2,
                                 ratings_path=rpath2, corrections_path=cpath,
                                 s4_path=tmp2 / "s4.jsonl", save=False)
        tv = pA["preferences"]["teaching"]["value"]
        check(tv["counts"].get("brief") == 2 and tv["counts"].get("detailed") == 3,
              f"M1 讲法计数含旧行（{tv['counts']}）")
        check(tv.get("recent", {}).get("detailed") == 2,
              f"21 天窗口剔除 60 天前的旧行（recent={tv.get('recent')}）")
        check(tv.get("lean") == "detailed",
              f"EDF 聚合：detailed 加权均分高且两侧各≥2 → lean=detailed（{tv.get('lean')}）")
        fv = pA["preferences"]["followup_direction"]["value"]
        check("code" in fv.get("promoted", []),
              f"跨 3 章节同方向 → 晋升为稳定特征（promoted={fv.get('promoted')}）")

        # OLM 纠错：用户否认 lean → 重建后 lean 被压制（纠错是确定性重放的原始事件）
        cpath.parent.mkdir(parents=True, exist_ok=True)
        cpath.write_text(json.dumps(
            {"ts": "2026-10-02T12:30:00", "family": "teaching", "key": "lean",
             "verdict": "不对", "note": "[smoke test] 我没有这个倾向"},
            ensure_ascii=False) + "\n", encoding="utf-8")
        pB = profile_mod.rebuild(user_id="m1", sessions_dir=sdir2,
                                 ratings_path=rpath2, corrections_path=cpath,
                                 s4_path=tmp2 / "s4.jsonl", save=False)
        tvB = pB["preferences"]["teaching"]["value"]
        check(tvB.get("lean") is None and tvB.get("user_denied") is True,
              "OLM 纠错「不对」→ lean 压制 + user_denied（纠错随重建幂等重放）")
        check(bool(pB["metacognition"]["olm_corrections"]),
              "纠错进入 metacognition.olm_corrections")
        s = profile_mod.summarize(pB)
        check(bool(s.get("lines")) and any("已忽略" in ln for ln in s["lines"]),
              f"summary 人话行且标注被否认条目（{s['lines'][:1]}）")
        check(len(s.get("refs") or []) == len(s.get("lines") or []),
              "summary 的 refs 与 lines 等长（前端按行发纠正请求的依据）")
        # 通用否认（terminology/synthesis 族）：key 剔除 + user_denied
        with cpath.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": "2026-10-02T12:31:00", "family": "terminology",
                                "key": "term_friction", "verdict": "不对",
                                "note": "[smoke test]"}, ensure_ascii=False) + "\n")
        pC = profile_mod.rebuild(user_id="m1", sessions_dir=sdir2,
                                 ratings_path=rpath2, corrections_path=cpath,
                                 s4_path=tmp2 / "s4.jsonl", save=False)
        tmC = pC["preferences"]["terminology"]
        check(not tmC["value"].get("term_friction") and tmC.get("user_denied") is True,
              "通用否认：术语条目剔除 + user_denied（原始证据仍在 evidence）")
    finally:
        shutil.rmtree(tmp2, ignore_errors=True)

    # 接口契约（真数据目录 + 临时 OLM 存储，不污染真实画像/纠错文件）
    tmp3 = Path(tempfile.mkdtemp(prefix="profile_api_"))
    _old_cp, _old_pd = profile_mod.CORRECTIONS_PATH, profile_mod.PROFILE_DIR
    try:
        profile_mod.CORRECTIONS_PATH = tmp3 / "olm.jsonl"
        profile_mod.PROFILE_DIR = tmp3
        r = cli.post("/api/profile/correct",
                     json={"family": "teaching", "key": "lean", "verdict": "对",
                           "note": "[smoke test] 确认"})
        check(r.status_code == 200, f"POST /api/profile/correct 合法 -> {r.status_code}")
        check((tmp3 / "olm.jsonl").exists(), "纠错落到 append-only 存储（S3）")
        r = cli.post("/api/profile/correct",
                     json={"family": "不存在的族", "key": "x", "verdict": "对"})
        check(r.status_code == 400, f"未知 family 报 400（{r.status_code}）")
        r = cli.get("/api/profile/summary")
        check(r.status_code == 200 and bool((r.get_json() or {}).get("lines")),
              "GET /api/profile/summary 返回人话行")
    finally:
        profile_mod.CORRECTIONS_PATH, profile_mod.PROFILE_DIR = _old_cp, _old_pd
        shutil.rmtree(tmp3, ignore_errors=True)

    print("-" * 72)
    print("3j) 画像 M1-b（子代理运行模式）：S4 缓存 pending→apply→重放；应用进程不调任何 LLM")
    # 解析器：干净 JSON / 带```json 围栏 / 垃圾输出 → 三种都要有确定行为
    _clean = '[{"family": "followup_direction", "key": "code", "statement": "s", "quote": "q", "confidence": 0.5}]'
    _fenced = "```json\n" + _clean + "\n```"
    check(len(profile_mod.parse_soft_response(_clean)) == 1, "软通道解析：纯 JSON")
    check(len(profile_mod.parse_soft_response(_fenced)) == 1, "软通道解析：```json 围栏")
    check(profile_mod.parse_soft_response("我觉得没有偏好") == [], "软通道解析：垃圾输出 → []（不抛错）")
    # 合并：假设必须挂 hard_match（与硬信号互证与否），quote 必须可回溯到原因原文
    _reasons = ["讲得太啰嗦了，想要更简洁的", "代码例子很到位"]
    _hyps = [{"family": "followup_direction", "key": "code", "statement": "偏好代码",
              "quote": "代码例子很到位", "confidence": 0.6},
             {"family": "followup_direction", "key": "compare", "statement": "偏好对比",
              "quote": "这句原话不存在", "confidence": 0.9}]
    _hyps2 = profile_mod.merge_soft(pA, _hyps, _reasons)
    _by = {h["key"]: h for h in _hyps2}
    check(_by["code"]["hard_match"] is True, "软通道合并：与硬信号同向 → hard_match=True")
    check(_by["compare"]["hard_match"] is False, "软通道合并：硬信号无此方向 → hard_match=False")
    check(_by["compare"]["quote_verified"] is False, "quote 不在原因原文里 → quote_verified=False（不脑补）")

    # S4 运行模式（执行者=ZCode 子代理，GLM token）：pending → apply 机械验证 → 重建重放
    tmpj = Path(tempfile.mkdtemp(prefix="profile_s4_"))
    try:
        rj = tmpj / "ratings.jsonl"
        _rowsj = [
            {"ts": "2026-10-03T09:00:00", "trace_id": "j1", "condition": "chat",
             "teaching": "detailed", "score": 2, "reason": "讲得太啰嗦了，想要更简洁的",
             "material": "m"},
            {"ts": "2026-10-03T09:05:00", "trace_id": "j2", "condition": "chat",
             "teaching": "detailed", "score": 5, "reason": "代码例子很到位", "material": "m"},
            {"ts": "2026-10-03T09:10:00", "trace_id": "j3", "condition": "ab",
             "teaching": "brief", "score": 4, "reason": "[smoke test] 排除", "material": "m"},
        ]
        rj.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in _rowsj),
            encoding="utf-8")
        s4j = tmpj / "s4.jsonl"
        pen = profile_mod.pending_soft(ratings_path=rj)
        check(bool(pen) and pen["kind"] == "soft" and len(pen["reasons"]) == 2,
              "pending：返回待推断输入包（smoke 行排除、无缓存 → 待推断）")
        _fp = pen["fingerprint"]
        _res_bad = [{"family": "followup_direction", "key": "code", "statement": "偏好代码",
                     "quote": "这句原话不存在"},
                    {"family": "不存在的族", "key": "x", "statement": "s",
                     "quote": "代码例子很到位"}]
        r1 = profile_mod.apply_soft(_res_bad, _fp, path=s4j, ratings_path=rj)
        check(r1["ok"] is True and r1["accepted"] == 0 and len(r1["rejected"]) == 2,
              f"apply 机械验证：坏 quote 与坏 family 全被拒（{[x['reject_reason'] for x in r1['rejected']]}）")
        check(not s4j.exists(), "全部被拒 → 不写任何缓存行")
        _res_good = [{"family": "followup_direction", "key": "code",
                      "statement": "偏好代码例子", "quote": "代码例子很到位",
                      "confidence": 0.6}]
        r2 = profile_mod.apply_soft(_res_good, _fp, model="zcode-glm-test",
                                    path=s4j, ratings_path=rj)
        check(r2["ok"] is True and r2["accepted"] == 1, "apply 机械验证：合法假设写入 S4")
        r3 = profile_mod.apply_soft(_res_good, _fp, path=s4j, ratings_path=rj)
        check(r3["ok"] is False and "重复" in r3["error"], "同指纹重复 apply → 拒绝（幂等）")
        pJ = profile_mod.rebuild(user_id="s4", sessions_dir=tmpj / "sessions",
                                 ratings_path=rj, corrections_path=tmpj / "c.jsonl",
                                 s4_path=s4j, save=False)
        dh = pJ["display_hypotheses"]
        check(dh.get("model") == "zcode-glm-test" and bool(dh.get("hypotheses"))
              and dh["hypotheses"][0]["quote_verified"] is True,
              "重建重放 S4：假设带溯源标记（quote_verified=True）")
        check(dh["hypotheses"][0]["hard_match"] is False,
              "S1 无同向证据时 hard_match 如实为 False（不虚报互证）")
        # 新原因到达 → 指纹变化 → 重新待推断
        with rj.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": "2026-10-03T09:20:00", "trace_id": "j4",
                                "condition": "chat", "teaching": "brief", "score": 2,
                                "reason": "又一条新原因", "material": "m"},
                               ensure_ascii=False) + "\n")
        pen2 = profile_mod.pending_soft(ratings_path=rj)
        check(bool(pen2) and pen2["fingerprint"] != _fp,
              "新原因到达 → 指纹变化 → 重新进入待推断")
    finally:
        shutil.rmtree(tmpj, ignore_errors=True)

    # 读接口：summary 无 llm 参数，hypotheses 来自缓存或待推断标记
    r = cli.get("/api/profile/summary")
    check(r.status_code == 200, f"GET /api/profile/summary -> {r.status_code}")
    check("hypotheses" in (r.get_json() or {}),
          "summary 返回 hypotheses（缓存内容或待推断标记，不再有 llm 参数）")

    print("-" * 72)
    print("3k) 画像 M2-a：节点级接触状态机（graph_targets 硬信号通道；LLM 通道是 M2-b）")
    tmpk = Path(tempfile.mkdtemp(prefix="profile_m2a_"))
    try:
        sk = tmpk / "sessions"
        sk.mkdir()
        (sk / "s1.json").write_text(json.dumps({
            "session_id": "s1", "material": "m", "lecture": "1.4",
            "created": "2026-10-03T10:00:00",
            "turns": [
                {"turn_id": "t01", "question": "量词这一段我没懂", "answer": "……",
                 "teaching": "detailed",
                 "graph_targets": ["s14__predicate", "s13__propositional_function"]},
                {"turn_id": "t02", "question": "懂了，谢谢", "answer": "……",
                 "teaching": "detailed", "graph_targets": ["s14__predicate"],
                 "score": 4},
            ]}, ensure_ascii=False), encoding="utf-8")
        pK = profile_mod.rebuild(user_id="m2a", sessions_dir=sk,
                                 ratings_path=tmpk / "r.jsonl",
                                 corrections_path=tmpk / "c.jsonl",
                                 s4_path=tmpk / "s4.jsonl", save=False)
        nd = pK["cognition"]["nodes"]
        check(nd.get("s14__predicate", {}).get("hypothesis") == "证据提示困惑",
              f"主干节点：困惑信号优先于后续好自评（{nd.get('s14__predicate', {}).get('hypothesis')}）")
        check(nd.get("s13__propositional_function", {}).get("hypothesis") == "接触未反应",
              "被展开的次要节点：只记接触（困惑只归主干）")
        ev = nd.get("s14__predicate", {}).get("evidence") or []
        check(len(ev) == 2 and all(e.get("src") == "s1" for e in ev),
              f"节点证据指针齐全（{len(ev)} 条，均可溯源到轮次）")
        check("1.4" in (pK["cognition"]["sections"] or {}),
              "节级聚合照常工作（旧字段向后兼容）")
        # 向后兼容：没有 graph_targets 的旧会话不产生节点记录
        tmpk2 = tmpk / "old"
        (tmpk2 / "sessions").mkdir(parents=True)
        (tmpk2 / "sessions" / "s0.json").write_text(json.dumps({
            "session_id": "s0", "material": "m", "lecture": "1.1",
            "created": "2026-10-01T10:00:00",
            "turns": [{"turn_id": "t01", "question": "什么是命题", "answer": "……",
                       "teaching": "brief"}]}, ensure_ascii=False), encoding="utf-8")
        pOld = profile_mod.rebuild(user_id="m2a_old", sessions_dir=tmpk2 / "sessions",
                                   ratings_path=tmpk2 / "r.jsonl",
                                   corrections_path=tmpk2 / "c.jsonl",
                                   s4_path=tmpk2 / "s4.jsonl", save=False)
        check(pOld["cognition"]["nodes"] == {},
              "旧会话（无 graph_targets 字段）→ nodes 为空，不报错不脑补")
    finally:
        shutil.rmtree(tmpk, ignore_errors=True)

    print("-" * 72)
    print("3l) 画像 M2-b：误解档案管道（pending→apply 机械验证→S4 重放；执行者=子代理）")
    tmpl = Path(tempfile.mkdtemp(prefix="profile_m2b_"))
    try:
        sl = tmpl / "sessions"
        sl.mkdir()
        (sl / "s1.json").write_text(json.dumps({
            "session_id": "s1", "material": "rosen-ch1", "lecture": "1.1",
            "created": "2026-10-03T11:00:00",
            "turns": [{"turn_id": "t01",
                       "question": "What time is it? 这种句子我以为是命题，我不明白为什么不是",
                       "answer": "命题的定义是……（讲解原文）", "teaching": "detailed",
                       "graph_targets": ["s11__proposition"]}]},
            ensure_ascii=False), encoding="utf-8")
        (sl / "s2.json").write_text(json.dumps({
            "session_id": "s2", "material": "rosen-ch1", "lecture": "1.1",
            "created": "2026-10-04T11:00:00",
            "turns": [{"turn_id": "t01",
                       "question": "反问句我也当成命题了，反问句哪来的真假，我不明白",
                       "answer": "关键在真值……（讲解原文）", "teaching": "detailed",
                       "graph_targets": ["s11__proposition"]}]},
            ensure_ascii=False), encoding="utf-8")
        s4l = tmpl / "s4.jsonl"
        pen = profile_mod.pending_misconceptions(sessions_dir=sl, s4_path=s4l)
        check(len(pen) == 2 and all(t["candidates"] for t in pen),
              f"pending：两个触发会话各一个任务（{len(pen)}）")
        check(all(c["key"].startswith("s11__proposition#") for c in pen[0]["candidates"]),
              f"候选集来自节点归属（{[c['key'] for c in pen[0]['candidates']]}）")
        # 前置链缩小（真实图）：s11__compound_proposition 的候选应含自身+前置 s11__proposition
        cands2 = profile_mod.misconception_candidates(
            profile_mod._graph("rosen-ch1"), "s11__compound_proposition")
        owners = {c["key"].split("#")[0] for c in cands2}
        check("s11__proposition" in owners and "s11__compound_proposition" in owners,
              "候选集 = 主干自身 + 前置链（结构过滤，无嵌入依赖）")
        fp0, fp1 = pen[0]["fingerprint"], pen[1]["fingerprint"]
        # apply 机械验证：坏 quote / 坏 key 全拒
        r_bad = profile_mod.apply_misconception(
            [{"key": pen[0]["candidates"][0]["key"], "verdict": "疑似",
              "quote": "对话里没有这句话"}], fp0, path=s4l, sessions_dir=sl)
        check(r_bad["ok"] is True and r_bad["accepted"] == 0 and r_bad["rejected"],
              "apply：quote 不在对话原文 → 拒（不脑补红线）")
        r_key = profile_mod.apply_misconception(
            [{"key": "s99__nope#0", "verdict": "疑似",
              "quote": pen[0]["dialogue"][:5]}], fp0, path=s4l, sessions_dir=sl)
        check(r_key["ok"] is True and r_key["accepted"] == 0 and r_key["rejected"],
              "apply：key 不在候选集 → 拒（LLM 无权发明清单外误解）")
        good_key = pen[0]["candidates"][0]["key"]
        r_ok = profile_mod.apply_misconception(
            [{"key": good_key, "verdict": "疑似", "quote": "我不明白为什么不是",
              "confidence": 0.6}], fp0, model="zcode-glm-test",
            path=s4l, sessions_dir=sl)
        check(r_ok["accepted"] == 1, f"apply：合法判定入库（key={good_key}）")
        r_dup = profile_mod.apply_misconception(
            [{"key": good_key, "verdict": "疑似", "quote": "我不明白为什么不是"}],
            fp0, path=s4l, sessions_dir=sl)
        check(r_dup["ok"] is False, "同指纹重复 apply → 拒（幂等）")
        # 第二个独立会话同 key 再犯 → 重建后状态应为「已确认」
        good_key2 = pen[1]["candidates"][0]["key"]
        check(good_key2 == good_key, "两个会话的候选集键一致（同节点）")
        r_ok2 = profile_mod.apply_misconception(
            [{"key": good_key2, "verdict": "疑似", "quote": "反问句哪来的真假",
              "confidence": 0.6}], fp1, path=s4l, sessions_dir=sl)
        check(r_ok2["accepted"] == 1, "第二会话同误解再次入库")
        pL = profile_mod.rebuild(user_id="m2b", sessions_dir=sl,
                                 ratings_path=tmpl / "r.jsonl",
                                 corrections_path=tmpl / "c.jsonl",
                                 s4_path=s4l, save=False)
        mc = pL["cognition"]["misconceptions"]
        check(mc.get(good_key, {}).get("status") == "已确认",
              f"跨 2 个独立会话再犯 → 已确认（{mc.get(good_key, {}).get('status')}）")
        check(len(mc[good_key]["evidence"]) == 2 and mc[good_key]["n_sessions"] == 2,
              "证据链含两个会话的逐字引文")
        ssum = profile_mod.summarize(pL)
        check(any("误解档案" in ln for ln in ssum["lines"]),
              f"summary 出现误解档案行（{[ln for ln in ssum['lines'] if '误解' in ln]}）")
        check(profile_mod.pending_misconceptions(sessions_dir=sl, s4_path=s4l) == [],
              "两个任务都已有缓存 → pending 清零")
    finally:
        shutil.rmtree(tmpl, ignore_errors=True)

    if no_model:
        print("=" * 72)
        print("--no-model：跳过真实模型调用")
        return report(fails)

    print("=" * 72)
    print("4) 真实模型调用（两条件各一次，串行以便看清差异）")
    if not cfg.api_key:
        check(False, "没有 DEEPSEEK_API_KEY，无法测模型链路")
        return report(fails)

    flask_app.config["DRY_RUN"] = False
    t0 = time.time()
    r = cli.post("/api/ask", json={"question": q, "lecture": "L01", "top_k": 3, "material": "kb"})
    dt = time.time() - t0
    check(r.status_code == 200, f"POST /api/ask (真实模型) -> {r.status_code}  {dt:.1f}s")
    d = r.get_json() or {}
    if d.get("error"):
        check(False, f"模型调用失败：{d['error']}")
        return report(fails)

    answers = d.get("answers", {})
    check(set(answers) == {"A", "B"}, f"返回 A/B 两个槽位（{sorted(answers)}）")
    # 盲测的关键：HTTP 响应里不能出现条件名
    raw = json.dumps(d, ensure_ascii=False)
    check("baseline" not in raw, "响应里不出现 'baseline'（盲测不泄露标签）")
    check("optimized" not in raw, "响应里不出现 'optimized'（盲测不泄露标签）")

    for slot in ("A", "B"):
        aa = answers.get(slot) or {}
        txt = aa.get("text") or ""
        check(bool(txt), f"槽位 {slot}: 拿到讲解 {len(txt)} 字符")
        check(aa.get("error") is None, f"槽位 {slot}: 无错误（{aa.get('error')}）")
        check(aa.get("finish_reason") != "length" and not aa.get("truncated"),
              f"槽位 {slot}: 未被截断（finish_reason={aa.get('finish_reason')}）")
        # 长度是**软约束**（见 docs/05 §六）：多轮实测都超出目标值。
        # 用户 2026-09-26 把概览档上限从 600–800 改成 2000（详细档本来就没有上限）。
        # 这里只断言"没有回到整章串讲那个量级"，**不**断言正好落在上限内
        # （那是愿望，不是当前行为；按愿望写断言只会得到假红灯）。
        check(len(txt) < 4000, f"槽位 {slot}: 输出 {len(txt)} 字符（未回到整章串讲量级）")
        if len(txt) > 2000:
            print(f"     ⚠️ 槽位 {slot} 超出 2000 字目标（实际 {len(txt)}）——软约束，已知会超")
        print(f"     {slot}: {len(txt)} 字, {aa.get('completion_tokens')} tok, "
              f"{aa.get('attempts')} 次尝试")
        print("     ---- 开头 200 字 ----")
        print("     " + txt[:200].replace("\n", "\n     "))

    check((answers["A"].get("text") or "") != (answers["B"].get("text") or ""),
          "两槽位产出不同文本（否则说明差异没生效，是最严重的静默失败）")

    print("-" * 72)
    print("4.5) 画像 summary（真实数据）：结构断言（辅助推断由子代理批跑，不在这里调 LLM）")
    r = cli.get("/api/profile/summary")
    check(r.status_code == 200, f"GET /api/profile/summary -> {r.status_code}")
    _s = r.get_json() or {}
    check("lines" in _s and "hypotheses" in _s,
          "summary 返回 lines + hypotheses（缓存内容或待推断标记）")

    print("=" * 72)
    print("5) 盲测流程 + 评分落盘（真实写一条，再读回验证）")
    if RATINGS_PATH.exists():
        before = RATINGS_PATH.read_text(encoding="utf-8").count("\n")
    else:
        before = 0

    # 打分前不许揭晓
    r = cli.post("/api/reveal", json={"trace_id": d["trace_id"]})
    labels = (r.get_json() or {}).get("labels", {})
    check(set(labels) == {"A", "B"}, "reveal 能返回 A/B 的标签")
    slot_of = {s: labels[s]["condition"] for s in labels}
    check(sorted(slot_of.values()) == ["baseline", "optimized"], f"A/B 覆盖两个条件（{slot_of}）")

    # 按槽位打分（模拟盲测：A、B 各一条）
    for slot in ("A", "B"):
        r = cli.post(
            "/api/rate",
            json={
                "trace_id": d["trace_id"],
                "slot": slot,
                "score": 3,
                "reason": f"[smoke test] 槽位 {slot} 的验证记录",
            },
        )
        check(r.status_code == 200, f"POST /api/rate slot={slot} -> {r.status_code}")

    check(RATINGS_PATH.exists(), f"评分文件已生成：{RATINGS_PATH}")
    lines = [l for l in RATINGS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    check(len(lines) == before + 2, f"行数 {before} -> {len(lines)}")
    last_two = [json.loads(l) for l in lines[-2:]]
    check({r_["slot"] for r_ in last_two} == {"A", "B"}, "两行分别记了槽位 A、B")
    check(
        {r_["condition"] for r_ in last_two} == {"baseline", "optimized"},
        "两行落盘时各自还原出了真实条件",
    )
    check(all(r_.get("blind") is True for r_ in last_two), "两行都标了 blind=True")
    check(all(bool(r_["answer"]) for r_ in last_two), "评分行里带上了对应的讲解原文（可回溯）")
    check(
        all(r_["citations"] == [c["chunk_id"] for c in d["citations"]] for r_ in last_two),
        "评分行里带上了引用页",
    )
    print("     最后两行（先打印真实记录，再断言）:")
    for r_ in last_two:
        print("     " + json.dumps(
            {k: (v[:60] + "…" if isinstance(v, str) and len(v) > 60 else v) for k, v in r_.items()},
            ensure_ascii=False,
        ))

    print("=" * 72)
    print("6) 统计口径只报分布，不下结论")
    r = cli.get("/api/stats")
    st = r.get_json() or {}
    check(st.get("n", 0) >= 2, f"/api/stats 记到 {st.get('n')} 条")
    print("     " + json.dumps(st.get("by_condition", {}), ensure_ascii=False)[:400])
    print(f"     数据目录：{DATA_DIR}")

    return report(fails)


def report(fails: list[str]) -> int:
    print("=" * 72)
    if fails:
        print(f"结论：{len(fails)} 项未通过")
        for f in fails:
            print("  - " + f)
        return 1
    print("结论：全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
