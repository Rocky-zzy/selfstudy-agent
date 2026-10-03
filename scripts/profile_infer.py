# -*- coding: utf-8 -*-
"""画像辅助推断的 runner 接口——**执行者是 ZCode 子代理（GLM token）**。

应用进程不调任何辅助 LLM（用户 2026-10-03 拍板"不要我填智谱key，你自己用子代理"）。
分工：
    本脚本 pending  → 打印待推断输入包（确定性，无 LLM）
    ZCode 子代理    → 读输入包，产出 JSON（假设/误解判定，quote 逐字摘录）
    本脚本 apply    → **机械验证**（family 合法、quote 逐字在原文里）→ 写 S4 缓存
    画像重建        → 从 S4 确定性重放（幂等铁律不破）

用法：
    python scripts/profile_infer.py pending
    python scripts/profile_infer.py apply --file results.json --model zcode-glm

results.json 格式：
    {"fingerprint": "<pending 输出里的指纹>",
     "results": [{"family": "...", "key": "...", "statement": "...",
                  "quote": "...", "confidence": 0.5}, ...]}
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import student_profile as sp  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="画像辅助推断 runner（ZCode 子代理专用）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_pending = sub.add_parser("pending", help="打印待推断输入包（JSON）")
    p_pending.add_argument("--n", type=int, default=30, help="原因栏最多取几条")

    p_apply = sub.add_parser("apply", help="机械验证子代理产出并写入 S4")
    p_apply.add_argument("--file", required=True, help="子代理产出的 results.json")
    p_apply.add_argument("--model", default="zcode-glm-subagent", help="产出来源标注")

    args = ap.parse_args()

    if args.cmd == "pending":
        pen_soft = sp.pending_soft(n=args.n)
        pen_mc = sp.pending_misconceptions()
        for t in pen_mc:
            t["task_note"] = ("对照候选易错点清单，判断这段对话是否显示学生持有该误解；"
                              "verdict 只用「疑似/不像」；quote 必须逐字摘自对话原文；"
                              "没有命中就返回空 items [];不脑补、不发明清单外的误解。")
        print(json.dumps({
            "soft": pen_soft or {"note": "无待推断"},
            "misconception": pen_mc or {"note": "无待推断"},
        }, ensure_ascii=False, indent=1))
        return 0

    if args.cmd == "apply":
        raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
        kind = raw.get("kind") or "soft"
        if kind == "misconception":
            out = sp.apply_misconception(raw.get("results") or [],
                                         raw.get("fingerprint") or "",
                                         model=args.model)
        else:
            out = sp.apply_soft(raw.get("results") or [],
                                raw.get("fingerprint") or "",
                                model=args.model)
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0 if out.get("ok") else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
