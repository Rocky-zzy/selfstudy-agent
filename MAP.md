# 项目地图

## 在用的

| 路径 | 是什么 |
|---|---|
| `platform/app.py` | Flask 路由：登录、学生作答、教师批改、出题、导出 |
| `platform/work_store.py` | 作答库：students / teachers / attempts / events / snapshots / messages / submissions / grades |
| `platform/student_review.py` | 学生端错题与复盘：安全反馈投影、assessment_hash、订正输入/核验 |
| `platform/review_store.py` | 复盘新表：收藏/笔记/草稿、订正版本、核验任务（不进原评分表） |
| `platform/review_queue.py` | 订正核验队列；由 `grading_queue._loop` 每轮顺带 claim 一条 |
| `platform/pipeline.py` | AI 出题产线：A 题面 → B 锚点 → C 校验 → D 评分与界面 |
| `platform/ai_helper.py` `ai_presets.py` | 模型调用与学生 / 老师自接模型 |
| `platform/validators.py` `anchors.py` | 机器校验器与锚点判定 |
| `platform/templates/` `static/` | 页面、样式、KaTeX / MathLive（本地化） |
| `data/question_bank.db` | 本地题目 / 作答库（服务器独立） |
| `data/events.jsonl` | 本地事件镜像（运行时产物，不入 git） |
| `data/graph/mathforai_L0X.py` | L01–L09 讲内知识图，唯一真相源 |
| `data/graph/mathforai_cross.py` | 跨讲知识图，唯一真相源 |
| `data/graph/mathforai-*.json` | `chapters.py` 运行时读取的图；由 build 脚本生成 |
| `data/kb_mathforai/chunks.jsonl` | 手写笔记逐页知识库（主产物） |
| `docs/platform/7_作答层_设计.md` | 作答、锚点、三步校验、教师端 |
| `docs/platform/8_出题产线_契约.md` | A/B/C/D 产线契约 |
| `docs/platform/12_部署指南.md` | 服务器、认证、上线、备份 |
| `scripts/build_math_graph.py` | 校验并构建讲内 / 跨讲图 |
| `scripts/build_notes_kb.py` | 从 `Math for ai/` 生成知识库（需要源 PDF） |
| `scripts/gen_question.py` | 命令行出题 |
| `scripts/import_generated.py` | 把产线 JSON 导入题库 |
| `platform/grading_rubrics.json` | 固定评分表（v2：旧 25 条 + 20 题修订版按完整指纹匹配） |
| `data/question_bank/reviewed_20261128.json` | 线上 20 题双语修订包（基线指纹/修订指纹/变更摘要） |
| `scripts/apply_question_review.py` | 按完整基线指纹应用修订包；默认 dry-run，`--apply` 才写 |
| `scripts/export_data.py` | 导出分析数据集 |
| `docs/platform/20_错题与复盘.md` | 学生端错题收录、反馈、收藏/草稿、订正核验与表/接口 |
| `work/mistake-review/check_review.py` | 错题与复盘集中 fixture 验收（隔离 DB / stub） |
| `work/mistake-review/check_followup.py` | 二轮增量验收：manual/hash/并发/lease/草稿/UI/work_zh |
| `work/mistake-review/run_fixture_server.py` | 127.0.0.1:5063 本地浏览 fixture（复制隔离 DB + 固定 stub） |
| `scripts/backup.py` | SQLite 热备 |
| `scripts/deploy_remote.py` | 同步代码到服务器（不覆盖数据库） |

## 数据和源材料（不入 git）

| 路径 | 说明 |
|---|---|
| `Math for ai/` | AIAA 2711 手写笔记 PDF，约 95 MB；`build_notes_kb.py` 需要 |
| `_archive/2711课件/` | 课程 lecture slides，约 70 MB；仅作源材料保留 |
| `data/kb_mathforai/` | 从源 PDF 构建的文本 / 图片 / manifest；约 19 MB |
| `data/trial/` | 服务器 trial 快照（研究数据，按需保留） |
| `data/thinking_ab/` | 思考模式 A/B 实验报告 |
| `data/gen_drafts/` | 出题过程草稿 |
| `data/gen_out/` | 出题产线 JSON、L04–L06 导入包 |
| `exports/` | 导出数据（zip / CSV） |
| `data/walkthrough/` | 已删除的旧 UI 截图 |
| `.env` | API key、`MATH_SECRET` 等；绝不入 git |

## 归档 / 历史

| 路径 | 说明 |
|---|---|
| `docs/archive/` | 旧项目 23 份文档 + `PROJECT_STATE_20261119.md` 旧状态快照 |
| `_archive/` | 已清理；只剩 `2711课件/` 与 `MANIFEST.md` |
| `docs/platform/5` `6` `9` `10` `11` | 历史设计 / 暂停方案，读前先看当前状态 |
| `docs/GRAPH_L01_L03.md` | 已移到 `docs/archive/`，被当前 L01–L09 图取代 |

## 常用命令

```powershell
python platform/app.py
python platform/smoke_test.py
python scripts/smoke_composite.py
python scripts/export_data.py
python scripts/build_math_graph.py --build
python scripts/build_notes_kb.py --build
```

## 不再使用

- `/papers/*` 旧套题路由（已删除）
- `/mode/*` 角色切换（登录替代）
- `/api/enter` 学号直入（登录替代）
- `/dev/as/*` 开发者冒充（已删除）
- `platform/generator.py`（旧出题器，已删除）
- 旧 `rosen-ch1` 图 / 旧 `L01.json`（已删除）