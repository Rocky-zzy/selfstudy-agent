# -*- coding: utf-8 -*-
"""建/校验 Math for AI（AIAA 2711）L01–L09 知识图。

唯一真相源：data/graph/mathforai_L0X.py（每讲一个模块，GRAPH = {...}）。
产物：
    data/graph/mathforai-L0X.json   平台 chapters.py 读的图
    docs/GRAPH_MATHFORAI.md         总览（表格 + 程序性节点步骤 + 关键证据）

校验（不通过拒绝写盘）：
  结构   id 规范化/唯一、type 合法、keywords/sources/section 齐备、
         prerequisites/contrast/broader 只能引用本讲节点、前置不成环、
         procedure 必须有 subgoals（concept 不许有）
  溯源   sources 页必须存在于知识库；evidence 必须逐字出现在指定页；
         subgoal 的 source_line 必须逐字出现在该节点的 sources 页里

用法：
    python scripts/build_math_graph.py --check
    python scripts/build_math_graph.py --build
    python scripts/build_math_graph.py --build l04 l05     # 只处理指定讲（仍全校验）
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GRAPH_DIR = ROOT / "data" / "graph"
KB = ROOT / "data" / "kb_mathforai" / "chunks.jsonl"
MANIFEST = ROOT / "data" / "kb_mathforai" / "manifest.json"
DOC = ROOT / "docs" / "GRAPH_MATHFORAI.md"
CROSS_MOD = GRAPH_DIR / "mathforai_cross.py"
CROSS_DOC = ROOT / "docs" / "GRAPH_CROSS.md"
CROSS_OUT = GRAPH_DIR / "mathforai-cross.json"

TYPE_CN = {
    "prerequisite": "前置", "application": "应用", "generalization": "推广",
    "special_case": "特例", "contrast": "对照", "analogy": "类比",
}

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def norm(s: str) -> str:
    """去掉空白并统一排版变体再比子串（理由同 legacy build_math_graph.norm）。"""
    s = s or ""
    for a, b in (("\ufb01", "fi"), ("\ufb02", "fl"), ("\ufb00", "ff"),
                 ("\ufb03", "ffi"), ("\ufb04", "ffl"),
                 ("\u2013", "-"), ("\u2014", "-"), ("\u2212", "-"),
                 ("\u2018", "'"), ("\u2019", "'"), ("\u201c", '"'), ("\u201d", '"'),
                 ("\u00a0", " "), ("\u03bb", "λ"), ("\u2192", "→"), ("\u21a6", "↦"),
                 ("\u27e8", "⟨"), ("\u27e9", "⟩"), ("\u2264", "≤"), ("\u2265", "≥"),
                 ("\u2208", "∈"), ("\u2286", "⊆"), ("\u2260", "≠"), ("\u00b7", "·"),
                 ("\u221a", "√"), ("\u03b8", "θ"), ("\u03c6", "φ"), ("\u03c0", "π")):
        s = s.replace(a, b)
    return re.sub(r"\s+", "", s)


def load_chunks() -> dict[str, dict]:
    out = {}
    for line in KB.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            out[r["chunk_id"]] = r
    return out


def load_graphs() -> list[dict]:
    graphs = []
    for p in sorted(GRAPH_DIR.glob("mathforai_L0[1-9].py")):
        spec = importlib.util.spec_from_file_location(f"g_{p.stem}", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        g = getattr(mod, "GRAPH", None)
        if not g:
            raise SystemExit(f"{p.name}：缺 GRAPH")
        graphs.append(g)
    return graphs


def validate(g: dict, chunks: dict[str, dict]) -> list[str]:
    bad: list[str] = []
    scope = g.get("scope", "?")
    nodes = g.get("nodes") or []
    if not nodes:
        return [f"{scope}：nodes 缺失或为空"]
    if not g.get("lecture_title"):
        bad.append(f"{scope}：缺 lecture_title")
    pgs = g.get("pages") or []
    prefix = scope.split("-")[-1].lower()
    want = sorted(k for k in chunks if k.startswith(prefix + "-p"))
    if pgs and want:
        if pgs[0] != int(want[0].rsplit("p", 1)[1]):
            bad.append(f"{scope}：pages 起点 {pgs[0]} 与知识库 {want[0]} 不符")
        if pgs[-1] != int(want[-1].rsplit("p", 1)[1]):
            bad.append(f"{scope}：pages 终点 {pgs[-1]} 与知识库 {want[-1]} 不符")

    ids = [n.get("id") for n in nodes]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        bad.append(f"{scope}：id 重复 {dup}")
    idset = set(ids)
    src_of = {}

    for n in nodes:
        nid = n.get("id")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", str(nid)):
            bad.append(f"{nid}：id 不是 snake_case")
        if not n.get("title"):
            bad.append(f"{nid}：缺 title")
        if not n.get("section"):
            bad.append(f"{nid}：缺 section（在课件里的位置，出题时要报给老师）")
        if n.get("type") not in ("concept", "procedure"):
            bad.append(f"{nid}：type={n.get('type')!r} 非法")
        if not n.get("keywords"):
            bad.append(f"{nid}：缺 keywords（没它就没法把提问匹配到节点）")
        if not n.get("misconceptions"):
            bad.append(f"{nid}：缺 misconceptions（出题要预埋的典型错误）")
        srcs = n.get("sources") or []
        if not srcs:
            bad.append(f"{nid}：缺 sources")
        for s in srcs:
            if s not in chunks:
                bad.append(f"{nid}：sources 里的 {s!r} 不在知识库里")
        src_of[nid] = srcs
        for key in ("prerequisites", "contrast"):
            for ref in n.get(key) or []:
                if ref not in idset:
                    bad.append(f"{nid}：{key} 引用了不存在的节点 {ref!r}")
                if ref == nid:
                    bad.append(f"{nid}：{key} 引用了自己")
        b = n.get("broader")
        if b and b not in idset:
            bad.append(f"{nid}：broader 引用了不存在的节点 {b!r}")
        subs = n.get("subgoals") or []
        if subs and n.get("type") != "procedure":
            bad.append(f"{nid}：concept 却有 subgoals（层次放错）")
        if n.get("type") == "procedure" and not subs:
            bad.append(f"{nid}：procedure 却没有 subgoals")
        for i, sg in enumerate(subs, 1):
            if not sg.get("label"):
                bad.append(f"{nid}：第 {i} 步缺 label")
            sl = sg.get("source_line") or ""
            if not sl:
                bad.append(f"{nid}：第 {i} 步缺 source_line")
                continue
            hay = "".join(norm(chunks.get(s, {}).get("text", "")) for s in srcs)
            if norm(sl) not in hay:
                bad.append(f"{nid}：第 {i} 步 source_line 在 sources 里找不到 —— "
                           f"不许凭印象写原文：{sl[:40]!r}")

    deps = {n["id"]: n.get("prerequisites") or [] for n in nodes}
    state: dict[str, int] = {}

    def dfs(u: str, path: list[str]) -> None:
        if state.get(u) == 1:
            bad.append("prerequisites 成环：" + " → ".join(path + [u]))
            return
        if state.get(u) == 2:
            return
        state[u] = 1
        for v in deps.get(u, []):
            dfs(v, path + [u])
        state[u] = 2

    for u in deps:
        dfs(u, [])

    for ev in g.get("evidence") or []:
        pid, q = ev.get("page"), ev.get("quote") or ""
        if pid not in chunks:
            bad.append(f"evidence 引用了不存在的页 {pid!r}")
            continue
        if norm(q) not in norm(chunks[pid]["text"]):
            bad.append(f"evidence 在 {pid} 里找不到：{q[:46]!r}")

    # 覆盖提示（不拦截）：本讲有页没被任何节点或 evidence 引用
    used = {s for srcs in src_of.values() for s in srcs}
    used |= {e.get("page") for e in g.get("evidence") or []}
    uncovered = [k for k in want if k not in used]
    if uncovered:
        print(f"  [i] {scope}：{len(uncovered)} 页未被节点引用 {uncovered[:6]}"
              + (" …" if len(uncovered) > 6 else ""))
    return bad


def summary(g: dict) -> str:
    types: dict[str, int] = {}
    for n in g["nodes"]:
        types[n["type"]] = types.get(n["type"], 0) + 1
    subs = sum(len(n.get("subgoals") or []) for n in g["nodes"])
    mis = sum(len(n.get("misconceptions") or []) for n in g["nodes"])
    return (f"{len(g['nodes'])} 节点（concept {types.get('concept', 0)} / "
            f"procedure {types.get('procedure', 0)}），子目标 {subs} 条，"
            f"易错点 {mis} 条，evidence {len(g.get('evidence') or [])} 条")


# ---------------- 跨讲层 ----------------

def load_cross() -> dict | None:
    if not CROSS_MOD.exists():
        return None
    spec = importlib.util.spec_from_file_location("cross", CROSS_MOD)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "CROSS", None)


def _node_index(graphs: list[dict]) -> dict[tuple[str, str], dict]:
    idx = {}
    for g in graphs:
        lec = g["scope"].split("-")[-1]
        for n in g["nodes"]:
            idx[(lec, n["id"])] = n
    return idx


def validate_cross(cross: dict, graphs: list[dict], chunks: dict[str, dict]) -> list[str]:
    bad: list[str] = []
    types = set(cross.get("edge_types") or {})
    if not types:
        bad.append("cross：缺 edge_types（边的类型表）")
    idx = _node_index(graphs)
    edges = cross.get("edges") or []
    if not edges:
        return ["cross：edges 为空"]

    seen: set[tuple] = set()
    pairs: set[tuple] = set()
    anchors_ok = 0
    for i, e in enumerate(edges, 1):
        f, t, typ = e.get("from"), e.get("to"), e.get("type")
        if not (isinstance(f, list) and len(f) == 2 and isinstance(t, list) and len(t) == 2):
            bad.append(f"边 {i}：from/to 必须是 [讲, 节点]")
            continue
        if f == t:
            bad.append(f"边 {i}：{f} 指向自己")
        if f[0] == t[0]:
            bad.append(f"边 {i}：{f}→{t} 同讲（跨讲层只放跨讲边）")
        for x in (f, t):
            if tuple(x) not in idx:
                bad.append(f"边 {i}：节点 {x} 不存在")
        if typ not in types:
            bad.append(f"边 {i}：type={typ!r} 不在 edge_types 里")
        if not (e.get("why") or "").strip():
            bad.append(f"边 {i}：缺 why（不写理由的边等于没连）")
        anchors = e.get("anchors") or []
        if not anchors:
            bad.append(f"边 {i}：缺 anchors（要能回到两讲的原文页）")
        for a in anchors:
            if a not in chunks:
                bad.append(f"边 {i}：anchor {a!r} 不在知识库里")
                continue
            if chunks[a]["lecture"] not in (f[0], t[0]):
                bad.append(f"边 {i}：anchor {a!r} 属于 {chunks[a]['lecture']}，"
                           f"不是两端 {f[0]}/{t[0]} 的页")
            else:
                anchors_ok += 1
        key = (tuple(f), tuple(t))
        if key in seen:
            bad.append(f"边 {i}：重复边 {f}→{t}")
        if (tuple(t), tuple(f)) in seen:
            print(f"  [i] cross：{f}↔{t} 有双向边（确认这是有意的）")
        seen.add(key)
        pairs.add((f[0], t[0]))

    edge_set = set(seen)

    def linked(a: list, b: list) -> bool:
        if a[0] == b[0]:
            return True
        return (tuple(a), tuple(b)) in edge_set or (tuple(b), tuple(a)) in edge_set

    tids: set[str] = set()
    for th in cross.get("themes") or []:
        tid = th.get("id")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", str(tid)):
            bad.append(f"主线 {tid!r}：id 不是 snake_case")
        if tid in tids:
            bad.append(f"主线 {tid}：id 重复")
        tids.add(tid)
        if not th.get("title") or not th.get("goal"):
            bad.append(f"主线 {tid}：缺 title/goal")
        path = th.get("path") or []
        if len(path) < 3:
            bad.append(f"主线 {tid}：path 少于 3 个节点")
        for p in path:
            if tuple(p) not in idx:
                bad.append(f"主线 {tid}：节点 {p} 不存在")
        for a, b in zip(path, path[1:]):
            if tuple(a) in idx and tuple(b) in idx and not linked(a, b):
                bad.append(f"主线 {tid}：{a} 与 {b} 之间没有跨讲边、也不同讲")
        if len(th.get("hooks") or []) < 2:
            bad.append(f"主线 {tid}：少于 2 个综合题钩子")
        for rec in th.get("recommendations") or []:
            a, b = map(tuple, rec["nodes"])
            if list(a) not in path or list(b) not in path or not (
                (a, b) in edge_set or (b, a) in edge_set
            ):
                bad.append(f"主线 {tid}：推荐组合必须在主线上且有直接跨讲边")
            if not rec.get("intent") or not rec.get("bridge"):
                bad.append(f"主线 {tid}：推荐组合缺少出题意图或桥接说明")

    # 覆盖率提示（不拦截）：哪些节点完全没有跨讲边
    touched = {tuple(e["from"]) for e in edges if isinstance(e.get("from"), list)}
    touched |= {tuple(e["to"]) for e in edges if isinstance(e.get("to"), list)}
    lonely = [f"{k[0]}:{k[1]}" for k in idx if k not in touched]
    if lonely:
        print(f"  [i] cross：{len(lonely)} 个节点没有跨讲边（叶子概念可以接受）：{lonely[:8]}"
              + (" …" if len(lonely) > 8 else ""))
    print(f"  [i] cross：{len(edges)} 条跨讲边、{len(cross.get('themes') or [])} 条主线、"
          f"{len(pairs)} 个有向讲对、{anchors_ok} 个页锚点")
    return bad


def summary_cross(cross: dict) -> str:
    cnt: dict[str, int] = {}
    for e in cross["edges"]:
        cnt[e["type"]] = cnt.get(e["type"], 0) + 1
    dist = " / ".join(f"{TYPE_CN.get(k, k)} {v}" for k, v in sorted(cnt.items(), key=lambda x: -x[1]))
    return (f"{len(cross['edges'])} 条跨讲边（{dist}），"
            f"{len(cross.get('themes') or [])} 条复习主线")


def render_cross(cross: dict, graphs: list[dict]) -> None:
    idx = _node_index(graphs)
    cnt: dict[str, int] = {}
    for e in cross["edges"]:
        cnt[e["type"]] = cnt.get(e["type"], 0) + 1
    pair_cnt: dict[tuple[str, str], int] = {}
    for e in cross["edges"]:
        k = tuple(sorted((e["from"][0], e["to"][0])))
        pair_cnt[k] = pair_cnt.get(k, 0) + 1

    def name(p: list) -> str:
        n = idx.get(tuple(p))
        return f"`{p[0]}:{p[1]}`" + (f" {n['title']}" if n else "")

    lines = ["# Math for AI 跨讲知识图（L01–L09）", "",
             "> 由 `scripts/build_math_graph.py --build` 从 `data/graph/mathforai_cross.py` 生成。",
             "> 跨讲边只在已有节点之间连；每条边带 `why`（为什么连）和两讲的页码 `anchors`（回原文核对）。",
             "> 主线的每一步必须是相邻节点：同讲内的关系，或一条跨讲边（构建脚本会检查）。", "",
             "| 边 | 主线 | 讲对（无向） | 边类型 |", "|---|---|---|---|",
             f"| {len(cross['edges'])} | {len(cross.get('themes') or [])} | {len(pair_cnt)} | "
             + "；".join(f"{TYPE_CN.get(k, k)} {v}" for k, v in sorted(cnt.items(), key=lambda x: -x[1]))
             + " |", "",
             "## 复习主线", "",
             "每条主线是一份复习/综合题骨架：按 path 走一遍，再挑 `钩子` 做综合题。", ""]
    for th in cross.get("themes") or []:
        lines += [f"### {th['title']}（`{th['id']}`）", "", f"**目标**：{th['goal']}", "", "路径："]
        for i, p in enumerate(th["path"], 1):
            lines.append(f"{i}. {name(p)}")
        lines += ["", "综合题钩子："]
        for h in th.get("hooks") or []:
            lines.append(f"- {h}")
        for rec in th.get("recommendations") or []:
            lines += ["", "**推荐组合** " + " × ".join(map(name, rec["nodes"])),
                      "", rec["intent"] + rec["bridge"]]
        lines.append("")
    lines += ["## 跨讲边（按类型）", ""]
    for typ in cross.get("edge_types") or {}:
        es = [e for e in cross["edges"] if e["type"] == typ]
        if not es:
            continue
        lines += [f"### {TYPE_CN.get(typ, typ)}（{typ}，{len(es)} 条）", "",
                  "| from | to | 为什么 | 锚点 |", "|---|---|---|---|"]
        for e in es:
            lines.append(f"| {name(e['from'])} | {name(e['to'])} | {e['why']} | "
                         f"{'、'.join('`%s`' % a for a in e['anchors'])} |")
        lines.append("")
    lines += ["## 讲对覆盖", "", "| 讲对 | 边数 |", "|---|---|"]
    for k, v in sorted(pair_cnt.items(), key=lambda x: (-x[1], x[0])):
        lines.append(f"| {k[0]}–{k[1]} | {v} |")
    lines.append("")
    CROSS_DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")


def render(graphs: list[dict]) -> None:
    lines = ["# Math for AI 知识图谱总览（L01–L09）", "",
             "> 由 `scripts/build_math_graph.py --build` 从 `data/graph/mathforai_L0X.py` 生成。",
             "> 每条的 `sources` / `evidence` / `source_line` 都能在 `data/kb_mathforai/` 的对应页里逐字找到。",
             "> 每讲的图只在本讲内连边；跨讲关系单独一层，见 `docs/GRAPH_CROSS.md`。", "",
             "## 怎么切知识点（口径）", "",
             "1. **一个节点 = 一个能单独讲、能单独考的点**；太粗（如「线性代数」）或太细（如「某个公式的某个因子」）都算切错。",
             "2. **程序性节点**（`type: procedure`）必须能拆成 3–5 步，每步配 `source_line`（逐字原文），否则说明它其实是概念。",
             "3. **证据必须逐字**：`evidence` 与 `source_line` 都从知识库对应页原样抄；构建脚本回查不到就拒绝写盘。",
             "4. **字段各有用途**：`prerequisites` 决定先讲什么，`broader` 决定讲多全，`contrast` 给易混对象，",
             "   `misconceptions` 给「常见的坑」清单，`keywords` 用来把学生提问匹配到节点。",
             "5. **讲内边与跨讲边分开**：每讲的图只放讲内关系；跨讲的有类型边、复习主线放在 `mathforai_cross.py`（见 `GRAPH_CROSS.md`）。",
             "6. **每页都要被覆盖**：本讲每一页至少被一个节点的 `sources` 或某条 `evidence` 引用（漏页会打印 `[i]` 提示）。", "",
             "重建：`python scripts/build_notes_kb.py`（转写）→ `python scripts/build_math_graph.py --build`（校验+写讲内 JSON/本文件+跨讲 JSON/`GRAPH_CROSS.md`）。", "",
             "| 讲 | 标题 | 页 | 节点 | evidence | 跨讲前置 |", "|---|---|---|---|---|---|"]
    for g in graphs:
        lines.append(f"| {g['scope'].split('-')[-1]} | {g.get('lecture_title', '')} | "
                     f"{g.get('pages', ['?', '?'])[0]}–{g.get('pages', ['?', '?'])[-1]} | "
                     f"{len(g['nodes'])} | {len(g.get('evidence') or [])} | "
                     f"{'；'.join(g.get('cross_lecture') or []) or '—'} |")
    lines.append("")
    for g in graphs:
        code = g["scope"].split("-")[-1]
        lines += [f"## {g.get('lecture_title', code)}（{g['scope']}）", "",
                  f"- 页范围：{g.get('pages', ['?', '?'])[0]}–{g.get('pages', ['?', '?'])[-1]}；"
                  f"来源：`{g.get('source_file', '')}`"]
        if g.get("source_files"):
            lines.append(f"- 补充材料：{'、'.join('`%s`' % f for f in g['source_files'])}")
        if g.get("cross_lecture"):
            lines.append("- 跨讲前置（只声明、不连边）：" + "；".join(g["cross_lecture"]))
        lines += ["", "| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |", "|---|---|---|---|---|---|"]
        for n in g["nodes"]:
            lines.append(f"| `{n['id']}` | {n['title']} | {n['type']} | "
                         f"{'、'.join(n.get('sources') or [])} | "
                         f"{'、'.join(n.get('prerequisites') or []) or '—'} | "
                         f"{len(n.get('misconceptions') or [])} |")
        procs = [n for n in g["nodes"] if n.get("subgoals")]
        for n in procs:
            lines += ["", f"**{n['id']}** 的步骤："]
            for i, sg in enumerate(n["subgoals"], 1):
                lines.append(f"{i}. {sg['label']}")
        if g.get("evidence"):
            lines += ["", "**关键证据（逐字原文）**："]
            for ev in g["evidence"]:
                lines.append(f"- `{ev['page']}`：{ev['quote']}")
        lines.append("")
    DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("only", nargs="*", help="只构建这些讲（如 l04 l05）")
    args = ap.parse_args()
    chunks = load_chunks()
    graphs = load_graphs()
    cross = load_cross()
    total_bad = 0
    for g in graphs:
        bad = validate(g, chunks)
        if bad:
            print(f"  [!!] {g['scope']}：{len(bad)} 处问题")
            for x in bad:
                print("        " + x)
            total_bad += len(bad)
        else:
            print(f"  [OK] {g['scope']}：{summary(g)}")
    if cross:
        bad = validate_cross(cross, graphs, chunks)
        if bad:
            print(f"  [!!] mathforai-cross：{len(bad)} 处问题")
            for x in bad:
                print("        " + x)
            total_bad += len(bad)
        else:
            print(f"  [OK] mathforai-cross：{summary_cross(cross)}")
    else:
        print("  [i] 没有 mathforai_cross.py，跳过跨讲层")
    if not args.build:
        return 1 if total_bad else 0
    if total_bad:
        print(f"\n✗ 有 {total_bad} 处问题，**拒绝写盘**（别把坏数据固化成图）")
        return 1
    only = {s.lower() for s in args.only}
    for g in graphs:
        if only and g["scope"].split("-")[-1].lower() not in only:
            continue
        dst = GRAPH_DIR / f"{g['scope']}.json"
        dst.write_text(json.dumps(g, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"  写入 {dst.relative_to(ROOT)}")
    render(graphs)
    print(f"  写入 {DOC.relative_to(ROOT)}")
    if cross:
        CROSS_OUT.write_text(json.dumps(cross, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
        print(f"  写入 {CROSS_OUT.relative_to(ROOT)}")
        render_cross(cross, graphs)
        print(f"  写入 {CROSS_DOC.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
