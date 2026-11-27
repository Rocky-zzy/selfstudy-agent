# platform/ — Flask 应用

## 启动

```powershell
python platform/app.py
python platform/smoke_test.py
```

本地默认中文；设置 `MATH_LANG=en` 为英文。服务器用 `scripts/run_server.sh` 启动并读取 `.env`。

## 登录与角色

- `GET /login`：学生 / 老师（开发者）登录页
- `POST /login/student`：8 位学号
- `POST /login/teacher`：用户名 + 密码
- `GET /logout`
- 学生与教师路由 / API 在 `app.py` 的 `_auth_guard` 中按会话角色隔离。
- 学生只能访问自己的 attempt。

- 学生直接访问教师页（`/grading`、`/teacher/ai` 等）返回 404。
- 教师访问 `/q/<qid>` 或作业内做题页进入试做沙盒；页面有「教师试做」横幅，不进入学生数据。
## 页面

| 路径 | 角色 | 内容 |
|---|---|---|
| `/` | 学生 | 作业 + 练习 |
| `/` | 老师 | 课程 / 章节 / 作业复核入口 |
| `/assignments/<aid>` | 学生 | 作业题目 |
| `/assignments/<aid>/q/<qid>`、`/q/<qid>` | 学生 / 教师试做 | 做题页；教师进入沙盒 |
| `/grading`、`/grading/<aid>` | 老师 | 批改队列 |
| `/submissions/<aid>` | 老师 | 提交详情 + 交互分 |
| `/chapters/<code>` | 老师 | 章节与题目 |
| `/questions/<qid>` | 老师 | 题面 / 标准解答 / 设计对照 |
| `/generate` | 老师 | AI 出题（A/B/C/D） |
| `/gen/review` | 老师 | 出题审核 |
| `/teacher/ai` | 老师 | 出题模型配置 |
| `/student/ai` | 学生 | 自接模型配置 |

旧的 `/papers/*`、`/mode/*`、`/api/enter`、`/dev/as/*` 已删除。

## 主要模块

| 文件 | 作用 |
|---|---|
| `app.py` | 路由、登录、页面、API |
| `store.py` | 题库 / 作业表 |
| `work_store.py` | 学生、老师、attempts、事件、提交、评分 |
| `pipeline.py` | A→B→C→D 出题产线与闸门 |
| `ai_helper.py` / `ai_presets.py` | 模型调用 / 服务商预设 |
| `validators.py` / `anchors.py` | 通用校验器 / 锚点判定 |
| `review.py` | 出题产物人审 |
| `md.py` | Markdown + LaTeX 渲染 |
| `i18n.py` / `i18n_en.json` | 英文界面文案 |
| `work_zh.py` / `work_zh.json` | 中文做题覆盖层 |

## 数据

运行库是 `data/question_bank.db`（题目 + 作答），事件另镜像到 `data/events.jsonl`。
`data/graph/mathforai-*.json` 由 `chapters.py` 读取；`data/kb_mathforai/` 是知识库。
原始课程 PDF、运行库、导出、密钥都不入 git；见根目录 `DATA_NOT_INCLUDED.md`。

## 自检

```powershell
python platform/smoke_test.py
python platform/smoke_work.py          # 需要本地 5055 已启动
python scripts/smoke_composite.py
```