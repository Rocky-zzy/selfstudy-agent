# Math for AI · 题目库

按章节组织的题库 + 套题 + AI 出题。

## 启动

    python platform/app.py          → http://127.0.0.1:5055
    python platform/smoke_test.py   # 自检

## 三种视图

- **学生视图**：只有**题面**和一句**通用交付要求**（delivery）。不显示逐项评分点、答案、设计。
- **教师视图**：评分依据（逐项）、标准解答、设计依据。
- **对照视图**：左学生 / 右教师，一屏核对。

## 页面

| 路径 | 内容 |
|---|---|
| `/` | 三章概览 + 套题横幅 |
| `/chapters/<code>` | 本章节点 + 题目列表 |
| `/papers` | 套题列表 |
| `/papers/<id>` | 套题学生视图：卷首 + 连续 6 题（题面 + 通用交付） |
| `/papers/<id>/teacher` | 套题教师视图：评分依据 + 标准解答 + 设计说明 |
| `/questions/<id>` | 单题对照视图 |
| `/questions/<id>/student` | 单题学生视图 |
| `/questions/<id>/teacher` | 单题教师视图 |
| `/generate` | AI 出题（DeepSeek；无 key 时模板草稿） |
| `/questions/new` | 手动新建 |

## 数据

`data/question_bank.db`：

- `questions`：statement / delivery / requirements（教师侧评分依据）/ solution / design
- `papers` + `paper_items`：套题与题目顺序、分节

学生可见字段只有 `statement` 与 `delivery`；`requirements` / `solution` / `design` 只进教师视图。

## 当前套题

`paper_l01_l03_01` · 线性代数与几何 · 综合套题（L01–L03，6 题，A/B/C/D 分节）。
来源与改造说明见 `docs/platform/6_套题一_线性代数与几何.md`。

## 与旧版的关系

旧版工作台（作答 / 证据 / 教师端）归档在 `platform/_legacy_v1/`，保留可回退。
