# Math for AI 作业平台

> 新窗口从这里开始：读完本文 + [PROJECT_STATE.md](PROJECT_STATE.md) 就够。
> 目录说明见 [MAP.md](MAP.md)，历史材料在 `_archive/`（见其中 MANIFEST）。

## 这是什么

《人工智能中的数学》（AIAA 2711，13 周 / 约 200 人）的**作业平台 + 过程数据采集**。
学生：读题 → 写解答（含公式）→ 随时问助教 → 逐题提交 → 拿判定与标准解答。
老师：看提交 → 审交互 → 批交互分。正确性由 AI 判，锚点由机器判。
研究：每一步都留时间戳与版本，可导出分析。

## 跑起来

```powershell
python platform/app.py          # → http://127.0.0.1:5055
python platform/smoke_work.py   # 端到端自检（学生流程 + 提交 + 判定）
```

- 学生入口：`/papers/paper_l01_l03_01`
- 教师入口：`/papers/paper_l01_l03_01/submissions`（顶部有「按题批改」与「导出成绩 CSV」）
- 依赖已本地化（KaTeX / MathLive 在 `platform/static/vendor`），断网可用；
  换机器时跑 `python scripts/fetch_vendor.py` 可重新拉取。

## 现在的状态（详见 PROJECT_STATE）

- 学生端：作答、公式、助教（无档位，首轮给完整定义）、锚点、逐题提交、静默锁屏；
- 教师端：提交列表 + 筛选 + 按题批改队列 + 成绩 CSV + 原文批注（✓ / 红下划线 / 红字更正）+ 交互分；
- 评分：每题 10 = 锚点 4（机器）+ 作答 3（AI）+ 交互 3（教师）；
- 数据：`data/question_bank.db` + `data/events.jsonl`。

## 三条正在形成的方向

1. **不再手工打标签**：做自动打标流水线（老师给知识点/要求 → 出题 + 打标签 + 配三步校验 + 生成作答界面）；
2. **三步校验不是逐题做**：它属于上面那条产线的一部分；
3. **部署不做新 harness**：做成插件插进 DSH / Codex 这类现成 harness，不自建 agent/MCP。

## 主要文档

| 文档 | 内容 |
|---|---|
| [PROJECT_STATE.md](PROJECT_STATE.md) | 阶段、当前任务、决定、下一步 |
| [MAP.md](MAP.md) | 目录地图：什么在用、什么归档 |
| `docs/platform/1–7` | 背景与目标 / 框架 / 路线与风险 / 出题流程 / 候选题 / 套题一 / 作答层设计 |
| `数据采集思路/` | 原始研究设计（PDF/PPT/DOCX） |

## 纪律（来自旧项目的代价）

先找已有的，不自造量表；能规则判定的不让模型猜；行为规则开课前冻结，所有记录带版本与时间戳。
