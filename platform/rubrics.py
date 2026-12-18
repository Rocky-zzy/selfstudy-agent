# -*- coding: utf-8 -*-
"""固定评分表（rubric）的加载、校验和题目指纹匹配。

评分表是随代码打包的静态文件（默认 platform/grading_rubrics.json），不是运行数据库。
只按题目内容指纹匹配；同 code 但指纹不符时绝不套用旧表。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
DEFAULT_PATH = APP_DIR / "grading_rubrics.json"
BODY_POINTS = 3.0
ALLOWED_VERDICTS = ("correct", "partial", "wrong", "missing", "uncertain")
# Codex 的 seed 用这组字段做 canonical JSON 指纹；保留为默认，便于本地/部署版本匹配。
DEFAULT_FINGERPRINT_FIELDS = ("statement", "solution", "requirements", "anchors",
                              "checks", "anchor_points", "answer_points",
                              "interaction_points")

_CACHE: dict[str, tuple[tuple[int, int], dict]] = {}


class RubricError(ValueError):
    """评分表格式错误。启动/加载时直接报出来，不猜。"""


def path() -> Path:
    return Path(os.environ.get("MATH_RUBRIC_PATH") or DEFAULT_PATH)


def _norm_text(value) -> str:
    s = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    s = unicodedata.normalize("NFC", s)
    lines = [re.sub(r"[ \t\f\v]+", " ", line).strip() for line in s.split("\n")]
    return "\n".join(line for line in lines if line)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _add_variants(out: list[str], text: str) -> None:
    h = _sha(text)
    out.extend([h, "sha256:" + h, h[:16], "sha256:" + h[:16]])


def question_fingerprints(question: dict, fields: list[str] | None = None) -> set[str]:
    """题目内容指纹：与 Codex seed 的 implementation_contract 完全一致。

    sha256(json.dumps({k: question.get(k) for k in fingerprint_fields},
    ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    不做 code/title/content_sha 兜底，避免同题号旧表误套。
    """
    q = question or {}
    fields = list(fields or DEFAULT_FINGERPRINT_FIELDS)
    exact = {}
    for f in fields:
        v = q.get(f)
        # 题库读取时通常已是 list；若传入原始 JSON 字符串，按原值参与序列化。
        if isinstance(v, str) and f in ("requirements", "anchors", "checks"):
            try:
                v = json.loads(v)
            except Exception:
                pass
        exact[f] = v
    raw = json.dumps(exact, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {"sha256:" + _sha(raw), _sha(raw)}


def _fingerprint_values(raw) -> list[str]:
    out: list[str] = []

    def walk(x):
        if isinstance(x, str):
            if x.strip():
                out.append(x.strip())
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple, set)):
            for v in x:
                walk(v)

    walk(raw)
    return out


def _normalize_fp(value: str) -> str:
    s = str(value or "").strip().lower()
    if s.startswith("sha256:"):
        s = s[len("sha256:"):].strip()
    # 允许 "code:hash" / "variant:hash" 这类写法。
    if ":" in s:
        s = s.rsplit(":", 1)[1].strip()
    return s


def rubric_hash(rubric: dict, version: str = "") -> str:
    payload = {"version": version or "", "rubric": rubric or {}}
    return _sha(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")))[:32]


def _clean_id(value, what: str) -> str:
    s = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,40}", s):
        raise RubricError("%s 不是合法 id: %r" % (what, value))
    return s


def _clean_text(value, what: str) -> str:
    s = str(value or "").strip()
    if not s:
        raise RubricError("%s 不能为空" % what)
    return s


def _points(value, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RubricError("%s.points 必须是数字" % where)
    p = float(value)
    if p <= 0:
        raise RubricError("%s.points 必须大于 0" % where)
    return p


def validate(data: dict) -> dict:
    """严格校验评分表；错误带位置，避免带病上线。"""
    if not isinstance(data, dict):
        raise RubricError("评分表根节点必须是对象")
    version = str(data.get("version") or "").strip()
    if not version:
        raise RubricError("缺 version")
    policy = data.get("policy")
    if not isinstance(policy, dict):
        raise RubricError("policy 必须是对象")
    questions = data.get("questions")
    if not isinstance(questions, list) or not questions:
        raise RubricError("questions 必须是非空数组")

    seen_codes: set[str] = set()
    seen_bindings: set[tuple[str, str]] = set()
    for qi, q in enumerate(questions):
        where = "questions[%d]" % qi
        if not isinstance(q, dict):
            raise RubricError("%s 必须是对象" % where)
        code = _clean_text(q.get("code"), where + ".code")
        seen_codes.add(code)
        if not str(q.get("title") or "").strip():
            raise RubricError("%s.title 不能为空" % where)
        fps = _fingerprint_values(q.get("question_fingerprints"))
        if not fps:
            raise RubricError("%s.question_fingerprints 不能为空" % where)
        # 同一 code 可以有多版本（本地/部署）；同一指纹重复绑定才是错误。
        for fp in fps:
            bind = (code, _normalize_fp(fp))
            if bind in seen_bindings:
                raise RubricError("%s.question_fingerprints 重复绑定: %s" % (where, fp))
            seen_bindings.add(bind)

        items = q.get("answer_items")
        if not isinstance(items, list) or not items:
            raise RubricError("%s.answer_items 必须是非空数组" % where)
        ids: set[str] = set()
        total = 0.0
        for ii, it in enumerate(items):
            iw = "%s.answer_items[%d]" % (where, ii)
            if not isinstance(it, dict):
                raise RubricError("%s 必须是对象" % iw)
            iid = _clean_id(it.get("id"), iw + ".id")
            if iid in ids:
                raise RubricError("%s.answer_items id 重复: %s" % (where, iid))
            ids.add(iid)
            _clean_text(it.get("label"), iw + ".label")
            total += _points(it.get("points"), iw)
            _clean_text(it.get("correct"), iw + ".correct")
            _clean_text(it.get("partial"), iw + ".partial")
        if abs(total - BODY_POINTS) > 1e-6:
            raise RubricError("%s.answer_items points 合计应为 %s，实际 %s"
                              % (where, BODY_POINTS, round(total, 4)))

        anchors = q.get("manual_anchors")
        if anchors is None:
            anchors = []
        if not isinstance(anchors, list):
            raise RubricError("%s.manual_anchors 必须是数组" % where)
        for ai, an in enumerate(anchors):
            aw = "%s.manual_anchors[%d]" % (where, ai)
            if not isinstance(an, dict):
                raise RubricError("%s 必须是对象" % aw)
            key = _clean_id(an.get("key"), aw + ".key")
            if key in ids:
                raise RubricError("%s.id/key 与正文评分项重复: %s" % (where, key))
            ids.add(key)
            _clean_text(an.get("correct"), aw + ".correct")
            _clean_text(an.get("partial"), aw + ".partial")
    return data


def load(force: bool = False) -> dict:
    p = path()
    try:
        st = p.stat()
    except FileNotFoundError:
        raise RubricError("评分表文件不存在: %s" % p)
    key = str(p.resolve())
    stamp = (int(st.st_mtime_ns), int(st.st_size))
    if not force and key in _CACHE and _CACHE[key][0] == stamp:
        return _CACHE[key][1]
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RubricError("评分表 JSON 无法解析: %s" % exc)
    validate(data)
    _CACHE[key] = (stamp, data)
    return data


def partial_ratio(rubric: dict, policy: dict | None = None) -> float:
    """partial 的权重。默认 0.5；评分表 policy 可覆盖。"""
    for src in (rubric or {}, policy or {}):
        v = src.get("partial_ratio") if isinstance(src, dict) else None
        if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1:
            return float(v)
    return 0.5


def find_for_question(question: dict, data: dict | None = None) -> dict:
    """按完整内容指纹跨 code 匹配；code 只用于报错诊断。

    本地/部署题库存在同 code 不同题、不同 code 同题的情况，不能按 code 先筛。
    """
    try:
        data = data or load()
    except RubricError as exc:
        return {"ok": False, "reason": "rubric_unavailable", "detail": str(exc)}
    code = str((question or {}).get("code") or "").strip()
    candidates = question_fingerprints(question or {}, data.get("fingerprint_fields"))
    same_code = []
    for rubric in data.get("questions") or []:
        rcode = str(rubric.get("code") or "").strip()
        if rcode == code:
            same_code.append(rubric)
        fps = {_normalize_fp(x) for x in _fingerprint_values(rubric.get("question_fingerprints"))}
        hit = candidates & fps
        if hit:
            return {"ok": True, "rubric": rubric, "version": data.get("version") or "",
                    "policy": data.get("policy") or {},
                    "hash": rubric_hash(rubric, data.get("version") or ""),
                    "match": sorted(hit)[0]}
    if same_code:
        return {"ok": False, "reason": "rubric_version_mismatch",
                "detail": "题目 %s 的内容指纹与评分表不一致" % code}
    return {"ok": False, "reason": "no_rubric",
            "detail": "评分表没有题目 %s" % (code or "（无 code）")}


def find_for_fingerprint(fingerprint: str, data: dict | None = None) -> dict:
    """source 清单验收用：按单个完整 fingerprint 跨 code 精确匹配。"""
    try:
        data = data or load()
    except RubricError as exc:
        return {"ok": False, "reason": "rubric_unavailable", "detail": str(exc)}
    fp = _normalize_fp(fingerprint)
    if not fp:
        return {"ok": False, "reason": "no_rubric", "detail": "空 fingerprint"}
    for rubric in data.get("questions") or []:
        fps = {_normalize_fp(x) for x in _fingerprint_values(rubric.get("question_fingerprints"))}
        if fp in fps:
            return {"ok": True, "rubric": rubric, "version": data.get("version") or "",
                    "policy": data.get("policy") or {},
                    "hash": rubric_hash(rubric, data.get("version") or ""),
                    "match": fp}
    return {"ok": False, "reason": "no_rubric", "detail": "评分表没有指纹 %s" % fp[:16]}


def frozen(rubric: dict) -> dict:
    """只保留判分需要的字段，作为提交时冻结的副本。"""
    return {
        "id": rubric.get("id") or "",
        "code": rubric.get("code") or "",
        "title": rubric.get("title") or "",
        "answer_items": [
            {"id": x.get("id"), "label": x.get("label"), "points": float(x.get("points") or 0),
             "correct": x.get("correct") or "", "partial": x.get("partial") or ""}
            for x in (rubric.get("answer_items") or [])
        ],
        "manual_anchors": [
            {"key": x.get("key"), "correct": x.get("correct") or "",
             "partial": x.get("partial") or ""}
            for x in (rubric.get("manual_anchors") or [])
        ],
    }


def display_table(binding, english=False):
    """Translate only system-authored rubric copy, leaving the scoring binding intact."""
    rubric = (binding or {}).get("rubric") or {}
    if not english:
        return rubric
    try:
        translations = _english_copy()
    except (OSError, ValueError):
        return rubric
    result = dict(rubric)
    for group in ("answer_items", "manual_anchors"):
        result[group] = [
            {key: translations.get(value, value) if key in ("label", "correct", "partial")
             and isinstance(value, str) else value for key, value in row.items()}
            for row in rubric.get(group, [])
        ]
    return result


def display_label(value):
    try:
        return _english_copy().get(value, value)
    except (OSError, ValueError):
        return value


@lru_cache(maxsize=1)
def _english_copy():
    return json.loads((APP_DIR / "grading_rubrics_en.json").read_text(encoding="utf-8"))
