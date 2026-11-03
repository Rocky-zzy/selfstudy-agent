# -*- coding: utf-8 -*-
"""产线产物的人审：读 data/gen_out/*.json，给审阅人一个"不用自己算"的页面。

原则：所有能算的都已经算过（参考值、判定结论、抽样通过率、改一个数还过不过），
审阅人只做判断：标签和判定是不是同一件事、题面和解答有没有答非所问。
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import similarity
import store
import validators

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "gen_out"

# 这些校验器要靠同题其它空的值，单独抽样没意义
CONTEXT_ONLY = {"linear_combo", "pair_difference", "closest_point_witness",
                "residual_check", "quadratic_form_norm"}


def _read(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _fmt(ts) -> str:
    import datetime
    try:
        return datetime.datetime.fromtimestamp(float(ts)).strftime("%m-%d %H:%M")
    except Exception:
        return ""


def duplicated(statement: str, threshold: float = 0.6) -> bool:
    nb = similarity.nearest(statement, similarity.bank_statements(store.DB))
    return bool(nb and nb["score"] >= threshold)


def _machine_ok(d: dict) -> bool:
    """产线 v1 的产物 + 所有闸门都过，才配进人审。"""
    gates = d.get("gates") or []
    return bool(gates) and any(g[0] == "A 正确性" for g in gates) and all(g[1] for g in gates)


def list_artifacts() -> dict:
    items = []
    hidden = 0
    for p in sorted(OUT.glob("*.json")):
        d = _read(p)
        if not d or "question" not in d:
            continue
        q = d.get("question") or {}
        if not _machine_ok(d) or duplicated(q.get("statement") or ""):
            hidden += 1
            continue
        rv = d.get("review") or {}
        items.append({
            "name": p.stem,
            "ts": d.get("ts") or 0,
            "ts_fmt": _fmt(d.get("ts") or 0),
            "title": q.get("title") or "（无标题）",
            "intent": (d.get("input") or {}).get("intent") or "",
            "status": rv.get("status") or "",
            "imported": (d.get("imported") or {}).get("qid") or "",
            "note": rv.get("note") or "",
            "gates_ok": all(g[1] for g in (d.get("gates") or [])),
            "n_anchor": len(q.get("anchors") or []),
            "n_check": len(q.get("checks") or []),
        })
    items.sort(key=lambda x: x["ts"], reverse=True)
    return {"items": items, "hidden": hidden}


def load(name: str) -> dict | None:
    p = OUT / (name + ".json")
    return _read(p) if p.exists() else None


def import_artifact(name: str) -> dict:
    """把审过的产物写进题库（status=draft）。幂等：已经入过就返回原来的 qid。"""
    d = load(name)
    if not d:
        return {"ok": False, "error": "产物不存在"}
    done = (d.get("imported") or {}).get("qid")
    if done:
        return {"ok": True, "qid": done, "already": True}
    q = d.get("question") or {}
    reqs = [r.get("text") if isinstance(r, dict) else str(r) for r in (q.get("requirements") or [])]
    maps = [(r.get("text"), r.get("maps_to")) for r in (q.get("requirements") or []) if isinstance(r, dict)]
    meta = q.get("meta") or {}
    design = {
        "brief": q.get("brief"),
        "nodes": meta.get("nodes"),
        "difficulty": meta.get("difficulty"),
        "maps_to": maps,
        "artifact": name,
        "gates": d.get("gates"),
    }
    qid = store.create(
        chapter=meta.get("chapter") or (d.get("input") or {}).get("chapter") or "L01",
        title=q.get("title") or "(无标题)",
        statement=q.get("statement") or "",
        requirements=reqs,
        solution=q.get("solution") or "",
        design=design,
        source="pipeline",
        model="deepseek",
        status="draft",
        delivery=q.get("delivery") or "",
        anchors=q.get("anchors") or [],
        checks=q.get("checks") or [],
        ui=q.get("ui") or {},
        code=store.next_code("G"),
    )
    d["imported"] = {"qid": qid, "ts": __import__("time").time(), "artifact": name}
    (OUT / (name + ".json")).write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "qid": qid, "already": False}


def save_review(name: str, payload: dict) -> bool:
    p = OUT / (name + ".json")
    d = _read(p)
    if d is None:
        return False
    d["review"] = payload
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def _candidates(anchor: dict, n: int = 30, seed: int = 7) -> list:
    rng = random.Random(seed)
    t = anchor.get("type")
    out = []
    if t == "vector":
        d = int(anchor.get("dim") or 3)
        for _ in range(n):
            out.append([rng.randint(-3, 3) for _ in range(d)])
    elif t == "vectors":
        d = int(anchor.get("dim") or 3)
        k = int(anchor.get("min") or 2)
        for _ in range(n):
            out.append([[rng.randint(-3, 3) for _ in range(d)] for _ in range(k)])
    elif t == "matrix":
        r, c = int(anchor.get("rows") or 2), int(anchor.get("cols") or 2)
        for _ in range(n):
            out.append([[rng.randint(-3, 3) for _ in range(c)] for _ in range(r)])
    elif t == "number":
        for _ in range(n):
            out.append(round(rng.uniform(-2, 2), 2))
    elif t in ("numbers", "ints"):
        k = int(anchor.get("count") or 2)
        for _ in range(n):
            out.append([rng.randint(-3, 3) for _ in range(k)])
    return out


def probe(anchor: dict, n: int = 30) -> dict:
    """抽样：30 个随机值里判定通过几个；再把参考值改一个数，看还过不过。"""
    v = anchor.get("validator") or {}
    name = v.get("name")
    info = {"skipped": False, "n": 0, "passed": 0, "example": None, "mutated": None, "why": ""}
    if anchor.get("type") == "text" or name == "manual":
        info["skipped"] = True
        info["why"] = "文本/人工判定，机器抽不了样，只能人看"
        return info
    if name in CONTEXT_ONLY:
        info["skipped"] = True
        info["why"] = "依赖同题其它空，这里不抽"
        return info
    vals = _candidates(anchor, n)
    for x in vals:
        try:
            r = validators.check(v, x, {})
        except Exception:
            continue
        info["n"] += 1
        if r.get("ok") is True:
            info["passed"] += 1
        elif info["example"] is None:
            info["example"] = {"value": x, "detail": (r.get("detail") or "")[:60]}
    # 改一个数：参考值 +1 还能过吗
    ref = anchor.get("reference")
    if isinstance(ref, list) and ref and isinstance(ref[0], (int, float)):
        mut = list(ref)
        mut[0] = mut[0] + 1
        try:
            r = validators.check(v, mut, {})
            info["mutated"] = {"value": mut, "ok": r.get("ok"), "detail": (r.get("detail") or "")[:60]}
        except Exception:
            pass
    return info


def analyze(d: dict) -> dict:
    q = d.get("question") or {}
    anchors = []
    for a in q.get("anchors") or []:
        v = a.get("validator") or {}
        try:
            r = validators.check(v, a.get("reference"), {a2.get("key"): a2.get("reference")
                                                         for a2 in (q.get("anchors") or [])})
        except Exception as exc:
            r = {"ok": False, "detail": str(exc)}
        anchors.append({
            "key": a.get("key"), "type": a.get("type"), "label": a.get("label"),
            "hint": a.get("hint"), "reference": a.get("reference"),
            "validator": v.get("name"), "params": json.dumps(v.get("params") or {}, ensure_ascii=False),
            "ok": r.get("ok"), "detail": r.get("detail", ""),
            "probe": probe(a),
        })
    checks = []
    for c in q.get("checks") or []:
        v = c.get("evaluator") or {}
        key = ((c.get("inputs") or [{}])[0]).get("key")
        ref_in = (c.get("reference_inputs") or {}).get(key)
        try:
            r = validators.check(v, ref_in, {a["key"]: a["reference"] for a in anchors})
        except Exception as exc:
            r = {"ok": False, "detail": str(exc)}
        checks.append({"id": c.get("id"), "title": c.get("title"), "prompt": c.get("prompt"),
                       "inputs": json.dumps(c.get("inputs") or [], ensure_ascii=False),
                       "evaluator": v.get("name"), "params": json.dumps(v.get("params") or {}, ensure_ascii=False),
                       "ok": r.get("ok"), "detail": r.get("detail", "")})
    nb = similarity.nearest(q.get("statement") or "", similarity.bank_statements(store.DB))
    return {"question": q, "anchors": anchors, "checks": checks,
            "gates": d.get("gates") or [], "input": d.get("input") or {},
            "review": d.get("review") or {}, "name": d.get("_name") or "",
            "nearest": nb, "machine_ok": _machine_ok(d), "imported": d.get("imported") or {}}
