# 数据与源材料：哪些不在仓库里

这个仓库保存**程序本体 + 知识结构 + 文档**。
课程 PDF、运行数据库、导出、trial 快照、模型密钥不入 git。
这份文件说明缺什么、是否需要、怎么恢复。

## 不在仓库里的内容

| 路径 | 大小 | 为什么不在 | 缺了会怎样 |
|---|---:|---|---|
| `Math for ai/` | ~95 MB | 11 份 AIAA 2711 手写笔记 PDF，源材料，版权 / 体积 | 不能重建 `data/kb_mathforai`；平台做题不受影响 |
| `_archive/2711课件/` | ~70 MB | 课程 lecture slides，源材料，不入 git | 不影响当前平台；只影响回查旧 slides |
| `data/question_bank.db` | ~0.6 MB | 运行数据，含学生作答；服务器另有一份 | 新库会从种子重建，但没有历史作答 / 学生 |
| `data/events.jsonl` | 随运行增长 | 事件镜像，运行数据 | 平台仍可用；研究分析缺本地事件流 |
| `data/kb_mathforai/` | ~19 MB | 从手写笔记视觉转写出的知识库 | 知识图 evidence 回溯和重建会缺输入 |
| `data/trial/` | ~1.2 MB | 服务器 trial 快照，含真实学生数据 | 不影响平台；历史 trial 分析缺数据 |
| `data/thinking_ab/` | 小 | 思考模式实验报告 | 不影响平台 |
| `data/gen_drafts/` | 小 | 出题过程草稿（按 id 一个 JSON） | 不影响已入库题目；历史草稿丢失 |
| `data/gen_out/` | 小 | 出题产线 JSON 与 L04–L06 导入包 | 不影响已入库题目；重复导入 / 追溯缺文件 |
| `exports/` | ~1 MB | 分析数据导出（CSV / zip） | 不影响平台；已有导出丢失 |
| `.env` | 小 | **含 API key 和 `MATH_SECRET`，绝不入 git** | 需要自己创建；没有 key 时 AI 功能不可用 |

> `data/walkthrough/`、`data/_form/`、旧 `exports` 测试产物已在 2026-11-20 清理。
> `_archive` 里与当前平台无关的旧 Agent 代码 / 知识库 / 数据集 / 旧平台数据 / Rosen 教材
> 也已清理；只保留 `2711课件/` 和 `_archive/MANIFEST.md`。

## 在仓库里的关键数据

| 路径 | 为什么入库 |
|---|---|
| `data/graph/mathforai_L0X.py` | L01–L09 讲内知识图的唯一真相源（手工维护） |
| `data/graph/mathforai_cross.py` | 跨讲图 / 复习主线 / 综合题钩子的唯一真相源 |
| `data/graph/mathforai-*.json` | `chapters.py` 运行时读取的构建产物 |
| `platform/seed_paper.json` | 平台种子题的源数据 |
| `platform/work_zh.json` | 英文题库的中文做题覆盖层 |
| `platform/i18n_en.json` | 英文界面文案 |
| `docs/GRAPH_*.md` | 由构建脚本生成的图谱总览，供人读 |

## 恢复步骤

```powershell
# 1) 依赖
python -m pip install -r requirements.txt

# 2) 配置（不要提交）
#    DEEPSEEK_API_KEY=sk-...
#    MATH_SECRET=一串随机字符
#    MATH_LANG=zh（本地）或 en（服务器）

# 3) 启动
python platform/app.py
```

如果要恢复知识库：

1. 把 11 份笔记 PDF 放回 `Math for ai/`（文件名要和 `scripts/build_notes_kb.py` 的 `FILES` 一致）；
2. 设置 `DEEPSEEK_API_KEY`；
3. 运行 `python scripts/build_notes_kb.py`（会渲染页面并逐页视觉转写，耗时 / 会产生 API 费用）；
4. 运行 `python scripts/build_math_graph.py --build` 重新校验并生成图谱。

如果要恢复服务器数据：

- 从服务器 `data/question_bank.db` 或其备份复制到 `data/question_bank.db`；
- `data/events.jsonl` 可在服务器上随运行重新生成，历史事件要以数据库为准；
- 不要把服务器数据库上传覆盖本地，反之亦然。

## 一个必须知道的限制

`data/kb_mathforai` 的文本是 **DeepSeek 视觉转写**，不是 PDF 文本层。
中文旁注、公式、上下标大多保留，但手写连笔仍可能有偏差；涉及公式的严格结论要回查
`data/kb_mathforai/pages/` 原图。页图可由 `Math for ai/` 的 PDF 重新渲染。

## 当前不使用的旧材料

- Rosen 离散数学教材 / `rosen-ch1` 图：旧项目材料，已清理。
- 旧知识库、旧 Agent 代码、旧平台 v1、旧实验数据：已在 2026-11-20 清理；
  旧项目文档仍在 `docs/archive/`。