# Math for AI 作业平台

《人工智能中的数学》（AIAA 2711）的学生作业平台 + 过程数据采集。
学生读题、写解答、向 AI 助教求助、跑三步校验、提交；老师批改、出题、审题、导出数据。

**先读这三份就够：**

1. [PROJECT_STATE.md](PROJECT_STATE.md) — 现在做到哪、还缺什么
2. [MAP.md](MAP.md) — 目录地图：哪些在用、哪些是数据/归档
3. [docs/README.md](docs/README.md) — 设计文档索引

## 当前状态

- 新机试用地址：<http://10.121.75.78:5055/>（服务已起；校园网 5055 待管理员放行，Windows / 旧机直连当前超时）
- 回退地址：<http://10.120.17.126:5055/>（旧机继续运行，本轮未停）
- 新机：Ubuntu 24.04 / 16C32G / `/home/Zhiyuan-Zhou/mathforai`，gunicorn + 用户 cron，数据从旧机 SQLite 在线快照迁移
- 学生：输入 8 位学号进入；密码后续加
- 老师（开发者）：`teacher1` + 密码（密码由管理员掌握；教师和开发者是同一角色）
- 题库：服务器 20 题（active 8 / draft 12）
- 界面：服务器英文；本地中文；做题页可 `?lang=zh` 切换
- 登录后学生 / 老师两端完全分开，路由和 API 按会话角色校验

- 学生首页：下一步卡片 + L01→L09 学习路径；只展开有题章节
- 老师：题目页有「试做本题」，进入隔离沙盒；学生直接访问教师页返回 404
## 快速启动

统一登录联调的接口、身份字段及 API 配置现状见
[统一登录联调说明](docs/platform/18_统一登录联调.md)。仓库包含 AI 批改 v5 和当前登录代码；SSO 与中央 API 配置接入待实现。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

$env:MATH_SECRET = python -c "import secrets; print(secrets.token_hex(32))"
$env:MATH_HOST = "127.0.0.1"
$env:MATH_PORT = "15055"
$env:MATH_DATA = Join-Path $PWD "outputs/integration-data"
$env:MATH_DB = Join-Path $env:MATH_DATA "question_bank.db"
$env:MATH_GRADING_WORKER = "0"

python platform/app.py                 # http://127.0.0.1:15055
```

全新数据库自动导入 7 道内置样题。使用虚拟学号 `99000001` 登录即可进入真实作答页。
`MATH_*` 配置通过进程环境变量传入；`.env.example` 是字段参考。没有 Key 时助教使用演示回复，配置真实 API 后才能验证模型调用。
首次启动会生成开发教师账号 `teacher1`，内置开发口令为 `12345678`；共享测试环境前须按联调说明修改。

服务器部署、HTTPS、备份和认证说明见
[docs/platform/12_部署指南.md](docs/platform/12_部署指南.md)。
旧机 `scripts/deploy_remote.py` 只同步代码，**不会覆盖服务器数据库**；新机使用 `scripts/run_gunicorn.sh` / `scripts/watchdog_gunicorn.sh`，不要套用旧脚本。

## 目录

| 路径 | 内容 |
|---|---|
| `platform/` | Flask 应用：路由、作答存储、AI 出题产线、模板与静态资源 |
| `data/question_bank.db` | 本地题目 / 作答库（服务器另有一份，不随部署覆盖） |
| `data/graph/` | L01–L09 与跨讲知识图（`mathforai-*.json` 是运行时数据） |
| `data/kb_mathforai/` | 从手写笔记构建的可追溯知识库；`chunks.jsonl` 为主产物 |
| `scripts/` | 建图、建知识库、导入题目、导出数据、部署、自检 |
| `docs/platform/` | 设计、作答层、出题产线、部署指南 |
| `docs/archive/` | 旧项目文档（只读）和旧版项目状态快照 |
| `Math for ai/` | AIAA 2711 手写笔记 PDF（源材料，不入 git） |
| `_archive/2711课件/` | 课程 slides（源材料，不入 git；运行时不需要） |
| `exports/` | 导出数据（本地产物，不入 git） |
| `_archive/` | 已清理，仅保留课程 slides 与清单 |

## 数据说明

- 原始课程 PDF、运行数据库、导出、trial 快照、生成草稿都不在 git 里。
- 哪些必须保留、哪些可重建、缺了会怎样：见 [DATA_NOT_INCLUDED.md](DATA_NOT_INCLUDED.md)。
- 旧版项目状态（2026-11-19）保留在
  [docs/archive/PROJECT_STATE_20261119.md](docs/archive/PROJECT_STATE_20261119.md)；
  当前状态以根目录 `PROJECT_STATE.md` 为准。

## 已知限制

- 新机 `10.121.75.78:5055` 目前只在新机本机 / SSH 转发内可达；校园网外部直连被防火墙拦截，需管理员放行 TCP 5055 或提供反向代理。
- 学生目前只凭 8 位学号进入，知道学号就能进；正式上线前要加密码和登录限流。
- 老师没有改密入口；`teacher1` 的初始密码是临时方案。
- 当前是 HTTP，校园网试用可以，正式上线必须 HTTPS。
- L04-P1…L09-P3 仍是 draft，待教师审题启用。
- Kimi / Qwen / GPT 没有真实 Key 的端到端验证；新机只确认 DeepSeek 网络可达且 Key 已配置（布尔），未做付费调用。

## 常用入口

| 入口 | 作用 |
|---|---|
| `/login` | 学生 / 老师登录 |
| `/` | 学生下一步 + 学习路径；老师课程与章节 |
| `/q/<id>` | 学生做题；老师进入试做沙盒 |
| `/grading` | 老师批改 |
| `/generate` | 老师 AI 出题 |
| `/teacher/ai` | 老师出题模型配置 |
| `/student/ai` | 学生自接模型 |
