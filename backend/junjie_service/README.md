# junjie_service · M0-04 操作审计与 AI 日志

> **负责边界：审计审核 LLM 由泽楠负责，当前以 Dify 工作流应用「EX-01_审计审核」交付；junjie 只负责日志、查询、改判、脱敏、错误码、演示页与对接。**
> `junjie_service` 不自建审计模型客户端，不保存审计模型提示词或模型厂商 Key，也不直接调用 LLM 供应商。

本目录是教育服务系统中俊杰（junjie）负责的 M0-04 后端模块及本地演示页：在关键操作/AI 动作写入前先落 `pending` 日志，调用 Dify 工作流 API（blocking）并解析标准化结论（2026-12-18 已与 EX-01 开始节点 13 个变量对齐，并真调取得真实的 `audit_result` 拒绝结论）；支持 `approved`/`rejected`/`pending`、日志分页筛选、详情、人工改判、敏感信息脱敏和明确标注的 MOCK 降级。

## 1. 能力与责任边界

| 能力 | 负责方 | 本次实现 |
|---|---|---|
| 审计审核 LLM（EX-01） | 泽楠：Dify 工作流「EX-01_审计审核」 | junjie 只通过 Dify 工作流 API 调用；工作流未成功执行/不可用时按配置返回 `approved + MOCK` 或失败停留 `pending` |
| 审计日志写入 | junjie | 校验参数、脱敏、写前插入 `pending` 行；接口返回后更新终态与原因 |
| 日志查询 | junjie | 分页 + 模块/动作/结果/操作人/时间/会话/客户/人工改判筛选 |
| 详情与人工改判 | junjie | 保存原始 AI 结论与改判历史；改判必须填写原因 |
| 错误码与降级 | junjie | 业务错误统一 HTTP 200 + 信封；成功 `0`、参数 `4001`、审计驳回 `4003`、内部/外部不可用 `5000` |
| 演示页 | junjie | `/` 审计工作台：写前审计表单、KPI、日志表格、详情、人工改判 |
| 数据库结构 | junjie | **不新增/不修改建表 SQL**；复用 `ai_audit_log` 现有字段，扩展上下文保存进 `payload_snapshot` JSON |

未修改 `sql/base_sql`、`sql/base_seed` 或其他成员目录；没有新增 `sql/junjie_ddl.sql`（本模块不需要）。

## 2. 外部审计：Dify 工作流 EX-01_审计审核

> 2026-12-18 确认：泽楠的审计 LLM 不是自建 HTTP 服务，而是 Dify 工作流应用。应用节点、独立审计模型及结果规范化脚本由泽楠在 Dify 中维护；junjie 只按 Dify 标准 workflow API 调用，**不实现审计模型、不保存提示词、不直连模型供应商**。

### 2.1 应用与调用参数

- Dify 应用：工作流应用 **EX-01_审计审核**，app-id `16acc6ca-d3db-4ae0-a2f2-95ddfe3fc5ba`。
- Dify 站点：`https://192.168.2.137/`；API Endpoint：`https://192.168.2.137/v1`；调用路径：`/workflows/run`（即完整地址 `https://192.168.2.137/v1/workflows/run`）。
- API 密钥：在对应 Dify 应用中创建的 API 密钥（2026-12-18 09:31 创建），仅写入本地未跟踪的 `.env` 的 `AUDIT_LLM_SERVICE_TOKEN`；不进入仓库、本 README 或日志。`.env.example` 中仅为空占位。
- 鉴权头：`Authorization: Bearer <AUDIT_LLM_SERVICE_TOKEN>`。
- Dify 为内网 HTTPS 自签证书（浏览器提示“不安全”）；本模块通过 `AUDIT_LLM_INSECURE_TLS=true` 仅对该审计地址关闭证书校验，其他出站请求不受影响。生产环境应换可信证书并设为 `false`。
- 环境变量：`AUDIT_LLM_BASE_URL`（默认 `https://192.168.2.137/v1`）、`AUDIT_LLM_REVIEW_PATH`（默认 `/workflows/run`）、`AUDIT_LLM_TIMEOUT_SECONDS`（默认 `60.0`）、`AUDIT_LLM_INSECURE_TLS`（默认 `true`）。兼容别名 `AUDIT_SERVICE_BASE_URL`、`AUDIT_LLM_PATH` 仅在主变量未设置时使用。

### 2.2 junjie 发出的 Dify 请求

`POST {AUDIT_LLM_BASE_URL}{AUDIT_LLM_REVIEW_PATH}`，请求头为 `Content-Type: application/json`、`Accept: application/json`、`X-Request-Id: <request_id>` 和上面的 Bearer 鉴权头。Body 是 Dify 标准 blocking 工作流格式：

```json
{
  "inputs": {
    "module_name": "M3_crm",
    "action_type": "db_write",
    "target_table": "crm_lead",
    "target_id": "128",
    "operator_id": "2",
    "primary_model": "glm-4-flash",
    "audit_model": "deepseek-v4-flash",
    "payload_json": "{...已脱敏的审计材料 JSON 字符串...}",
    "keywords": "M3_crm db_write crm_lead",
    "context_text": "会话/客户/人工确认等上下文摘要",
    "rule_version": "",
    "confidence_threshold": "0.8",
    "request_id": "demo-request-001"
  },
  "response_mode": "blocking",
  "user": "junjie"
}
```

2026-12-18 重新读取 Dify `/parameters`：开始节点共 **13 个变量**，其中 **5 个必填**（`module_name`、`action_type`、`primary_model`、`audit_model`、`payload_json`）、**8 个可选**（`operator_id`、`target_table`、`target_id`、`keywords`、`context_text`、`rule_version`、`confidence_threshold`、`request_id`）；类型为 **11 个 text-input + 2 个 paragraph**（`payload_json`、`context_text`）。junjie 的 `_build_workflow_inputs` 始终返回这 13 个键并统一转成字符串；**`confidence_threshold` 也必须是字符串**（传数字会被 Dify 以 `invalid_param` 拒绝）。

| Dify 输入变量 | 必填 | junjie 映射/取值 |
|---|---|---|
| `module_name` | 是 | 请求的 `module_name`；公开 API 也必填 |
| `action_type` | 是 | 请求的 `action_type`（`db_write` 等）；公开 API 也必填 |
| `target_table` / `target_id` | 否 | 目标表和主键；缺失/为空时发空串 |
| `operator_id` | 否 | 操作人 ID 的字符串形式；Dify 开始节点不要求。junjie 公开 `audit/check` 仍要求 `operator_id` 或 `context.operator_id` 至少一个用于留痕，缺失返回 `4001` |
| `primary_model` | 是 | 发起本次动作的主模型名，Dify 必填；公开 API 也必填且不能为空白，缺失/空白返回 `4001`、不写日志、不调 Dify；网关对内部直调兜底 `unspecified`，保证不向 Dify 发送空串 |
| `audit_model` | 是 | `context.audit_model`，缺省 `deepseek-v4-flash`（Dify 节点标注的独立审计模型）。它只是传给工作流的开始变量，**不能覆盖 Dify 中模型节点的实际配置** |
| `payload_json` | 是 | 脱敏后的证据 JSON 字符串；字段见下 |
| `keywords` | 否 | `context.keywords`（列表用 `, ` 连接或字符串）；缺省为 `"模块 动作 目标表"`，最长 512 字符 |
| `context_text` | 否 | 由目标表/主键、主模型、引用来源、人工确认和脱敏上下文生成的摘要 |
| `rule_version` | 否 | `context.rule_version`，缺省空串 |
| `confidence_threshold` | 否 | `context.confidence_threshold` 转为字符串，缺省 `"0.8"` |
| `request_id` | 否 | 请求的 `request_id`，缺失时由 junjie 生成 |

`payload_json` 包含：`request_id`、`module_name`、`action_type`、`operator_id`、`target_table`、`target_id`、`primary_model`、`audit_model`、`input`、`output`、`input_snapshot`、`output_snapshot`、`primary_output`、`references`、`context`、`human_confirmation`。其中 `input`/`output`/`context`/`human_confirmation` 来自脱敏后的副本，raw 手机号、邮箱等不会进入 Dify 请求。

### 2.3 Dify 响应与解析

Dify 工作流成功时返回标准 blocking 响应（HTTP 200）：顶层有 `workflow_run_id`、`task_id`、`data` 等；`data.status == "succeeded"` 且 `data.outputs` 为对象。junjie 校验：HTTP 必须 2xx、响应必须是合法 JSON、`data` 必须为对象、`status` 必须为 `succeeded`、`outputs` 必须为对象；否则一律视为**外部审计不可用**，不把错误响应当审核结论。

2026-12-18 已用真实成功响应核对：`data.outputs` 为对象，当前包含两项：

- `audit_result`：结果规范化节点输出的 **JSON 字符串**；解码后的真实字段包括 `audit_status`/`decision`（`rejected`）、`risk_level`（`high`）、`reason`、`violated_rules`（字符串数组）、`missing_info`（字符串数组）、`suggested_fix`、`confidence`（本次 `0.95`）、`threshold`（本次 `0.8`）、`raw_valid`（`true`）；
- `audit_model`：字符串（当前为 `deepseek-v4-flash`）。

junjie 会解包 `audit_result` 的 JSON 字符串及 `result/result_json/output/output_json/normalised/normalized/verdict/audit` 等包装，容错解析支持：

- 结论键：`decision` 优先，其次 `audit_status`、`status`；值 `approved` / `rejected` / `pending`（兼容 `通过`、`驳回`、`待人工复核` 等常见写法），以及 `approved`/`rejected` 布尔值；
- 原因：`audit_reason`、`reason`、`decision_reason`、`risk_reason`、`conclusion`、`explanation`、`summary`、`message`、`comment`；
- 模型/版本：`audit_model`/`model_name`/`model`（缺省 `deepseek-v4-flash`），`audit_model_version`/`model_version`/`version`；
- 风险与违规：`risk_level`/`risk`、`violations` 或真实输出的 `violated_rules`（列表或字符串）；`missing_info`、`suggested_fix`、`confidence`、`threshold`、`raw_valid` 原样保存在 `payload_snapshot.audit.raw`；
- 结论缺失/未知/相互矛盾（如 `approved=true` 同时 `rejected=true`）按不可用处理；`pending` 配 `approved=false` 仍是 `pending`。

> 说明：`audit_model` 取自工作流顶层输出并写入日志；当前规范化结果未返回模型版本，因此 `audit_model_version` 为 `null`。如果未来 Dify 字段改名或输出无法解析，junjie 按外部审计不可用处理，不猜测结论。

### 2.4 结论与降级行为

| 外部结果 | junjie 返回码 | 日志状态/来源 | 说明 |
|---|---|---|---|
| Dify `approved` | `0` | `approved` / `zenan_service` | 真实工作流通过；`mock=false`，记录模型/版本/原因/风险 |
| Dify `rejected` | `4003`，message `审计未通过` | `rejected` / `zenan_service` | 真实驳回，不放行 |
| Dify `pending` | `4003`，message `审计待人工复核，未放行` | `pending` / `zenan_service` | 真实待复核结论，`mock=false`，**不会转成 MOCK 通过** |
| 不可用且 `MOCK_BASE_SERVICES=true` | `0`，`audit_status=approved` | `approved` / `MOCK`，模型与版本均为 `MOCK` | 原因以 `[MOCK]` 开头；UI/KPI 显示 MOCK，不代表真实审核通过 |
| 不可用且 `MOCK_BASE_SERVICES=false` | `5000` | `pending` / `zenan_service`，`audit_model=null` | 原因以 `[外部审计不可用]` 开头；调用方不得放行写入 |

不可用包括：Dify 网络/TLS 失败、超时、401/400 等 HTTP 非 2xx、`invalid_param`、`data.status` 非 `succeeded`、缺结论、非法 JSON。`/health` 的 `external_audit_configured=true` 只表示地址已配置，不代表 Dify 应用可成功执行或审核模型可用；真实连通/执行结果由 `/audit/check` 的调用结果体现。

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
| `operator_id` | 操作人 ID；请求体无此字段时可从 `context.operator_id` 取，两处都没有返回 `4001`（这是 junjie 的留痕要求；Dify 的 `operator_id` 变量本身可选） |
| `primary_model`* | 发起本次动作的主模型名；**公开 API 必填且非空白**，缺失或空白在写日志/调用 Dify 之前返回 `4001`；不作为 junjie 调用模型的依据 |
| `primary_output` / `output` | 主模型输出；兼容 `output_snapshot` |
| `input` / `payload` | 输入证据；兼容 `input_snapshot` |
| `references` / `reference` | 引用来源列表 |
| `context` | 会话/客户/上下文；`session_id`、`customer_id` 会进入快照并可用于筛选 |
| `model_version`、`human_confirmation` | 模型版本、人工确认状态；`human_confirmation` 缺省 `confirmed=false` |
| `target_table`、`target_id`、`request_id` | 目标表、主键、请求追踪号 |

处理顺序：参数校验 → 生成掩码后的 `payload_snapshot` → **先插入并提交 `pending` 日志**（此时 `audit_model` 为空）→ 调用 Dify → 更新结果。因此即使 Dify 或后续流程异常，也能查到调用前的记录。Dify 明确返回 `pending` 时，记录更新为 `pending`、`audit_source=zenan_service`、`mock=false`，业务码为 `4003`。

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
| `4003` | 审计未通过（`rejected`，message `审计未通过`）或审计待人工复核（`pending`，message `审计待人工复核，未放行`）；两种都不放行，日志已更新为对应状态 |
| `5000` | 内部错误或外部审计不可用且 `MOCK_BASE_SERVICES=false`；此时记录保持 `pending` |

## 4. 脱敏与数据存放

- 写入 `payload_snapshot` 及返回给前端的 `input`/`output` 已脱敏：手机号、邮箱、18 位身份证号模式、密码/令牌/密钥/身份证等敏感键递归掩码。
- junjie 发给 Dify 的 `inputs.payload_json` 中 `input`/`output`/`context`/`human_confirmation` 也全部取脱敏后的副本，避免把明文手机号/邮箱送给工作流/审计模型。
- 不新增表、不改列；`session_id`、`customer_id`、`input`、`output`、`references`、`model_version`、`human_confirmation`、`audit`、`manual_override_history` 等都在 `payload_snapshot` 内。对 `session_id`/`customer_id` 的筛选用 `JSON_EXTRACT`。
- 本地演示数据库使用仓库 `sql/base_sql` + `sql/base_seed` 初始化，`base_seed` 自带的 100 条记录保持原样。验收产生的测试行可在演示前删除并重置自增；这不属于生产逻辑。

## 5. 启动

在 `backend/junjie_service/` 下：

```powershell
# Python 3.11+；本机验收使用 3.13.11
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# 编辑 .env：填入本机 MySQL 连接；在 AUDIT_LLM_SERVICE_TOKEN 填入 Dify 应用 API 密钥；按需调整 MOCK_BASE_SERVICES 等
python -m uvicorn main:app --host 127.0.0.1 --port 8005
```

打开 <http://127.0.0.1:8005/> 进入演示页，<http://127.0.0.1:8005/docs> 查看接口文档。数据库需要已导入仓库的 `sql/base_sql` 与 `sql/base_seed`。`.env` 不提交；`.env.example` 只给占位值。

本机验收时，3306 的本地 MySQL 凭据未知，因此另起了一个隔离的临时 MySQL 容器（宿主端口 3307）导入 `base_sql` + `base_seed`，仅通过未跟踪的 `.env` 指向它；未改团队 `docker-compose`、未动本机 3306 服务。团队其他环境只需改 `MYSQL_*` 配置。真实 Dify API 密钥只放在本地 `.env`（已忽略），不要打印到日志或复制进 README、工单和提交。

### 环境变量

| 变量 | 默认/说明 |
|---|---|
| `MYSQL_HOST` / `MYSQL_PORT` / `MYSQL_DATABASE` / `MYSQL_USER` | `127.0.0.1` / `3306` / `education_service` / `root` |
| `MYSQL_PASSWORD` | 必填，无默认 |
| `MOCK_BASE_SERVICES` | `true`；设为 `false` 时外部审计不可用直接失败（`5000`） |
| `AUDIT_LLM_BASE_URL` | 默认 `https://192.168.2.137/v1`；别名 `AUDIT_SERVICE_BASE_URL` |
| `AUDIT_LLM_REVIEW_PATH` | 默认 `/workflows/run`；别名 `AUDIT_LLM_PATH` |
| `AUDIT_LLM_SERVICE_TOKEN` | Dify 应用的 API 密钥（Bearer 鉴权）；必填，只放本地 `.env` |
| `AUDIT_LLM_TIMEOUT_SECONDS` | 默认 `60.0` |
| `AUDIT_LLM_INSECURE_TLS` | 默认 `true`：仅对审计 Dify 地址关闭 HTTPS 证书校验（内网自签）；有可信证书或生产环境应设为 `false` |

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
│   ├── external_audit.py      # Dify /workflows/run 网关：inputs 映射、blocking 调用、规范化解析、错误处理、MOCK 工具（无模型供应商调用）
│   └── audit_service.py       # 日志写入、掩码、查询、详情、人工改判
├── demo/
│   ├── index.html
│   ├── style.css
│   └── app.js
├── tests/
│   └── test_audit_unit.py
└── README.md
```

`services/audit_llm.py`（原先自建的独立审计模型客户端/提示词）已删除；配置中的 `AUDIT_LLM_API_KEY`、`AUDIT_LLM_MODEL` 以及 `Settings.audit_model_configured` 已移除，防止误用。保留的 `AUDIT_LLM_SERVICE_TOKEN` 是 Dify 应用密钥，不是模型厂商密钥。

## 7. 演示页说明

- 顶部展示服务/数据库状态、外部审计归属与 MOCK 提示；六个 KPI 卡片：全部、已通过、已驳回、待处理、绕过、人工改判。
- “写入前审计”表单默认填入含手机号/邮箱/未经确认价格承诺的样例；调用真实 `POST /api/junjie/audit/check`（后端由 Dify 网关处理），右侧展示状态、业务码、日志 id、模型/来源、原因、风险等级/违规项和 MOCK 说明。
- “审计日志”支持模块、动作、结果、操作人、起止日期筛选，10/20/50 条分页；表格含最新记录，行内可打开详情。
- 详情显示 13 项核心信息、当前原因、原始 AI 结论、改判历史、脱敏快照 JSON；可通过单选框+操作人+原因提交人工改判。
- 页面响应式：桌面 1440 宽度与手机 390×844 下无页面级横向溢出；宽表格仅在自身容器内横向滚动。
- 演示页没有登录/RBAC；操作人 ID 来自请求体或请求头，仅用于本地演示与联调，生产接入需由统一身份/权限体系接管。

## 8. 验证记录

以下为本地隔离 MySQL（3307）+ 真实 Dify（`https://192.168.2.137/v1`，2026-12-18）和本地假 Dify 的验证。临时脚本在 `D:/DSH/junjie-dify-verify/` 等工作区，不在仓库、也不交付。

### 8.1 单元测试与静态检查

在 `backend/junjie_service/` 执行：

```powershell
python -X utf8 -m unittest discover -s tests -v
```

结果：**31 个单元测试全部通过（`Ran 31 tests in 0.749s ... OK`）**。覆盖：Dify 默认 URL/path、timeout 60、`AUDIT_LLM_INSECURE_TLS` 默认 true 与覆盖；所有 start inputs 的映射（`confidence_threshold` 强制字符串）、blocking body 与 Bearer 头；`approved`/`rejected`/`pending` 解析；嵌套/JSON 字符串输出解包；矛盾/未知/缺失结论；工作流 `failed`、顶层错误、Dify HTTP 400 错误详情、非法 JSON、缺地址；TLS 仅对审计请求关闭校验；MOCK 结果与真实结论（`mock=false`）边界；脱敏函数；请求模型别名与校验；五个必填开始变量的非空约束、真实 `audit_result`（含 `violated_rules`）解析、`primary_model` 公开必填及网关兜底。语法检查：`node --check demo/app.js` 通过；`python -m compileall -q .` 通过。

### 8.2 真实 Dify 调用与 junjie 接口联动（2026-12-18 对齐后复测）

- 重新读取 `GET https://192.168.2.137/v1/parameters`：开始节点 13 个变量，必填为 `module_name`、`action_type`、`primary_model`、`audit_model`、`payload_json`；可选为 `operator_id`、`target_table`、`target_id`、`keywords`、`context_text`、`rule_version`、`confidence_threshold`、`request_id`；类型为 11 个 text-input + 2 个 paragraph（`payload_json`、`context_text`）。此前 `Model deepseek-chat not exist.` 的阻塞已由泽楠在 Dify 修复，模型节点现为 `deepseek-v4-flash`。
- 经本机 junjie API `POST /api/junjie/audit/check` 实际调用（本地 `MOCK_BASE_SERVICES=true`）：
  - 缺少 `primary_model` → HTTP 200、业务码 `4001`；`primary_model` 为空白 → 业务码 `4001`；两次都没有新增日志、没有请求 Dify。
  - 正常请求（`primary_model=glm-4-flash`，`audit_model` 缺省为 `deepseek-v4-flash`，样例含未获人工确认的高风险状态修改及 `7 天内保证出分` 承诺）→ HTTP 200、业务码 `4003`、message `审计未通过`；**Dify 返回真实 `audit_result`**，junjie 未走 MOCK。日志 id `102`（本次验收时的历史 id）：`audit_status=rejected`、`audit_model=deepseek-v4-flash`、`audit_model_version=null`、`mock=false`、`audit_source=zenan_service`、`risk_level=high`，`violations` 为 `["HIGH_RISK_STATUS_CHANGE_NO_CONFIRMATION","NO_EXPLICIT_AUTHORIZATION","PLATFORM_NO_GUARANTEE_PROMISE","MISSING_BEFORE_STATE"]`。
  - `audit_reason`：`该操作要在未获人工确认（confirmed=false）的情况下修改线索 #128 的意向状态，且未提供变更前状态与授权依据，属于高风险的状态变更；同时输出内容包含「7 天内保证出分」和签约优惠承诺，属于平台明令禁止的承诺效果、误导性宣传，因此该项操作本身即不合规。`
  - `GET /api/junjie/audit/102` 详情可读；`manual_override=0`；`payload_snapshot.audit.raw` 保留了 JSON 字符串 `audit_result` 及解码字段（`decision`、`audit_status`、`risk_level`、`reason`、`violated_rules`、`missing_info`、`suggested_fix`、`confidence`、`threshold`、`raw_valid` 等），`raw.violated_rules` 提升为 `violations`，`raw.raw_valid=true`；`payload_snapshot` 中原始手机号 `13800138000`、邮箱 `wang@example.com` 不存在，脱敏值存在。
  - 日志总数从 101 增至 102。两个验收测试行（101、102）在记录证据后已清理，本地库回到 `base_seed` 的 100 条基线；以后重新运行会从新的 id 起算，README 中的 id 仅是本次验收记录。
  - 首轮验收脚本曾把旧样例的规则 ID 写死，导致脚本断言失败，但该次 API 已经返回真实 `rejected`（日志 101）；放开为“非空字符串规则列表”后第二次完整通过。Dify 返回的具体违规规则会随输入变化，junjie 不应写死规则 ID。

**结论：junjie_service 的 13 个 inputs 已与 zenan Dify EX-01 当前开始节点一一对齐；真实调用已拿到并解析 `audit_result`（`rejected` / `risk_level=high` / `audit_model=deepseek-v4-flash`），junjie 按契约返回 `4003 审计未通过`，不再使用 MOCK 或旧的模型错误。**

### 8.3 本地假 Dify 的网关/服务层联动（不冒充真实模型结果）

用 `D:/DSH/junjie-dify-verify/fake_dify_service_check.py` 启动本地假 Dify blocking 服务并走 `perform_audit_check`（`MOCK_BASE_SERVICES=true`）：

- `approved` → 业务码 `0`，日志 id `103`，`mock=false`、`audit_source=zenan_service`、`audit_model=deepseek-v4-flash`；
- `rejected` → 业务码 `4003`，日志 id `104`，`audit_status=rejected`，不放行；
- `pending` → 业务码 `4003`，日志 id `105`，`audit_status=pending`、`mock=false`，不走 MOCK 通过；
- 假服务收到的 3 次请求均为 `response_mode=blocking`、`user=junjie`、`confidence_threshold` 为字符串；`inputs.payload_json` 中原始 `13800138000`/`wang@example.com` 不存在，脱敏值 `138****8000`/`w***@example.com` 存在。

### 8.4 演示页浏览器验收（2026-12-17 基线）

- Ego Lite 0.6.4.33 DOM 实测（当时对接旧通用网关，任务空间 16）：筛选、重置、发起审计、详情脱敏、人工改判、分页正常，无 JS 异常；手机 390×844 下页面 `scrollWidth=390`、无非预期横向溢出，详情弹层宽 356。
- 视觉截图：Ego 的 `Page.captureScreenshot` 在 localhost 挂起，改用无头 Chrome 截 1440×1100 与 1440×2600；文件在 `D:/DSH/junjie-audit-verify-2153/shots/chrome-desktop-top.png`、`chrome-desktop-tall.png`。
- 本次 Dify 改动主要在后端网关、配置和页面提示文案，未改变页面交互逻辑；完整前端交互套件未因 Dify 改动重跑。2026-12-18 服务重启后 `/health` 与 `/`、日志接口已再次确认可用。
- 所有验收产生的本地审计行在交付前清理回 `base_seed` 的 100 条基线。

## 9. 已知限制与待处理

1. **真实 Dify 的结论覆盖范围**：2026-12-18 真调验证了一笔含未授权/高风险承诺的样例，拿到真实 `rejected/high`；真实 `approved`/`pending` 路径尚未用真实模型样例逐一验证，仍由本地假 Dify 与 31 个单元测试覆盖。真实规则列表随输入变化，junjie 不硬编码规则 ID。
2. **输出字段由泽楠的 Dify 节点维护**：当前输出为 `audit_result`（JSON 字符串）和 `audit_model`，字段见 2.3；若后续规范化节点改名或增加必填输入，应重新对齐。当前没有模型版本字段，故 `audit_model_version=null`；`audit_model` 在本侧只是开始变量与日志展示值，真正执行的模型节点配置由 Dify 管理。
3. **内网自签证书**：`AUDIT_LLM_INSECURE_TLS=true` 会关闭对该 Dify 地址的证书校验，仅用于当前内网自签环境；可换可信证书或使用 CA 后设为 `false`。API 密钥保存在本地未跟踪 `.env`，不入库、不在日志输出；如怀疑泄露应立即在 Dify 轮换。
4. **未实现登录/RBAC/操作人强鉴权、重试/熔断**：演示页只按请求体/请求头记录操作人；一次 Dify 调用默认超时 60 秒，失败按 MOCK 约定处理。
5. **测试数据与降级边界**：真实调用仍遵循“Dify 明确返回 `pending`/`rejected` 不放行；Dify 不可用且 `MOCK_BASE_SERVICES=true` 才返回带 `MOCK` 标记的降级”。真调验收测试行 101、102 已清理，本地库基线为 100 条。

## 10. 答辩口径（一句话）

**“审计审核 LLM 由泽楠以 Dify 工作流应用「EX-01_审计审核」交付；俊杰这边只负责 `ai_audit_log` 写前日志、分页筛选/详情、人工改判、脱敏、错误码、演示页，并通过 Dify 标准 `/workflows/run` 接口对接（HTTPS 自签已按配置兼容、密钥只放本地）；2026-12-18 已将 13 个开始变量与 Dify 一一对齐并真调拿到真实 `audit_result`（日志 102：`rejected`、模型 `deepseek-v4-flash`、`mock=false`、风险 `high`），junjie 按契约返回 `4003 审计未通过`；MOCK 仅在外部接口不可用且开关开启时带标记降级，不冒充真实审核通过。”**
