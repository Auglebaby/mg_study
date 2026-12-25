# 俊杰 Dify 工作流导出

本目录保留俊杰名下 11 个 Dify 应用的受控源稿：前 9 个为 2026-12-19 的初始导出来源，后新增的 `M5-08_general_dashboard_analysis.yml` 与 `M3-04_daily_report_analysis.yml` 是随后创建的独立应用源稿。初始 9 个由已登录的 Dify 工作室（`https://192.168.2.137`，工作区“不争's Workspace”，应用编辑者 Knight）逐应用执行“导出应用”，再从 `.ifpkg` 归档中取出原始 `app.yaml`。**初始导出**未改动节点、提示词或连线；随后按评审意见只加固了 7 份摘要工作流的规范化代码节点，详见下文“源稿护栏修订”。导出或修订均不等同于已重新发布/独立重跑验收；真实调用结果仍以对应运行记录为准。2026-12-21：M5-08 与 M3-04 日报分析分别作为独立应用真实导入并发布，以各自专属 Key 完成真实模型调用和页面验收；专属配置只在 ignored `.env`，本目录源稿不含凭据。

| 仓库源稿 | Dify 应用 | DSL 版本 | 节点数 | 节点类型 |
| --- | --- | --- | --- | --- |
| `M0-04_audit_review.yml` | 操作审计与 AI 日志 | 0.7.0 | 5 | start 1、code 2、llm 1、end 1 |
| `M5-01_customer_operations.yml` | M5-01 全域客户经营分析（月） | 0.7.0 | 5 | start 1、code 2、llm 1、end 1 |
| `M5-02_career_daily_report.yml` | M5-02 员工日报汇总（日） | 0.7.0 | 5 | start 1、code 2、llm 1、end 1 |
| `M5-03_weekly_employee_report.yml` | M5-03 员工日报周汇总（周） | 0.7.0 | 5 | start 1、code 2、llm 1、end 1 |
| `M5-04_psych_weekly_report.yml` | M5-04 学生心理健康周报（周） | 0.7.0 | 5 | start 1、code 2、llm 1、end 1 |
| `M5-05_complaint_weekly_report.yml` | M5-05 投诉处理周报（周） | 0.7.0 | 5 | start 1、code 2、llm 1、end 1 |
| `M3-04_voice_daily_report.yml` | M3-04 口述日报 | 0.7.0 | 4 | start 1、llm 1、code 1、end 1 |
| `M3-05_management_daily_review.yml` | M3-05 管理日报查阅与汇总 | 0.7.0 | 4 | start 1、llm 1、end 1、code 1 |
| `M3-07_newcomer_onboarding.yml` | M3-07 新人入职指引 | 0.7.0 | 6 | start 1、knowledge-retrieval 1、template-transform 1、llm 1、end 1、code 1 |
| `M5-08_general_dashboard_analysis.yml` | M5-08 通用分析工作流 | 0.7.0 | 4 | start 1、llm 1、code 1、end 1 |
| `M3-04_daily_report_analysis.yml` | M3-04 日报分析 | 0.7.0 | 4 | start 1、llm 1、code 1、end 1 |

新增的日报分析应用与既有“M3-04 口述日报”整理应用职责分离：前者只读给出写得如何、完成、风险/遗漏、建议和管理者提炼（见 [`单框日报与AI分析使用说明`](../../docs/模块功能使用说明/M3-04_单框日报与AI分析_使用说明.md)）；后者只提取五类待确认草稿，员工必须显式采用才会随原文保存。两份新增源稿由本仓新建并导入发布，不属于下文“初始 9 份导出未改动”的哈希校验范围。

## 导入与重绑定

1. 在 Dify 工作室逐个导入 `.yml`（或对应的工作流导入入口），核对版本为 0.7.0。`.ifpkg` 是平台导出包装，仓库只保存其中的 `app.yaml`，不需要提交归档或下载文件名。
2. 模型依赖及知识检索绑定的是原实例资源，导入其他实例后需重新选择工作区内的可用模型/知识库并复查节点引用；不要复用原实例的 API 密钥。
3. 导出中 `workflow.environment_variables` 均为空，未发现嵌入式应用密钥、Bearer 令牌或 `sk-`/`app-` 凭据。模型配置可能包含供应商/模型标识，不含访问凭据。
4. 源码与 Dify 线上版本、后端真实调用证据是三件事：本目录补上了可审查、可迁移的源稿，不替代发布记录的重新实测。

## 源稿护栏修订（2026-12-19，仅仓库源稿，未发布）

初始导出的 9 个文件均保留原始快照（修订前文件另存仓库外备份）；其后仅修改以下 7 个文件的工作流 `code` 节点内容，提示词、模型、变量、节点数量和连线未动：`M3-05_management_daily_review.yml`、`M3-07_newcomer_onboarding.yml`、`M5-01_customer_operations.yml`、`M5-02_career_daily_report.yml`、`M5-03_weekly_employee_report.yml`、`M5-04_psych_weekly_report.yml`、`M5-05_complaint_weekly_report.yml`。`M0-04_audit_review.yml` 与 `M3-04_voice_daily_report.yml` 不在本次改动范围。

规范化节点现在先去掉思考段并提取首个 JSON 对象，再按各域字段白名单重建；与旧版“缺键填 `""`/`[]`”不同，必填字符串/列表/布尔/嵌套字段缺失、类型错误、核心文本空白、列表或嵌套对象字段混入非字符串/空白条目都会使代码节点失败，不再输出半成品。未知键仍丢弃；明确允许为空的有 `M3-07.handoff_summary`、所有域的空列表/空对象列表（若该域有对象列表）。`M3-07.need_human_handoff` 必须是布尔值，不接受 `0`/`"false"`。各域字段清单见对应使用说明的“规范化”小节；实际约束以实现及 `backend/junjie_service/tests/test_junjie_dify_summary_contracts.py` 为准。

**发布边界：** 上述修改只存在于 Git 源稿，尚未导入或重新发布到 Dify 线上应用，也未用新版真实联网重跑。线上在管理员重新导入/发布并重新验收前仍是旧版本；不能把仓库加固描述成“线上已生效”。旧 `manifest.yaml` 哈希只适用于初始导出；修订后的 7 份文件与旧哈希不同是预期结果，应以后续提交记录和代码复核为准，不要用旧哈希覆盖回退。

## 校验口径

初始导出的 9 个文件为 UTF-8、LF，SHA-256 与原始 Dify 包内 `manifest.yaml` 一致，均能由 YAML 解析器加载；具体与修订前备份哈希见同次修复的仓库外验证记录。后续如再导出，请先比较 `version`、节点数量/类型和哈希，再决定是否覆盖，避免用旧草稿回退线上。涉及规范化代码的改动需同时跑仓库契约单测，并在获得授权后重新导入 Dify、发布到受控应用并做真实调用验收。
