# Follow-up 独立题库 v1

> 纸面小测用，不是交互题；不进入平台 questions 表，不触发学生端 AI。

## 文件

- bank.json：规范化题库（机器读取的规范源）。
- L02-P1-FU.md：L02-P1（原 P4）的 Follow-up，纸面题 + 答案 + rubric。
- L01-P4-FU.md：L01-P4（原 P7）的 Follow-up，纸面题 + 答案 + rubric。

## 约定

- 每题通过 parent_code 关联原题；parent_question_id 在 v1 为空，未来导入数据库时按 code 解析。
- 当前两题 status=draft，需教师审核。
- 题目为英文，跟随原 P4/P7（现 L02-P1/L01-P4）的语言。
- 不允许在小测中显示原题题面、原题答案或原题 AI 对话。

## 规则

见 [docs/platform/16_Follow-up题生成规则_v1.md](../../docs/platform/16_Follow-up题生成规则_v1.md)。
