# Codex → DSH（方案 A）

用户在 Codex 中讨论；Codex 规划、下发任务、检查结果；DSH 官方 headless CLI 执行。无需 MCP、插件或系统 PATH 修改。

## 使用

以后在本项目告诉 Codex「按 DSH 工作流完成……」即可。项目根目录 `AGENTS.md` 已定义默认职责和入口。

手动调用（PowerShell，项目根目录）：

```powershell
New-Item -ItemType Directory -Force outputs/dsh | Out-Null
@'
目标：……
范围：只修改……；保留现有无关改动。
验收：运行……，产物应满足……。
禁止：不得部署、提交、删除数据或读取密钥。
'@ | Set-Content outputs/dsh/task.md -Encoding utf8
python scripts/dsh_run.py --task-file outputs/dsh/task.md
```

Python 需要 3.9+；只使用标准库。`--session` 是脚本维护的别名，默认 `codex-main`；首轮自动建立真实会话，之后同一别名续接。新功能可换别名，或加 `--new-session`。`--workspace` 默认为项目根目录，可指定项目内子目录用于隔离测试；同一会话的工作目录不可变化。`--timeout` 默认 900 秒。脚本会在超时或 Ctrl+C 时终止该 CLI 的进程树。

CLI 默认位置为 `%LOCALAPPDATA%/Programs/DeepSeek Harness/resources/runtime/cli/bin/dsh.cmd`，可用 `DSH_CLI` 环境变量覆盖。任务经 UTF-8 stdin 输入；复杂多行中文不经过 cmd 引号转义。

## 输出与判定

每次执行都会向 stderr 打印运行目录。stdout 为最终回复。运行目录位于 `outputs/dsh/runs/<时间-随机值>/`，包含：

| 文件 | 用途 |
|---|---|
| `task.md` | 本次派工原文 |
| `events.jsonl` | 官方 CLI 的机器可读事件 |
| `stderr.log` | CLI 诊断 |
| `result.json` | 成功与否、退出码、耗时、工作目录、会话 ID |
| `report.md` | 启动脚本保证落盘的最终答复与运行结果 |

`outputs/dsh/sessions.json` 保存别名到真实会话的映射。`outputs/dsh/.run.lock` 使用操作系统文件锁，文件存在不代表正在运行，进程退出即释放。所有输出均沿用已有 `outputs/` Git 忽略规则。

退出码 0 需要同时满足：进程成功退出，官方返回 `final` 且结束原因是 `completed`，没有超时或输出错误。这只说明 DSH 运行完成；产物正确性仍由 Codex 核验。启动失败时可能没有完整报告，检查 stderr。

## 凭据、权限与桌面并存

- 使用启动环境中的 `DEEPSEEK_API_KEY`；缺失时仅从项目 `.env` 加载该字段，传入子进程，不写入 profile、不打印密钥。API 调用使用该 Key 的计费额度。
- `workspace-write` 配合 `approval-policy never`；权限不够时失败汇报，不等候无人可处理的交互审批，不自动切换 full-access。
- DSH 桌面保持开启没有问题；headless 启动独立进程，不依赖 GUI 存活。不要在桌面端同时操作相同文件或同一会话。脚本锁不能阻止 GUI 或直接 CLI 的并行写入。
- 不修改 Codex 全局审批配置。本聊天已授权 shell 调用；其他环境的组织策略或沙盒仍可能要求审批，应按实际规则处理。

## 本机验证（2026-11-26）

- CLI `0.2.2-rc.5` 的 help 确认 headless、JSON 事件、权限和续接参数可用。
- 原方案中的任意固定 `--session-id codex-main` 不可直接使用：官方要求该 ID 已存在；本脚本以别名映射解决。
- 不注入 API Key 时，默认 `deepseek-official` 返回 `MISSING_CREDENTIAL`；尝试进程级 `deepseek-account` 覆盖返回 `ACCOUNT_SIGN_IN_REQUIRED`，未修改用户 profile。因此本实现使用项目已有 API Key。
- 在 `outputs/dsh/smoke-20261126/` 中，官方 CLI 从 cwd 创建了 `probe.txt`，内容精确为 `DSH_CODEX_PROBE_20261126`，退出 0，含文件生成与检查的首轮总耗时约 18.22 秒。这是一次任务总耗时，不是纯启动基准。
- 对真实会话第二轮发送中文任务，不允许读文件或调用工具，DSH 凭上下文准确返回上轮文件名与字符串，耗时约 3.61 秒，退出 0。
- 通过最终的 `scripts/dsh_run.py` 入口再次验收：首轮生成含中文、双引号和 `$` 的文件（17.06 秒），Codex 读回全文精确匹配；第二轮不调用工具即返回上轮暗号和文件名（3.85 秒），会话 ID 保持一致，报告和事件均落盘。
- 持有项目锁时，第二个启动器立即退出 2；同一会话换工作目录被拒绝；1 秒超时探针终止 CLI 进程树并生成失败报告、退出 1。默认 `codex-main` 未绑定测试会话，留给首次正式派工。
- 项目原有大量未提交工作，探针只在 `outputs/` 中生成文件；接入未修改业务代码或 DSH profile。
