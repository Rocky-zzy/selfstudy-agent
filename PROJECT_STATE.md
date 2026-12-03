# Project State

> 最后更新：2026-12-03（Asia/Shanghai）

## Goal

**从零设计**《人工智能中的数学》的作业平台：学生读题、自己写、向 AI 求助、跑三步校验、提交；
平台把过程证据变成作业交付物的一部分，同时变成研究数据。
**以项目落地为第一目的**（约 200 名学生，明年春季）。

## Current Phase

**平台端 v0.1 试用版已部署；新 16C32G 服务器已装好，但校园网到 5055 尚未放行。**

- 新机地址：<http://10.121.75.78:5055/>（新机本机与 SSH direct-tcpip 验证正常；Windows 直连、旧机直连 5055 均超时，待管理员放行）
- 回退地址：<http://10.120.17.126:5055/>（旧机继续运行，本轮未停止/未改旧平台）
- 新机：Ubuntu 24.04，16C/32G，`/home/Zhiyuan-Zhou/mathforai`，Flask 3.1.3 + gunicorn 27.0.1（2 worker × 16 gthread，0.0.0.0:5055）；用户 crontab `@reboot` + 每分钟 watchdog + 每日 03:10 备份
- 题库：21 道（原 20 题 + test1 新题 `q_196e57eb0d`；active 8 / draft 13），由旧机 SQLite 在线快照迁移；新库各表行数与旧库一致
- AI 批改 v5 已于 2026-11-26 部署到新机：新增 5 张表 + 3 张既有表字段，20/20 题按内容匹配固定评分表；旧 AI 结果不自动重批
- 当前重点：请管理员放行校园网到新机 TCP 5055（或提供反向代理）；老师审题、学生密码、HTTPS 仍未完成
- 2026-11-29：线上 20 题审查修订已部署到新机：英文主库 20/20、中文覆盖 20/20、v2 rubric 20/20，8 active / 12 draft，checks 15；部署前备份 integrity=ok。
- 2026-11-30：test1 体检修复已部署到新机：27 个白名单文件 SHA-256 与本地一致；正式库只升级 L03-P1（新中英解答、英文指纹 `6f5e3d2e…`、`rubric-L03-P1-v3`），其余 19 题与 test1 新题内容不变；`snapshots.anchors` 已补列。线上 test1 9.5/10、3 轮对话/2 次 check 与历史评分逐记录不变；备份 `backups/test1-fixes-20261130-214637`（integrity=ok）。
- 2026-12-01：学生端“错题与复盘”v1 已部署到新机：16 个白名单文件 SHA-256 16/16；只新增 `review_marks/review_corrections/review_correction_jobs` 3 张表与 5 个索引，既有 27 张表逐行摘要不变；备份 `backups/mistake-review-20261201-131059`（integrity=ok）；新 PID 1343234、health 200、2 worker；test1 9.5/10、3 轮/2 check 不变；watchdog 恢复；真实模型未调用。
- 2026-12-02：教师批改页单条 test 展示与导出按钮布局修复已上线新机：3 个白名单文件 SHA-256 3/3；备份 `backups/grading-display-20261202-214328`（integrity=ok）；新 PID 3585058、health 200、2 worker；test1 9.5/10、6 条对话、2 次 check 与 30 张表摘要不变；watchdog 恢复；未调用模型。
- 2026-12-03 00:10：教师端题目对照页滚动、题卡「有子题」标记和右上角子题入口已上线新机。9 个文件 SHA-256 与本地一致，服务在新 SSH 连接中复查 health 200、PID 3754639，2 worker，watchdog 原样恢复。以 `developer1` 只读核验 L02-P1 题卡、对照页、教师页、L02-P1-FU 详情和原批改入口。备份 `backups/followup-ui-20261203-001004`（integrity=ok），部署前后 30 张表摘要一致。
- 2026-12-03 09:09：批改与订正的完整评分材料、出题 AI 复核状态和 Tutor 公开填值上下文已上线新机。6 个运行文件 SHA-256 与本地一致，新 SSH 连接复查 health 200、PID 180401，2 worker，watchdog 原样恢复。教师出题／批改页和 L02-P1 中英文作答页均返回 200。服务器隔离库配合模拟模型验证了超时重试、初评与订正证据及 Tutor 中英文请求。备份 `backups/agent-prompt-audit-20261203-090947`（integrity=ok），部署前后 30 张表摘要一致。

- 2026-12-03 11:41：跨讲图谱与教师出题选项已部署到新机。7 个运行文件 SHA-256 与本地一致，新 SSH 连接复查 health 200、PID 354677、2 worker，watchdog 原样恢复。以 `developer1` 核验综合出题页和 8 条推荐组合，服务器隔离库用模拟模型通过选点、双语约束、作答证据及草稿恢复检查。备份 `backups/graph-authoring-20261203-114111`（integrity=ok），部署前后 30 张数据库表摘要一致。

- 2026-12-03 14:25：Tutor help-v11、Follow-up 候选设计、教师逐条复核及出题流式阶段进度已上线。11 个运行文件 SHA-256 全部一致，新 SSH 连接复查 health 200、PID 544283、2 worker，watchdog 原样恢复。以 `developer1` 核验子题设计页和教师提交详情；服务器隔离库通过子题生成、版本保护及流式事件测试。备份 `backups/teacher-workflows-20261203-142523`，数据库完整性检查通过，30 张表摘要一致。

## Current Task

**学生端“错题与复盘”v1（2026-12-01 13:11 已部署）**：新增学生 nav/首页入口、`/student/review` 列表与详情、做题页 AI 反馈连接（2s→5s 单 timer 轮询）、收藏/笔记/草稿、单题订正与独立核验队列。来源按 `attempt.assignment_id`；只收录已交的确定错误/漏答/失败 check，未跑 check 标待补验证，仅交互分扣分、未交、试做不收集；状态不依赖 `fin.complete`。订正只写 `review_marks/review_corrections/review_correction_jobs`，不调用原 `api_submit`、不改原提交/成绩/教师改判/AI 评分；assessment_hash 排除交互分，旧任务/旧判定 CAS 后标 stale。隔离 fixture 集中脚本 74/74 通过；二轮增量 `check_followup.py` 37/37 通过，覆盖 manual 锚点、hash 排除 status/交互、并发幂等、lease/hash fail-closed、不截断草稿、requirements 隐藏与证据、work_zh、列表计数和逗号解析。Codex 已完成实际浏览器验收：1440/390 列表详情无横向溢出、KaTeX 可用；收藏/笔记保存；文字 manual+vectors 订正 passed，核验期间新输入 draft 完全保留且不自动重载，查看结果后草稿恢复；分数/空格向量订正 passed 且原 checks 重核验 passed。部署更新 16 个白名单文件，新增 3 张 review_* 表/5 索引，未改既有 27 张表逐行数据；新 PID 1343234，health 200，test1 仍 9.5/10、3 轮/2 check；watchdog 原样恢复；模型均 stub，未发真实模型请求。备份 `backups/mistake-review-20261201-131059`。Git 提交由 Codex 处理。机制与边界见 [docs/platform/20_错题与复盘.md](docs/platform/20_错题与复盘.md)。

**test1 体检修复（2026-11-30 已部署）**：27 个白名单文件已上线；正式库只升级 L03-P1（新中英解答、`rubric-L03-P1-v3`），`snapshots.anchors` 已补列，线上 test1 的 9.5 分/3 轮对话/2 次 check 未变。部署与验收见 `outputs/test1-fixes/deploy-report.md`。

**线上 20 题审查修订包（2026-11-28 完成，2026-11-29 已部署）**：

- 新增 `data/question_bank/reviewed_20261128.json`：20 题版本化双语修订包，含基线完整指纹、修订指纹、英文/中文题面、交付、要求、解答、锚点、checks、ui、design.maps_to/hidden_test 与逐题变更摘要。
- `platform/work_zh.json` 20 条中文覆盖层同步，每条按英文/中文完整修订指纹匹配（不再按 id/code 回退）；`platform/seed_paper.json` 与 `platform/bank_en.json` 中原有 7 题同步修正，重启 `sync_seed_meta`/英文覆盖不会把锚点改回旧版。
- `platform/grading_rubrics.json` 追加 20 条 v2（正文各 3 项 ×1 分），旧 25 条与旧指纹保留；旧 44 个 local/deployed 源仍 44/44 匹配。
- 新增 `scripts/apply_question_review.py`：默认 dry-run，`--apply` 才写；按完整基线指纹匹配，SQLite backup API 备份、事务内复核、冲突跳过；不改 status/code/id/chapter/points/账号/作答。
- 新增 `platform/static/numparse.js` 受限数值解析（分数、根式、四则、括号；无 eval），锚点与 check 共用；无效输入保留原文并提示。投影/标准正交基的容差显式 1e-3，旧默认 1e-6 兼容。
- 2026-11-29 00:44 已部署到新机：17/17 文件 SHA-256 与本地一致；正式库 `--language en` 应用 20 题（changed=20，0 missing/conflict/error）；部署前私有备份 `backups/question-review-20261129-004346`（700，DB/文件 600，integrity=ok），应用脚本另存 `db-before-apply/question_bank.db.before_review_20261129-004418`。新 master PID 1369487（2 worker × 16 gthread、--preload、0.0.0.0:5055），health 200；服务端签名教师会话只读 GET 核验 20/20 中文页、4 道重点题英文页与教师页；断 SSH 重连 PID 不变；部署后 error.log/gunicorn.out 无 Traceback/ERROR。Windows 直连 5055 仍 3 秒超时，SSH direct-tcpip GET `/api/health` 200、服务器本机 HTTP 200 证明服务正常，未改防火墙/代理。
- 部署未改账号、作答、成绩、revision、作业关系、`.env`、教师凭据摘要或 12 道 draft 状态；未发模型请求、未跑旧 31 项/smoke 全套。过程与独立复核见 `work/question-review-deploy/result.json`、`readonly_verify.json`、`manifest.json`。
- 本地 `data/question_bank.db` 最终 4 道完整指纹匹配题为最终版（本轮升级 L01-P1 的措辞版、此前升级 L01-P3 中间版/补齐 delivery），最终备份 `data/backups/question_bank.db.before_review_20261129-002825`（integrity=ok）；15 道同 code 不同内容的本地题保持原样，L09-P3 本地不存在。
- 验收返工已补：前端数值采集顺序与 raw 回填、提交时按当前 anchors 确定性重核验 check、v2 中英 40/40 指纹、`--language zh` 应用、公开锚点 number 不露 min/max、题面/交付去答案泄漏、正文评分对象/理由分离、`sync_seed_meta`/`bank_en` 完整匹配保护、中文覆盖完整指纹与真实题 id、bank_en labels 7/7。检查总数 27→15。

### 上一项：学生首页 v2 + 教师试做边界 + 按钮修复（2026-11-22，已部署）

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
- 错题与复盘：学生 nav 与首页有入口和待复盘数；列表默认待订正，可切全部/已通过/收藏/待复核，按来源与章节过滤；详情显示冻结题面、原作答、前 3 个关键问题、证据/理由/需补正、可折叠标准解答；订正草稿服务端保存，可反复提交并由独立队列核验。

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
| 题库 | 21 道（原 20 题 + test1 新题 `q_196e57eb0d`）；L01-P1…L09-P3（MIX 预留 cross-P*） |
| 状态 | active 8 / draft 13（原 20 题为 8 / 12；test1 新题 1 道 draft） |
| AI 批改 v5 | 已部署（2026-11-26）；固定评分表 46 条（旧 25 + 20 题 v2 + `rubric-L03-P1-v3`），线上 20/20 按修订后内容匹配；新增 5 张表已迁移，`grading_jobs=1 completed`（test1）；旧 AI 结果需教师重跑 |
| 20 题修订 | 已部署（2026-11-29 00:44）；20/20 英文修订指纹、20/20 中文覆盖、20/20 v2 rubric；checks 15；备份 `backups/question-review-20261129-004346` |
| test1 修复 | 已部署（2026-11-30 21:46）；27 个白名单文件；L03-P1 新解答 + `rubric-L03-P1-v3`；备份 `backups/test1-fixes-20261130-214637`；`snapshots.anchors` 已迁移 |
| 错题与复盘 v1 | 已部署（2026-12-01 13:11）；16 个白名单文件；新增 3 张 `review_*` 表 + 5 索引；PID 1343234；备份 `backups/mistake-review-20261201-131059`；线上 `review_*` 0 行、无模型调用 |
| 题目语言 | 服务器全英文；中文靠 `work_zh.json` 覆盖层显示 |
| 学生账号 | 首次输入 8 位学号自动建档 |
| 老师账号 | `teacher1`（初始密码由用户指定；库中只存哈希；迁移未重置）；`developer1`（2026-11-30 新增，用户私人教师端试用/演示账户，库中只存哈希） |
| 会话密钥 | 新机 `.env` 从旧机安全复制并保留 `MATH_SECRET`；未输出内容 |
| 数据 | 新机 `data/question_bank.db`（旧库在线快照）；旧机数据保留作回退 |

## Key Decisions

- **学生首页 = 下一步 + 路径**：先给行动，再给结构；不用排行榜、连续天数等没有数据支撑的指标。
- **学生 / 老师彻底分离**：不靠前端隐藏按钮，路由和 API 按会话角色校验。
- **错题复盘只读原判定**：自动收录读时从 `grading.compute_final()` 派生；订正走新表与新队列，原成绩、教师改判、AI 评分和 check 历史不被改写。只有交互分扣分不算错题；未跑 check 标待补验证。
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
- **题目未齐**：服务器 21 道，active 8 / draft 13（原 20 题为 8 / 12，test1 新题 `q_196e57eb0d` 为 draft）；L07–L09 英文草稿（L07-P1/P2、L08-P1/P2、L09-P2/P3）已入库，20 题修订与中文覆盖层已于 2026-11-29 部署；draft 仍需教师逐题审后启用。
- **外部模型**：Kimi / Qwen / GPT 没有真实 Key 做过端到端；本轮只验证 DeepSeek 网络可达与 `has_key=true`，未做付费模型调用。
- **AI 批改 v5 边界**：只有新提交才冻结 rubric/入队；旧 `ai_reviews` 不能安全映射到固定项，旧提交显示待处理，教师需在详情页手动重跑；没有新题自动 rubric，补表后旧提交也要重新提交才使用新表。旧 AI 结果不会自动批量重批。
- **错题与复盘 v1 边界**：已上线，只新增 3 张 `review_*` 表；线上 `review_*` 均 0 行，没有真实订正任务；`review_correction` 仅做结构/单元与 stub 浏览器验证，真实模型表现待观察；无冻结 revision 的旧提交仍只读。

## Next Action

1. **放行新机 5055**：请网络管理员允许校园网访问 `10.121.75.78` TCP 5055，或给校内反向代理 / 443；放行前对外仍用旧地址回退。
2. **老师审题**：逐题看 L04-P1…L09-P3 的题面、标准解答、锚点、校验；合格后启用。
3. **审 L07–L09 新题**：服务器英文 L07-P1/P2、L08-P1/P2、L09-P2/P3（六道 draft）逐题审、试做、启用；本地中文草稿保留作对照。
4. **学生密码**：首次改密、老师改密、登录失败限流。
5. **HTTPS + 恢复演练**：新机端口放行后配 HTTPS；用一次备份做恢复演练。
6. **真实模型**：Kimi / Qwen / GPT 各用真实 Key 走一次「保存并测试 + 出题」。
7. **老师试用反馈**：重点看事件是否落库、试做是否顺手、学生首页是否一眼知道下一步。
8. **使用 AI 批改 v5**：新提交自动入队；旧 AI 结果由教师手动重跑；新题定稿前先补固定评分表（本轮未实现自动生成）。
9. **20 题修订已部署（2026-11-29）**：备份与验收证据见 `work/question-review-deploy/`；后续只需教师查看并决定是否启用 draft，不需要再次部署同一修订包。
10. **test1 修复已上线（2026-11-30）**：只读页面与线上 test1 记录已验收；后续观察 `review-v6` / `help-v9` 的实际模型表现，不再重复部署同一包。备份与证据见 `work/test1-fixes-deploy/` 和 `outputs/test1-fixes/deploy-report.md`。
11. **错题与复盘 v1 已上线（2026-12-01 13:11）**：只读页面与 test1 保护已验收；备份与证据见 `work/mistake-review-deploy/` 与 `outputs/mistake-review/deploy-report.md`。后续观察真实模型表现（当前仍 stub），并按试用反馈决定是否扩大范围。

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

- 2026-11-28：20 题审查修订包本地验证：初轮集中脚本通过；验收返工新增定向验证通过（前端真实 work.js DOM harness：1/0 阻止/修正可提交/raw 回填/未用 check 不挡；真实提交路由：check 通过后改错锚点冻结 false；中英 rubric 40/40；`--language zh` 应用/幂等；startup sync 保护；公开锚点 min/max；中文覆盖完整指纹两例；bank_en 7/7）。`platform/test_grading_sources.py` 44/44；未跑旧 31 项/smoke 全套，未调用真实模型。本地库最终 4 题，最终备份 integrity=ok。DSH 自身 sandbox 不能启动 Edge；Codex 已独立实际 Edge 验收通过。

- 2026-11-29 00:44：20 题修订部署到新机。17 个白名单文件安装后 SHA-256 与本地 17/17 一致；正式库 `scripts/apply_question_review.py --apply --language en` 报告 changed=20、missing/conflict/errors=0；部署前 DB 快照与应用前快照 integrity=ok，目录 700、文件 600；20 题最终英文修订指纹 20/20、v2 rubric 20/20、`work_zh` 20/20，status 仍 8 active / 12 draft，id/code/chapter/分值/checks 15 全部保持；账号、作答、成绩、revision、作业关系表摘要与 `.env`/教师凭据摘要未变。Gunicorn 按原配置重启为 PID 1369487（master + 2 worker，2×16 gthread、--preload、0.0.0.0:5055），health 200；换新 SSH 连接后 PID 不变；watchdog cron 原样恢复并连续空跑，未触发日志截断。服务端签名教师会话只读 GET 核验 20/20 中文页、`/grading` 200、重点题 L01-P4 2×2、L03-P1 分数提示、L07-P2 开放点、L09-P1 不露答案范围；未创建学生/attempt/check/提交，未发模型请求。Windows 直连 5055 仍 3 秒超时；SSH 与本机 HTTP 正常。

- 2026-11-30：新机新增教师 `developer1`。写入前用 SQLite backup API 建私有快照 `backups/teacher-account-20261130-142123`（目录 700、DB 600，integrity=ok）；事务内复核生产库 realpath，按现有 teachers 语义插入（id `tea_602c90fb0f`，只存 Werkzeug 哈希），teachers 1→2；teacher1 哈希与属性未变，其余 26 张表内容与表集合未变，integrity=ok、foreign_key_check 0；`/api/health` 200。执行器无明文密码，未在账号创建轮做真实登录；Codex 已在服务器本机用原密码独立登录：`POST /login/teacher` 返回 302 并跳转 `/`、取得会话，携带会话 GET `/` 与 `/grading` 均 200，页面显示 `developer1`，`last_login_at` 已更新。凭据与 cookie 未落盘。Windows 直连 5055 仍未放通，本轮未改防火墙或代理。

- 2026-11-30 21:46：test1 修复部署到新机。27 个白名单文件安装后 SHA-256 与本地 27/27 一致；远端预检仅 `base.html`（少末尾空行）与 `pipeline.py`（少一条注释和末尾空行）与 baseline 非逐字一致，无 SSO/别组新内容；`app.py` 与 baseline 完全一致。私有备份 `backups/test1-fixes-20261130-214637`（目录 700、DB/文件 600，DB 快照 integrity=ok，SHA-256 `ea2f4f87…2485`；含 ROLLBACK.md、protected/questions/snapshots 快照）。远端副本演练与正式应用均为 changed=1/upgraded=1/already=19，只有 `q_3ea40f60a1`（L03-P1）变化，questions 21（active 8 / draft 13），integrity=ok；L03-P1 英文指纹 `6f5e3d2e…7509`、`work_zh` 20/20、`rubric-L03-P1-v3`；`snapshots.anchors` 已补列，10 条历史快照旧列哈希不变、新列 `{}`。线上 test1 的 student 20261201、attempt `at_d9fc36c9264e`、revision `rev_bb61e695bd19`、job `job_31979ecbd7fd`、6 条消息/3 轮、2 次 check、9.5/10 与历史评分逐记录等于首次部署前快照；`q_196e57eb0d` 与 `fu_00322c0c5a` 仍 draft；无新模型请求/重批。服务重启为 PID 281296（2×16 gthread、--preload、0.0.0.0:5055），health 200；断 SSH 重连与两分钟后复查 PID 不变；页面只读 GET 通过（教师 developer1、学生 20261201、提交详情 Submitted/9.5/6 messages/3 turns、Follow-up 入口、generate、static 7/7）；新增 error.log 0 Traceback/ERROR；watchdog 原样恢复。前两次尝试因验收脚本 bug 自动回滚，用首次备份复核 test1 未变，第三次成功；详见 `outputs/test1-fixes/deploy-report.md`。Windows 直连 5055 仍 3 秒超时，未改网络。

- 浏览器实测（`window.confirm` 强制禁用）：草稿 End 弹出页面内确认框并发出 `POST /close`；取消不发请求；New draft / End this draft 同样可用；Ask AI 空指令有提示。
- 2026-12-01 13:11：错题与复盘 v1 部署到新机。16 个白名单文件安装后 SHA-256 16/16；预检 9 个等于本轮前 baseline、`work.css` 等于 test1 部署版本、6 个新文件，无 SSO/别组改动；私有备份 `backups/mistake-review-20261201-131059`（目录 700、DB/原文件 600，DB SHA-256 `5dc9d21a…0d28`，integrity=ok，含 ROLLBACK.md/保护快照）。生产副本连续两次 `work_store.init()` 与正式迁移均只新增 `review_marks/review_corrections/review_correction_jobs` 3 张表 + 5 个索引，既有 27 张表逐行行数与摘要不变，test1 保护记录逐条不变。新 Gunicorn PID 1343234（2×16 gthread、--preload、0.0.0.0:5055），health 200；新 SSH 连接 PID 不变，watchdog cron 原样恢复并在 13:12:01 空跑无重启。只读页面：教师 developer1 `/grading` 200，学生 20261201 复盘列表（open/all/zh）/详情/API/原工作页 200，`review.js` 200，教师页 404/API 403、匿名 302/401，API 无内部评分表/validator/raw/密钥泄露。`review_*` 均 0 行，`grading_jobs` 1 completed、`ai_review_runs` 1 completed，无新模型请求；test1 仍 9.5/10、3 轮/2 check。error.log 新增 10 行 Gunicorn 启停 INFO、0 Traceback/ERROR；Windows 直连仍 3 秒超时，未改网络。详见 `outputs/mistake-review/deploy-report.md` 与 `work/mistake-review-deploy/`。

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
- 2026-12-01：学生端错题与复盘 v1 本地验收。`work/mistake-review/check_review.py` 在隔离 fixture DB（`MATH_AI=stub`、`MATH_GRADING_WORKER=0`）**74/74 通过**：作业/练习来源、交互分不误收、check 未跑/失败/提交已通过、pending/failed/uncertain、教师逐项/整体改判、冻结题面、收藏/笔记/草稿恢复、订正通过/仍需修正/模型失败、NaN/超长/空必填/联合上下文超限、幂等/旧 tab 409/CAS/stale/lease、三角色边界、原提交/评分历史逐行摘要不变、migration 幂等、中英页面与 `?lang=zh`、JS `data-label` 对齐。二轮 `check_followup.py` **37/37 通过**：manual 锚点语义判定、hash 排除 fin.status/ai_status 与交互分、事务内并发幂等、latest-only 幂等、claim/lease 状态同步、空 hash fail-closed、草稿不截断、requirements 隐藏/逐字证据、work_zh 展示、note 候选/legacy、逗号解析。未发真实模型请求；未跑旧 31 项/smoke 全套；DSH 内 Edge headless 被沙箱阻断，Codex 已完成实际浏览器验收（1440/390 列表详情无横向溢出、KaTeX；收藏/笔记；文字 manual+vectors 与分数/空格向量订正 passed、草稿保留且不自动重载；证据 `work/mistake-review/browser-*.json` 与截图），模型均 stub。产物见 `work/mistake-review/` 与 `outputs/mistake-review/report.md`；线上部署见 2026-12-01 13:11 条目。
- 2026-12-01：本地浏览 fixture `work/mistake-review/run_fixture_server.py` 绑定 127.0.0.1:5063，manifest 固定写 `work/mistake-review/fixture/current-manifest.json`；Codex 已完成 1440/390 的实际浏览器验收（`browser-initial.json`/`browser-actions.json`/`browser-correction.json`/`browser-view-result.json`/`browser-numeric.json` 与截图）；DSH 不再启停该服务。
