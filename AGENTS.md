# AGENTS.md — 留学服务机构 AI 系统团队协作与 AI 编码规范

> **致所有团队成员的 AI 助手**：在编写任何代码、SQL 或 Dify 配置前，**必须先阅读本文件**，并遵守工作区隔离、命名统一与表归属规则。完整细节见 [docs/TEAM_DEV_GUIDE.md](docs/TEAM_DEV_GUIDE.md)。

## 1. 团队成员与工作区严格隔离（Hard Boundary）

**核心铁律**：在你的会话中，只允许修改当前开发者名下的目录与分支，**严禁修改其他成员目录、严禁擅自修改 `backend/shared/` 与 `docs/db_init.sql`**（公共变更须提 PR 并同步全员）。

| 成员 | 标识 (`<name>`) | 专属后端目录 | 专属前端目录 | 专属 Dify 目录 | 专属分支 / Worktree | 负责核心模块 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **俊钦** | `junqin` | `backend/junqin_service/` | `frontend/junqin_web/` + `frontend/wechat_app/` | `dify/junqin/` | `feat/junqin` | M0-05 集成适配层(网关/微信)、M3-08 学生综管、M4-01 请假、M4-03 投诉 |
| **杨泽楠** | `zenan` | `backend/zenan_service/` | `frontend/zenan_web/` | `dify/zenan/` | `feat/zenan` | M1 客户研判全套、M3-01~03/M3-12 意向客户与写安全、EX-01 |
| **吕庆** | `lvqing` | `backend/lvqing_service/` | `frontend/lvqing_web/` | `dify/lvqing/` | `feat/lvqing` | M0-06/10 模型与降级、M2 客服核心(知识库/多意图/推荐/报名/兜底) |
| **文浩** | `wenhao` | `backend/wenhao_service/` | `frontend/wenhao_web/` | `dify/wenhao/` | `feat/wenhao` | M0-08 通知中心、M2-02/07/08/12 FAQ/RAG/质检、M2-13 渠道、M3-10 待办推送 |
| **俊杰** | `junjie` | `backend/junjie_service/` | `frontend/junjie_web/` | `dify/junjie/` | `feat/junjie` | M0-04 审计与 AI 日志、M3-04~07 日报/组织/入职、M5 智能报告全套 |
| **齐镁** | `qimei` | `backend/qimei_service/` | `frontend/qimei_web/` | `dify/qimei/` | `feat/qimei` | M4-02/04~10 心理关怀/学业考务/进度追踪/生活支持/增值转化/高危预警 |

## 2. 技术栈与端口分配

- **数据库**：MySQL 8.0 (`education_service`)，字符集 `utf8mb4_unicode_ci`，**严禁使用物理外键 (`FOREIGN KEY`)**，关联关系在应用层维护。
- **后端**：Python 3.11+ / FastAPI + Dify Workflow（Dify 对外暴露黑盒接口，Python 负责复杂 CRUD / 鉴权 / 定时任务 / 审计落库）。
  - `backend/gateway/` (由 `junqin` 维护)：统一网关端口 **`8000`**，按 `/api/<name>/*` 转发。
  - 各成员独立服务端口：`junqin: 8001`、`zenan: 8002`、`lvqing: 8003`、`wenhao: 8004`、`junjie: 8005`、`qimei: 8006`。
- **前端**：Web 端（官网/潜在客户/学生 vs 内部员工管理系统，按后端下发的 `visible_modules` 与 `capabilities` 动态裁剪入口与按钮，做到“**隐藏接口而非拒绝访问**”）+ 微信端（小程序+公众号，挂靠 `frontend/wechat_app/`）。

## 3. 统一编码与架构红线

1. **统一响应结构**：所有 FastAPI 接口必须返回 `{"code": 0, "message": "ok", "data": ...}`（非 0 为错误码）。
2. **统一身份上下文与鉴权复用**：`junqin` 在 `POST /api/junqin/auth/verify-context`、`backend/shared/auth_client.py` 及 `dify/junqin/M0-05_auth_verify_tool.yml` 提供可复用的身份校验与脱敏基础档案上下文（遵循双不可见，绝不透传心理预警或客户研判原始评分）；各端 Dify 入口仅做路由与隐式隐藏，数据行级权限必须在各自 FastAPI 服务端复核。
3. **写库前审计**：所有由 AI 触发的写库/改判操作，必须先调用 `junjie` 提供的审计 LLM 接口（**使用与主模型不同的独立模型**）返回 `approved` 后才可落库，并写入 `ai_audit_log`。
4. **显性二次确认**：用户修改/提交关键信息（如意向录入、状态变更、请假审批）必须先返回预览，用户确认后再写库。
5. **通知中心复用**：定时/触发器由各业务模块自行维护，发送统一调用 `wenhao` 的通知中心接口（`title`, `content`, `target_url`, `channel`, `user_id`）。
6. **命名规范**：
   - 数据库表/字段：`snake_case`（如 `student_psych_alert`、`create_time`、`update_time`）。
   - Python 文件/函数/变量：`snake_case`；Pydantic/ORM 类：`PascalCase`。
   - API 路由：`/api/<member>/<resource>`（小写复数/连字符）。
   - Dify 工作流导出文件：`dify/<member>/<card_id>_<slug>.yml`。
7. **Git Worktree 铁律**：开发前确认自己在个人分支（如 `junqin` / `feat/<member>`）或 `../worktrees/<member>` 目录；只 `git add` 自己目录下的文件；合并前先 `git pull origin dev` 解决冲突再提 PR。
8. **Dify 与密钥安全**：全队共用统一 Dify 实例，各自建独立 App 并导出 `.yml` 至 `dify/<member>/`；所有 API Key、数据库密码统一从本地 `.env` 读取（参考 [.env.example](.env.example)），**严禁硬编码密钥或提交 `.env` / 个人 Agent 记忆配置（`.agent/*`、`.cursor/`、`.claude/` 等）**。
9. **跨模块 Mock 降级要求**：调用他人基类接口（鉴权 `junqin`、审计 `junjie`、通知 `wenhao`、模型降级 `lvqing`）时，必须在客户端支持 `MOCK_BASE_SERVICES=true` 降级开关，未连调通时自动走约定 Mock 并打印 `[MOCK]` 日志。

## 4. 防拷打检查清单（提交代码与合并前必检）

1. **多意图拆分策略**：当用户输入一句话包含多个意图（如既问学费又报名活动）时，必须采用**“主意图立即执行 + 副意图结构化引导确认/队列接续”**策略，严禁静默丢弃副意图或互相串线。
2. **优惠释放与价格合规**：`zenan` 的“争取客源 / 多方对比”模块**禁止 AI 直接承诺底价或口头乱改价格**，仅允许依据配置输出优惠券/早鸟权益建议并写入跟进留痕。
3. **数据脱敏与双不可见**：所有列表与外部接口返回手机号/邮箱**必须掩码脱敏**（如 `138****0001`）；前端严禁向客户或普通销售直接展示客户画像原始权重评分与负向标签（双不可见）。

