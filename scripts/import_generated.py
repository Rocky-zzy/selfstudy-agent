# -*- coding: utf-8 -*-
"""把 data/gen_out/ 里的产线产物（A→D 的 JSON）导入题库（默认 draft）。

用途：本地产线生成、服务器上导入。部署脚本不覆盖服务器数据库，所以题目内容
不能跟着 deploy_remote.py 走，要在目标库上单独跑一次这个脚本。

用法：
    python scripts/import_generated.py data/gen_out/l4l6_*.json
    MATH_DB=/path/to/question_bank.db python scripts/import_generated.py data/gen_out/l4l6_*.json

幂等：同一份内容（statement+solution+anchors+checks 的指纹）不会导两次；
同一个导入清单里的条目也不会重复。导入后写 --manifest（默认 data/gen_out/imported.json）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))

import ai_helper  # noqa: E402
import pipeline    # noqa: E402
import store       # noqa: E402


def _load(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[skip] {path.name} 读不了：{exc}")
        return None
    if not (data.get("question") or {}).get("statement"):
        print(f"[skip] {path.name} 不是产线产物（没有 question.statement）")
        return None
    if not data.get("input"):
        print(f"[skip] {path.name} 缺 input（chapter/nodes）")
        return None
    return data


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", help="产线 JSON 文件（可多个、可用通配符）")
    ap.add_argument("--manifest", default=str(ROOT / "data" / "gen_out" / "imported.json"))
    ap.add_argument("--status", default="draft", choices=["draft", "active"])
    ap.add_argument("--code-prefix", default="",
                    help="可选旧式题号前缀；默认空 = 按章节自动编号 L01-P1 / cross-P1")
    args = ap.parse_args()

    store.init()
    manifest_path = Path(args.manifest)
    manifest = {}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}

    imported = 0
    for raw in args.files:
        if any(ch in raw for ch in "*?["):
            pat = Path(raw)
            names = sorted(pat.parent.glob(pat.name))
        else:
            names = [Path(raw)]
        for name in names:
            data = _load(name)
            if not data:
                continue
            q = data["question"]
            ch = (data["input"].get("chapter") or "").strip()
            nodes = data["input"].get("nodes") or []
            rules = data["input"].get("rules") or []
            if not ch:
                print(f"[skip] {name.name} 缺章节")
                continue
            key = name.stem
            sha = pipeline.content_sha(q)
            prev = (manifest.get(key) or {})
            if prev.get("sha") == sha and store.get(prev.get("db_id") or ""):
                print(f"[skip] {key} 已在库里 {prev.get('code')} {prev['db_id']}")
                continue
            same = store.find_by_sha(sha)
            if same:
                row = store.get(same) or {}
                manifest[key] = {"sha": sha, "db_id": same, "code": row.get("code", ""), "chapter": ch}
                print(f"[skip] {key} 内容已入库 {row.get('code')} {same}")
                continue
            reqs = [r.get("text") for r in (q.get("requirements") or []) if r.get("text")]
            maps = [(r.get("text"), r.get("maps_to")) for r in (q.get("requirements") or [])]
            design = dict(q.get("design") or {})
            design.update({"nodes": nodes, "maps_to": maps, "rules": rules,
                           "difficulty": (q.get("meta") or {}).get("difficulty", ""),
                           "artifact": str(name)})
            code = store.next_code(args.code_prefix) if args.code_prefix else ""
            db_id = store.create(
                chapter=ch, title=q.get("title") or "(无标题)",
                statement=q.get("statement") or "", requirements=reqs,
                solution=q.get("solution") or "", design=design, source="pipeline",
                model=ai_helper.MODEL, status=args.status, delivery=q.get("delivery") or "",
                anchors=q.get("anchors") or [], checks=q.get("checks") or [],
                ui=q.get("ui") or {}, code=code, content_sha=sha)
            manifest[key] = {"sha": sha, "db_id": db_id, "code": code, "chapter": ch}
            imported += 1
            print(f"[ok]   {key} -> {code} {db_id} ({ch}, {args.status})")

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n导入 {imported} 道；清单 {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
