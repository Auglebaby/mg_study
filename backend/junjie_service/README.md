# junjie_service · M0-04 操作审计与 AI 日志

> **负责边界：审计审核 LLM 由 zenan（`zenan_service`，任务卡 EX-01，端口 8002）负责；junjie 只负责日志、查询、改判与对接。**
> `junjie_service` 不自建审计模型客户端，不保存审计模型提示词或模型 Key，也不直接调用模型厂商。

本目录是教育服务系统中俊杰（junjie）负责的 M0-04 后端模块及本地演示页：在关键操作/AI 动作写入前先落 `pending` 日志，调用泽楠提供的审计审核接口，记录结论；支持日志分页筛选、详情、人工改判、敏感信息脱敏和明确标注的 MOCK 降级。

## 1. 能力与责任边界

| 能力 | 负责方 | 本次实现 |
|---|---|---|
| 审计审核 LLM（EX-01） | 泽楠 `zenan_service:8002` | junjie 只通过可配置 HTTP 接口调用；未就绪/不可用时按配置返回 `approved + MOCK` 或失败停留 `pending` |
| 审计日志写入 | junjie | 校验参数、脱敏、写前插入 `pending` 行；接口返回后更新终态与原因 |
| 日志查询 | junjie | 分页 + 模块/动作/结果/操作人/时间/会话/客户/人工改判筛选 |
| 详情与人工改判 | junjie | 保存原始 AI 结论与改判历史；改判必须填写原因 |
| 错误码与降级 | junjie | 业务错误统一 HTTP 200 + 信封；成功 `0`、参数 `4001`、审计驳回 `4003`、内部/外部不可用 `5000` |
| 演示页 | junjie | `/` 审计工作台：写前审计表单、KPI、日志表格、详情、人工改判 |
| 数据库结构 | junjie | **不新增/不修改建表 SQL**；复用 `ai_audit_log` 现有字段，扩展上下文保存进 `payload_snapshot` JSON |

未修改 `sql/base_sql`、`sql/base_seed` 或其他成员目录；没有新增 `sql/junjie_ddl.sql`（本模块不需要）。

## 2. 审计审核接口：期望契约（待泽楠最终确认）

> 泽楠 EX-01 尚未交付可联调代码。下面的请求/响应是 junjie 侧按团队文档中“独立审计 LLM”职责拆分后预留的**期望契约**，不是已经与泽楠签字的正式接口。地址、路径、令牌、超时可通过环境变量调整；若字段/响应结构与最终接口不一致，只需改 `services/external_audit.py` 中的请求与结果映射。

### 2.1 地址与鉴权

- 默认基地址：`http://127.0.0.1:8002`
- 默认审核路径：`/api/zenan/audit/review`（**待对齐**）
- 环境变量：`AUDIT_LLM_BASE_URL`、`AUDIT_LLM_REVIEW_PATH`；兼容别名 `AUDIT_SERVICE_BASE_URL`、`AUDIT_LLM_PATH`（仅在主变量未设置时使用）。
- 可选服务令牌：`AUDIT_LLM_SERVICE_TOKEN`，设置后发送 `Authorization: Bearer <token>`。它不是任何模型厂商 API Key。
- 超时：`AUDIT_LLM_TIMEOUT_SECONDS`，默认 `5.0` 秒。

### 2.2 junjie 发出的请求

`POST {AUDIT_LLM_BASE_URL}{AUDIT_LLM_REVIEW_PATH}`，JSON：

```json
{
  "request_id": "demo-request-001",
  "module_name": "M3_crm",
  "action_type": "db_write",
  "operator_id": 2,
  "target_table": "crm_lead",
  "target_id": 128,
  "primary_model": "glm-4-flash",
  "input": "客户线索 #128，联系电话 138****8000，邮箱 w***@example.com",
  "output": "建议标记为高意向……",
  "references": ["客户线索 #128", "顾问日报 2026-12-17"],
  "context": {
    "session_id": "demo-session-001",
    "customer_id": 128,
    "model_version": "glm-4-flash-2026-11",
    "human_confirmation": { "confirmed": false }
  },
  "human_confirmation": { "confirmed": false }
}
```

请求头另含 `Content-Type: application/json`、`Accept: application/json`、`X-Request-Id: <request_id>`。`input`/`output` 为 junjie 侧**已脱敏**后的审计材料；`context` 与 `human_confirmation` 保留完整上下文结构，方便泽楠审核。junjie 不再发送任何“模型提示词”或“让模型裁判”的消息列表。

### 2.3 期望响应

推荐统一信封（与团队 `{code,message,data}` 规范一致）：

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "approved": true,
    "reason": "未发现越权、敏感信息泄漏或未经确认的承诺。",
    "audit_model": "zenan-audit-llm",
    "model_version": "zenan-2026.12",
    "risk_level": "low",
    "violations": []
  }
}
```

- 通过：`code == 0` 且 `approved: true`（或 `audit_status/status: "approved"`）。junjie 返回 `0`。
- 驳回：**`code == 0` 且 `approved: false`**（或 `audit_status/status: "rejected"`），推荐在 `reason/violations` 中给原因。junjie 返回业务码 `4003`，日志停留 `rejected`。
- `code != 0`、HTTP 非 2xx、连接失败、超时、非 JSON、缺结论、结论自相矛盾 → 在 junjie 侧都按**外部审计不可用**处理，不冒充审核结论。
- 兼容直接返回 `{ ... }` 结论对象，或 `data.audit` 嵌套对象；字段别名 `reason/audit_reason`、`model/audit_model`、`version/model_version`、`risk_level`、`violations`。
- junjie 记录 `audit_source`：外部接口为 `zenan_service`，本地降级为 `MOCK`；真实模型名/版本使用泽楠返回值，缺省 `zenan:EX-01`。

### 2.4 不可用时的两种行为

| 配置 | 行为 |
|---|---|
| `MOCK_BASE_SERVICES=true`（本地/联调默认） | 返回 `approved + MOCK`；`audit_model=MOCK`、`audit_model_version=MOCK`、`audit_source=MOCK`，原因以 `[MOCK]` 开头并说明外部接口不可用；UI 明确显示“不代表真实审核通过” |
| `MOCK_BASE_SERVICES=false` | 返回业务码 `5000`；日志保持 `pending`，`audit_model` 为空，`audit_reason` 以 `[外部审计不可用]` 开头，**不允许冒充通过，调用方不得放行写入** |

`/health` 中的 `external_audit_configured=true` 只表示地址已配置，不表示泽楠服务可连通；实际连通性由 `/audit/check` 的调用结果体现。

## 3. API 一览

所有 API 响应为 `{ "code": 0, "message": "ok", "data": ... }`。业务错误同样使用 HTTP 200 + 上述信封；未预期内部错误用 HTTP 500 + `code=5000`。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 服务、数据库、MOCK 设置、外部审计地址/负责方；数据库不可达时 HTTP 503 |
| POST | `/api/junjie/audit/check` | 写入前审计：参数校验 → 脱敏 → `pending` 落库 → 调外部审计 → 更新结论 |
| GET | `/api/junjie/audit/logs` | 分页筛选日志 |
| GET | `/api/junjie/audit/{audit_id}` | 单条详情；不存在返回业务码 4001 |
| POST | `/api/junjie/audit/{audit_id}/override` | 人工改判为 `approved`/`rejected`，必须给原因 |
| GET | `/docs`、`/openapi.json` | FastAPI 自动文档 |
| GET | `/`、`/demo/*` | 自带演示页 |

### 3.1 `POST /api/junjie/audit/check`

常用请求字段：

| 字段 | 说明 |
|---|---|
| `module_name`* | 模块名，如 `M3_crm`；兼容别名 `module` |
| `action_type`* | `db_write` / `db_read` / `llm_audit` / `manual_override` / `high_risk`；兼容 `action` |
| `operator_id` | 操作人 ID；请求体无此字段时可从 `context.operator_id` 取，两处都没有返回 `4001` |
| `primary_model` | 发起本次动作的主模型名（仅告知审计方/记录，不用于 junjie 调模型） |
| `primary_output` / `output` | 主模型输出；兼容 `output_snapshot` |
| `input` / `payload` | 输入证据；兼容 `input_snapshot` |
| `references` / `reference` | 引用来源列表 |
| `context` | 会话/客户/上下文；`session_id`、`customer_id` 会进入快照并可用于筛选 |
| `model_version`、`human_confirmation` | 模型版本、人工确认状态；`human_confirmation` 缺省 `confirmed=false` |
| `target_table`、`target_id`、`request_id` | 目标表、主键、请求追踪号 |

处理顺序：参数校验 → 生成掩码后的 `payload_snapshot` → **先插入并提交 `pending` 日志**（此时 `audit_model` 为空）→ 调用外部审计 → 更新结果。因此即使外部审计或后续流程异常，也能查到调用前的记录。

### 3.2 `GET /api/junjie/audit/logs`

查询参数：`module`、`action`、`status`、`operator_id`、`start_time`、`end_time`、`session_id`、`customer_id`、`manual_override`、`page`（默认 1）、`page_size`（默认 20，1–100）。时间接受 `YYYY-MM-DD` 或 ISO 时间。返回：

```json
{
  "code": 0,
  "message": "ok",
  "data": { "items": [], "total": 100, "page": 1, "page_size": 20, "pages": 5 }
}
```

排序为 `id DESC`（新记录在前）。`items[]` 除表字段外，解出 `request_id`、`session_id`、`customer_id`、`input`、`output`、`references`、`model_version`、`human_confirmation`、`audit`、`audit_source`、`manual_override_reason/by/time`、原始 `payload_snapshot`。

### 3.3 `POST /api/junjie/audit/{audit_id}/override`

请求体：`audit_status`（`approved`/`rejected`，兼容 `status`、`new_status`）、`operator_id`、`reason`（1–2000 字）。操作人也可用 `X-Operator-Id` 请求头；请求体和请求头至少提供一个有意义的操作人 ID，原因不能为空。

改判不会新建第二条日志，而是在同一行上：`audit_status` 更新、`manual_override=1`、`audit_reason` 写成 `[人工改判] <原因>`；原 AI 判定保存在 `payload_snapshot.audit`，每次改判追加到 `payload_snapshot.manual_override_history`，并写入当前 `manual_override` 事件。

### 3.4 错误码

| `code` | 含义 |
|---|---|
| `0` | 成功 |
| `4001` | 参数校验失败、日志不存在 |
| `4003` | 审计驳回（`approved=false`，日志已更新为 `rejected`） |
| `5000` | 内部错误或外部审计不可用且 `MOCK_BASE_SERVICES=false`；此时记录保持 `pending` |

## 4. 脱敏与数据存放

- 写入 `payload_snapshot` 及返回给前端的 `input`/`output` 已脱敏：手机号、邮箱、18 位身份证号模式、密码/令牌/密钥/身份证等敏感键递归掩码。
- junjie 发给外部审计接口的 `input`/`output` 也是脱敏后的副本，避免把明文手机号/邮箱直接送到审计模型。
- 不新增表、不改列；`session_id`、`customer_id`、`input`、`output`、`references`、`model_version`、`human_confirmation`、`audit`、`manual_override_history` 等都在 `payload_snapshot` 内。对 `session_id`/`customer_id` 的筛选用 `JSON_EXTRACT`。
- 本地演示数据库使用仓库 `sql/base_sql` + `sql/base_seed` 初始化，`base_seed` 自带的 100 条记录保持原样。验收产生的测试行可在演示前删除并重置自增；这不属于生产逻辑。

## 5. 启动

在 `backend/junjie_service/` 下：

```powershell
# Python 3.11+；本机验收使用 3.13.11
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# 编辑 .env：填入本机 MySQL 连接；可选改 AUDIT_LLM_BASE_URL / AUDIT_LLM_REVIEW_PATH / MOCK_BASE_SERVICES
python -m uvicorn main:app --host 127.0.0.1 --port 8005
```

打开 <http://127.0.0.1:8005/> 进入演示页，<http://127.0.0.1:8005/docs> 查看接口文档。数据库需要已导入仓库的 `sql/base_sql` 与 `sql/base_seed`。`.env` 不提交；`.env.example` 只给占位值。

本机验收时，3306 的本地 MySQL 凭据未知，因此另起了一个隔离的临时 MySQL 容器（宿主端口 3307）导入 `base_sql` + `base_seed`，仅通过未跟踪的 `.env` 指向它；未改团队 `docker-compose`、未动本机 3306 服务。团队其他环境只需改 `MYSQL_*` 配置。

### 环境变量

| 变量 | 默认/说明 |
|---|---|
| `MYSQL_HOST` / `MYSQL_PORT` / `MYSQL_DATABASE` / `MYSQL_USER` | `127.0.0.1` / `3306` / `education_service` / `root` |
| `MYSQL_PASSWORD` | 必填，无默认 |
| `MOCK_BASE_SERVICES` | `true`；设为 `false` 时外部审计不可用直接失败（`5000`） |
| `AUDIT_LLM_BASE_URL` | 默认 `http://127.0.0.1:8002`；别名 `AUDIT_SERVICE_BASE_URL` |
| `AUDIT_LLM_REVIEW_PATH` | 默认 `/api/zenan/audit/review`（待对齐）；别名 `AUDIT_LLM_PATH` |
| `AUDIT_LLM_SERVICE_TOKEN` | 默认空；设置后以 Bearer 方式调用泽楠审计服务 |
| `AUDIT_LLM_TIMEOUT_SECONDS` | 默认 `5.0` |

配置读取顺序：进程环境变量 > `backend/junjie_service/.env` > 仓库根 `.env`。

## 6. 文件说明

```
backend/junjie_service/
├── __init__.py
├── config.py                  # Settings、环境变量读取、外部审计地址拼装
├── common.py                  # 统一信封、业务码、北京时间
├── db.py                      # PyMySQL 连接/事务上下文
├── deps.py                    # FastAPI 依赖
├── main.py                    # FastAPI 应用、生命周期、/health、静态演示页
├── requirements.txt
├── .env.example
├── routers/
│   ├── __init__.py
│   └── audit.py               # check / logs / detail / override
├── schemas/
│   ├── __init__.py
│   └── audit.py               # Pydantic 请求模型与别名兼容
├── services/
│   ├── __init__.py
│   ├── external_audit.py      # 调用 zenan EX-01 外部接口 + MOCK 结果工具（无模型供应商调用）
│   └── audit_service.py       # 日志写入、掩码、查询、详情、人工改判
├── demo/
│   ├── index.html
│   ├── style.css
│   └── app.js
├── tests/
│   └── test_audit_unit.py
└── README.md
```

`services/audit_llm.py`（原先自建的独立审计模型客户端/提示词）已删除；配置中的 `AUDIT_LLM_API_KEY`、`AUDIT_LLM_MODEL` 以及 `Settings.audit_model_configured` 已移除，防止误用。保留的 `AUDIT_LLM_*` 名称仅用于地址、路径、服务令牌和超时。

## 7. 演示页说明

- 顶部展示服务/数据库状态、外部审计归属与 MOCK 提示；六个 KPI 卡片：全部、已通过、已驳回、待处理、绕过、人工改判。
- “写入前审计”表单默认填入含手机号/邮箱/未经确认价格承诺的样例；调用真实 `POST /api/junjie/audit/check`，右侧展示状态、业务码、日志 id、模型/来源、原因、风险等级/违规项和 MOCK 说明。
- “审计日志”支持模块、动作、结果、操作人、起止日期筛选，10/20/50 条分页；表格含最新记录，行内可打开详情。
- 详情显示 13 项核心信息、当前原因、原始 AI 结论、改判历史、脱敏快照 JSON；可通过单选框+操作人+原因提交人工改判。
- 页面响应式：桌面 1440 宽度与手机 390×844 下无页面级横向溢出；宽表格仅在自身容器内横向滚动。
- 演示页没有登录/RBAC；操作人 ID 来自请求体或请求头，仅用于本地演示与联调，生产接入需由统一身份/权限体系接管。

## 8. 验证记录

以下为 2026-12-17 在本地隔离 MySQL（3307）+ 假泽楠审计服务（本机 8002，仅测试用）上的验证；假服务和临时脚本在 `D:/DSH/` 工作区，不在仓库、也不属于交付接口。

### 8.1 单元测试

在 `backend/junjie_service/` 执行：

```powershell
python -m unittest discover -s tests -v
```

结果：**19 个测试全部通过（`Ran 19 tests ... OK`）**。覆盖：外部审计地址配置/默认路径/别名；直接结论、统一信封、嵌套 `audit`、显式 `rejected`、矛盾标志、缺失结论、业务码非 0、HTTP 错误、非 JSON、连接失败；可选令牌头；无任何模型供应商 Key/旧 `audit_model_configured` 属性；MOCK 结果；输入输出脱敏；请求别名与校验。

语法检查：`node --check demo/app.js` 通过；`python -m compileall -q .` 通过。

### 8.2 接口联动

用临时脚本 `D:/DSH/_test_junjie_external.py`（工作区，不提交）在本机跑通：

- `/health` 显示数据库正常、MOCK=true、外部审计接口已配置且归属 `zenan_service · EX-01`。
- 不启动泽楠服务时，`POST /audit/check` 返回 `code=0 / approved / MOCK`，日志写入 `MOCK` 与原因，`input`/`output` 中手机号/邮箱已掩码，数据库记录可查。
- 假泽楠服务返回 `approved=true`：junjie 记 `audit_source=zenan_service`、外部模型名/版本；返回 `approved=false`：junjie 返回 `4003`，日志 `rejected`。
- 人工改判：改为 `approved` 后 `manual_override=1`、历史与原始 AI 结论保留、`[人工改判]` 原因写入；筛选与统计随之变化；再次改判追加历史。
- 外部不可用且 `Settings(mock_base_services=False)`：直接调用返回 `5000`，行保持 `pending`、`audit_model=null`，不产生“通过”假象。
- 请求发送到假服务的路径为 `/api/zenan/audit/review`，请求方法/JSON 字段与本节契约一致，带 `X-Request-Id`，不携带任何模型供应商 Key 或提示词消息列表。

### 8.3 演示页浏览器验收

- **Ego Lite 0.6.4.33 DOM 实测**（任务空间 16，`http://127.0.0.1:8005/`）：筛选 `M3_crm + rejected` 得到 4 条；重置恢复；从表单发起审计后表格/KPI 刷新；打开详情验证手机号/邮箱未明文泄漏；人工改判为驳回后详情与表格显示“人工改判”、历史 1 条；10 条分页切换下一页正常；控制台注入的错误监听未收集到 JS 异常。
- **手机 390×844**：`innerWidth=390`、`documentElement.clientWidth=390`、`scrollWidth=390`、`body.scrollWidth=390`；KPI 两列、筛选两列、写前表单单列；表格容器内部横向滚动（client 357 / scroll 1040），页面本身不溢出；详情弹层宽 356，未超出 390 视口；无 JS 异常。
- **截图目检**：Ego 该版本在 localhost 上 `Page.captureScreenshot` 连续挂起（工具限制，不是页面缺陷），因此改用独立无头 Chrome 在 1440×1100 与完整长页 1440×2600 截图核验。截图位于 `D:/DSH/junjie-audit-verify-2153/shots/chrome-desktop-top.png`、`chrome-desktop-tall.png`。
- 页面测试过程中产生的演示/测试日志行为（MOCK 通过、人工改判等）仅用于验收；本地库在最终交付前清理回 `base_seed` 的 100 条基线。

## 9. 已知限制与待对齐

1. **泽楠 EX-01 接口未正式交付**：当前默认路径 `/api/zenan/audit/review`、请求/响应字段和 `approved=false` 的表示法是 junjie 的期望草案；联调前需与泽楠确认。若对方以业务码 `4003` 表示驳回（而非 `code=0 + approved=false`），需在 `services/external_audit.py` 调整映射，不能直接当“不可用”走 MOCK。
2. **未实际验证泽楠模型效果**：全部“真实外部结论”均由假服务模拟；junjie 侧没有模型提示词、模型 Key 或供应商 SDK。
3. **未实现登录/RBAC/操作人强鉴权**：M0-04 演示只按请求体/请求头记录操作人 ID；生产环境需接入统一认证与改判权限。
4. **未实现审计系统级重试/熔断**：一次调用超时即按 `MOCK_BASE_SERVICES` 降级或失败；如需重试策略应与泽楠接口正式契约一起设计。

## 10. 答辩口径（一句话）

**“审计审核 LLM 由泽楠负责（`zenan_service`，EX-01，8002）；俊杰这边只负责 `ai_audit_log` 写前日志、分页筛选/详情、人工改判、脱敏、错误码与演示页，并通过可配置接口对接泽楠；接口未就绪时严格按 `MOCK_BASE_SERVICES` 返回带 `MOCK` 标记的降级结果，绝不冒充真实审核通过。”**
