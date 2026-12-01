# -*- coding: utf-8 -*-
"""题库英文版：界面语言是英文时，把题库内容也换成英文。

分工：
    中文原版 = platform/seed_paper.json（老师出题、开发调试看的都是这份，不翻译它）；
    英文覆盖层 = platform/bank_en.json（只放译文与标签，不动锚点/校验的判定参数）。

覆盖范围：
    questions   按 code（P1–P7）对应，写回 title / statement / delivery / requirements /
                solution / design，以及锚点与三步校验的 label、hint、title、prompt、输入标签；
    assignments 按 id，写回 title / description；
    nodes       按知识图谱里的 node id，给节点标题（chapters 读取时用）。

安全规则：只改写“服务器上还是中文原样”的行；老师手工改过的行跳过，重启不会覆盖。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_DATA = json.loads((_HERE / "bank_en.json").read_text(encoding="utf-8"))

QUESTIONS: dict = _DATA.get("questions") or {}
ASSIGNMENTS: dict = _DATA.get("assignments") or {}
NODES: dict = _DATA.get("nodes") or {}

# bank_en 的 key 仍是旧编号 P1–P7；数据库在 2026-11-25 已改成 L01-P1 等。
CODE_ALIASES = {"P1": "L01-P1", "P2": "L01-P2", "P3": "L01-P3", "P4": "L02-P1",
                "P5": "L03-P1", "P6": "L03-P2", "P7": "L01-P4"}


def question(code: str):
    """英文版的一道题（P1–P7）；没有就返回 None。"""
    return QUESTIONS.get((code or "").strip().upper())


def assignment(aid: str):
    return ASSIGNMENTS.get(aid or "")


def node_title(node_id: str):
    """知识点的英文标题；没有译文返回 None（调用方沿用中文）。"""
    return NODES.get(node_id or "")


def _seed_meta(store_mod):
    try:
        paper = json.loads(store_mod.SEED.read_text(encoding="utf-8"))
    except Exception:
        return {}, {}
    qs = {q.get("code"): (q.get("title"), q.get("statement") or "", q.get("solution") or "",
                          q.get("anchors") or [], q.get("checks") or [])
          for q in paper.get("questions", [])}
    asg = {a.get("id"): a.get("title") for a in paper.get("assignments", [])}
    return qs, asg


def apply_to_db(store_mod=None, force: bool = False) -> dict:
    """把英文版写进数据库（幂等）。返回一份报告，方便部署后核对。

    force=True 时无视“是不是中文原样”直接覆盖——改译文时用，会盖掉老师的手工修改。
    """
    if store_mod is None:
        import store as store_mod      # noqa: PLC0415
    import pipeline as pipe            # noqa: PLC0415

    report = {"questions": [], "assignments": [], "skipped": [], "missing": []}
    seed_q, seed_a = _seed_meta(store_mod)
    c = store_mod._conn()
    try:
        now = time.time()
        for key, en in QUESTIONS.items():
            code = key
            row = c.execute("SELECT * FROM questions WHERE code=?", (code,)).fetchone()
            if not row:
                code = CODE_ALIASES.get(key, key)
                row = c.execute("SELECT * FROM questions WHERE code=?", (code,)).fetchone()
            if not row:
                report["missing"].append(key)
                continue
            cn = seed_q.get(code)
            # Only translate rows that are still exactly the Chinese seed question,
            # including its anchors/checks; never overwrite teacher edits.
            if not force and cn:
                try:
                    row_anchors = json.loads(row["anchors"] or "[]")
                    row_checks = json.loads(row["checks"] or "[]")
                except (TypeError, ValueError):
                    row_anchors = row_checks = None
                if (row["title"] != cn[0] or row["statement"] != cn[1]
                        or row["solution"] != cn[2]
                        or row_anchors != cn[3] or row_checks != cn[4]):
                    report["skipped"].append(code)
                    continue

            anchors = json.loads(row["anchors"] or "[]")
            for a in anchors:
                want = next((x for x in en.get("anchors") or [] if x.get("key") == a.get("key")), None)
                if want:
                    if want.get("label"):
                        a["label"] = want["label"]
                    if want.get("hint"):
                        a["hint"] = want["hint"]
                    if want.get("labels") and "labels" in a:
                        a["labels"] = want["labels"]
                    over = want.get("validator_params") or {}
                    if over and isinstance(a.get("validator"), dict):
                        a["validator"]["params"] = {**(a["validator"].get("params") or {}), **over}

            checks = json.loads(row["checks"] or "[]")
            for ch in checks:
                want = next((x for x in en.get("checks") or [] if x.get("id") == ch.get("id")), None)
                if not want:
                    continue
                if want.get("title"):
                    ch["title"] = want["title"]
                if want.get("prompt"):
                    ch["prompt"] = want["prompt"]
                labels = want.get("input_labels") or {}
                for inp in ch.get("inputs") or []:
                    if inp.get("key") in labels:
                        inp["label"] = labels[inp["key"]]

            sha = pipe.content_sha({"statement": en.get("statement"),
                                    "solution": en.get("solution"),
                                    "anchors": anchors, "checks": checks})
            c.execute(
                "UPDATE questions SET title=?, statement=?, delivery=?, requirements=?, solution=?,"
                " design=?, anchors=?, checks=?, content_sha=?, updated_at=? WHERE id=?",
                (en.get("title") or row["title"], en.get("statement") or row["statement"],
                 en.get("delivery") or row["delivery"],
                 json.dumps(en.get("grading") or [], ensure_ascii=False),
                 en.get("solution") or row["solution"],
                 json.dumps(en.get("design") or {}, ensure_ascii=False),
                 json.dumps(anchors, ensure_ascii=False),
                 json.dumps(checks, ensure_ascii=False), sha, now, row["id"]))
            report["questions"].append(code)

        for aid, en in ASSIGNMENTS.items():
            row = c.execute("SELECT title FROM assignments WHERE id=?", (aid,)).fetchone()
            if not row:
                report["missing"].append(aid)
                continue
            cn_title = seed_a.get(aid)
            if not force and cn_title and row["title"] != cn_title:
                report["skipped"].append(aid)
                continue
            c.execute("UPDATE assignments SET title=?, description=? WHERE id=?",
                      (en.get("title") or row["title"], en.get("description") or "", aid))
            report["assignments"].append(aid)

        c.commit()
    finally:
        c.close()
    return report
