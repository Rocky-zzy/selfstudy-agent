# -*- coding: utf-8 -*-
r"""阶段三学生画像 —— M0 骨架：存储 + 硬信号通道（纯规则，零 LLM）。

依据与边界（先读，设计单一来源：`docs/20_阶段三深度学生画像_文献综合与提案.md` v3）：
- **画像 = 派生视图**（`docs/19` 记忆库架构）：唯一真相源是 S1（data/sessions/）
  与 S2（ratings.jsonl）。本模块随时可以从两个原始存储**全量重建**，且重建必须幂等
  ——画像文件里只有"状态 + 证据指针"，没有对话原文，删掉画像文件零损失。
- **只做硬信号通道**（规则读结构化字段）；LLM 软通道是 M1（`docs/20` §3.3），
  本模块不 import 任何模型调用。
- **M0 阶段画像对生成零影响**（`docs/00` 步骤 8）：标杆锚定（`docs/20` §7.2）的
  消费机制=基准+有界偏移，先设计、后接通、再实测；画像现在只记录。
- 层次模型（`docs/20` §7.1）：每个条目带 `scope`（global/section/node）与 `level`
  （deep/mid/shallow）。M0 只按条目族写出生层次；晋升/过期逻辑 M1 实现。
- 冷启动守卫（`docs/00` M5 同族）：会话数 < N_PERSONAL 时 baseline.policy="global"，
  不下任何个人结论——"先用全局、边用边攒、攒够换个人"。
- smoke 行（reason/question 含 "[smoke test]"）与 `policy.load_history` 同一过滤，
  自检记录永不进画像。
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

PROFILE_VERSION = 1
DEFAULT_USER = "default"   # 内测期单用户
N_PERSONAL = 3             # 攒够 N 个会话才切个人基线（学姐判词）

# P2 追问方向的关键词规则（v0 硬通道；多标签：一问可同时命中多个方向）。
# 层次：这是 L-深（个性层）的分布，不做类型标签——只计数（docs/20 §7.1）。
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
    """画像 schema：四区块（docs/20 §3.0）+ baseline。全部可从 S1/S2 重建。"""
    return {
        "profile_version": PROFILE_VERSION,
        "user_id": user_id,
        "updated_at": None,
        # —— C 偏好档案（阶段三核心，docs/20 §3.3）——
        "preferences": {
            # P1 讲法：讲法档位选择分布（S2）。level=mid，scope=global
            "teaching": _family("mid", "global"),
            # P2 追问方向：多标签计数分布（S1 问型）。level=deep（个性层），只计数不做类型标签
            "followup_direction": _family("deep", "global"),
            # P3 综合件：讲义/综合件的生成与接受（S2 condition=lecture）
            "synthesis": _family("mid", "global"),
            # P4 术语：原因栏术语阻力信号（S2 reason）
            "terminology": _family("mid", "global"),
            # P5 节奏：会话频率与间隔（S1 created 时间戳）
            "rhythm": _family("mid", "global"),
        },
        # —— A 认知状态（docs/20 §3.1）：M0 只有节级接触假设；
        #     节点级假设与误解档案（268 条易错点）是 M2 的管道，留空位 ——
        "cognition": {
            "sections": {},       # {lecture: {hypothesis, confidence, evidence, updated_at}}
            "nodes": {},          # M2：节点级掌握假设
            "misconceptions": {},  # M2：误解档案（未触发/疑似/已确认）
        },
        # —— B 过程/策略状态（docs/20 §3.2）——
        "process": {
            "question_types": {},  # {new/confusion/followup: n}（与策略层同一规则源）
            "help_seeking": {},    # M1：Aleven 求助编码
        },
        # —— D 元认知状态（docs/20 §3.4）：M3 的内容，留空位 ——
        "metacognition": {
            "calibration_pairs": [],  # M3：评分 vs 后续行为配对
            "olm_corrections": [],    # M1 起：用户对画像的纠正（最高价值数据）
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


def rebuild(user_id: str = DEFAULT_USER,
            sessions_dir: Path = SESSIONS_DIR,
            ratings_path: Path = RATINGS_PATH,
            save: bool = True) -> dict:
    """从 S1+S2 全量重建画像（幂等：同一份原始数据结果逐字段一致）。

    save=False 供 smoke 在临时目录上做单元断言，不落盘。
    """
    p = default_profile(user_id)
    prefs = p["preferences"]
    now = _now()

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
            for t in turns:
                q = t.get("question") or ""
                qt = _classify_question(q, t.get("teaching") or "")
                qtypes[qt] = qtypes.get(qt, 0) + 1
                ptr = _ptr_s1(s.get("session_id") or f.stem, t.get("turn_id") or "")
                s_evidence.append(ptr)
                if qt == "confusion":
                    has_confusion = True
                # P2 追问方向（多标签）
                for d in _directions(q):
                    fam = prefs["followup_direction"]
                    fam["value"][d] = fam["value"].get(d, 0) + 1
                    fam["evidence"].append(ptr)
                if isinstance(t.get("score"), int) and t["score"] >= 4:
                    has_good_self_score = True

            # 节级接触假设（A 层 v0；节点级归属是 M2 的管道）
            if lec:
                hyp = ("证据提示困惑" if has_confusion
                       else ("自评支持理解" if has_good_self_score else "接触未反应"))
                p["cognition"]["sections"][lec] = {
                    "hypothesis": hyp, "confidence": 0.3,
                    "evidence": s_evidence, "updated_at": now,
                }

    # ---- S2：评分事件 → 讲法分布 / 综合件 / 术语 / 分数分布 ----
    score_dist: dict[str, int] = {}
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
            teaching = r.get("teaching")
            if teaching in ("brief", "detailed", "followup"):
                fam = prefs["teaching"]
                fam["value"][teaching] = fam["value"].get(teaching, 0) + 1
                fam["evidence"].append(ptr)
            if r.get("condition") == "lecture":
                fam = prefs["synthesis"]
                fam["value"]["lecture_generated"] = fam["value"].get("lecture_generated", 0) + 1
                fam["evidence"].append(ptr)
            reason = r.get("reason") or ""
            if any(k in reason for k in TERM_KW):
                fam = prefs["terminology"]
                fam["value"]["term_friction"] = fam["value"].get("term_friction", 0) + 1
                fam["evidence"].append(ptr)
            if isinstance(r.get("score"), int):
                score_dist[str(r["score"])] = score_dist.get(str(r["score"]), 0) + 1

    # ---- 节奏与基线 ----
    if created_ts:
        created_ts.sort()
        gaps = []
        for a, b in zip(created_ts, created_ts[1:]):
            try:
                d = (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 86400
                gaps.append(d)
            except ValueError:
                pass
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

    for fam in prefs.values():
        if fam["value"]:
            fam["updated_at"] = now
            fam["confidence"] = 0.3  # v0 硬通道：计数存在但未经双通道互证（M1 升级口径）
    p["process"]["question_types"] = qtypes
    p["updated_at"] = now

    if save:
        save_profile(p, user_id)
    return p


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
    """读接口用：有画像读画像（但若真相源比画像新，仍以重建为准——派生视图永不说谎）。"""
    p = load_profile(user_id)
    if p is None:
        return rebuild(user_id)
    fresh = rebuild(user_id, save=False)
    save_profile(fresh, user_id)
    return fresh
