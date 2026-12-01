# docs/ 索引

> 当前状态以根目录 [PROJECT_STATE.md](../PROJECT_STATE.md) 为准；目录地图见 [MAP.md](../MAP.md)。

## 先看

| 文档 | 内容 | 什么时候看 |
|---|---|---|
| [platform/12_部署指南.md](platform/12_部署指南.md) | 服务器、登录认证、备份、上线 | 部署 / 上线 |
| [platform/18_统一登录联调.md](platform/18_统一登录联调.md) | 独立启动、虚拟账号、登录与 API 配置接入位置 | 双平台联调 |
| [platform/17_AI批改规则.md](platform/17_AI批改规则.md) | 固定评分表、证据、计分与教师改判 | 改 AI 批改 |
| [platform/19_题库审查修订.md](platform/19_题库审查修订.md) | 线上 20 题双语修订包、v2 评分表、应用脚本与验证 | 审题 / 部署 |
| [platform/20_错题与复盘.md](platform/20_错题与复盘.md) | 学生端错题收录、AI 反馈、收藏/笔记/草稿、订正核验、表与接口 | 改学生复盘 / 部署 |
| [platform/7_作答层_设计.md](platform/7_作答层_设计.md) | 作答、锚点、三步校验、教师端 | 改作答功能 |
| [platform/8_出题产线_契约.md](platform/8_出题产线_契约.md) | A/B/C/D 出题产线契约 | 改出题 |
| [platform/13_出题约束与提示词说明.md](platform/13_出题约束与提示词说明.md) | 约束、判断类型、认知活动、alignment | 改提示词 |

## 设计与背景

| 文档 | 内容 | 状态 |
|---|---|---|
| [platform/1_背景与目标.md](platform/1_背景与目标.md) | 课程、目标、研究问题 | 背景 |
| [platform/2_平台设计框架.md](platform/2_平台设计框架.md) | 平台部件与依据 | 设计背景 |
| [platform/3_实施路线与风险.md](platform/3_实施路线与风险.md) | 路线、风险、验收 | 历史路线 |
| [platform/4_出题流程_能力目标与题目设计表.md](platform/4_出题流程_能力目标与题目设计表.md) | A 线能力目标 / 题目设计表 | 出题参考 |
| [platform/14_AI证明审查题.md](platform/14_AI证明审查题.md) | AI 证明审查题：题型、AI-1/AI-2 产线、评分锚点、PA01 试点 | 试点 |
| [platform/15_L07-L09_基础题设计.md](platform/15_L07-L09_基础题设计.md) | L07–L09 基础题：缺口、教育评估调研、六道题设计（G11–G16） | 新增 |
| [platform/16_Follow-up题生成规则_v1.md](platform/16_Follow-up题生成规则_v1.md) | Follow-up 纸面小测题：第一版规则、独立父子题库、P4/P7 样题、出题后生成入口 | 新增 |
| [platform/5_核心题候选_题面与标准解答.md](platform/5_核心题候选_题面与标准解答.md) | 旧版 6 道候选 | 历史参考 |
| [platform/6_套题一_线性代数与几何.md](platform/6_套题一_线性代数与几何.md) | 旧套题一 | 历史参考 |
| [platform/9_可信提交_讨论.md](platform/9_可信提交_讨论.md) | 可信提交方案讨论 | 暂停 |
| [platform/10_双端流程.html](platform/10_双端流程.html) | 双端流程图 | 暂停 |
| [platform/11_学生端插件_实现方案.md](platform/11_学生端插件_实现方案.md) | 学生端插件方案 | 暂停 |

## 知识图谱

| 文档 | 内容 |
|---|---|
| [GRAPH_MATHFORAI.md](GRAPH_MATHFORAI.md) | L01–L09 讲内知识图（146 节点 / 程序性步骤 / evidence） |
| [GRAPH_CROSS.md](GRAPH_CROSS.md) | 跨讲图（57 条有类型边 / 8 条复习主线 / 综合题钩子） |
| [GRAPH_PROOF_L07_L08.md](GRAPH_PROOF_L07_L08.md) | L07 优化 / L08 概率图的证明题切入点 |
| [platform/4_出题流程_能力目标与题目设计表.md](platform/4_出题流程_能力目标与题目设计表.md) | 能力目标、题目设计表 |
| [REF_LIT_两篇论文整理.md](REF_LIT_两篇论文整理.md) | 两篇 AI 数学文献整理 |

知识图**唯一真相源**是 `data/graph/mathforai_L0X.py` 与 `mathforai_cross.py`；
上面的 Markdown 由 `scripts/build_math_graph.py --build` 生成，不要手改。

## 历史 / 归档

- [archive/](archive/) — 旧项目 23 份文档（只读，不再维护）
- [archive/PROJECT_STATE_20261119.md](archive/PROJECT_STATE_20261119.md) — 2026-11-19 的详细状态快照
- [archive/GRAPH_L01_L03.md](archive/GRAPH_L01_L03.md) — 旧 L01–L03 图索引，已被当前 L01–L09 图取代

> 归档里的结论多有针对旧项目（自学辅助 Agent / Rosen）的前提，**不要直接当作现在平台的设计前提**。
