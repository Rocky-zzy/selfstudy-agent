# -*- coding: utf-8 -*-
"""出题产线 v1：**分步生成、每步过闸门**（不落库）。

步骤（前一步过不了就不进下一步）：
  A 题面 + 标准解答 + 可验证断言   → G0 正确性（断言机器验 + 干净度）
  B 锚点                          → G2 可判（validator 存在、参考值跑得通）
  C 三步校验                      → G5/G6 + 角度（不能和锚点同一个判定）
  D 评分依据 + 界面 + 元数据        → G1/G3/G4/G7
  E 全量闸门复检 → 存盘

用法：
  python scripts/gen_question.py --chapter L01 --nodes subspace,linear_combination \
      --intent "……"
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))

import ai_helper    # noqa: E402
import chapters     # noqa: E402
import similarity   # noqa: E402
import store        # noqa: E402
import validators   # noqa: E402

OUT = ROOT / "data" / "gen_out"
BLACKLIST = ["核", "秩", "零空间", "行空间", "列空间", "正交化", "投影公式",
             "特征值", "特征向量", "Gram", "Schmidt"]
DIRTY = ["等等", "算错了", "重新找", "刚才", "抱歉", "订正", "口误"]

CORE = """你是《人工智能中的数学》(Mathematics for AI) 课程的出题产线。课程覆盖线性代数与解析几何：
仿射空间、范数/内积/正定、投影、基与维数。
你每次只做被要求的那一步，不要提前设计别的部分。
只输出一个 JSON 对象：不要 markdown 代码块、不要任何解释文字。"""

CATALOG = """校验器目录（name: params）：
matvec {W, y, min?}         x 代入 Wx，与 y 比对
in_kernel {W, nonzero?, tol?} 向量满足 Wx=0
orthonormal {count?, dim?, orthogonal_to?} 两两正交、单位长
projection_check {B, x}     p 是否等于 B(BᵀB)⁻¹Bᵀx
residual_check {B, x, projection_key}  r = x − p 且 Bᵀr = 0
matrix_equal {expected}     矩阵逐项相等
path_compare {A, A_hat, nonzero_z?}  [z, 路径一, 路径二]
number_in_range {min?, max?, abs_lt?}
linear_combo {B, target_key}  λ 使 Bλ 等于某锚点
closest_point_witness {B, x, projection_key} 另取一点，验证不比 p 更近
pair_difference {source_key} 两个锚点向量之差
int_list_equal {values}
orthogonal_to {v, nonzero?}
in_span {basis}             向量是否在给定向量组张成里
quadratic_form {M, expect?} xᵀMx 是否等于期望值
positive_definite {}        对称矩阵是否正定
solution_dim {A, b, extra?} 线性方程组解集维数（无解 −1）
text_contains {any_of}      文本含关键词（any_of 是二维数组）
manual {}                   只存档，教师复核（只能给 text 类型锚点用）"""


def ask(prompt: str, max_tokens: int = 2600) -> str:
    payload = {"model": ai_helper.MODEL, "temperature": 0.3, "max_tokens": max_tokens,
               "messages": [{"role": "system", "content": CORE},
                            {"role": "user", "content": prompt}]}
    data = ai_helper._post(payload, timeout=180)
    return data["choices"][0]["message"]["content"]


def jparse(text: str) -> dict:
    t = text.strip().strip("'").strip()
    if "{" in t:
        t = t[t.index("{"): t.rindex("}") + 1]
    return json.loads(t)


def say(msg: str) -> None:
    print("  " + msg, flush=True)


# ---------------------------------------------------------------- A 题面+解答
def stage_draft(chapter: str, nodes: list[str], intent: str, node_titles: dict) -> dict:
    base = (f"章节：{chapter}\n知识点：\n"
            + "\n".join(f"- {n}（{node_titles[n]}）" for n in nodes)
            + f"\n\n老师想要什么：{intent}\n\n"
            "先只产出【题面 + 标准解答 + 可机器验证的断言】，不要设计锚点、校验、界面。\n"
            "JSON 结构：\n"
            '{"brief": {"scenario": "...", "deliverable": "...", "points": ["..."], "forbidden": ["..."], "risks": ["..."]},\n'
            ' "title": "...", "statement": "...", "delivery": "...", "solution": "...",\n'
            ' "solution_claims": [{"text": "解答里的原话", "validator": {"name": "...", "params": {}},\n'
            '                      "input": <喂给校验器的值>, "expect": true}]}\n\n'
            "硬规则：\n"
            "- 题面 markdown + LaTeX（行内 $...$，独立 $$...$$），80–600 字，不出现连续小问；\n"
            "- **标准解答必须是最终稿**：分步、结论明确，不许出现「等等 / 算错了 / 重新找」这类草稿痕迹；\n"
            "- 解答里每一个具体数值断言（反例、维数、某个点是否满足条件）都要写进 solution_claims，至少 3 条；\n"
            "- claims 的 text 从解答原话里摘；否定性断言用 \"expect\": false；\n"
            "- 校验器只能从下面的目录里选：\n" + CATALOG)
    for i in range(3):
        q = jparse(ask(base))
        issues = check_draft(q)
        if not issues:
            return q
        say(f"A 轮 {i + 1} 没过：{issues[:3]}")
        base = base.split("\n\n【上一版的问题")[0] + (
            "\n\n【上一版的问题，逐条改掉，其余保持】\n" + "\n".join("- " + x for x in issues)
            + "\n\n上一版：\n" + json.dumps(q, ensure_ascii=False))
    return q


def check_draft(q: dict) -> list[str]:
    bad = []
    st = (q.get("statement") or "").strip()
    sol = q.get("solution") or ""
    if not (80 <= len(st) <= 600):
        bad.append(f"题面 {len(st)} 字（要 80–600）")
    import re as _re
    sub = [ln for ln in st.splitlines()
           if _re.match(r"^\s*(\d+[.、)]|[(（]\d+[)）]|[①②③④⑤])", ln)]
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
            r = validators.check(c.get("validator"), c.get("input"), {})
        except Exception as exc:
            bad.append(f"第 {i + 1} 条断言跑不通：{exc}")
            continue
        if bool(r.get("ok")) is not bool(c.get("expect", True)):
            bad.append(f"第 {i + 1} 条断言判错：{(c.get('text') or '')[:24]} → {r.get('detail')}")
    return bad


def critique(q: dict) -> list[str]:
    prompt = ("你是复核人。只检查**数学正确性与自洽性**，不评价风格。\n\n"
              f"题面：\n{q.get('statement')}\n\n标准解答：\n{q.get('solution')}\n\n"
              "逐条检查：每个具体数值、每个反例是否真的成立？推理有没有跳步、前后矛盾、条件用错？\n"
              '只输出 JSON：{"problems": ["..."]}，没有就给空数组。')
    try:
        probs = jparse(ask(prompt, 1200)).get("problems") or []
    except Exception:
        return []
    return [str(p)[:120] for p in probs][:5]


# ---------------------------------------------------------------- B 锚点
def stage_anchors(q: dict) -> list[dict]:
    base = ("下面是**已经通过正确性检查**的题目和标准解答。请只为它设计锚点（学生必须交出的具体对象）。\n\n"
            f"题面：\n{q.get('statement')}\n\n标准解答：\n{q.get('solution')}\n\n"
            '输出 JSON：{"anchors": [{"key": "k1", "type": "vectors|vector|matrix|number|numbers|ints|text",'
            ' "label": "...", "hint": "...", "dim": 3, "min": 2, "max": 4,'
            ' "validator": {"name": "...", "params": {}}, "reference": <能通过的值>}]}\n\n'
            "硬规则：\n"
            "- 1–4 条；每条只放一个学生必须交出的对象；label 用**题面语言**，禁止方法名"
            "（核、秩、零空间、行空间、列空间、正交化、投影公式、特征值、特征向量、Gram、Schmidt）；\n"
            "- input 的 hint 只说填什么，不说怎么算；\n"
            "- validator 只能从目录里选，reference 必须真的能通过它（自己先代进去算一遍）；\n"
            "- text 类型的锚点只能用 manual；\n" + CATALOG)
    for i in range(3):
        anchors = jparse(ask(base)).get("anchors") or []
        issues = check_anchors(anchors)
        if not issues:
            return anchors
        say(f"B 轮 {i + 1} 没过：{issues[:3]}")
        base = base.split("\n\n【上一版的问题")[0] + (
            "\n\n【上一版的问题，逐条改掉】\n" + "\n".join("- " + x for x in issues)
            + "\n\n上一版：\n" + json.dumps(anchors, ensure_ascii=False))
    return anchors


def check_anchors(anchors: list[dict]) -> list[str]:
    bad = []
    if not (1 <= len(anchors) <= 4):
        bad.append(f"锚点 {len(anchors)} 条（要 1–4）")
    ctx = {a.get("key"): a.get("reference") for a in anchors}
    for a in anchors:
        v = a.get("validator") or {}
        for w in BLACKLIST:
            if w in (a.get("label") or ""):
                bad.append(f"{a.get('key')} 的 label 含方法名「{w}」")
        try:
            validators.validate_spec(v)
        except Exception as exc:
            bad.append(f"{a.get('key')}: {exc}")
            continue
        if a.get("type") == "text" and v.get("name") != "manual":
            bad.append(f"{a.get('key')} 是 text，只能用 manual")
        try:
            r = validators.check(v, a.get("reference"), ctx)
        except Exception as exc:
            bad.append(f"{a.get('key')} 参考值跑不通：{exc}")
            continue
        if r.get("ok") is not True and not (v.get("name") == "manual" and r.get("ok") is None):
            bad.append(f"{a.get('key')} 参考值没过（{r.get('detail')}）")
    return bad


# ---------------------------------------------------------------- C 校验
def stage_checks(q: dict, anchors: list[dict]) -> list[dict]:
    base = ("下面是已经定稿的题目、标准解答和锚点。请为它设计**三步校验**（0–2 条）。\n\n"
            f"题面：\n{q.get('statement')}\n\n标准解答：\n{q.get('solution')}\n\n"
            f"锚点：\n{json.dumps(anchors, ensure_ascii=False)}\n\n"
            '输出 JSON：{"checks": [{"id": "c1", "kind": "substitute|cross_path|property|precondition",'
            ' "title": "...", "prompt": "...", "inputs": [{"key": "q", "type": "vector", "dim": 3, "label": "q"}],'
            ' "evaluator": {"name": "...", "params": {}}, "reference_inputs": {"q": [...]}}]}\n\n'
            "硬规则（不满足就不配，宁可 0 条）：\n"
            "1) 必须验证**另一个 claim**（最小性、唯一性、反例存在……）；只是把锚点的对象换个方式再算一遍的，不要；\n"
            "2) prompt 只说「验证什么」，不说为什么、不说怎么算；\n"
            "3) 每条只能有 1 个 input；reference_inputs 必须能通过 evaluator；\n"
            "4) evaluator 的 name+params 不能和任何一条锚点完全相同；\n"
            "5) text 类型不做校验；\n" + CATALOG)
    for i in range(3):
        checks = jparse(ask(base)).get("checks") or []
        issues = check_checks(checks, anchors)
        if not issues:
            return checks
        say(f"C 轮 {i + 1} 没过：{issues[:3]}")
        base = base.split("\n\n【上一版的问题")[0] + (
            "\n\n【上一版的问题，逐条改掉】\n" + "\n".join("- " + x for x in issues)
            + "\n\n上一版：\n" + json.dumps(checks, ensure_ascii=False))
    return checks


def check_checks(checks: list[dict], anchors: list[dict]) -> list[str]:
    bad = []
    ctx = {a.get("key"): a.get("reference") for a in anchors}
    anchor_sigs = {json.dumps(a.get("validator"), ensure_ascii=False, sort_keys=True) for a in anchors}
    if len(checks) > 2:
        bad.append(f"校验 {len(checks)} 条（要 ≤2）")
    for c in checks:
        for f in ("id", "kind", "title", "prompt", "inputs", "evaluator"):
            if not c.get(f):
                bad.append(f"{c.get('id') or '?'} 缺 {f}")
        ins = c.get("inputs") or []
        if len(ins) != 1:
            bad.append(f"{c.get('id')} 有 {len(ins)} 个输入（只支持 1 个）")
            continue
        v = c.get("evaluator") or {}
        if json.dumps(v, ensure_ascii=False, sort_keys=True) in anchor_sigs:
            bad.append(f"{c.get('id')} 的判定和某条锚点完全一样（同角度）")
        try:
            validators.validate_spec(v)
            r = validators.check(v, (c.get("reference_inputs") or {}).get(ins[0].get("key")), ctx)
        except Exception as exc:
            bad.append(f"{c.get('id')} 跑不通：{exc}")
            continue
        if r.get("ok") is not True:
            bad.append(f"{c.get('id')} 参考输入没过（{r.get('detail')}）")
    return bad


# ---------------------------------------------------------------- D 评分/界面
def stage_meta(q: dict, anchors: list[dict], checks: list[dict], chapter: str, nodes: list[str]) -> dict:
    base = ("题目已定稿。请补齐评分依据、作答界面配置和元数据。\n\n"
            f"题面：\n{q.get('statement')}\n\n锚点：\n{json.dumps(anchors, ensure_ascii=False)}\n"
            f"校验：\n{json.dumps(checks, ensure_ascii=False)}\n\n"
            '输出 JSON：{"requirements": [{"text": "...", "maps_to": "k1"}],'
            ' "ui": {"hint": "一句话，不说方法"}, "meta": {"chapter": "L01", "nodes": ["..."], "difficulty": "basic"}}\n'
            "规则：评分依据 3–5 条，每条 maps_to 必须是某个锚点 key 或校验 id；ui.hint 只提示填什么。")
    for i in range(3):
        got = jparse(ask(base, 1200))
        issues = check_meta(got, anchors, checks, chapter, nodes)
        if not issues:
            return got
        say(f"D 轮 {i + 1} 没过：{issues[:3]}")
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
            bad.append(f"第 {i + 1} 条映射到 {(r or {}).get('maps_to')!r} 不存在")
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


# ---------------------------------------------------------------- E 总闸门
def final_gates(q: dict, chapter: str, nodes: list[str]) -> list[tuple[str, bool, str]]:
    out = []
    out.append(("A 正确性", not check_draft(q), "；".join(check_draft(q))))
    out.append(("B 锚点", not check_anchors(q.get("anchors") or []),
                "；".join(check_anchors(q.get("anchors") or []))))
    out.append(("C 校验", not check_checks(q.get("checks") or [], q.get("anchors") or []),
                "；".join(check_checks(q.get("checks") or [], q.get("anchors") or []))))
    out.append(("D 评分/界面", not check_meta(q, q.get("anchors") or [], q.get("checks") or [],
                                              chapter, nodes),
                "；".join(check_meta(q, q.get("anchors") or [], q.get("checks") or [], chapter, nodes))))
    st = q.get("statement") or ""
    leaks = [w for w in ("先求", "先算", "第一步") if w in st]
    out.append(("E 不泄题", not leaks, "、".join(leaks)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", required=True)
    ap.add_argument("--nodes", required=True)
    ap.add_argument("--intent", required=True)
    args = ap.parse_args()

    ch = chapters.get(args.chapter)
    if not ch:
        print("章节不存在:", args.chapter)
        return 2
    nodes = [n.strip() for n in args.nodes.split(",") if n.strip()]
    known = {n["id"]: n for n in ch.get("nodes") or []}
    missing = [n for n in nodes if n not in known]
    if missing:
        print("知识点不存在:", missing, "可选:", list(known)[:12])
        return 2
    titles = {n: known[n]["title"] for n in nodes}

    t0 = time.time()
    def stop(stage: str, issues: list[str]) -> int:
        print(f"\n【停在 {stage}】{len(issues)} 条没过：")
        for x in issues[:6]:
            print("  - " + x)
        print("\n这一版不入库、也不算完成；请按上面几条重跑，或人工介入。")
        return 1

    print("A 出题面与解答…")
    q = stage_draft(args.chapter, nodes, args.intent, titles)
    bad = check_draft(q)
    if bad:
        return stop("A 正确性", bad)
    print("  A 通过，进入复核")
    probs = []
    for k in range(3):
        probs = critique(q)
        if not probs:
            break
        say(f"复核第 {k + 1} 轮提了 {len(probs)} 条：{probs[0][:60]}")
        fix = ("复核人对下面这道题提了意见。请**改题面和/或解答与断言**，把问题真正解决掉。\n意见：\n"
               + "\n".join("- " + x for x in probs)
               + "\n\n题面：\n" + q.get("statement") + "\n\n解答：\n" + q.get("solution")
               + "\n\n断言：" + json.dumps(q.get("solution_claims"), ensure_ascii=False)
               + '\n\n只输出 JSON：{"statement": "...", "solution": "...", "solution_claims": [...]}')
        new = jparse(ask(fix))
        for k2 in ("statement", "solution", "solution_claims"):
            if new.get(k2):
                q[k2] = new[k2]
    if probs:
        return stop("A 复核", probs)
    bad = check_draft(q)
    if bad:
        return stop("A 正确性（复核后）", bad)

    print("B 设计锚点…")
    q["anchors"] = stage_anchors(q)
    bad = check_anchors(q["anchors"])
    if bad:
        return stop("B 锚点", bad)
    print("C 设计校验…")
    q["checks"] = stage_checks(q, q["anchors"])
    bad = check_checks(q["checks"], q["anchors"])
    if bad:
        return stop("C 校验", bad)
    print("D 评分依据与界面…")
    meta = stage_meta(q, q["anchors"], q["checks"], args.chapter, nodes)
    q["requirements"] = meta.get("requirements") or []
    q["ui"] = meta.get("ui") or {}
    q["meta"] = meta.get("meta") or {"chapter": args.chapter, "nodes": nodes, "difficulty": "basic"}

    gates = final_gates(q, args.chapter, nodes)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"staged_{time.strftime('%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"input": {"chapter": args.chapter, "nodes": nodes, "intent": args.intent},
                                "question": q, "gates": gates, "ts": time.time()},
                               ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== 总闸门 ===")
    for name, ok, detail in gates:
        print(("PASS " if ok else "FAIL ") + name + ("  " + detail if detail else ""))
    print(f"\n用时 {time.time() - t0:.1f}s，产物 {path}")
    print("\n=== 题面 ===\n" + (q.get("statement") or ""))
    print("\n=== 锚点 ===")
    for a in q.get("anchors") or []:
        print(f"- {a.get('key')} [{a.get('type')}] {a.get('label')}  ← {(a.get('validator') or {}).get('name')}")
    print("\n=== 校验 ===")
    for c in q.get("checks") or []:
        print(f"- {c.get('id')} {c.get('title')} / {c.get('prompt')}")
    return 0 if all(g[1] for g in gates) else 1


if __name__ == "__main__":
    raise SystemExit(main())
