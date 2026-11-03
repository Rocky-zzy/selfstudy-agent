# 项目地图

## 在用的（改代码看这里）

| 路径 | 是什么 |
|---|---|
| `platform/` | 平台本体：app.py（路由）、work_store.py（作答数据）、ai_helper.py（助教）、ai_review.py（AI 判分）、anchors.py（锚点判定）、validators.py（通用校验器注册表，产线用）、review.py（产线产物人审）、templates/、static/ |
| `platform/static/vendor/` | 本地化的 KaTeX + MathLive（断网可用） |
| `data/` | 运行时数据：`question_bank.db`（题库+作答）、`events.jsonl`（事件镜像）、`graph/`（章节知识节点，chapters.py 要读） |
| `docs/platform/1–8` | 设计文档（7 = 作答层与教师端；8 = 出题产线契约） |
| `docs/refs/` | 文献摘录（MQI 判据、EDF 等） |
| `docs/archive/` | 旧项目文档 23 份（只读，不再维护） |
| `scripts/` | 在用的 10 个：fetch_vendor / export_data / update_statements / sim_student / reset_work_data / attach_validators / attach_checks / check_anchor_parity / smoke_checks / **gen_question（出题产线，分步生成，产物在 data/gen_out）** |
| `数据采集思路/` | 原始研究设计（课程研究设想、数据采集方案） |

## 归档的（不要在里面找现行逻辑）

`_archive/`：旧自学 Agent 代码、知识库、实验日志、课件、Rosen 教材、旧平台 v1、旧数据（图谱/题库/评分表）、
旧脚本、临时文件。清单与恢复方法见 `_archive/MANIFEST.md`。

> 注意：`data/graph` 虽然看起来像旧数据，但 `platform/chapters.py` 运行时读它，**不能归档**。

## 常用命令

```powershell
python platform/app.py            # 起服务
python platform/smoke_work.py     # 自检
python scripts/export_data.py     # 导出分析包
python scripts/sim_student.py --id sim_x --code P1 --draft "..." --ask "..." --anchors '{}' --submit
```
