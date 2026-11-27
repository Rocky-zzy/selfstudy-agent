# Project State

> 最后更新：2026-11-26 19:42（Asia/Shanghai）

## Goal

**从零设计**《人工智能中的数学》的作业平台：学生读题、自己写、向 AI 求助、跑三步校验、提交；
平台把过程证据变成作业交付物的一部分，同时变成研究数据。
**以项目落地为第一目的**（约 200 名学生，明年春季）。

## Current Phase

**平台端 v0.1 试用版已部署；新 16C32G 服务器已装好，但校园网到 5055 尚未放行。**

- 新机地址：<http://10.121.75.78:5055/>（新机本机与 SSH direct-tcpip 验证正常；Windows 直连、旧机直连 5055 均超时，待管理员放行）
- 回退地址：<http://10.120.17.126:5055/>（旧机继续运行，本轮未停止/未改旧平台）
- 新机：Ubuntu 24.04，16C/32G，`/home/Zhiyuan-Zhou/mathforai`，Flask 3.1.3 + gunicorn 27.0.1（2 worker × 16 gthread，0.0.0.0:5055）；用户 crontab `@reboot` + 每分钟 watchdog + 每日 03:10 备份
- 题库：20 题（active 8 / draft 12），由旧机 SQLite 在线快照迁移；新库各表行数与旧库一致
- AI 批改 v5 已于 2026-11-26 部署到新机：新增 5 张表 + 3 张既有表字段，20/20 题按内容匹配固定评分表；旧 AI 结果不自动重批
- 当前重点：请管理员放行校园网到新机 TCP 5055（或提供反向代理）；老师审题、学生密码、HTTPS 仍未完成

## Current Task

**学生首页 v2 + 教师试做边界 + 按钮修复（2026-11-22，已部署）**：

- 学生首页从“作业 + 练习两个清单”改为 **A 的下一步卡片 + B 的章节路径**：
  - 顶部显示学号、已完成 / 可做题 / 进行中；
  - 一个“下一步”大卡片：优先未完成的作业题，其次自由练习；显示作业 / 章节进度；
  - 作业保留紧凑入口，不复制整张作业页；
  - 章节路径只展示当前有题的章节，按 L01→L09 顺序展开；已交题可回看；
  - 暂无题目的章节合并成一行“暂未开放：L04 · …”，不再铺空卡片。
- 权限边界：
  - 学生直接访问 `/grading`、`/teacher/ai`、`/generate` 等教师页 → **404**，不再 302 回学生首页；
  - 教师访问 `/q/<qid>`、作业内做题页 → 进入 **教师试做沙盒**，有横幅“教师试做 · 不计入学生成绩”；
  - 试做使用 `__tryout__:<teacher>` 身份，不建 students 行，不进入学生提交 / 导出；可保存、校验、提交，但不跑 AI 复核、不写学生记忆；
  - 教师从题目教师视图可直接点「试做本题」；学生访问教师试做 attempt → 404。
- 本地与服务器验证均通过；服务器数据未覆盖。

- 出题页的「End / New draft / 删除题目 / 清空模型」原来依赖原生 `confirm()`；在嵌入浏览器里会被静默拦掉，
  表现为按钮点下去没反应。现改为页面内确认框（`ui.js`）；`app.js` / `style.css` 加版本参数，避免旧缓存。
- 2026-11-23：本地生成 L07–L09 基础题 G11–G16（各 2 道 draft，待审）；设计、调研与验证见
  [docs/platform/15_L07-L09_基础题设计.md](docs/platform/15_L07-L09_基础题设计.md)。
- 2026-11-24：精简章节卡片；出题编辑器改为默认渲染 + 双击编辑；锚点/校验自动补输入形状；题面 minor/major 改动自动保留或重生成锚点/校验；已部署服务器。
- 2026-11-25：助教问答改为每场 **15 轮硬上限**；第 10 轮起在界面提示剩余轮数；模型上下文改为最近 **10 条消息（5 轮问答）**；学生明显跑题时提醒专注本题。已部署服务器。
- 2026-11-25：Follow-up v1：纸面小测规则入库、独立文件库、原 P4/P7 两道纸面样题（现 L02-P1-FU / L01-P4-FU）；后续已接入 followups 独立表和生成入口。
- 2026-11-25：题号统一为 L01-P1…L09-P3（MIX 预留 cross-P*）；父题对应：P1→L01-P1、P2→L01-P2、P3→L01-P3、P7→L01-P4、P4→L02-P1、P5→L03-P1、P6→L03-P2；旧编号保留在 design.legacy_code。
- 2026-11-25：AI 出题页保存后新增第 4 步纸面 Follow-up 生成；结果独立写入 followups 表（parent_question_id + parent_code），并可在父题教师页查看 Follow-up 列表和详情页。
- 2026-11-25：章节卡片在标题下恢复章节简介，并去掉两行截断/省略号，完整展示（教师首页 + 学生路径）。
- 2026-11-25：Follow-up 生成结果可在出题页直接编辑：题面、答案、交付要求、rubric 都可改；渲染预览 + 双击编辑 + 保存，行为与 AI 出题编辑一致。
- 2026-11-26：AI 批改 v5 **已部署到新机 10.121.75.78（2026-11-26 19:36）**。固定评分表 `platform/grading_rubrics.json`（25 条 rubric，按题目内容指纹匹配，本地 24 题、线上 20 题 20/20 匹配）；提交冻结 revision/rubric/锚点/checks；SQLite 持久任务队列 + lease + CAS；详情/列表/CSV 统一走 `grading.compute_final()`，失败/待复核/pending 不冒充完整总分。规则见 `docs/platform/17_AI批改规则.md`。部署只做新增表/字段的兼容迁移（5 张表 + submissions/grades/ai_reviews 各 revision_id 等），未覆盖正式 DB/.env，教师密码哈希与题目内容不变。本轮不自动生成新题 rubric，无匹配时显式 needs_review；旧 AI 结果需教师手动重跑，不自动批量花费。

## What Works

### 登录与角色

- `/login` 先选学生 / 老师（开发者）。
- 学生：输入 8 位学号直接进入；密码尚未实现。
- 老师：`teacher1` + 密码；老师与开发者是同一角色。
- 会话：Flask signed session，`HttpOnly` + `SameSite=Lax`，30 天有效。
- 学生只能访问自己的 attempt；旧的 `/mode/*`、`/dev/as/*`、`/api/enter` 已删除。

### 学生端

- 首页：下一步卡片 + 作业入口 + 章节路径。
- 做题：题面、公式、锚点、三步校验、AI 助教、提交判定。
- 做题页支持中英切换（`?lang=zh`）。
- 学生可接入自己的模型（DeepSeek / Kimi / Qwen / GPT + 自定义），Key 只存服务器。
- 练习页不再单列成几十张卡，题目收进章节路径。

### 教师端

- 课程与章节、作业批改、提交详情、交互分、成绩 CSV。
- AI 出题：A 题面 / B 锚点 / C 校验 / D 评分与界面；草稿人工审核后入库。
- 结构化编辑：题面分块、每个锚点一个文本框、每个校验一个文本框、底部单一 AI 交互栏。
- `alignment`：说明题面如何体现老师选择的约束 / 判断类型 / 认知活动。
- 出题模型：教师级配置，支持四家预设 + 自定义 OpenAI 兼容接口。
- 教师可从题目页「试做本题」，进入隔离的试做沙盒。

## Online State

| 项 | 当前值 |
|---|---|
| URL | 新机 <http://10.121.75.78:5055/>（本机 / SSH 转发正常；校园网 5055 待放行）；回退 <http://10.120.17.126:5055/> |
| 服务器 | 新机 Ubuntu 24.04 / 16C32G / `/home/Zhiyuan-Zhou/mathforai`；旧机 Ubuntu 22.04 继续运行 |
| 运行方式 | 新机 gunicorn（2 worker × 16 gthread）+ 用户 cron；旧机 Flask + cron |
| 备份 | 新机 `backups/`（目录 700、文件 600），每日 03:10 `scripts/backup.py`，cron 前 `umask 077` |
| 题库 | 20 道；L01-P1…L09-P3（MIX 预留 cross-P*） |
| 状态 | active 8 / draft 12；L04-P1…L09-P3 为 draft |
| AI 批改 v5 | 已部署（2026-11-26）；固定评分表 25 条，线上 20/20 按内容匹配；新增 5 张表已迁移，`grading_jobs=0`；旧 AI 结果需教师重跑 |
| 题目语言 | 服务器全英文；中文靠 `work_zh.json` 覆盖层显示 |
| 学生账号 | 首次输入 8 位学号自动建档 |
| 老师账号 | `teacher1`（初始密码由用户指定；库中只存哈希；迁移未重置） |
| 会话密钥 | 新机 `.env` 从旧机安全复制并保留 `MATH_SECRET`；未输出内容 |
| 数据 | 新机 `data/question_bank.db`（旧库在线快照）；旧机数据保留作回退 |

## Key Decisions

- **学生首页 = 下一步 + 路径**：先给行动，再给结构；不用排行榜、连续天数等没有数据支撑的指标。
- **学生 / 老师彻底分离**：不靠前端隐藏按钮，路由和 API 按会话角色校验。
- **老师 = 开发者**：不再有单独开发者角色；老师保留试做能力。
- **试做必须是沙盒**：不能复用学生 attempt 或学生身份，也不能进研究数据。
- **学生先只用学号**：密码后续加；当前不是强认证，正式上线前必须补。
- **题目内容与过程数据分开**：题目、锚点、校验进题库；作答、对话、事件进 attempts / events。
- **老师改题优先**：AI 只给建议；机器检查敢挡，老师决定是否入库。
- **模型默认关思考**：出题 / 判分默认 `deepseek-flash`，避免思维链吃满 tokens。
- **原始课程材料不入 git**：PDF 体积大、版权敏感；见 `DATA_NOT_INCLUDED.md`。

## Blockers / Risks

- **新机 5055 外部被拦（当前第一阻碍）**：新机本机 / SSH 转发访问 `127.0.0.1:5055` 正常，但 Windows 与旧机直连 `10.121.75.78:5055` 均超时；新机 `ufw` active。需要管理员放行校园网到 TCP 5055，或提供校内反向代理（443/80）。不改防火墙、不用 root。
- **学生没有密码**：知道 8 位学号即可进入，试用期可接受，正式上线前必须加密码 + 限流。
- **老师没有改密入口**：`teacher1` 初始密码是临时方案，正式上线前换成强密码并支持改密。
- **HTTP**：新机当前仍是 HTTP，学号 / 密码在 HTTP 上明文传输；外部端口放行后仍需 HTTPS。
- **备份恢复演练**：新机已装每日 03:10 在线备份并跑通一次 integrity_check，但尚未做完整恢复演练。
- **旧机仍是 Flask**：旧地址作为回退继续运行，不是生产形态；新机不再使用 Flask 自带服务器。
- **题目未齐**：服务器 active 8 / draft 12；L07–L09 英文草稿（L07-P1/P2、L08-P1/P2、L09-P2/P3）已入库，中文覆盖层已合并，待教师审题启用；本地中文草稿保留。
- **外部模型**：Kimi / Qwen / GPT 没有真实 Key 做过端到端；本轮只验证 DeepSeek 网络可达与 `has_key=true`，未做付费模型调用。
- **AI 批改 v5 边界**：只有新提交才冻结 rubric/入队；旧 `ai_reviews` 不能安全映射到固定项，旧提交显示待处理，教师需在详情页手动重跑；没有新题自动 rubric，补表后旧提交也要重新提交才使用新表。旧 AI 结果不会自动批量重批。

## Next Action

1. **放行新机 5055**：请网络管理员允许校园网访问 `10.121.75.78` TCP 5055，或给校内反向代理 / 443；放行前对外仍用旧地址回退。
2. **老师审题**：逐题看 L04-P1…L09-P3 的题面、标准解答、锚点、校验；合格后启用。
3. **审 L07–L09 新题**：服务器英文 L07-P1/P2、L08-P1/P2、L09-P2/P3（六道 draft）逐题审、试做、启用；本地中文草稿保留作对照。
4. **学生密码**：首次改密、老师改密、登录失败限流。
5. **HTTPS + 恢复演练**：新机端口放行后配 HTTPS；用一次备份做恢复演练。
6. **真实模型**：Kimi / Qwen / GPT 各用真实 Key 走一次「保存并测试 + 出题」。
7. **老师试用反馈**：重点看事件是否落库、试做是否顺手、学生首页是否一眼知道下一步。
8. **使用 AI 批改 v5**：新提交自动入队；旧 AI 结果由教师手动重跑；新题定稿前先补固定评分表（本轮未实现自动生成）。

## Verification

- `python platform/smoke_test.py`：全部通过（含登录、教师试做、学生不能访问教师页、越权作答、旧入口 404）。
- `python scripts/smoke_composite.py`：全部通过（综合题闸门 + 生成页接线）。
- 本地英文界面：学生首页和教师试做页均无中文残留；桌面 / 手机截图检查通过。
- 服务器：active 8 / draft 6 未变；学生教师页 404、教师试做页 200、试做 API 返回沙盒、学生访问试做 attempt 404。
- 服务器部署后 `/api/health` 正常，数据库未覆盖。
- 2026-11-23：L07–L09 英文版以 draft 导入服务器（G08–G13），服务器现存 20 题（active 8 / draft 12）；中文覆盖层合并后，服务器 `/q/<qid>` 英文页与 `?lang=zh` 中文页均返回 200，标题语言正确；导入前已备份服务器数据库。
- 本地题库新增 L07–L09 基础题 G11–G16（draft）：六份产物的 final_gates、页面渲染、锚点校验与 smoke test 均通过；服务器未同步。
- 2026-11-24：本地浏览器实测出题编辑器预览：5 个 Markdown 块默认渲染，双击进入 textarea，失焦后重新渲染；当时教师首页章节卡无 summary/nodes。smoke test 通过（含预览接口、矩阵形状补齐、题面 minor/major 分级）。服务器已重新部署代码（20 题未变，DB 未覆盖）。
- 2026-11-24：服务器复验：/api/gen/render 返回 HTML；work_zh 覆盖层 20 条；/api/health 正常，题库仍为 20 题（active 8 / draft 12），未覆盖数据库。
- 2026-11-25：助教轮数限制：本地 API 实测第 10 轮返回“还剩 5 轮”提示、第 15 轮后返回 429，上下文注入最近 10 条消息；work 页包含 15/10 配置与提示框；smoke test 全部通过。服务器复验 `ASK_LIMIT=15`、`ASK_WARN_AT=10`、prompt=help-v7、work 页 data attrs 与静态资源均正确，题库仍为 20 题。
- 2026-11-25：Follow-up v1 规则与样题：`data/followups/bank.json` 2 题（L02-P1-FU / L01-P4-FU）JSON 校验通过；父题 code/章节匹配；两题均为纸面格式、无 AI、原题不可见、new_nodes/new_theorems 为空、rubric 各 10 分；答案为独立复算。
- 2026-11-25：题号迁移已在本地和服务器执行；服务器 20 题当前编号 L01-P1…L09-P3，work_zh 20 条同步；followups 表已建，L02-P1-FU / L01-P4-FU 已入库；父题教师页显示 Follow-ups 列表，详情页 200；章节简介完整展示；服务器 Follow-up 编辑 API 实测 200；备份在 data/question_bank.db.before_renumber_*。
- 2026-11-26：新机部署完成。旧库在线快照迁移，新库 integrity=ok，22 张表行数与旧库完全一致；20 题（active 8 / draft 12）、1 teacher、2 students、5 attempts、2 followups；teacher 密码哈希未变。新机 `/api/health` 200；SSH direct-tcpip 验证 `/login` 200、`/static/style.css` 与 `/static/app.js` 200、`/grading` 与 `/teacher/ai` 未登录 302 回登录。断开 SSH 重连后 PID 1555608 不变。首次备份 integrity=ok，目录 700 / 文件 600；cron 已加 `umask 077`。隔离副本运行 `smoke_test.py` 全部通过（rc=0）；`smoke_composite.py` 中文模式全部通过（rc=0），英文模式有 2 条语言断言失败（MIX 名称、综合题入口文案），非功能故障。外部 Windows 与旧机直连 `10.121.75.78:5055` 均超时，本机 200；新机 `ufw` active，待管理员放行。
- 2026-11-26：AI 批改 v5 本地测试：`platform/test_grading_v5.py` 31 项全过（隔离 DB/stub）；`test_grading_sources.py` 44/44 local/deployed fingerprint 匹配；`smoke_test.py` 与 `scripts/smoke_composite.py` 在隔离 DB 副本上全部通过；`platform/grading_rubrics.json` 与 Codex seed SHA-256 一致。5 个合成案例真实模型小样 5/5 与固定 item 预期一致（总 6 次调用，含空证据校验修复后 1 次重试），记录在 `outputs/dsh/grading-live-evaluation.json`。
- 2026-11-26 19:36：AI 批改 v5 部署到新机。14 个白名单文件远端 SHA-256 与本地完全一致；迁移前私有备份 `backups/deploy-v5-20261126-193626`（700，DB 快照/文件 600，integrity=ok）；仅新增 `submission_revisions/ai_review_runs/item_grades/teacher_reviews/grading_jobs` 5 张表和 `submissions/grades/ai_reviews.revision_id`、`ai_reviews.status`，未覆盖正式 DB/.env；teacher 密码哈希、.env SHA-256、20 题内容 hash、既有 22 张表行数全部不变。Gunicorn 重启为 PID 1901779（master + 2 worker），health 200；两个 worker 各有 1 个 0.5s 轮询线程，`grading_jobs=0`，未发模型请求。教师会话只读核验 `/grading` 200、作业批改页 200、现有 open attempt 详情 200、CSV 200（无已提交 attempt，仅表头）；匿名 `/grading` 302，学生会话访问教师页 404。线上 20 题评分表 20/20 按内容匹配；断 SSH 重连 PID 不变；本次启动 error.log 无 Traceback/ERROR。Windows 直连 5055 仍 3 秒超时，经 SSH direct-tcpip 核验应用正常，未改防火墙/代理。

- 浏览器实测（`window.confirm` 强制禁用）：草稿 End 弹出页面内确认框并发出 `POST /close`；取消不发请求；New draft / End this draft 同样可用；Ask AI 空指令有提示。
## Local Commands

```powershell
python -m pip install -r requirements.txt
python platform/app.py                 # 本地中文界面，http://127.0.0.1:5055
$env:MATH_LANG='en'; python platform/app.py   # 本地英文界面
python platform/smoke_test.py
python scripts/smoke_composite.py
```

服务器部署：见 `docs/platform/12_部署指南.md`；旧机 `scripts/deploy_remote.py` 不覆盖服务器数据库，且不适用于新机。新机运维用 `scripts/run_gunicorn.sh` / `scripts/watchdog_gunicorn.sh`。

## Reading Order

1. [README.md](README.md) — 项目是什么、怎么跑
2. [MAP.md](MAP.md) — 目录地图
3. 本文件 — 当前状态、风险、下一步
4. [docs/platform/12_部署指南.md](docs/platform/12_部署指南.md) — 服务器 / 认证 / 上线
5. [docs/README.md](docs/README.md) — 设计文档索引
