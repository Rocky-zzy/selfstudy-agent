# -*- coding: utf-8 -*-
r"""跨模型复核：用 deepseek-chat 当**第二家族评判者**，把已有批次的盲评分片重判一遍。

为什么需要这一步（docs/12 §7.3 的折扣①）：r4 与 r5 的 GLM 盲评判者是**不同轮的独立上下文**，
"优化侧 High 50%→80%" 里有多少是机制、多少是判官轮间变异，无法分离。
解法：用**同一个**第二评判者把 r4、r5 都重判一遍——评判者固定后，两轮的差
只剩生成端的机制变化。

为什么用 deepseek-chat（= 生成端模型）是安全的：
- 判的是**盲评分片**（X/Y 随机标签，无 condition），r4/r5 两批的文本**全部**由 deepseek-chat 生成，
  所以"自家族偏袒"对两侧条件、对两轮批次**同时存在、互相抵消**——它不能制造 r4↔r5 的假差异；
- GLM 判官与 deepseek 判官之间还可以算**跨家族一致率**，顺便量化家族偏见的量级。

纪律对应：总原则"先找已有协议"——判据仍是 MQI 原文（docs/refs/MQI判据_原文摘录.md 的
同一套四级定义），协议文本与 GLM 盲评判者逐字同源；这是**验证既有测量**，不是新构念。
M11：先 --shard 跑 1 片走通再放全量。F 组：原始响应落盘 logs/，失败逐条记录。

用法：
    python scripts/crossmodel_judge.py --batch r5 --shard 7     # 试点（最小的片）
    python scripts/crossmodel_judge.py --batch r4 --batch r5    # 全量（两批 14 片）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 与 GLM 盲评判者同源的打分协议（persona + 规则，逐字对应 r5 工作流的 PERSONA）。
PROTOCOL = """你是一名独立的教育测量编码员（MQI 编码），按公开编码手册对「课程自学讲解」文本独立打分。

打分规则（严格遵守）：
1. 每条待判文本判 5 个编码，取值整数 0–3：
   - "3" = Explanations：0=NotPresent（无解释或只是步骤描述）；1=Low（孤立出现一次）；2=Mid（两处以上简短解释，或不止简短但不是重点）；3=High（解释是这篇的主要特征——不必占大部分，但必须是主要工作；铺垫过程可算作解释的一部分）
   - "4" = Mathematical Sense-Making：关注意义、量与运算关系、合理性、找反例；High 需「持续地」关注意义（0–3 按手册四级）
   - "12" = Mathematical Content Errors：⚠️ 高分是坏的。0=无错；1=轻微不扭曲；2=扭曲但不影响理解；3=严重扭曲/影响理解
   - "13" = Imprecision in Language or Notation：⚠️ 高分是坏的，同上四级
   - "14" = Lack of Clarity in Presentation：⚠️ 高分是坏的，同上四级
2. 整篇讲解 = 一个 segment（本项目定下的映射，照此执行）。
3. 不得把长度当判据，不得从长度/风格猜测文本来自什么条件；X/Y 只是随机标签。逐条独立打分。
4. 编码 12 的判定必须回分片里 courseware 的课件原文核对：讲解「照抄课件」的数值错误不算讲解者的错；「自己算出来」的数值错了才算。判 12≥1 时在 note 里写明依据哪一页。
5. 不确定时取低值，并在 note 里写「不确定」。
6. note 用中文，格式参照：「3=2：理由…；4=2：理由…；12、13、14 未见」（非零编码都要给具体理由；12/13/14 为 0 时写「未见」或说明核过什么）。
7. 若分片结构与说明不符，如实报告，不要编造判定。"""


def _client():
    import os
    from openai import OpenAI

    from demo_app import load_dotenv
    load_dotenv(ROOT / ".env")
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not key:
        raise RuntimeError("没有读到 DEEPSEEK_API_KEY（.env）")
    return OpenAI(api_key=key, base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))


def _parse_rows(text: str) -> list[dict] | None:
    """从回复里抠出 JSON 数组并校验；不行就返回 None（调用方重试/记录）。"""
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return None
    try:
        rows = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(rows, list):
        return None
    for r in rows:
        if not isinstance(r, dict) or "id" not in r:
            return None
        for c in ("3", "4", "12", "13", "14"):
            v = r.get(c)
            if not isinstance(v, int) or not 0 <= v <= 3:
                return None
        if not isinstance(r.get("note"), str) or len(r["note"]) < 8:
            return None
    return rows


def judge_shard(cli, shard: dict, log_dir: Path, tag: str) -> tuple[list[dict] | None, str]:
    """判一个分片。返回（判定行或 None, 失败原因）。"""
    payload = json.dumps(
        {"questions": shard["questions"], "courseware": shard["courseware"],
         "items": [{"id": it["id"], "text": it["text"]} for it in shard["items"]]},
        ensure_ascii=False)
    user = (PROTOCOL
            + f"\n\n下面是你要判的分片（shard={shard['shard']}）的完整 JSON。"
              f"对 items 里的每条文本判 5 个编码。\n\n"
              "【输出格式（硬性要求）】你的回复必须**只包含一个 JSON 数组**：以 [ 开头、以 ] 结束，"
              f"共 {len(shard['items'])} 个元素，每个元素形如 "
              '{"id": "q18X", "3": 2, "4": 2, "12": 0, "13": 0, "14": 0, "note": "3=2：理由…；…"}。'
              "不要输出 markdown 标题、表格、总结或任何解释文字——理由全部写进每条的 note 字段。\n\n"
            + payload)
    last_err = ""
    for attempt in (1, 2):
        try:
            resp = cli.chat.completions.create(
                model="deepseek-chat", temperature=0, max_tokens=8000,
                messages=[{"role": "user", "content": user}],
            )
            text = resp.choices[0].message.content or ""
            (log_dir / f"{tag}_shard{shard['shard']}_try{attempt}.txt").write_text(
                text, encoding="utf-8")
            rows = _parse_rows(text)
            if rows is not None:
                ids_in = {it["id"] for it in shard["items"]}
                if {r["id"] for r in rows} != ids_in:
                    last_err = f"id 不齐：得 {sorted(r['id'] for r in rows)} 期望 {sorted(ids_in)}"
                    continue
                return rows, ""
            last_err = "回复不是合法的判定 JSON"
        except Exception as e:  # 连接类错误：记下重试
            last_err = f"{type(e).__name__}: {e}"
        time.sleep(2)
    return None, last_err


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", action="append", required=True, help="批次名，可重复")
    ap.add_argument("--shard", type=int, default=0, help="只跑第 N 片（试点用）")
    ap.add_argument("--shards-file", default="judge_shards.json",
                    help="分片输入文件名（raw 对照轮用 judge_raw_shards.json）")
    ap.add_argument("--out", default="judge_result_ds.json",
                    help="输出判定文件名（与 --shards-file 配套）")
    args = ap.parse_args()

    cli = _client()
    log_dir = ROOT / "logs" / "crossmodel"
    log_dir.mkdir(parents=True, exist_ok=True)

    for batch in args.batch:
        d = ROOT / "data" / "mqi" / "batches" / batch
        shards = json.loads((d / args.shards_file).read_text(encoding="utf-8"))
        if args.shard:
            shards = [s for s in shards if s["shard"] == args.shard]
        merged: dict[str, dict] = {}
        for s in shards:
            t0 = time.time()
            rows, err = judge_shard(cli, s, log_dir, f"{batch}")
            if rows is None:
                print(f"  [{batch} 片 {s['shard']}] ✗ 失败：{err}")
                continue
            for r in rows:
                merged[r["id"]] = r
            chars = sum(len(it["text"]) for it in s["items"]) + sum(
                len(v) for v in s["courseware"].values())
            print(f"  [{batch} 片 {s['shard']}] {len(rows)} 条，{time.time()-t0:.0f}s，"
                  f"输入 {chars} 字符")
        if args.shard:
            out = d / f"{args.out.replace('.json', '')}_shard{args.shard}.json"
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"  [{batch}] 试点结果已写 {out.name}（{len(rows)} 条，仅该片，不合并）")
            continue
        # 完整性校验（与 merge_mqi_judge 同一标准）：缺条不写盘。
        # 全集 = 分片文件里的条目（raw 对照轮的盲评输入就是分片本身，id 是 p*，
        # 与该批次 opt/base 轮的 blind.json（q*）不是一个集合——别拿错参照）。
        blind_ids = {it["id"] for s in shards for it in s["items"]}
        missing = blind_ids - set(merged)
        if missing:
            print(f"  [{batch}] ⚠️ 缓写盘：缺 {len(missing)} 条")
            continue
        out = d / args.out
        out.write_text(json.dumps([merged[i] for i in sorted(merged)],
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  [{batch}] 已写 {out.name}（{len(merged)} 条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
