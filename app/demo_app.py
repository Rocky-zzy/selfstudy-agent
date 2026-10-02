# -*- coding: utf-8 -*-
"""最小闭环：课件 → 检索相关页 → LLM 生成讲解 → 用户读 → 打满意度分。

本文件对应 docs/00_错题本.md §四「步骤 1」。刻意做小：
一次提问 → 同一批检索页 → 两个条件的讲解并排出 → 各打一次分。

启动：
    python app/demo_app.py            # 需要 .env 里 DEEPSEEK_API_KEY
    python app/demo_app.py --dry-run  # 只跑检索，不调模型（验通路）
打开 http://127.0.0.1:5000
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, render_template, request

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from generator import (  # noqa: E402
    DEFAULT_TEACHING,
    chat_user_prompt,
    LECTURE_INTENT_RE,
    TEACHING_LABEL,
    TEACHING_MODES,
    GenConfig,
    generate,
    generate_lecture,
)
from retrieval import build_context, list_lectures, load_chunks, search  # noqa: E402
from mathrender import render_math  # noqa: E402
from graph_inject import (  # noqa: E402
    GraphError,
    build_injection,
    build_lecture_injection,
    load_graph,
    wrap,
)
import policy as policy_mod  # noqa: E402  阶段二策略层（规则版）
import student_profile as profile_mod  # noqa: E402  阶段三画像（M0：纯记录，不碰生成）

DATA_DIR = ROOT / "data"
RATINGS_PATH = DATA_DIR / "ratings.jsonl"
LECTURES_DIR = DATA_DIR / "lectures"
SESSIONS_DIR = DATA_DIR / "sessions"  # S1 会话存储（记忆库，docs/19）
SESSIONS: dict[str, dict] = {}  # 进程内缓存（磁盘是真相源，重启后懒加载）

# ---------------------------------------------------------------------------
# 素材登记表。**临时素材与知识库物理隔离**：
#   kb  → knowledge_base/chunks.jsonl（AIAA 2711，正式资产）
#   ml1 → temp_material/ml1/chunks.jsonl（Machine Learning I，用户 2026-09-17
#         明确说明"只是临时测试样本，不要进知识库"）
# 临时素材只是**换一条读取路径**，检索/生成/打分逻辑完全相同——
# 不为它单开一套代码。
# ---------------------------------------------------------------------------
MATERIALS: dict[str, dict] = {
    "kb": {
        "key": "kb",
        "title": "AIAA 2711 课件（知识库）",
        "path": ROOT / "knowledge_base" / "chunks.jsonl",
        "temp": False,
        "note": "13 PDF / 132 页 / 128 chunks。正式资产。",
    },
    "ml1": {
        "key": "ml1",
        "title": "Machine Learning I.pptx（临时素材）",
        "path": ROOT / "temp_material" / "ml1" / "chunks.jsonl",
        "temp": True,
        "note": "83 页课件，代码为截图、需视觉转写。**不进知识库**。",
        # 这份课件天然分 5 块。分区就是**页区间**，不另造切分逻辑；
        # 整份 51.5k 字符太大，按块学才符合"一个知识点一个知识点来"。
        "topics": [
            {"title": "NumPy：向量化与数组", "lo": 7, "hi": 29},
            {"title": "SciPy：优化 / 线代 / 统计 / 稀疏", "lo": 30, "hi": 39},
            {"title": "Pandas：Series / DataFrame / GroupBy", "lo": 40, "hi": 52},
            {"title": "Matplotlib & Seaborn：可视化", "lo": 53, "hi": 62},
            {"title": "机器学习基础：四类 ML 与工作流", "lo": 63, "hi": 83},
        ],
    },
    "nlp6": {
        "key": "nlp6",
        "title": "AIAA 4051 L6 · Grammar and Syntax（临时素材）",
        "path": ROOT / "temp_material" / "nlp6" / "chunks.jsonl",
        "temp": True,
        "note": "31 页 PDF。**关键定义在图里**（如 p7 的 CFG 四元组文本层是空的），已整页渲染转写。**不进知识库**。",
        # 分区=页区间（不另造切分逻辑）。每块 7–8 页，保证「详细」档能把整块喂进去
        "topics": [
            {"title": "语法基础与浅层句法（n-gram / HMM / 成分）", "lo": 1, "hi": 6},
            {"title": "上下文无关文法 CFG 的结构", "lo": 7, "hi": 14},
            {"title": "句法分析：自顶向下 / 自底向上 / 歧义", "lo": 15, "hi": 20},
            {"title": "CYK 算法：动态规划与 CNF 转换", "lo": 21, "hi": 31},
        ],
    },
    "rosen-ch1": {
        "key": "rosen-ch1",
        "title": "Rosen 离散数学 第1章 逻辑与证明（主数据集）",
        "path": ROOT / "data" / "rosen" / "ch1" / "chunks.jsonl",
        "temp": False,
        "note": "Rosen《离散数学及其应用》第8版，第 1 章 8 节 / 120 页。**第三方教材，不进仓库**（见 DATA_NOT_INCLUDED.md）。",
    },
}
DEFAULT_MATERIAL = "rosen-ch1"

# 素材 → L0 知识结构图（`data/graph/<scope>.json`）。
# 按素材定图，不按讲号推导：Rosen 的"讲"是 1.1/1.2，按讲号推导会让图**静默失效**。
GRAPH_SCOPE_BY_MATERIAL = {
    "kb": "L01",
    "rosen-ch1": "rosen-ch1",
}

# 「整讲直灌」的字符上限：超过就退回命中页模式，并且**必须报出去**（不静默降级）
# 2026-09-29：命中页退役，一律整节直灌（用户定）。上限只是防溢出的保险丝
#（Rosen 最大一节 93k 字符 ≈ 27k tokens，远够），真超了必须明示、不静默截。
WHOLE_LECTURE_CHAR_LIMIT = 200000

# 讲义档的输入上限：讲义要覆盖整节，问答的 20k 上限对它太紧；但 deepseek 上下文
# 有限，超限的节**截尾并明确报出**（不静默降级——尾部页面不会出现在讲义里）。
LECTURE_CHAR_LIMIT = 200000

# 内存态：本进程内生成过的讲义（评分时要取回原文；md 同时落盘 data/lectures/）
LECTURES: dict[str, dict] = {}

# OFFER_SYNTHESIS 去重：同一 (素材,节) 每进程只主动提示一次（重启即重置，无害）
SYNTH_OFFERED: set[tuple[str, str]] = set()

flask_app = Flask(__name__, template_folder=str(APP_DIR / "templates"))
flask_app.config["JSON_AS_ASCII"] = False
flask_app.json.ensure_ascii = False

# 内存态：本次进程内最近一次提问
LAST: dict = {}
LOCK = threading.Lock()

CONDITIONS = ("baseline", "optimized")
CONDITION_LABEL = {
    "baseline": "基线（同款 LLM + 整讲直灌 + 范围约束）",
    "optimized": "优化（整讲直灌 + 范围约束 + 讲解方式约束）",
}
SLOTS = ("A", "B")


def _slot_answer(slot: str) -> dict:
    """服务端持有 A/B -> condition 的映射。

    前端只拿 A/B 代号，**不下发标签**，所以盲测期间打开开发者工具也看不到
    哪个是优化版。这是防"知情偏见"的实现要点，不是锦上添花。
    """
    with LOCK:
        snap = dict(LAST)
    return (snap.get("slot_answer") or {}).get(slot) or {}


def load_dotenv(path: Path) -> None:
    """极简 .env 读取：只设 os.environ，不覆盖已存在的变量。"""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


@flask_app.get("/")
def index():
    from generator import GenConfig

    cfg = GenConfig.from_env()
    return render_template(
        "index.html",
        has_key=bool(cfg.api_key),
        model=cfg.model,
        base_url=cfg.base_url,
        strip_opt=cfg.strip_opt_constraints,
        default_material=DEFAULT_MATERIAL,
    )


@flask_app.get("/api/materials")
def api_materials():
    """素材清单 + 每份素材可选的"讲"。供 UI 动态填下拉框（不写死讲次）。"""
    out = []
    for key, m in MATERIALS.items():
        item = {
            "key": key,
            "title": m["title"],
            "temp": m["temp"],
            "note": m["note"],
            "exists": Path(m["path"]).exists(),
            "lectures": [],
            "topics": m.get("topics", []),
        }
        if item["exists"]:
            try:
                item["lectures"] = list_lectures(load_chunks(m["path"]))
            except Exception as e:
                item["error"] = f"{type(e).__name__}: {e}"
        out.append(item)
    return jsonify({"default": DEFAULT_MATERIAL, "materials": out})


@flask_app.post("/api/ask")
def api_ask():
    body = request.get_json(silent=True) or {}
    question = (body.get("question") or "").strip()
    material_key = (body.get("material") or DEFAULT_MATERIAL).strip()
    mat = MATERIALS.get(material_key)
    if mat is None:
        return jsonify({"error": f"未知素材：{material_key!r}"}), 400
    # lecture 为空 → 该素材全库检索（临时课件常常只有一份"整讲"）
    lecture = (body.get("lecture") or "").strip() or None
    # topic = 分区的下标（页区间）。整份素材太大时按分区学，而不是硬灌 51k 字符
    topic_idx = body.get("topic")
    page_range = None
    topic_title = None
    topics = mat.get("topics") or []
    if topic_idx is not None and str(topic_idx) != "":
        try:
            ti = int(topic_idx)
        except (TypeError, ValueError):
            return jsonify({"error": f"topic 必须是整数下标，收到 {topic_idx!r}"}), 400
        if not 0 <= ti < len(topics):
            return jsonify({"error": f"topic 下标越界：{ti}（共 {len(topics)} 个分区）"}), 400
        t = topics[ti]
        page_range = (t["lo"], t["hi"])
        topic_title = t["title"]
    top_k = int(body.get("top_k") or 3)
    # 讲法三档：**两条件共用**（不参与对照，保证差异只来自"讲得好不好"）
    teaching = (body.get("teaching") or DEFAULT_TEACHING).strip()
    # 讲义档（L1，用户 2026-09-28 拍板的交互）：讲法选「讲义」，或问题文本命中意图
    # （"把 1.1 整理成讲义"）→ **先确认再生成**，不许静默开跑（讲义几千字、耗时长）。
    # 这里在讲法校验之前拦截："lecture" 不是 A/B 对照的讲法档，走的是独立通路。
    if teaching == "lecture" or LECTURE_INTENT_RE.search(question or ""):
        if not lecture:
            return jsonify({"error": "生成讲义需要先在「节」下拉里选一节"}), 400
        return jsonify({
            "needs_confirm": True,
            "material": material_key,
            "lecture": lecture,
            "message": f"把《{lecture}》这一节重建成一份自足讲义？",
            "hint": "讲义覆盖整节、篇幅几千字（约十几秒到一分钟）。点「生成讲义」开始。",
        })
    if teaching not in TEACHING_MODES:
        return jsonify({"error": f"teaching 必须是 {TEACHING_MODES + ('lecture',)}，收到 {teaching!r}"}), 400
    # 起步阶段默认给整讲：见 retrieval.search 的 whole_lecture 说明
    # （纯词面检索会漏掉"讲这个概念、但措辞不同"的那一页）
    # 2026-09-29：命中页退役（用户定"一次输入一整个封装好的课件"）——一律整节直灌。
    # body 的 whole_lecture 仍接受但不再生效；APP_HIT_PAGES_ONLY 同步作废。
    whole = True
    # L0 知识结构是否注入（**两条件共用**，与讲法/范围同理：它不参与对照）。
    # 做成开关是为了能用同一批题跑开/关两轮，验证"图谱能不能改进讲解"这条通路。
    use_graph = body.get("use_graph")
    if use_graph is None:
        use_graph = os.environ.get("APP_NO_GRAPH", "") != "1"
    use_graph = bool(use_graph)
    # 阶段二策略层开关（默认开；APP_NO_POLICY=1 或请求带 use_policy=false 关掉——
    # MQI 批次生成必须关：批内 opt/base 同拿适配块虽内部一致，但会与历史轮不可比）
    use_policy = body.get("use_policy")
    if use_policy is None:
        use_policy = os.environ.get("APP_NO_POLICY", "") != "1"
    use_policy = bool(use_policy)

    if not question:
        return jsonify({"error": "问题为空"}), 400

    t0 = time.time()
    try:
        chunks = load_chunks(mat["path"])
        pool = [
            c
            for c in chunks
            if (lecture is None or c.lecture == lecture)
            and (page_range is None or page_range[0] <= c.page <= page_range[1])
        ]
        pool_chars = sum(len(c.text or "") for c in pool)
        effective_whole = whole
        # 不许静默降级：选中范围超过整讲上限时退回命中页，并把这件事明确报给前端
        if whole and pool_chars > WHOLE_LECTURE_CHAR_LIMIT:
            effective_whole = False
        selected = search(
            question,
            chunks,
            lecture=lecture,
            top_k=top_k,
            bridge=True,
            whole_lecture=effective_whole,
            whole_lecture_char_limit=WHOLE_LECTURE_CHAR_LIMIT,
            page_range=page_range,
        )
        context = build_context(selected)
    except Exception as e:
        return jsonify({"error": f"检索失败：{type(e).__name__}: {e}"}), 500

    # L0 知识结构注入：只注入"本次上下文真的出现过"的节点（可核对），命中不了就不注入。
    # 注入文本**追加在课件原文之后**——两条件拿到完全相同的一份，所以它不参与对照。
    graph_used: list[str] = []
    graph_note = ""
    if use_graph:
        # 用哪张图不能靠"讲号长得像 L01"来判断：Rosen 的"讲"是 1.1/1.2，
        # 一旦按讲号推导，主数据集的图**永远加载不上**，而且不报错——静默失效。
        # 所以按**素材**定图；没有对应图就跳过（不是每份素材都建了图）。
        scope = GRAPH_SCOPE_BY_MATERIAL.get(material_key)
        candidates = [scope] if scope else []
        for sc in candidates:
            try:
                g = load_graph(sc)
            except GraphError:
                continue
            inj, ids = build_injection(g, [c.chunk_id for c in selected], question)
            if inj:
                context = context + "\n\n" + wrap(inj)
                # 可能"没挑出该展开的节点，只给了本次页上的知识点目录"（ids 为空但确有注入）
                graph_used = ids
                # ids[0] 是目标节点（=主干指定，docs/16）；没有目标时 ids 里没有"目标"可言，
                # note 里就不标主干——**指定了没有必须能看出来**（docs/00 E 组）。
                graph_note = (f"已注入 {len(ids)} 个知识结构节点（主干：{ids[0]}）" if ids
                              else "本次没挑出该展开的知识点，只注入了本次页上的知识点目录")
            else:
                graph_note = f"有图（{sc}）但本次没命中可注入的节点"
            break
    ctx_chars = len(context)

    citations = [c.to_dict() for c in selected]
    matched_terms = sorted({t for c in selected for t in c.matched})
    retrieval_ms = int((time.time() - t0) * 1000)
    # whole_lecture 模式下每页都带分数，若某页得分恒为 0 会被 UI 误标成"桥接页"，
    # 所以额外告诉 UI 这次是不是整讲模式
    mode = "whole_lecture" if effective_whole else "hit_pages"
    downgrade = None
    if whole and not effective_whole:
        scope_name = f"分区「{topic_title}」" if topic_title else "素材范围"
        downgrade = (
            f"{scope_name} {pool_chars} 字符超过整讲上限 {WHOLE_LECTURE_CHAR_LIMIT}，"
            f"已自动改为「命中页 + 桥接页」"
        )

    trace_id = uuid.uuid4().hex[:12]

    # 阶段二策略层（规则版）：证据从 ratings.jsonl 派生 → 规则选策略 →
    # prompt 类进共用适配块（两条件同拿），hint 类进界面提示。
    # 决策明细只打服务端日志——P3（可解释链落盘）用户 2026-09-28 搁置，保持不落盘。
    adaptation = ""
    policy_names: list[str] = []
    policy_hints: list[str] = []
    policy_cold = True
    if use_policy:
        pol = policy_mod.decide(
            history=policy_mod.load_history(RATINGS_PATH, material_key, lecture),
            material=material_key, lecture=lecture, teaching=teaching,
            question=question,
            synthesis_offered=(material_key, lecture or "") in SYNTH_OFFERED,
        )
        adaptation = pol["adaptation"]
        policy_names = [x.name for x in pol["policies"]]
        policy_hints = pol["hints"]
        policy_cold = pol["cold"]
        if "OFFER_SYNTHESIS" in policy_names:
            SYNTH_OFFERED.add((material_key, lecture or ""))
        print(f"[policy] {trace_id} material={material_key} lecture={lecture} "
              f"qtype={pol['question_type']} cold={policy_cold} "
              f"policies={policy_names} hints={policy_hints}")

    if flask_app.config.get("DRY_RUN"):
        payload = {
            "trace_id": trace_id,
            "question": question,
            "lecture": lecture,
            "material": material_key,
            "topic": topic_title,
            "topic_range": list(page_range) if page_range else None,
            "teaching": teaching,
            "teaching_label": TEACHING_LABEL[teaching],
            "mode": mode,
            "downgrade": downgrade,
            "pool_chars": pool_chars,
            "citations": citations,
            "matched_terms": matched_terms,
            "retrieval_ms": retrieval_ms,
            "ctx_chars": ctx_chars,
            "graph_used": graph_used,
            "graph_note": graph_note,
            "policy_names": policy_names,
            "hints": policy_hints,
            "policy_cold": policy_cold,
            "dry_run": True,
            "answers": {},
        }
        with LOCK:
            LAST.clear()
            LAST.update(payload)
        return jsonify(payload)

    cfg = GenConfig.from_env()
    if not cfg.api_key:
        return jsonify(
            {"error": "服务器没有读到 DEEPSEEK_API_KEY（检查工作区根目录 .env）"}
        ), 500

    results: dict[str, dict] = {}
    server_errs: list[str] = []  # 含条件名，只留在服务端
    lock = threading.Lock()

    def run(cond: str) -> None:
        r = generate(cond, context, question, cfg=cfg, teaching=teaching,
                     extra_system=adaptation)
        # 数学渲染在服务端做：LaTeX -> MathML（浏览器原生支持，前端零依赖）
        # 正文里的公式被换成占位符，随答案一起下发替换表。
        # 依据：用户 2026-09-21「公式没渲染处理，一堆杂乱的符号根本看不懂」（连提三次）。
        tpl_text, math_items, math_fails = render_math(r.text or "")
        with lock:
            if r.error:
                server_errs.append(f"{cond}: {r.error}")
            results[cond] = {
                "condition": cond,
                "label": CONDITION_LABEL[cond],
                "text": r.text,
                "text_tpl": tpl_text,
                "math": [{"token": m["token"], "mathml": m["mathml"], "ok": m["ok"],
                          "tex": m["tex"], "block": m["block"]} for m in math_items],
                "math_count": len(math_items),
                "math_fails": math_fails,
                "model": r.model,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "finish_reason": r.finish_reason,
                "truncated": r.truncated,
                "attempts": r.attempts,
                "error": r.error,
                "warnings": r.warnings,
            }

    threads = [threading.Thread(target=run, args=(c,), daemon=True) for c in CONDITIONS]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=cfg.timeout + 30)

    if not results:
        # 这是"两个都挂了"的硬失败，不涉及 A/B 盲测，可以说出条件名便于排查
        return jsonify({"error": "两个条件都没拿到结果：" + "；".join(server_errs)}), 502
    if server_errs:
        # 盲测：不下发条件名，只说"有一段失败"，条件名打印到服务端控制台
        print("[app] 生成失败（服务端明细，含条件名）：" + " | ".join(server_errs))

    # 盲测槽位：服务端随机决定 A/B 对应哪个条件，标签只留在服务端
    shuffled = list(CONDITIONS)
    random.shuffle(shuffled)
    slot_of = dict(zip(SLOTS, shuffled))
    answers = {
        slot: {
            "slot": slot,
            "model": (results.get(cond) or {}).get("model") or cfg.model,
            "text": (results.get(cond) or {}).get("text", ""),
            "text_tpl": (results.get(cond) or {}).get("text_tpl", ""),
            "math": (results.get(cond) or {}).get("math", []),
            "math_count": (results.get(cond) or {}).get("math_count", 0),
            "math_fails": (results.get(cond) or {}).get("math_fails", 0),
            "chars": len((results.get(cond) or {}).get("text", "") or ""),
            "completion_tokens": (results.get(cond) or {}).get("completion_tokens"),
            "finish_reason": (results.get(cond) or {}).get("finish_reason"),
            "truncated": (results.get(cond) or {}).get("truncated", False),
            "attempts": (results.get(cond) or {}).get("attempts", 1),
            "error": (results.get(cond) or {}).get("error"),
        }
        for slot, cond in slot_of.items()
    }

    payload = {
        "trace_id": trace_id,
        "question": question,
        "lecture": lecture,
        "material": material_key,
        "topic": topic_title,
        "topic_range": list(page_range) if page_range else None,
        "teaching": teaching,
        "teaching_label": TEACHING_LABEL[teaching],
        "mode": mode,
        "downgrade": downgrade,
        "pool_chars": pool_chars,
        "citations": citations,
        "matched_terms": matched_terms,
        "retrieval_ms": retrieval_ms,
        "ctx_chars": ctx_chars,
        "graph_used": graph_used,
        "graph_note": graph_note,
        "policy_names": policy_names,
        "hints": policy_hints,
        "policy_cold": policy_cold,
        "elapsed_ms": int((time.time() - t0) * 1000),
        "model": cfg.model,
        "answers": answers,
        # ⚠️ 这里**绝对不能**放含条件名的错误串：一旦某个条件失败就泄露了标签。
        # 盲测期间只告诉前端"有几段失败"。
        "failed_count": len(server_errs),
    }
    with LOCK:
        LAST.clear()
        LAST.update(payload)
        # 标签单独存，且**不放进 payload**（不进 HTTP 响应）
        LAST["slot_of"] = slot_of
        # 评分时要把"当时的讲解原文"一起落盘，所以整份 results 也留在服务端
        LAST["results"] = results
        LAST["slot_answer"] = {slot: results.get(cond) or {} for slot, cond in slot_of.items()}
    return jsonify(payload)


# ---------------------------------------------------------------------------
# S1 会话存储 + 对话模式（多轮持续对话；docs/19 记忆库架构）
# ---------------------------------------------------------------------------

# 对话历史进上下文的字符预算：超出丢最旧一轮并明示（不静默）
HISTORY_CHAR_BUDGET = 60000


def _session_path(sid: str) -> Path:
    return SESSIONS_DIR / f"{sid}.json"


def _session_save(s: dict) -> None:
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    _session_path(s["session_id"]).write_text(
        json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    SESSIONS[s["session_id"]] = s


def _session_get(sid: str) -> dict | None:
    if sid in SESSIONS:
        return SESSIONS[sid]
    pth = _session_path(sid)
    if pth.exists():
        s = json.loads(pth.read_text(encoding="utf-8"))
        SESSIONS[sid] = s
        return s
    return None


def _history_block(turns: list[dict]) -> tuple[str, int]:
    """会话轮次 → 对话历史文本块；超预算丢最旧并计数（不静默）。"""
    picked: list[dict] = []
    acc = 0
    dropped = 0
    for t in reversed(turns):
        cost = len(t.get("question") or "") + len(t.get("answer") or "") + 20
        if picked and acc + cost > HISTORY_CHAR_BUDGET:
            dropped += 1
            continue
        picked.append(t)
        acc += cost
    picked.reverse()
    if not picked:
        return "", dropped
    lines: list[str] = []
    for tp in picked:
        lines.append(f"学生：{tp.get('question')}")
        # 单轮答案过长时截尾——防一轮长答案吃光历史预算
        lines.append(f"你（讲解）：{(tp.get('answer') or '')[:4000]}")
        lines.append("")
    note = f"（更早的 {dropped} 轮已省略）\n" if dropped else ""
    block = ("以下是本次会话此前的对话（供衔接；学生再问相关内容时不要当作第一次讲，"
             "也不要整段重讲已讲过的部分）：\n\n" + note + "\n".join(lines))
    return block, dropped


@flask_app.post("/api/chat")
def api_chat():
    """对话模式：多轮持续对话，每轮一答（产品形态 = optimized 全套；A/B 对照在对照模式）。

    上下文组装（每轮）：课件整节原文 + 知识结构注入 + 会话历史（S1）+ 策略适配块。
    记忆库写入：本轮问答 append 进 S1；打分走 /api/rate_turn（写 S2）。
    """
    body = request.get_json(silent=True) or {}
    material_key = (body.get("material") or DEFAULT_MATERIAL).strip()
    mat = MATERIALS.get(material_key)
    if mat is None:
        return jsonify({"error": f"未知素材：{material_key!r}"}), 400
    lecture = (body.get("lecture") or "").strip() or None
    # 对话模式没有「追问」档——多轮本身就是追问流
    teaching = (body.get("teaching") or "detailed").strip()
    if teaching == "followup":
        teaching = "detailed"
    if teaching not in ("brief", "detailed"):
        return jsonify({"error": "对话模式的讲法只支持 brief / detailed / lecture"}), 400
    question = (body.get("question") or "").strip()
    if not question:
        return jsonify({"error": "问题为空"}), 400

    sid = (body.get("session_id") or "").strip()
    s = _session_get(sid) if sid else None
    if sid and s is None:
        return jsonify({"error": "session_id 不匹配（会话可能已被清理），请开新会话"}), 409
    if s is None:
        s = {"session_id": f"sess_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}",
             "material": material_key, "lecture": lecture, "created":
             datetime.now().isoformat(timespec="seconds"), "turns": []}
    if lecture is None:
        lecture = s.get("lecture")

    # 讲义意图与 /api/ask 同一契约：先确认，不静默生成
    if teaching == "lecture" or LECTURE_INTENT_RE.search(question):
        if not lecture:
            return jsonify({"error": "生成讲义需要先在「节」下拉里选一节"}), 400
        return jsonify({"needs_confirm": True, "material": material_key,
                        "lecture": lecture, "session_id": s["session_id"],
                        "message": f"把《{lecture}》这一节重建成一份自足讲义？",
                        "hint": "讲义覆盖整节、篇幅几千字（约十几秒到一分钟）。"})

    t0 = time.time()
    try:
        chunks = load_chunks(mat["path"])
        pool = [c for c in chunks if (lecture is None or c.lecture == lecture)]
        if lecture and not pool:
            return jsonify({"error": f"素材 {material_key} 里没有节 {lecture!r}"}), 400
        context = build_context(pool)
    except Exception as e:
        return jsonify({"error": f"读取课件失败：{type(e).__name__}: {e}"}), 500

    graph_note = ""
    scope = GRAPH_SCOPE_BY_MATERIAL.get(material_key)
    if scope:
        try:
            g = load_graph(scope)
            inj, ids = build_injection(g, [c.chunk_id for c in pool], question)
            if inj:
                context = context + "\n\n" + wrap(inj)
                graph_note = (f"已注入 {len(ids)} 个知识结构节点（主干：{ids[0]}）" if ids
                              else "只注入了本节知识点目录")
        except GraphError:
            graph_note = "素材没有对应的知识结构图"

    history_block, dropped = _history_block(s["turns"])

    # 策略层（与 /api/ask 同一规则；决策只打日志——P3 搁置）
    adaptation = ""
    policy_names: list[str] = []
    policy_hints: list[str] = []
    policy_cold = True
    pol = policy_mod.decide(
        history=policy_mod.load_history(RATINGS_PATH, material_key, lecture),
        material=material_key, lecture=lecture, teaching=teaching,
        question=question,
        synthesis_offered=(material_key, lecture or "") in SYNTH_OFFERED)
    adaptation = pol["adaptation"]
    policy_names = [x.name for x in pol["policies"]]
    policy_hints = pol["hints"]
    policy_cold = pol["cold"]
    if "OFFER_SYNTHESIS" in policy_names:
        SYNTH_OFFERED.add((material_key, lecture or ""))
    print(f"[policy/chat] {s['session_id']} qtype={pol['question_type']} "
          f"cold={policy_cold} policies={policy_names} hints={policy_hints}")

    cfg = GenConfig.from_env()
    if flask_app.config.get("DRY_RUN"):
        # dry-run 也保存会话骨架（不写轮次）——否则第二次带 session_id 的调用会 409
        _session_save(s)
        return jsonify({
            "session_id": s["session_id"], "dry_run": True,
            "turns": len(s["turns"]), "ctx_chars": len(context),
            "history_chars": len(history_block), "history_dropped": dropped,
            "policy_names": policy_names, "hints": policy_hints,
            "policy_cold": policy_cold,
        })

    if not cfg.api_key:
        return jsonify({"error": "服务器没有读到 DEEPSEEK_API_KEY（检查工作区根目录 .env）"}), 500

    user_ptext = chat_user_prompt(context, question, history_block)
    r = generate("optimized", context, question, cfg=cfg, teaching=teaching,
                 extra_system=adaptation, user_prompt_text=user_ptext)
    if r.error:
        return jsonify({"error": f"生成失败：{r.error}"}), 502

    tpl_text, math_items, math_fails = render_math(r.text or "")
    turn_id = f"t{len(s['turns']) + 1:02d}_{uuid.uuid4().hex[:4]}"
    turn = {"turn_id": turn_id, "question": question, "answer": r.text,
            "ts": datetime.now().isoformat(timespec="seconds"),
            "teaching": teaching, "policy_names": policy_names,
            "citations": [c.chunk_id for c in pool],
            "truncated": r.truncated}
    s["turns"].append(turn)
    if lecture and s.get("lecture") != lecture:
        s["lecture"] = lecture  # 会话内切节：以最新为准
    _session_save(s)

    return jsonify({
        "session_id": s["session_id"], "turn_id": turn_id,
        "text": r.text, "text_tpl": tpl_text,
        "math": [{"token": m["token"], "mathml": m["mathml"], "ok": m["ok"],
                  "tex": m["tex"], "block": m["block"]} for m in math_items],
        "math_fails": math_fails,
        "chars": len(r.text), "ctx_chars": len(context),
        "history_chars": len(history_block), "history_dropped": dropped,
        "truncated": r.truncated, "model": cfg.model,
        "graph_note": graph_note,
        "citations": [c.to_dict() for c in pool],
        "policy_names": policy_names, "hints": policy_hints,
        "policy_cold": policy_cold,
        "elapsed_ms": int((time.time() - t0) * 1000),
    })


def _profile_refresh() -> None:
    """评分落盘后重建画像（S1+S2 → 派生视图，幂等；docs/00 步骤 8）。

    失败只打日志——画像任何问题都不许影响评分主流程。M0 阶段画像对生成零影响。
    """
    try:
        profile_mod.rebuild()
        print("[profile] 已从 S1+S2 重建画像")
    except Exception as e:
        print(f"[profile] 重建失败（不影响评分）：{type(e).__name__}: {e}")


@flask_app.post("/api/rate_turn")
def api_rate_turn():
    """对话模式的每轮评分（可评可跳）。写 S2（ratings.jsonl，condition="chat"），
    并把分数回填进 S1 的对应轮。condition 用 "chat" 与对照模式的盲测行分开统计。"""
    body = request.get_json(silent=True) or {}
    s = (_session_get(body.get("session_id").strip())
         if (body.get("session_id") or "").strip() else None)
    if s is None:
        return jsonify({"error": "session_id 不匹配"}), 409
    turn_id = (body.get("turn_id") or "").strip()
    turn = next((x for x in s["turns"] if x["turn_id"] == turn_id), None)
    if turn is None:
        return jsonify({"error": "turn_id 不匹配"}), 409
    try:
        score = int(body.get("score"))
    except (TypeError, ValueError):
        return jsonify({"error": "score 必须是 1–5 的整数"}), 400
    if not 1 <= score <= 5:
        return jsonify({"error": "score 必须在 1–5 之间"}), 400
    reason = (body.get("reason") or "").strip()

    row = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "trace_id": turn_id,
        "session_id": s["session_id"],
        "question": turn["question"],
        "lecture": s.get("lecture"),
        "material": s.get("material"),
        "teaching": turn.get("teaching"),
        "slot": "",
        "condition": "chat",
        "blind": False,
        "score": score,
        "reason": reason,
        "model": None,
        "citations": turn.get("citations", []),
        "matched_terms": [],
        "answer": turn.get("answer", ""),
        "answer_chars": len(turn.get("answer") or ""),
        "truncated": bool(turn.get("truncated")),
        "error": None,
    }
    with RATINGS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    turn["score"] = score
    turn["reason"] = reason
    _session_save(s)
    _profile_refresh()
    return jsonify({"ok": True, "saved": row["ts"], "path": str(RATINGS_PATH)})


@flask_app.post("/api/reveal")
def api_reveal():
    """用户对 A、B 都打完分之后，才揭晓哪个是哪个。"""
    body = request.get_json(silent=True) or {}
    trace_id = body.get("trace_id")
    with LOCK:
        snap = dict(LAST)
    if not snap or snap.get("trace_id") != trace_id:
        return jsonify({"error": "trace_id 与最近一次提问不匹配"}), 409
    slot_of = snap.get("slot_of") or {}
    return jsonify(
        {
            "trace_id": trace_id,
            "labels": {slot: {"condition": cond, "label": CONDITION_LABEL[cond]} for slot, cond in slot_of.items()},
        }
    )


@flask_app.post("/api/rate")
def api_rate():
    """按**槽位**（A/B）打分，不按条件——这样盲测期间前端拿不到条件名。

    打分那一刻服务端才知道这个槽位是哪个条件，并把它连同讲解原文一起落盘。
    """
    body = request.get_json(silent=True) or {}
    trace_id = body.get("trace_id")
    slot = (body.get("slot") or "").strip().upper()
    score = body.get("score")
    reason = (body.get("reason") or "").strip()

    if slot not in SLOTS:
        return jsonify({"error": f"slot 必须是 {SLOTS}"}), 400
    try:
        score = int(score)
    except (TypeError, ValueError):
        return jsonify({"error": "score 必须是 1–5 的整数"}), 400
    if not 1 <= score <= 5:
        return jsonify({"error": "score 必须在 1–5 之间"}), 400

    with LOCK:
        snap = dict(LAST)
    if not snap or snap.get("trace_id") != trace_id:
        return jsonify({"error": "trace_id 与最近一次提问不匹配，请重新提问后再打分"}), 409

    slot_of = snap.get("slot_of") or {}
    condition = slot_of.get(slot)
    if condition is None:
        return jsonify({"error": f"槽位 {slot} 不属于本次提问"}), 409

    res = snap.get("slot_answer", {}).get(slot) or {}
    row = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "trace_id": trace_id,
        "question": snap.get("question"),
        "lecture": snap.get("lecture"),
        "material": snap.get("material"),
        "topic": snap.get("topic"),
        "teaching": snap.get("teaching"),
        "slot": slot,
        "condition": condition,
        "blind": True,
        "score": score,
        "reason": reason,
        "model": res.get("model") or snap.get("model"),
        "citations": [c["chunk_id"] for c in snap.get("citations", [])],
        "matched_terms": snap.get("matched_terms", []),
        "answer": res.get("text", ""),
        "answer_chars": len(res.get("text", "") or ""),
        "truncated": res.get("truncated", False),
        "error": res.get("error"),
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with RATINGS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    _profile_refresh()
    return jsonify({"ok": True, "saved": row["ts"], "path": str(RATINGS_PATH)})


@flask_app.post("/api/lecture")
def api_lecture():
    """讲义档：把一节重建成自足的 .md 讲义（L1，用户 2026-09-28 批准的交互）。

    必须带 confirm=true 才真正生成——确认步骤是用户定的交互，也防误触（几千字、耗时长）。
    讲义**不参与 A/B 对照**：产品功能、单次生成、单独评分（condition="lecture"）。
    输入预算 LECTURE_CHAR_LIMIT：讲义要覆盖整节，问答的 20k 不够；超限截尾并**明确报出**
    （尾部页面不会出现在讲义里，不许静默降级）。
    """
    body = request.get_json(silent=True) or {}
    material_key = (body.get("material") or DEFAULT_MATERIAL).strip()
    mat = MATERIALS.get(material_key)
    if mat is None:
        return jsonify({"error": f"未知素材：{material_key!r}"}), 400
    lecture = (body.get("lecture") or "").strip()
    if not lecture:
        return jsonify({"error": "缺少 lecture（要重建成讲义的节）"}), 400
    if not body.get("confirm"):
        return jsonify({
            "needs_confirm": True, "material": material_key, "lecture": lecture,
            "message": f"把《{lecture}》这一节重建成一份自足讲义？",
            "hint": "讲义覆盖整节、篇幅几千字（约十几秒到一分钟）。点「生成讲义」开始。",
        })

    t0 = time.time()
    try:
        chunks = load_chunks(mat["path"])
    except Exception as e:
        return jsonify({"error": f"读取知识库失败：{type(e).__name__}: {e}"}), 500
    pool = sorted((c for c in chunks if c.lecture == lecture), key=lambda c: c.page)
    if not pool:
        return jsonify({"error": f"素材 {material_key} 里没有节 {lecture!r}"}), 400

    downgrade = ""
    selected = pool
    total = sum(len(c.text or "") for c in pool)
    if total > LECTURE_CHAR_LIMIT:
        kept: list = []
        acc = 0
        for c in pool:
            if kept and acc + len(c.text or "") > LECTURE_CHAR_LIMIT:
                break
            kept.append(c)
            acc += len(c.text or "")
        excluded = [c.chunk_id for c in pool if c not in kept]
        selected = kept
        downgrade = (f"本节共 {total} 字符，超过讲义输入上限 {LECTURE_CHAR_LIMIT}——"
                     f"尾部 {len(excluded)} 页没有进入讲义：{'、'.join(excluded)}")

    context = build_context(selected)

    graph_note = ""
    scope = GRAPH_SCOPE_BY_MATERIAL.get(material_key)
    if scope:
        try:
            g = load_graph(scope)
            inj, ids = build_lecture_injection(g, lecture)
            if inj:
                context = context + "\n\n" + wrap(inj)
                graph_note = f"已注入本节 {len(ids)} 个知识结构节点（讲义覆盖整节，全部展开）"
        except GraphError:
            graph_note = f"素材 {material_key} 没有对应的知识结构图，讲义仅依据课件原文"

    cfg = GenConfig.from_env()
    res = generate_lecture(context, lecture, cfg=cfg)
    if res.error:
        return jsonify({"error": f"讲义生成失败：{res.error}"}), 502

    # 数学渲染与问答同一套：服务端抽 LaTeX → MathML，前端按替换表还原
    tpl_text, math_items, math_fails = render_math(res.text or "")

    lecture_id = f"lec_{time.strftime('%Y%m%d_%H%M%S')}"
    LECTURES_DIR.mkdir(parents=True, exist_ok=True)
    path = LECTURES_DIR / f"{material_key}_{lecture.replace('.', '_')}_{lecture_id}.md"
    path.write_text(res.text, encoding="utf-8")

    with LOCK:
        LECTURES[lecture_id] = {
            "material": material_key, "lecture": lecture, "md": res.text,
            "model": cfg.model, "path": str(path),
            "citations": [c.chunk_id for c in selected],
        }
    return jsonify({
        "lecture_id": lecture_id, "section": lecture, "md": res.text,
        "md_tpl": tpl_text,
        "math": [{"token": m["token"], "mathml": m["mathml"], "ok": m["ok"],
                  "tex": m["tex"], "block": m["block"]} for m in math_items],
        "math_fails": math_fails,
        "chars": len(res.text), "ctx_chars": len(context),
        "truncated": res.truncated, "finish_reason": res.finish_reason,
        "downgrade": downgrade, "graph_note": graph_note,
        "citations": [c.to_dict() for c in selected],
        "model": cfg.model, "path": str(path),
        "elapsed_ms": int((time.time() - t0) * 1000),
    })


@flask_app.post("/api/lecture_rate")
def api_lecture_rate():
    """讲义的满意度评分。与 A/B 的 /api/rate 同一套 1–5 + 一句话原因，
    但 condition="lecture"——它是产品功能的评分，不进盲测对照的统计口径。"""
    body = request.get_json(silent=True) or {}
    lecture_id = (body.get("lecture_id") or "").strip()
    try:
        score = int(body.get("score"))
    except (TypeError, ValueError):
        return jsonify({"error": "score 必须是 1–5 的整数"}), 400
    if not 1 <= score <= 5:
        return jsonify({"error": "score 必须在 1–5 之间"}), 400
    reason = (body.get("reason") or "").strip()

    with LOCK:
        lec = dict(LECTURES.get(lecture_id) or {})
    if not lec:
        return jsonify({"error": "lecture_id 不匹配（讲义记录在服务重启后失效；md 文件仍在 data/lectures/）"}), 409

    row = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "trace_id": lecture_id,
        "question": f"[讲义] {lec['material']} {lec['lecture']}",
        "lecture": lec["lecture"],
        "material": lec["material"],
        "teaching": "lecture",
        "slot": "",
        "condition": "lecture",
        "blind": False,
        "score": score,
        "reason": reason,
        "model": lec["model"],
        "citations": lec["citations"],
        "matched_terms": [],
        "answer": lec["md"],
        "answer_chars": len(lec["md"]),
        "truncated": False,
        "error": None,
    }
    with RATINGS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    _profile_refresh()
    return jsonify({"ok": True, "saved": row["ts"], "path": str(RATINGS_PATH)})


@flask_app.get("/api/profile")
def api_profile():
    """学生画像（派生视图，只读）。

    M0 阶段（docs/00 步骤 8）：仅供用户本人查看与自检（OLM 的地基），**不参与
    生成**——标杆锚定（docs/20 §7.2）的消费机制先设计、后接通、再实测。
    每次读取都先对 S1+S2 重建一遍：派生视图永不允许比真相源旧。
    """
    return jsonify(profile_mod.get_or_rebuild())


@flask_app.get("/api/profile/summary")
def api_profile_summary():
    """画像的人话版（OLM 呈现，docs/20 §3.3）。内测期对用户本人开放：
    每行带依据，被用户否认的条目标注"已忽略"。只读，不参与生成。

    ?llm=1 追加软通道假设（读原因栏，展示用、不落盘——student_profile 模块头）；
    dry-run 下明确 skipped（不烧钱），失败降级为 hypotheses.error 不影响基础行。
    """
    prof = profile_mod.get_or_rebuild()
    out = profile_mod.summarize(prof)
    if (request.args.get("llm") or "").lower() in ("1", "true"):
        if flask_app.config.get("DRY_RUN"):
            out["hypotheses"] = {"skipped": "dry-run"}
        else:
            cfg = GenConfig.from_env()
            if not cfg.api_key:
                out["hypotheses"] = {"error": "服务器没有读到 DEEPSEEK_API_KEY"}
            else:
                try:
                    out["hypotheses"] = profile_mod.soft_hypotheses(prof, cfg)
                except Exception as e:
                    out["hypotheses"] = {"error": f"{type(e).__name__}: {e}"}
    return jsonify(out)


@flask_app.post("/api/profile/correct")
def api_profile_correct():
    """OLM 协商：用户对画像条目的纠正（docs/20 §3.4 D2，"对吗？"的落点）。

    纠错是**用户产生的新事件**，不可从 S1/S2 推导 → append-only 存到
    data/profile/olm_corrections.jsonl（S3，`student_profile` 模块头注释），
    随重建确定性重放："不对"压制对应条目（user_denied），"对"提升置信度。
    """
    body = request.get_json(silent=True) or {}
    family = (body.get("family") or "").strip()
    key = (body.get("key") or "").strip()
    verdict = (body.get("verdict") or "").strip()
    note = (body.get("note") or "").strip()
    if family not in profile_mod.FAMILIES:
        return jsonify({"error": f"family 必须是 {profile_mod.FAMILIES} 之一"}), 400
    if verdict not in ("对", "不对"):
        return jsonify({"error": "verdict 必须是「对」或「不对」"}), 400
    row = {"ts": datetime.now().isoformat(timespec="seconds"),
           "family": family, "key": key, "verdict": verdict, "note": note}
    cp = profile_mod.CORRECTIONS_PATH
    cp.parent.mkdir(parents=True, exist_ok=True)
    with cp.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    _profile_refresh()
    return jsonify({"ok": True, "saved": row["ts"], "path": str(cp)})


@flask_app.get("/api/stats")
def api_stats():
    """只报分布，不下结论。

    **零方差的一致率不是证据**：曾经把「100% 一致」当成可靠信号，
    实际是因为所有判定都落在同一侧。所以这里把 reasons 和分布一起返回。
    """
    if not RATINGS_PATH.exists():
        return jsonify({"n": 0, "by_condition": {}, "note": "还没有评分数据"})
    by: dict[str, dict] = {}
    n = 0
    with RATINGS_PATH.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            n += 1
            b = by.setdefault(r["condition"], {"n": 0, "scores": [], "sum": 0, "reasons": []})
            b["n"] += 1
            b["scores"].append(r["score"])
            b["sum"] += r["score"]
            if r.get("reason"):
                b["reasons"].append(r["reason"])
    for b in by.values():
        b["mean"] = round(b["sum"] / b["n"], 2) if b["n"] else None
        b["distribution"] = {str(s): b["scores"].count(s) for s in range(1, 6)}
    return jsonify({"n": n, "by_condition": by, "path": str(RATINGS_PATH)})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5000)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--dry-run", action="store_true", help="只跑检索，不调模型")
    args = ap.parse_args()

    load_dotenv(ROOT / ".env")
    flask_app.config["DRY_RUN"] = args.dry_run
    cfg = GenConfig.from_env()
    print(f"[app] 知识库 : {ROOT / 'knowledge_base' / 'chunks.jsonl'}")
    print(f"[app] 评分落盘: {RATINGS_PATH}")
    print(f"[app] 模型    : {cfg.model} @ {cfg.base_url}")
    print(f"[app] API key : {'已读到' if cfg.api_key else '⚠️ 没读到（检查 .env）'}")
    if cfg.strip_opt_constraints:
        print("[app] ⚠️ APP_STRIP_OPT=1：optimized 条件的约束已被关掉（两条件同指令）")
    if args.dry_run:
        print("[app] dry-run 模式：不调用模型")
    print(f"[app] 打开 http://{args.host}:{args.port}")
    flask_app.run(host=args.host, port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
