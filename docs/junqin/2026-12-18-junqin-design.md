# 留学服务机构 AI 系统｜俊钦负责模块技术架构与实施设计文档（团队融合版）

> **文档状态**：已对齐 `mg_study` 团队开发总纲（[docs/TEAM_DEV_GUIDE.md](../TEAM_DEV_GUIDE.md)），进入执行阶段<br>
> **适用范围**：俊钦认领任务（`M0-05` 集成适配层/网关/微信、`M3-08` 学生业务综管、`M4-01` 请假审批、`M4-03` 售后工单、`EX-02` 读库清洗脱敏、`backend/gateway` 统一网关与前置鉴权路由演示）<br>
> **技术栈**：MySQL 8.0（35 张表基线）+ Dify Workflow + Python FastAPI（`gateway:8000` + `junqin_service:8001`）+ Web 工作台（`frontend/junqin_web/`）+ 微信端（`frontend/wechat_app/`）<br>
> **安全红线**：本设计文档及所有受 Git 追踪的文件**严禁写入真实数据库密码、Dify 账号密码或 API Key**；所有敏感配置仅存放于 `.gitignore` 忽略的本地 `.env` 文件中。

---

## 一、目标、非目标与反目标

### 1.1 目标（Goals）
1. **全面融入 `mg_study` 团队工程基线**：统一网关跑在 **`8000`** 端口、俊钦服务跑在 **`8001`** 端口、全接口统一为 **`/api/junqin/*`** 与 **`{"code": 0, "message": "ok", "data": ...}`**，共享 35 表数据库与统一测试账号体系。
2. **端到端可闭环演示与核心模块完善**：完整跑通“学生请假申请 → 班主任审批 → 回调通知与销假”、“学生投诉提交 → AI 摘要分类 → 老师跟进结案 → 回调通知与评价”、“老师成绩录入/修改（带二次确认与审计）”、“请假/投诉超时扫库自动催办与 `todo_item` 联动”、“`M0-05` 外部系统故障注入与自动重试对账”。
3. **跨组接口零阻塞与规范联调**：审计（`junjie:8005`）与通知（`wenhao:8004`）严格遵循团队 `MOCK_BASE_SERVICES=true|false` 开关与接口契约；`false` 时不越权直写他人表，`true` 时走本地闭环演示并打印 `[MOCK]` 日志。
4. **绝对隔离与零冲突协作**：严格限定在俊钦专属目录开发（`backend/gateway/`、`backend/junqin_service/`、`frontend/junqin_web/`、`frontend/wechat_app/`、`dify/junqin/`、`docs/junqin/`），不动团队公共只读文件（`AGENTS.md`、`.gitignore`、`docs/db_init.sql`、`docs/db_seed.sql`、`docs/TEAM_DEV_GUIDE.md`）。

### 1.2 非目标（Non-Goals）
- 不实现队友认领的业务模块（`M1`、`M2`、`M3` 其余员工功能、`M4` 心理/考务/进度/生活/增值、`M5` 智能报告），仅在前端预留入口及在网关预留路由代理。
- 本次不对前端 UI 进行重做或复杂重构，仅做 `/api/junqin/*`、响应体解包、账号切换与 `frontend/wechat_app/` 目录迁移的轻量适配。
- 不在 MySQL 中创建物理外键（`FOREIGN KEY`），关联关系在 FastAPI 应用层维护。

### 1.3 反目标（Anti-Goals）
- 修改 `AGENTS.md`、`.gitignore`、`docs/db_init.sql`、`docs/db_seed.sql`、`docs/TEAM_DEV_GUIDE.md` 或队友目录。
- 过度防御性编程或脱离团队契约的冗余封装；保留清晰适度的参数校验、状态机守卫与幂等控制。
- 提交 `.env`、真实密钥、`.agent/*`、`.codex/*`、`.venv/` 到 Git 仓库。

---

## 二、核心融合决策总览（5 项对齐）

| 决策维度 | 最终选定方案 |
| :--- | :--- |
| **1. Git 历史与分支** | 以 `origin/dev`（`902bd11`）为共同祖先新建 **`feat/junqin`** 分支，干净移植专属代码；原本地分支保留为 `backup/local-junqin-v1`。 |
| **2. 公共文件与个人隔离** | 公共 `AGENTS.md`、`.gitignore`、`.env.example`、`docs/db_init.sql`、`docs/db_seed.sql` **绝对零修改**（除经团队同步推送到 `dev` 的公共鉴权契约文档补充）；个人规范放在 `AGENTS.local.md` + `.agent/`；`.codex/` 与测试产物写入本机 `.git/info/exclude`；设计文档归入 `docs/junqin/`。 |
| **3. 网关、端口与接口契约** | 新建 `backend/gateway/`（端口 **`8000`**）；`backend/junqin_service/`（端口 **`8001`**）新增顶层 `main.py` 与 `GET /health`，全接口彻底重构为 **`/api/junqin/*`** + **`{"code": 0, "message": "ok", "data": ...}`**（错误码 `4001`/`4003`/`5000`），移除 `/api/v1/*`。 |
| **4. 数据库与跨组 Mock** | 基于团队 35 表 `docs/db_init.sql` + `docs/db_seed.sql`，复用 **张明宇 / 林班主任 / 张经理 / 系统管理员** 统一测试账号；移除自定义 `mock_audit_ai_log` 改对齐正式 **`ai_audit_log`**；跨组审计/通知受根目录 `.env` 的 `MOCK_BASE_SERVICES` 控制。 |
| **5. 微信端目录与 Dify 命名** | 公众号模拟器与移动 H5 迁入 **`frontend/wechat_app/`**（预留 `wenhao`/`lvqing` 客服渠道占位）；`dify/junqin/` 按 `<card_id>_<slug>.yml` 重命名为 `M0-05_pre_auth_router.yml`、`M4-01_student_workflow.yml`、`M3-08_enterprise_workflow.yml`、`M4-03_complaint_summary_workflow.yml`。 |

---

## 三、仓库目录规划（团队对齐版）

```text
EducationServiceSystem/
├── AGENTS.md                         # [只读] 团队公共 AI 规范
├── AGENTS.local.md                   # [个人忽略] 俊钦本地 Antigravity + Codex 协同边界
├── .gitignore                        # [只读] 团队公共忽略规则
├── .env.example                      # [只读] 团队环境变量模板
├── .env                              # [个人忽略] 本地真实配置（MySQL/Dify/MOCK_BASE_SERVICES）
├── .agent/                           # [个人忽略] 断点续传上下文（保留 .gitkeep）
├── backend/
│   ├── gateway/                      # [俊钦维护] 统一网关 (Port 8000)
│   │   ├── main.py                   # /api/<member>/* 转发 + 聚合 /health + 静态托管 Web/微信端
│   │   ├── requirements.txt
│   │   └── README.md
│   └── junqin_service/               # [俊钦独占] 业务微服务 (Port 8001)
│       ├── main.py                   # 顶层入口（导出 app，适配 uvicorn main:app --port 8001）
│       ├── .env.example
│       ├── requirements.txt
│       ├── init_db.py                # 幂等初始化（db_init -> db_seed -> 01_patch -> 02_seed）
│       ├── sql/
│       │   ├── 01_junqin_patch.sql   # 幂等增量列/索引与专属表（移除 mock_audit_ai_log）
│       │   └── 02_junqin_seed.sql    # 补充 5 通道连接器与超时/销假演示样本（复用团队账号）
│       ├── app/                      # 分层源码（core / api / schemas / services / repositories / adapters / clients / scheduler）
│       └── tests/                    # 单元与网关/契约测试
├── frontend/
│   ├── junqin_web/                   # [俊钦独占] Web 工作台（轻量适配 /api/junqin/*）
│   │   ├── index.html
│   │   └── assets/
│   └── wechat_app/                   # [俊钦主导] 微信公众号模拟器 + 兼容小程序/移动 H5
│       ├── index.html                # 公众号模拟器（PC 外壳 / 移动自适应，预留客服占位）
│       └── h5/index.html             # 兼容 H5 表单子页
├── dify/
│   ├── knowledge/                    # [保留] 公共知识库目录
│   └── junqin/                       # [俊钦独占] Dify DSL（<card_id>_<slug>.yml）
│       ├── M0-05_pre_auth_router.yml
│       ├── M4-01_student_workflow.yml
│       ├── M3-08_enterprise_workflow.yml
│       ├── M4-03_complaint_summary_workflow.yml
│       └── README.md
└── docs/
    ├── TEAM_DEV_GUIDE.md             # [只读] 团队协作总纲
    ├── db_init.sql                   # [只读] 35 张表建表脚本
    ├── db_seed.sql                   # [只读] 团队统一种子数据
    └── junqin/
        └── 2026-12-18-junqin-design.md
```

---

## 四、数据库与契约对齐细则

### 4.1 `01_junqin_patch.sql`（基于 35 表基线精简）
- **保留的幂等扩展列**（基于 `information_schema` 存储过程）：
  - `sys_user`：`phone`（同步填充 `contact_info` 手机号用于登录）、`wechat_unionid`（注：`wechat_openid` 与 `wecom_userid` 已在 35 表 `db_init.sql` 原生存在，无需重加）。
  - `student_admin_service`：`status` 枚举追加 `'returned'`、`return_time`、`cancel_reason`、`timeout_reminded_at`、`remind_count`、`idempotency_key`、`version`、联合索引 `idx_jq_leave_due`。
  - `student_feedback_ticket`：`attachment_urls`、`summary_source`、`resolved_time`、`due_time`、`escalated_level`、`last_reminded_at`、`idempotency_key`、`version`、联合索引 `idx_jq_ticket_due`。
  - `student_score`：`remark`、`idempotency_key`、`version`。
  - `notification_log`：35 表 `db_init.sql` 已补全 `target_url`、`wecom` 渠道、`retry_count`、`next_retry_time`、`send_time`，仅做必要兜底检查即可。
- **保留的俊钦专属新表（4 张）**：`sys_auth_sms_code`、`sys_auth_session`、`integration_connector_config`、`integration_sync_log`。
- **移除**：不再创建 `mock_audit_ai_log`，统一使用 35 表自带的 `ai_audit_log`。

### 4.2 统一账号与演示数据（`02_junqin_seed.sql`）
- 直接复用 `docs/db_seed.sql` 中的团队测试账号（由 `init_db.py` 幂等补全可用演示密码哈希及 `phone` 字段）：
  - **学生**：`stu_zhangmingyu`（张明宇，`student_id=1`，`13900000001`，班主任 `teacher_lin`）
  - **班主任**：`teacher_lin`（林班主任，`user_id=3`，`13800000003`）
  - **部门经理**：`manager_zhang`（张经理，`user_id=2`，`13800000002`）
  - **管理员**：`admin`（系统管理员，`user_id=1`，`13800000001`）
- 幂等补充用于演示“请假超时提醒 / 销假 / 投诉催办 / 结案评价 / 5 通道连接器”的增量样本数据，不与 `db_seed.sql` 已有主键冲突。

### 4.3 接口契约与跨组降级
- **网关 `backend/gateway/`（Port `8000`）**：
  - `GET /health`：返回网关及上游各成员服务探测状态（非阻塞短超时）；
  - `/api/junqin/*`、`/api/zenan/*`、`/api/lvqing/*`、`/api/wenhao/*`、`/api/junjie/*`、`/api/qimei/*`：按配置端口转发，上游未启动时返回标准结构 `{"code": 5000, "message": "upstream unavailable", "data": ...}`；
  - 静态托管 `/junqin_web` 与 `/wechat_app`，`/` 重定向 `/junqin_web/`。
- **业务服务 `backend/junqin_service/`（Port `8001`）**：
  - `GET /health` -> `{"code": 0, "message": "ok", "data": {"service": "junqin_service"}}`。
  - 全部接口挂载于 `/api/junqin/*` 并统一返回 `{"code": 0, "message": "ok", "data": ...}`；统一异常映射：`4001` 参数/业务校验错误、`4003` 鉴权失败/权限不足/审计驳回、`5000` 内部或降级异常。
  - **跨组调用开关 `MOCK_BASE_SERVICES`**：
    - `false`（联调模式）：写前审计调 `POST http://127.0.0.1:8005/api/junjie/audit/check`，通知发送调 `POST http://127.0.0.1:8004/api/wenhao/notify/send`（不越权直写 `ai_audit_log` / `notification_log` / `todo_item`）。
    - `true`（单兵演示模式）：打印 `[MOCK]` 日志，执行本地规则审计（可选 `AUDIT_MOCK_USE_DIFY`）并写入 `ai_audit_log`；通知写 `notification_log` 并桥接 `M0-05` 微信/短信通道；定时扫库幂等写/更新 `todo_item`。

### 4.4 统一身份上下文、Dify 多意图/循环优化与前端显隐（全队复用升级）

1. **统一身份与上下文接口（`POST /api/junqin/auth/verify-context` + `backend/shared/auth_client.py`）**：
   - 输入：`session_token`（或 Header `X-Session-Token`）、`required_permission`（可选动作码）、`include_profile`（默认 `true`）。
   - 输出三段脱敏结构（`{code: 0, message: "ok", data: ...}`）：
     - `identity`：`valid`、`authorized`、`user_id`、`student_id`、`real_name`、`role_code`、`user_type`、`department`、掩码 `phone`；
     - `basic_profile`：学生含 `student_no`、`school`、`major`、`grade`、`abroad_country`、`class_teacher_name`；员工含 `department`、`user_type`；
     - `profile_summary`（按需开关，严格遵守双不可见）：学生仅返回 `application_progress` 当前阶段与近期 `academic_deadline` 统计，**绝不查询或暴露 `student_psych_alert`、`student_psych_profile` 或销售侧 `customer_profile` 评分**；员工返回安全部门角色摘要。
   - 同时下发 `visible_modules`（后端驱动的侧边栏与模块列表）、`visible_menus`（兼容旧字段）、`capabilities`（动作级权限列表，如 `leave.approve`、`score.edit`）及 `demo_enabled`。
   - **全队复用底座**：`backend/shared/auth_client.py` 提供 `verify_context` 与 FastAPI 依赖 `require_context`，支持 `MOCK_BASE_SERVICES=true` 降级；`dify/junqin/M0-05_auth_verify_tool.yml` 可直接发布为全队复用的 Dify 鉴权工具 `junqin_auth_verify`。

2. **Dify 单意图 / 多意图队列 / 槽位循环熔断优化（`dify/junqin/`）**：
   - **规则快通道前置**：在调 LLM 前先用 Code 节点匹配确定性输入（`确认`、`取消`、`继续` 及高频查询指令），零延迟命中并省 Token。
   - **权限裁剪意图与置信度门槛**：从 `permissions_json` 动态拼装当前用户允许的动作清单注入 LLM 提示词，隐藏无权意图；要求 LLM 输出 `confidence (0~1)`，写操作低于 `0.75` 时先澄清不触发预览/落库。
   - **结构化副意图队列（`intent_queue`）**：将同轮中次要合法意图写入会话变量 `intent_queue`，主意图执行后提示用户“回复「继续」即可办理下一项”。
   - **槽位状态机（`active_slot`）+ 3 轮熔断**：增量追踪 `{"action", "filled", "missing", "rounds"}`；取消或切换话题自动清空；连续追问满 `3` 轮仍缺必填参数时自动熔断并下发对应 H5 表单直达链接（`/wechat_app/h5/?view=...`）。

3. **后端驱动的前端显隐（“用户察觉不到功能缺失”）**：
   - 侧边栏、`更多模块`（`M1`–`M5` 占位）及页面内操作按钮全部按后端下发的 `visible_modules` 与 `capabilities` 渲染；无权条目不入 DOM（不置灰、不弹 403），越权路由静默重定向回当前身份默认首页；演示切换条严格受 `demo_enabled` 控制。

---

## 五、质量把关、审查与推送节奏

1. **Git 基线与隔离初始化**：由 Antigravity 完成本地备份、`origin/dev` 对齐、`feat/junqin` 切出与 `.git/info/exclude` / `AGENTS.local.md` / 根 `.env` 生成。
2. **Codex 工程落地**：使用 `gpt-6.3-astra`（`high`）+ `--dangerously-bypass-approvals-and-sandbox` 调度 Codex 并行改造数据库、网关、业务后端、轻量前端适配与 Dify DSL，并完成 `pytest` + 双服务 + Playwright 端到端自测。
3. **Antigravity 审计与 Review**：核查工作区隔离、`TEAM_DEV_GUIDE.md` 契约合规性、无过度防御性代码、测试与实跑连通性；如有问题督促 Codex 修正 1 轮后复核。
4. **提交与推送**：以 `<type>(junqin): <描述>` 规范提交到 `feat/junqin`，并推送 `git push -u origin feat/junqin`。
