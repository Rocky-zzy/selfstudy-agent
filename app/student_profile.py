# -*- coding: utf-8 -*-
r"""阶段三学生画像 —— M0 骨架 + M1 偏好档案的硬信号部分。

依据与边界（先读，设计单一来源：`docs/20_阶段三深度学生画像_文献综合与提案.md` v3）：
- **画像 = 派生视图**（`docs/19` 记忆库架构）：唯一真相源是 S1（data/sessions/）、
  S2（ratings.jsonl）和 S3（olm_corrections.jsonl，用户对画像的纠错——用户主动
  产生的事件，不可从 S1/S2 推导，故单列）。本模块随时可以全量重建，且重建必须
  **幂等**——画像文件里只有"状态 + 证据指针 + 可重放的纠错效果"，没有对话原文。
- **硬信号通道**（规则读结构化字段）在本模块；LLM 软通道（读原因栏提偏好假设）
  只做**展示用假设、不落盘**（保持重建确定性），在 OLM summary 的展示层按需生成。
- **偏好闸门与标杆锚定**（`docs/20` §7.2）：本模块只产出"带证据的偏好状态"，
  不直接触碰生成过程（M0/M1 期间画像对生成零影响，`docs/00` 步骤 8）。
- 层次模型（`docs/20` §7.1）：条目带 scope/level；晋升（浅→深）只由**跨章节**
  证据触发（PROMOTION_MIN_SECTIONS）；21 天窗口是浅层"会过期"的操作化。
- 冷启动守卫（`docs/00` M5 同族）：会话数 < N_PERSONAL 时 baseline.policy="global"；
  讲法倾向（lean）两侧各 < 2 条评分或加权差 < 1.0 时不预设倾向。
- OLM 纠错（`docs/20` §3.4 D2）：用户"不对"的条目被压制并标记 user_denied，
  纠错随重建**确定性重放**（appends 是原始事件，重建重放效果，幂等）。
- smoke 行（"[smoke test]"）永不进画像（与 `policy.load_history` 同一过滤）。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import policy as policy_mod  # 复用同一份困惑/追问规则源（问型口径不许两处定义）

ROOT = Path(__file__).resolve().parent.parent
SESSIONS_DIR = ROOT / "data" / "sessions"      # S1（真相源之一）
RATINGS_PATH = ROOT / "data" / "ratings.jsonl"  # S2（真相源之二）
PROFILE_DIR = ROOT / "data" / "profile"         # 派生视图（运行态，不入库）
CORRECTIONS_PATH = PROFILE_DIR / "olm_corrections.jsonl"  # S3（append-only）
S4_PATH = PROFILE_DIR / "llm_inferences.jsonl"  # S4：辅助推断缓存（append-only）

PROFILE_VERSION = 2
DEFAULT_USER = "default"   # 内测期单用户
N_PERSONAL = 3             # 攒够 N 个会话才切个人基线（学姐判词）

# —— M1 参数（docs/20 §3.3 / §7.1）——
SHALLOW_WINDOW_DAYS = 21   # 浅层"会过期"的操作化：recent 只看最近 21 天
HALF_LIFE_DAYS = 30.0      # EDF 聚合的近期权重半衰期（HLR/AKT 思想，§3.3）
PROMOTION_MIN_SECTIONS = 3  # 跨 ≥3 个不同章节出现 → 晋升为稳定特征（学姐判词的操作化）
LEAN_MIN_PER_SIDE = 2      # 讲法倾向：两侧各 ≥2 条评分才比（M5 同族）
LEAN_MIN_DIFF = 1.0        # 加权均分差 ≥1.0 才算倾向
TEACHING_LABELS = {"brief": "概览", "detailed": "详细", "followup": "追问"}
FAMILIES = ("teaching", "followup_direction", "synthesis", "terminology", "rhythm")

# —— M2 参数（docs/20 §3.1 A2 误解档案；docs/00 步骤 8）——
MC_HOPS = 2            # 候选缩小：主干节点 + 前置链 2 层（用户 2026-10-03 批准的结构过滤）
MC_MAX_CANDIDATES = 40  # 候选上限（保险丝；正常 <30）
MC_ANSWER_TRUNC = 4000  # 推断输入里讲解全文的截断（与对话历史块同口径）
CONFIRM_MIN_SESSIONS = 2  # 跨 ≥2 个独立会话再犯 →「已确认」（docs/20 §3.1 状态机）

# P2 追问方向的关键词规则（v0 硬通道；多标签：一问可同时命中多个方向）。
# 层次：L-深（个性层）的分布，只计数不做类型标签（docs/20 §7.1）。
DIRECTION_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("code", ("代码", "code", "import ", "def ", "python", "numpy", "pandas",
              "写一段", "实现一段")),
    ("why_proof", ("为什么", "为啥", "证明", "推导", "原理", "怎么来的", "依据")),
    ("example", ("例子", "举例", "比如", "示例")),
    ("compare", ("对比", "区别", "差异", "比较", "不同点", "有什么不同")),
    ("boundary", ("什么时候", "何时", "边界", "例外", "必须", "一定", "前提")),
)

# P4 术语阻力的原因栏关键词（与 policy.GLOSS_KW 同源口径）
TERM_KW = ("术语",)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _ptr_s1(session_id: str, turn_id: str) -> dict:
    return {"src": "s1", "session": session_id, "turn": turn_id}


def _ptr_s2(trace_id: str, ts: str) -> dict:
    return {"src": "s2", "trace_id": trace_id, "ts": ts}


def default_profile(user_id: str = DEFAULT_USER) -> dict:
    """画像 schema：四区块（docs/20 §3.0）+ baseline。全部可从 S1/S2/S3 重建。"""
    return {
        "profile_version": PROFILE_VERSION,
        "user_id": user_id,
        "updated_at": None,
        # —— C 偏好档案（阶段三核心，docs/20 §3.3）——
        "preferences": {
            # P1 讲法：counts（全部）+ recent（21 天窗口）+ outcome（EDF 加权）
            #        + lean（倾向，M5 守卫）+ user_denied（OLM 纠错压制）
            "teaching": _family("mid", "global"),
            # P2 追问方向：counts（多标签）+ lectures（跨章节，晋升依据）
            #              + promoted。level=deep（个性层），只计数不做类型标签
            "followup_direction": _family("deep", "global"),
            # P3 综合件：讲义/综合件的生成与接受（S2 condition=lecture）
            "synthesis": _family("mid", "global"),
            # P4 术语：原因栏术语阻力信号（S2 reason）
            "terminology": _family("mid", "global"),
            # P5 节奏：会话频率与间隔（S1 created 时间戳）
            "rhythm": _family("mid", "global"),
        },
        # —— A 认知状态（docs/20 §3.1）：M0/M1 只有节级接触假设；
        #     节点级假设与误解档案（268 条易错点）是 M2 的管道，留空位 ——
        "cognition": {
            "sections": {},       # {lecture: {hypothesis, confidence, evidence, updated_at}}
            "nodes": {},          # M2：节点级掌握假设
            "misconceptions": {},  # M2：误解档案（未触发/疑似/已确认）
        },
        # —— B 过程/策略状态（docs/20 §3.2）——
        "process": {
            "question_types": {},  # {new/confusion/followup: n}（与策略层同一规则源）
            "help_seeking": {},    # M1 后续：Aleven 求助编码
        },
        # —— D 元认知状态（docs/20 §3.4）——
        "metacognition": {
            "calibration_pairs": [],  # M3：评分 vs 后续行为配对
            "olm_corrections": [],    # S3 的重放视图（用户对画像的纠正=最高价值数据）
        },
        # —— 个人提问基线（冷启动守卫）——
        "baseline": {
            "n_sessions": 0,
            "total_turns": 0,
            "follow_up_rate": None,   # 追问占比 = (总轮数-会话数)/总轮数
            "mean_turns_per_session": None,
            "score_dist": {},         # {"1".."5": n}（排除 smoke 行）
            "policy": "global",       # global | personal（n_sessions >= N_PERSONAL）
            "note": "先用全局、边用边攒、攒够换个人（学姐判词）",
        },
    }


def _family(level: str, scope: str) -> dict:
    return {"value": {}, "level": level, "scope": scope,
            "confidence": 0.0, "evidence": [], "updated_at": None}


def _is_smoke(r: dict) -> bool:
    return "[smoke test]" in (r.get("reason") or "") + (r.get("question") or "")


def _classify_question(question: str, teaching: str) -> str:
    """问型（docs/17 §五 分问型信号）——与 policy.decide 同一规则，不许两处定义。"""
    if teaching == "followup" or (question or "").startswith("追问"):
        return "followup"
    if policy_mod.CONFUSION_RE.search(question or ""):
        return "confusion"
    return "new"


def _directions(question: str) -> list[str]:
    q = question or ""
    return [name for name, kws in DIRECTION_RULES if any(k in q for k in kws)]


def _parse_ts(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


def _load_corrections(path: Path) -> list[dict]:
    f = Path(path)
    if not f.exists():
        return []
    rows: list[dict] = []
    for line in f.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if _is_smoke(r):
            continue  # 自检纠错不进画像
        rows.append(r)
    return rows


def _weighted_outcome(scored: list[tuple[datetime | None, int]], now_dt: datetime) -> dict:
    """EDF 三元组的聚合端：每条 (ts, score) 按 30 天半衰期加权（docs/20 §3.3）。"""
    num = den = 0.0
    last_ts = None
    for ts, score in scored:
        w = 1.0
        if ts is not None:
            age = max((now_dt - ts).total_seconds() / 86400, 0.0)
            w = 0.5 ** (age / HALF_LIFE_DAYS)
            iso = ts.isoformat(timespec="seconds")
            if last_ts is None or iso > last_ts:
                last_ts = iso
        num += w * score
        den += w
    return {"n": len(scored),
            "weighted_mean": round(num / den, 2) if den else None,
            "last_ts": last_ts}


def rebuild(user_id: str = DEFAULT_USER,
            sessions_dir: Path = SESSIONS_DIR,
            ratings_path: Path = RATINGS_PATH,
            corrections_path: Path | None = None,
            s4_path: Path | None = None,
            save: bool = True) -> dict:
    """从 S1+S2+S3+S4 全量重建画像（幂等：同一份原始数据结果逐字段一致）。

    save=False 供 smoke 在临时目录上做单元断言，不落盘。
    """
    if corrections_path is None:
        corrections_path = CORRECTIONS_PATH  # 动态读模块级（smoke 可重定向）
    p = default_profile(user_id)
    prefs = p["preferences"]
    now = _now()
    now_dt = datetime.now()
    cutoff = now_dt.timestamp() - SHALLOW_WINDOW_DAYS * 86400

    # ---- S3：OLM 纠错（先载入——它的效果要在聚合时施加，重放必须确定）----
    corrections = _load_corrections(Path(corrections_path))
    p["metacognition"]["olm_corrections"] = corrections
    denied_keys: dict[str, set[str]] = {}
    confirmed_families: set[str] = set()
    for c in corrections:
        fam = c.get("family") or ""
        if c.get("verdict") == "不对" and fam in FAMILIES:
            denied_keys.setdefault(fam, set()).add(str(c.get("key") or ""))
        elif c.get("verdict") == "对" and fam in FAMILIES:
            confirmed_families.add(fam)

    # ---- S1：会话 → 问型 / 追问方向 / 节级接触 / 节奏 / 基线 ----
    n_sessions = 0
    total_turns = 0
    created_ts: list[str] = []
    qtypes: dict[str, int] = {}
    if Path(sessions_dir).exists():
        for f in sorted(Path(sessions_dir).glob("*.json")):
            try:
                s = json.loads(f.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue  # 坏会话文件跳过，不挡重建
            turns = s.get("turns") or []
            if not turns:
                continue  # 空会话骨架（dry-run 契约产物）不是使用证据，不进任何计数
            n_sessions += 1
            total_turns += len(turns)
            if s.get("created"):
                created_ts.append(s["created"])

            lec = s.get("lecture")
            s_evidence: list[dict] = []
            has_confusion = False
            has_good_self_score = False
            # M2-a：节点级接触状态机（硬信号通道）。graph_targets 是讲解时系统已知的
            # "这轮在讲哪些节点"（ids[0]=主干）。旧会话没有该字段 → 自然跳过，向后兼容。
            node_flags: dict[str, dict] = {}
            for t in turns:
                q = t.get("question") or ""
                qt = _classify_question(q, t.get("teaching") or "")
                qtypes[qt] = qtypes.get(qt, 0) + 1
                ptr = _ptr_s1(s.get("session_id") or f.stem, t.get("turn_id") or "")
                s_evidence.append(ptr)
                if qt == "confusion":
                    has_confusion = True
                # P2 追问方向（多标签 + 跨章节记账，晋升依据 §7.1）
                for d in _directions(q):
                    fam = prefs["followup_direction"]
                    fam["value"].setdefault("counts", {})
                    fam["value"]["counts"][d] = fam["value"]["counts"].get(d, 0) + 1
                    if lec:
                        fam["value"].setdefault("lectures", {})
                        fam["value"]["lectures"].setdefault(d, {})
                        fam["value"]["lectures"][d][lec] = \
                            fam["value"]["lectures"][d].get(lec, 0) + 1
                    fam["evidence"].append(ptr)
                # 节点级信号：接触记到全部注入节点；困惑/好自评只记主干（ids[0]）
                targets = [x for x in (t.get("graph_targets") or []) if x]
                if targets:
                    for tid in targets:
                        node_flags.setdefault(
                            tid, {"confusion": False, "good": False, "evidence": []})
                        node_flags[tid]["evidence"].append(ptr)
                    if qt == "confusion":
                        node_flags[targets[0]]["confusion"] = True
                    if isinstance(t.get("score"), int) and t["score"] >= 4:
                        node_flags[targets[0]]["good"] = True
                if isinstance(t.get("score"), int) and t["score"] >= 4:
                    has_good_self_score = True

            # 节点级假设落位（M19：硬信号单通道，置信度封顶 0.3，等 M2-b LLM 通道互证）
            for tid, fl in node_flags.items():
                prev = p["cognition"]["nodes"].get(tid) or {}
                hyp = ("证据提示困惑" if fl["confusion"]
                       else ("自评支持理解" if fl["good"] else "接触未反应"))
                p["cognition"]["nodes"][tid] = {
                    "hypothesis": hyp, "confidence": 0.3,
                    "evidence": list(prev.get("evidence") or []) + fl["evidence"],
                    "updated_at": now,
                }

            # 节级接触假设（A 层 v0；节点级归属是 M2 的管道）
            if lec:
                hyp = ("证据提示困惑" if has_confusion
                       else ("自评支持理解" if has_good_self_score else "接触未反应"))
                p["cognition"]["sections"][lec] = {
                    "hypothesis": hyp, "confidence": 0.3,
                    "evidence": s_evidence, "updated_at": now,
                }

    # P2 晋升：跨 PROMOTION_MIN_SECTIONS 个不同章节出现，且未被用户否认（§7.1）
    fd_val = prefs["followup_direction"]["value"]
    promoted = []
    denied_dirs = denied_keys.get("followup_direction", set())
    for d, lec_map in (fd_val.get("lectures") or {}).items():
        if d in denied_dirs:
            continue
        if len(lec_map) >= PROMOTION_MIN_SECTIONS:
            promoted.append(d)
    fd_val["promoted"] = promoted
    if denied_dirs:
        fd_val["denied_keys"] = sorted(denied_dirs)

    # ---- S2：评分事件 → 讲法分布/EDF 聚合 / 综合件 / 术语 / 分数分布 ----
    score_dist: dict[str, int] = {}
    teaching_scored: dict[str, list[tuple[datetime | None, int]]] = {}
    teaching_recent: dict[str, int] = {}
    if Path(ratings_path).exists():
        for line in Path(ratings_path).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if _is_smoke(r):
                continue  # 自检记录不是真实评分（docs/06 §六；与 policy 同一过滤）
            ptr = _ptr_s2(str(r.get("trace_id") or ""), str(r.get("ts") or ""))
            ts_dt = _parse_ts(r.get("ts") or "")
            teaching = r.get("teaching")
            if teaching in TEACHING_LABELS:
                fam = prefs["teaching"]
                fam["value"].setdefault("counts", {})
                fam["value"]["counts"][teaching] = \
                    fam["value"]["counts"].get(teaching, 0) + 1
                fam["evidence"].append(ptr)
                if ts_dt is not None and ts_dt.timestamp() >= cutoff:
                    teaching_recent[teaching] = teaching_recent.get(teaching, 0) + 1
                if isinstance(r.get("score"), int):
                    teaching_scored.setdefault(teaching, []).append((ts_dt, r["score"]))
            if r.get("condition") == "lecture":
                fam = prefs["synthesis"]
                fam["value"]["lecture_generated"] = \
                    fam["value"].get("lecture_generated", 0) + 1
                fam["evidence"].append(ptr)
            reason = r.get("reason") or ""
            if any(k in reason for k in TERM_KW):
                fam = prefs["terminology"]
                fam["value"]["term_friction"] = fam["value"].get("term_friction", 0) + 1
                fam["evidence"].append(ptr)
            if isinstance(r.get("score"), int):
                score_dist[str(r["score"])] = score_dist.get(str(r["score"]), 0) + 1

    # P1 EDF 聚合 + lean（M5 守卫：两侧各 ≥2、加权差 ≥1.0；§7.2 偏好闸门的数据端）
    tv = prefs["teaching"]["value"]
    tv["recent"] = teaching_recent
    outcome = {t: _weighted_outcome(v, now_dt) for t, v in teaching_scored.items()}
    tv["outcome"] = outcome
    lean = None
    basis = "样本不足或差异不够，不预设倾向（冷启动守卫）"
    eligible = {t: o for t, o in outcome.items() if o["n"] >= LEAN_MIN_PER_SIDE}
    if len(eligible) >= 2:
        hi = max(eligible, key=lambda t: eligible[t]["weighted_mean"])
        lo = min(eligible, key=lambda t: eligible[t]["weighted_mean"])
        diff = eligible[hi]["weighted_mean"] - eligible[lo]["weighted_mean"]
        if diff >= LEAN_MIN_DIFF:
            lean = hi
            basis = (f"{TEACHING_LABELS[hi]} 加权均分 {eligible[hi]['weighted_mean']}（n="
                     f"{eligible[hi]['n']}）vs {TEACHING_LABELS[lo]} "
                     f"{eligible[lo]['weighted_mean']}（n={eligible[lo]['n']}），差 {diff:.1f}")
    tv["lean"] = lean
    tv["lean_basis"] = basis
    if "lean" in denied_keys.get("teaching", set()):
        # OLM 纠错：用户否认倾向 → 压制（原始计数保留，消费端看 user_denied）
        tv["lean"] = None
        tv["user_denied"] = True
        tv["lean_basis"] = "你否认过这条倾向，已忽略（原始证据保留）"

    # ---- 节奏与基线 ----
    if created_ts:
        created_ts.sort()
        gaps = []
        for a, b in zip(created_ts, created_ts[1:]):
            da, db = _parse_ts(a), _parse_ts(b)
            if da and db:
                gaps.append((db - da).total_seconds() / 86400)
        prefs["rhythm"]["value"] = {
            "n_sessions": n_sessions,
            "first_session": created_ts[0],
            "last_session": created_ts[-1],
            "mean_gap_days": round(sum(gaps) / len(gaps), 2) if gaps else None,
        }
        prefs["rhythm"]["evidence"] = [{"src": "s1", "session": "created_ts",
                                        "turn": c} for c in created_ts]

    baseline = p["baseline"]
    baseline["n_sessions"] = n_sessions
    baseline["total_turns"] = total_turns
    baseline["follow_up_rate"] = (
        round((total_turns - n_sessions) / total_turns, 3) if total_turns else None)
    baseline["mean_turns_per_session"] = (
        round(total_turns / n_sessions, 2) if n_sessions else None)
    baseline["score_dist"] = score_dist
    baseline["policy"] = "personal" if n_sessions >= N_PERSONAL else "global"

    # OLM 通用否认（teaching/lean 与 followup_direction 的特例在各自段落处理；
    # 其余族的 key 直接从 value 里剔除——原始证据仍在 evidence 里，可审计）
    for fam_name in ("terminology", "synthesis"):
        dk = denied_keys.get(fam_name, set())
        if dk:
            fam = prefs[fam_name]
            fam["value"] = {k: v for k, v in fam["value"].items() if k not in dk}
            fam["user_denied"] = True

    # 置信度：有条目=0.3（硬通道单通道，M19：未经互证不许高）；用户确认过=+0.3
    for name, fam in prefs.items():
        if fam["value"]:
            fam["updated_at"] = now
            fam["confidence"] = min(0.3 + (0.3 if name in confirmed_families else 0.0), 0.9)
    p["process"]["question_types"] = qtypes
    # S4：误解推断缓存 → cognition.misconceptions（确定性重放；只有「疑似」入库；
    # 同一易错点跨 ≥CONFIRM_MIN_SESSIONS 个独立会话再犯 →「已确认」，docs/20 §3.1）
    mc_rows = load_inferences(s4_path, "misconception")
    if mc_rows:
        per_key: dict[str, dict] = {}
        for row in mc_rows:
            ref = row.get("inputs_ref") or {}
            sid = str(ref.get("session") or "")
            for item in (row.get("output") or {}).get("items") or []:
                if item.get("verdict") != "疑似":
                    continue
                k = str(item.get("key") or "")
                e = per_key.setdefault(k, {"sessions": set(), "evidence": [], "conf": 0.0})
                e["sessions"].add(sid)
                e["evidence"].append({"session": sid, "turn": ref.get("turn"),
                                      "quote": item.get("quote"),
                                      "confidence": item.get("confidence", 0.5),
                                      "ts": row.get("ts")})
                try:
                    e["conf"] = max(e["conf"], float(item.get("confidence") or 0.5))
                except (TypeError, ValueError):
                    pass
        for k, e in per_key.items():
            p["cognition"]["misconceptions"][k] = {
                "status": "已确认" if len(e["sessions"]) >= CONFIRM_MIN_SESSIONS else "疑似",
                "confidence": e["conf"],
                "n_sessions": len(e["sessions"]),
                "evidence": e["evidence"],
                "updated_at": now,
            }
    # S4：辅助推断缓存 → 展示用假设（确定性重放；执行者=ZCode 子代理，应用不调 LLM）
    p["display_hypotheses"] = soft_from_cache(p, s4_path, Path(ratings_path))
    p["updated_at"] = now

    if save:
        save_profile(p, user_id)
    return p


# ---------------------------------------------------------------------------
# M1-b（2026-10-03 改版）：辅助推断的**执行者是 ZCode 子代理（GLM token）**，
# 不是应用进程——用户拍板"不要我填智谱key，你自己用子代理"。
# 应用只做三件确定性的事：
#   ① 算指纹（soft_fingerprint）② 列待推断清单（pending_soft）
#   ③ 机械验证子代理产出后写进 S4（apply_soft）
# 好处：①应用不需要任何辅助 API key；②S4 append-only、重建确定性重放，幂等铁律不破；
#      ③每次推断的中间产物可被检查（M19：看得见才可审计）。
# runner 接口：scripts/profile_infer.py（pending / apply 两个子命令）。
# ---------------------------------------------------------------------------

SOFT_SYSTEM = (
    "你是严谨的学习分析助手。从学生的评分原因原文里提取「偏好假设」。\n"
    "只输出 JSON 数组，不要输出任何其他文字、解释或代码围栏。\n"
    '每条形如：{"family": "teaching|followup_direction|synthesis|terminology|rhythm", '
    '"key": "简短关键词（如 detailed / brief / 代码 / 例子 / 更全覆盖）", '
    '"statement": "一句人话假设", "quote": "原因栏原话（逐字摘录）", "confidence": 0到1}\n'
    "规则：quote 必须逐字来自原文；只依据原话，不要脑补；没有可提取的就输出 []。"
)


def recent_reasons(ratings_path: Path = RATINGS_PATH, n: int = 30) -> list[str]:
    """S2 里有原因文本的最近 n 条（排除 smoke 行）——软通道的输入。"""
    out: list[str] = []
    f = Path(ratings_path)
    if not f.exists():
        return out
    for line in f.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if _is_smoke(r):
            continue
        reason = (r.get("reason") or "").strip()
        if reason:
            out.append(reason)
    return out[-n:]


def soft_fingerprint(reasons: list[str]) -> str:
    """输入指纹：原因集合的 sha1。指纹变了=有新原因=待重新推断。"""
    import hashlib
    return hashlib.sha1("\n---\n".join(reasons).encode("utf-8")).hexdigest()[:16]


def load_inferences(path: Path | None = None, kind: str | None = None) -> list[dict]:
    """读 S4（append-only）。坏行跳过；smoke 标记行永不进。"""
    f = Path(path) if path else S4_PATH
    if not f.exists():
        return []
    rows: list[dict] = []
    for line in f.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if _is_smoke(r):
            continue
        if kind and r.get("kind") != kind:
            continue
        rows.append(r)
    return rows


def pending_soft(ratings_path: Path = RATINGS_PATH, n: int = 30) -> dict | None:
    """待推断清单（确定性）：S2 原因集合的指纹在 S4 里没有对应缓存 → 返回输入包。"""
    reasons = recent_reasons(ratings_path, n)
    if not reasons:
        return None
    fp = soft_fingerprint(reasons)
    if any(r.get("fingerprint") == fp for r in load_inferences(None, "soft")):
        return None  # 缓存已覆盖当前输入
    return {"kind": "soft", "fingerprint": fp, "reasons": reasons}


def apply_soft(results: list[dict], fingerprint: str,
               model: str = "zcode-glm-subagent",
               path: Path | None = None,
               ratings_path: Path = RATINGS_PATH) -> dict:
    """机械验证子代理产出并写入 S4（append-only）。

    验证是**机械的**：family 必须合法、quote 必须逐字出现在原因原文里——
    子代理说什么是它的自由，进不进缓存由代码说了算。同指纹已有缓存 → 拒绝重复。
    """
    reasons = recent_reasons(ratings_path)
    if soft_fingerprint(reasons) != fingerprint:
        return {"ok": False, "error": "指纹不匹配（原因栏已变化），请重新取 pending 再推断"}
    if any(r.get("fingerprint") == fingerprint for r in load_inferences(path, "soft")):
        return {"ok": False, "error": "该指纹已有缓存（重复 apply，拒绝）"}
    blob = "\n".join(reasons)
    accepted: list[dict] = []
    rejected: list[dict] = []
    for h in results or []:
        item = dict(h)
        if item.get("family") not in FAMILIES:
            rejected.append({**item, "reject_reason": "family 不合法"})
            continue
        if not (item.get("quote") and item["quote"] in blob):
            rejected.append({**item, "reject_reason": "quote 不在原因原文里（不脑补红线）"})
            continue
        accepted.append({"family": item["family"], "key": str(item.get("key") or ""),
                         "statement": str(item.get("statement") or ""),
                         "quote": item["quote"],
                         "confidence": item.get("confidence", 0.5)})
    if accepted:
        f = Path(path) if path else S4_PATH
        f.parent.mkdir(parents=True, exist_ok=True)
        row = {"kind": "soft", "fingerprint": fingerprint, "ts": _now(),
               "model": model, "n_reasons": len(reasons), "output": accepted}
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"ok": True, "accepted": len(accepted), "rejected": rejected,
            "fingerprint": fingerprint}


def soft_prompt(reasons: list[str]) -> str:
    """给子代理的用户侧提示词（system 用 SOFT_SYSTEM）。"""
    return "以下是这位学生的评分原因原文（每行一条）：\n" + "\n".join(
        f"- {r}" for r in reasons)


def parse_soft_response(text: str) -> list[dict]:
    """解析子代理/LLM 输出：容忍 ```json 围栏；垃圾输出 → []（永不抛错）。"""
    t = (text or "").strip()
    i, j = t.find("["), t.rfind("]")
    if i < 0 or j <= i:
        return []
    try:
        data = json.loads(t[i:j + 1])
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if not all(k in item for k in ("family", "key", "statement", "quote")):
            continue
        out.append({"family": str(item["family"]), "key": str(item["key"]),
                    "statement": str(item["statement"]), "quote": str(item["quote"]),
                    "confidence": item.get("confidence", 0.5)})
    return out


def merge_soft(p: dict, hyps: list[dict], reasons: list[str]) -> list[dict]:
    """给每条假设挂互证标记（M19 的结构化：单通道信号必须与另一通道对照）。"""
    blob = "\n".join(reasons)
    prefs = p.get("preferences") or {}
    tv = (prefs.get("teaching") or {}).get("value") or {}
    fd_counts = ((prefs.get("followup_direction") or {}).get("value") or {}).get("counts") or {}
    out = []
    for h in hyps:
        h = dict(h)
        h["quote_verified"] = bool(h.get("quote")) and h["quote"] in blob
        fam = h.get("family")
        key = h.get("key")
        if fam == "teaching":
            h["hard_match"] = ((key in TEACHING_LABELS and tv.get("counts", {}).get(key, 0) > 0)
                               or key == "lean" and tv.get("lean") is not None)
        elif fam == "followup_direction":
            h["hard_match"] = fd_counts.get(key, 0) > 0
        elif fam in FAMILIES:
            h["hard_match"] = bool((prefs.get(fam) or {}).get("value"))
        else:
            h["hard_match"] = False
            h["family_valid"] = False
        out.append(h)
    return out


def soft_from_cache(p: dict, s4_path: Path | None = None,
                    ratings_path: Path = RATINGS_PATH) -> dict:
    """S4 缓存 → 展示用假设（确定性重放；无缓存 → 待推断标记）。"""
    reasons = recent_reasons(ratings_path)
    if not reasons:
        return {"note": "原因栏还没有文本"}
    fp = soft_fingerprint(reasons)
    rows = [r for r in load_inferences(s4_path, "soft") if r.get("fingerprint") == fp]
    if not rows:
        return {"note": "待推断（由 ZCode 子代理批跑后生效）", "fingerprint": fp}
    row = rows[-1]
    return {"fingerprint": fp, "model": row.get("model"), "ts": row.get("ts"),
            "hypotheses": merge_soft(p, row.get("output") or [], reasons)}


# ---------------------------------------------------------------------------
# M2-b：误解档案管道（docs/20 §3.1 A2；Eedi 三段式的结构过滤变体，用户已批准）。
# 生成假设→确认由 ZCode 子代理执行（GLM token）；应用做确定性的事：
# 选触发轮、算候选集（节点归属+前置链，不引入嵌入）、算指纹、机械验证、写 S4。
# ---------------------------------------------------------------------------

_MC_GRAPH_CACHE: dict[str, dict | None] = {}


def _graph(scope: str) -> dict | None:
    """带缓存的图加载；图缺失/损坏 → None（该素材无候选，不挡重建，不报错）。"""
    if scope not in _MC_GRAPH_CACHE:
        try:
            from graph_inject import load_graph
            _MC_GRAPH_CACHE[scope] = load_graph(scope)
        except Exception:
            _MC_GRAPH_CACHE[scope] = None
    return _MC_GRAPH_CACHE[scope]


def _scope_for(material: str) -> str | None:
    try:
        from graph_inject import GRAPH_SCOPE_BY_MATERIAL
        return GRAPH_SCOPE_BY_MATERIAL.get(material)
    except Exception:
        return None


def misconception_candidates(graph: dict, node_id: str, hops: int = MC_HOPS) -> list[dict]:
    """候选集 = 主干节点自己的易错点 + 前置链 hops 层内的易错点。

    结构过滤替代嵌入检索（用户 2026-10-03 批准的偏离；代价=管道效度必须由
    M2-c 反事实测试自证）。BFS 顺序去重，上限 MC_MAX_CANDIDATES。
    key 格式："节点id#序号"（图里易错点没有独立 id，序号即身份）。
    """
    nodes = {n.get("id"): n for n in graph.get("nodes") or []}
    out: list[dict] = []
    seen: set[str] = set()
    frontier = [node_id]
    visited: set[str] = set()
    for _ in range(hops + 1):
        nxt: list[str] = []
        for nid in frontier:
            if not nid or nid in visited or nid not in nodes:
                continue
            visited.add(nid)
            for i, text in enumerate(nodes[nid].get("misconceptions") or []):
                key = f"{nid}#{i}"
                if key not in seen:
                    seen.add(key)
                    out.append({"key": key, "text": text, "node": nid})
            nxt.extend(nodes[nid].get("prerequisites") or [])
        if not nxt:
            break
        frontier = nxt
    return out[:MC_MAX_CANDIDATES]


def _qualifying_mc_turn(s: dict) -> dict | None:
    """触发条件（docs/20 §3.3 成本控制）：confusion 问型或评分≤2，且有节点归属；
    每会话只取第一个（确定性，每会话最多推断 1 次）。"""
    for t in s.get("turns") or []:
        targets = [x for x in (t.get("graph_targets") or []) if x]
        if not targets:
            continue  # M2-a 之前的旧轮次无归属，跳过（不脑补归属）
        qt = _classify_question(t.get("question") or "", t.get("teaching") or "")
        low = isinstance(t.get("score"), int) and t["score"] <= 2
        if qt == "confusion" or low:
            return t
    return None


def _mc_dialogue(s: dict, t: dict) -> str:
    parts = [f"学生：{t.get('question') or ''}",
             f"讲解：{(t.get('answer') or '')[:MC_ANSWER_TRUNC]}"]
    if isinstance(t.get("score"), int):
        parts.append(f"学生自评：{t['score']}/5")
    if t.get("reason"):
        parts.append(f"学生解释：{t['reason']}")
    return "\n".join(parts)


def _mc_fingerprint(session_id: str, turn_id: str, dialogue: str,
                    candidates: list[dict]) -> str:
    import hashlib
    payload = "\n---\n".join(
        [session_id, turn_id, dialogue]
        + [f"{c['key']}\n{c['text']}" for c in candidates])
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


def pending_misconceptions(sessions_dir: Path = SESSIONS_DIR,
                           s4_path: Path | None = None) -> list[dict]:
    """待推断的误解任务（确定性）：触发轮 + 候选集 + 对话原文 + 指纹；有缓存则跳过。"""
    known = {r.get("fingerprint") for r in load_inferences(s4_path, "misconception")}
    if not Path(sessions_dir).exists():
        return []
    tasks: list[dict] = []
    for f in sorted(Path(sessions_dir).glob("*.json")):
        try:
            s = json.loads(f.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        t = _qualifying_mc_turn(s)
        if t is None:
            continue
        scope = _scope_for(s.get("material") or "")
        if not scope:
            continue
        g = _graph(scope)
        if not g:
            continue
        targets = [x for x in (t.get("graph_targets") or []) if x]
        cands = misconception_candidates(g, targets[0])
        if not cands:
            continue
        dialogue = _mc_dialogue(s, t)
        sid = s.get("session_id") or f.stem
        fp = _mc_fingerprint(sid, t.get("turn_id") or "", dialogue, cands)
        if fp in known:
            continue
        tasks.append({"kind": "misconception", "fingerprint": fp,
                      "session": sid, "turn": t.get("turn_id") or "",
                      "node": targets[0], "dialogue": dialogue,
                      "candidates": cands,
                      "score": t.get("score"), "reason": t.get("reason") or ""})
    return tasks


def apply_misconception(results: list[dict], fingerprint: str,
                        model: str = "zcode-glm-subagent",
                        path: Path | None = None,
                        sessions_dir: Path = SESSIONS_DIR) -> dict:
    """机械验证子代理的误解判定并写入 S4（append-only）。

    验证（全部机械，代码说了算）：key 必须在候选集内、quote 必须逐字在对话原文里、
    只有 verdict=「疑似」入档案（「不像」只留在产出行里供审计）。
    path 是 S4 文件——写入、去重检查、pending 匹配**必须用同一个文件**
    （第一版读写用了两个参数，重复检查查了别的文件，幂等闸门静默失效——已修）。
    """
    s4f = Path(path) if path else S4_PATH
    task = next((t for t in pending_misconceptions(sessions_dir, s4f)
                 if t["fingerprint"] == fingerprint), None)
    if task is None:
        return {"ok": False, "error": "无匹配的待推断任务（指纹不匹配或已缓存）"}
    if any(r.get("fingerprint") == fingerprint
           for r in load_inferences(s4f, "misconception")):
        return {"ok": False, "error": "该指纹已有缓存（重复 apply，拒绝）"}
    valid_keys = {c["key"] for c in task["candidates"]}
    accepted: list[dict] = []
    rejected: list[dict] = []
    for item in results or []:
        it = dict(item)
        if it.get("verdict") != "疑似":
            continue
        if it.get("key") not in valid_keys:
            rejected.append({**it, "reject_reason": "key 不在候选集内"})
            continue
        if not (it.get("quote") and it["quote"] in task["dialogue"]):
            rejected.append({**it, "reject_reason": "quote 不在对话原文里（不脑补红线）"})
            continue
        accepted.append({"key": it["key"], "verdict": "疑似", "quote": it["quote"],
                         "confidence": it.get("confidence", 0.5),
                         "note": str(it.get("note") or "")})
    if accepted:
        s4f.parent.mkdir(parents=True, exist_ok=True)
        row = {"kind": "misconception", "fingerprint": fingerprint, "ts": _now(),
               "model": model,
               "inputs_ref": {"session": task["session"], "turn": task["turn"],
                              "node": task["node"]},
               "output": {"items": accepted}}
        with s4f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"ok": True, "accepted": len(accepted), "rejected": rejected,
            "fingerprint": fingerprint}


def summarize(p: dict) -> dict:
    """画像 → 人话版（OLM 呈现的地基，docs/20 §3.3；内测期对用户本人开放）。

    只读、只说画像里有的东西、被否认的条目明确标注"已忽略"——不解释成别的。
    """
    prefs = p.get("preferences") or {}
    b = p.get("baseline") or {}
    lines: list[str] = []
    # refs 与 lines 等长：可纠正的行带 "family/key"（前端据此发 /api/profile/correct）
    refs: list[str | None] = []
    denied: list[str] = []

    tv = (prefs.get("teaching") or {}).get("value") or {}
    if tv.get("user_denied"):
        denied.append("teaching/lean")
        lines.append("讲法：你否认过这条倾向，已忽略。")
        refs.append(None)
    elif tv.get("lean"):
        o = tv.get("outcome") or {}
        hi = tv["lean"]
        others = [t for t in o if t != hi]
        cmp_txt = "、".join(
            f"{TEACHING_LABELS.get(t, t)} {o[t].get('weighted_mean')}" for t in others)
        recent = tv.get("recent") or {}
        recent_txt = "／".join(
            f"{TEACHING_LABELS.get(t, t)} {n} 次" for t, n in sorted(recent.items())) or "近 21 天无评分"
        lines.append(f"讲法：最近更吃「{TEACHING_LABELS.get(hi, hi)}」档"
                     f"（加权均分 {o[hi].get('weighted_mean')} vs {cmp_txt}；"
                     f"近 21 天：{recent_txt}）。依据：{tv.get('lean_basis', '')}")
        refs.append("teaching/lean")
    else:
        lines.append("讲法：还没有足够的评分差异，不预设倾向（冷启动守卫）。")
        refs.append(None)

    fv = (prefs.get("followup_direction") or {}).get("value") or {}
    counts = fv.get("counts") or {}
    denied_dirs = set(fv.get("denied_keys") or [])
    visible = {d: n for d, n in counts.items() if d not in denied_dirs}
    if visible:
        top = sorted(visible.items(), key=lambda kv: -kv[1])[:2]
        dir_labels = {"code": "代码", "why_proof": "原理/证明", "example": "例子",
                      "compare": "对比", "boundary": "适用条件"}
        names = "、".join(dir_labels.get(d, d) for d, _ in top)
        promoted = fv.get("promoted") or []
        extra = "（跨 ≥3 章出现，已算稳定特征）" if any(d in promoted for d, _ in top) else ""
        lines.append(f"追问方向：更常问{names}类问题{extra}。")
        refs.append(None)  # 聚合行不可整行否认；单方向否认走数据侧
    for d in sorted(denied_dirs):
        denied.append(f"followup_direction/{d}")
        lines.append(f"追问方向「{d}」：你否认过，已忽略。")
        refs.append(None)

    syn = (prefs.get("synthesis") or {}).get("value") or {}
    if syn.get("lecture_generated"):
        lines.append(f"综合件：生成过 {syn['lecture_generated']} 次讲义。")
        refs.append("synthesis/lecture_generated")
    term = (prefs.get("terminology") or {}).get("value") or {}
    if term.get("term_friction"):
        lines.append(f"术语：原因栏提到术语 {term['term_friction']} 次。")
        refs.append("terminology/term_friction")
    rh = (prefs.get("rhythm") or {}).get("value") or {}
    if rh.get("n_sessions"):
        gap = rh.get("mean_gap_days")
        lines.append("节奏：共 "
                     f"{rh['n_sessions']} 次学习会话"
                     + (f"，平均间隔 {gap} 天。" if gap is not None else "。"))
        refs.append(None)
    mc = ((p.get("cognition") or {}).get("misconceptions") or {})
    if mc:
        n_sus = sum(1 for v in mc.values() if v.get("status") == "疑似")
        n_conf = sum(1 for v in mc.values() if v.get("status") == "已确认")
        lines.append(f"误解档案：疑似 {n_sus} 条、已确认 {n_conf} 条"
                     f"（每条都带对话原话依据，明细在 /api/profile 的 cognition.misconceptions）。")
        refs.append(None)
    lines.append("基线：" + (
        f"已攒 {b.get('n_sessions', 0)} 个会话，个人基线启用。"
        if b.get("policy") == "personal"
        else f"才 {b.get('n_sessions', 0)} 个会话，先用全局默认（攒够 {N_PERSONAL} 个换个人基线）。"))
    refs.append(None)

    return {"user_id": p.get("user_id"), "generated_at": _now(),
            "lines": lines, "refs": refs, "denied": denied,
            "hypotheses": p.get("display_hypotheses") or {"note": "无"}}


def profile_path(user_id: str = DEFAULT_USER) -> Path:
    return PROFILE_DIR / f"{user_id}.json"


def save_profile(p: dict, user_id: str = DEFAULT_USER) -> None:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    profile_path(user_id).write_text(
        json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")


def load_profile(user_id: str = DEFAULT_USER) -> dict | None:
    f = profile_path(user_id)
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def get_or_rebuild(user_id: str = DEFAULT_USER) -> dict:
    """读接口用：读画像，但每次都先对真相源重重建一遍——派生视图永不说谎。"""
    fresh = rebuild(user_id, save=True)
    return fresh
