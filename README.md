# Mg Study · 留学服务机构 AI 系统

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![FastAPI](https://img.shields.io/badge/API-FastAPI-teal)
![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1)
![Dify](https://img.shields.io/badge/Dify-Workflow%20%2F%20Chatflow-155EEF)
[![License: All Rights Reserved](https://img.shields.io/badge/License-All_Rights_Reserved-A23D2C.svg)](LICENSE)
[![GitHub Pages](https://img.shields.io/badge/GitHub_Pages-Online_Showcase-123F36.svg)](https://icarus-h.github.io/mg_study/)

Mg Study 把留学咨询、顾问跟进、在读服务和经营报告串在一起。访客可以边问学费边预约讲座，顾问可以核对线索来源后认领客户，学生可以跟踪申请进度，老师在同一工作台处理审批和待办。

> **在线预览（GitHub Pages）**：
> - 项目展示主页：[https://icarus-h.github.io/mg_study/](https://icarus-h.github.io/mg_study/)
> - 交互式架构与 Dify 链路浏览器：[https://icarus-h.github.io/mg_study/arch/](https://icarus-h.github.io/mg_study/arch/)
> - 免后端离线交互 Demo（五角色隐藏式 DOM + A3 授权联动）：[https://icarus-h.github.io/mg_study/demo/](https://icarus-h.github.io/mg_study/demo/)

**首次运行**请从[快速启动](#start)开始。只看设计可直接阅读[系统架构](#architecture)和[写入时序](#write-flow)。接入已有服务请查阅[配置表](#configuration)与[文档索引](#references)。使用限制见[版权与许可声明](#license)。

## 需求痛点与解决方案

| 业务场景 | 常见问题 | 系统如何处理 |
| --- | --- | --- |
| 咨询转化 | 咨询记录散落在聊天、表格和简历里，顾问重复录入 | 按字段提取信息并保留原文证据，提示冲突和重复线索，经确认后转入 CRM |
| 多意图客服 | “学费多少？顺便帮我报名”容易只得到一个答案 | 先答主问题，将报名意图排队，用户选择继续后再补齐信息、确认报名 |
| AI 写库 | 模型误解一句话就可能改错客户状态 | 展示变更预览，核对操作者权限和一次性确认令牌，再由独立模型审计 |
| 审批催办 | 消息已读，申请仍无人处理 | 区分消息回执和待办状态，业务服务负责办结，通知中心按策略提醒和重试 |
| 学生关怀 | 考试、申请截止日和生活求助分散在多个入口 | 学生端聚合学业、申请和生活服务，心理关怀与高风险预警按授权范围处理 |
| 数据孤岛 | 员工日报、客户跟进和投诉统计口径不一 | 按业务域维护数据，由报告服务按权限取数、汇总并提供看板与报告草稿 |
| 权限泄露 | 页面隐藏了按钮，直接请求仍可能越权 | 前端裁剪入口，后端复核角色、动作和记录归属，跨服务只传必要的脱敏字段 |

## 核心设计理念

- **混合编排**。Dify Workflow / Chatflow 负责意图识别、信息抽取和文本生成。FastAPI 负责会话校验、确定性规则、事务、定时任务和外部调用。模型只提出操作建议。
- **人和模型分别把关**。关键变更先预览、再显式确认。AI 触发的业务写入还需由不同于主模型的审计模型复核，保留审计记录。优惠建议须有配置依据，助手不得承诺底价。
- **双不可见**。普通客户和销售视图不展示原始画像权重、负向标签。通用身份上下文不携带心理预警和研判原始评分。前端按权限生成 DOM，服务端执行行级限制。
- **统一通知**。业务服务决定何时提醒、提醒谁、何时办结。通知中心统一处理渠道、幂等、静默时段和投递结果。
- **可隔离联调**。`MOCK_BASE_SERVICES=true` 允许支持该开关的客户端使用约定替身。检查 `[MOCK]` 日志与回执中的 `mock` 字段。模拟审计、身份和投递不能作为真实验收依据。
- **逻辑关联**。六个服务共享 MySQL 库，按表划分写权限。通过业务 ID 和索引关联，应用层维护一致性，禁止物理外键。跨域变更通过表所属服务执行。

<a id="architecture"></a>

## 系统架构与核心链路

### 总体架构

```mermaid
flowchart TB
    web["官网 / 学生中心 / 员工工作台"] --> gw["FastAPI 网关 (:8000)"]
    mobile["微信模拟器 / H5 / 企微回调"] --> gw
    gw -->|"静态资源"| static["frontend"]
    gw -->|"/api/{member}/*"| api["六个业务服务 (:8001–8006)"]
    api --> auth["身份与权限校验 (junqin)"]
    api --> ai["Dify Workflow / Chatflow"]
    api --> audit["独立审计 (junjie)"]
    api --> db[("MySQL 8.0 / education_service")]
    api --> notify["通知中心 (wenhao)"]
    ai --> model["主模型 / 备用模型"]
    audit --> review["独立审计模型"]
    audit --> db
    notify --> channels["站内收件箱 / 外部渠道适配器"]
```

图中身份、审计和通知是六个业务服务对内复用的能力。网关按路径分发请求，保留业务前缀、查询参数和会话头。各服务独立校验权限。

<a id="write-flow"></a>

### AI 写库安全时序

以 CRM 意向客户录入为例。预览阶段不改客户记录，确认阶段才允许执行写入。

```mermaid
sequenceDiagram
    actor U as 顾问
    participant B as 工作台
    participant S as 线索服务
    participant A as 独立审计服务
    participant D as MySQL
    U->>B: 提交咨询资料
    B->>S: 请求预览并携带会话令牌
    S->>S: 校验权限、提取字段、查重
    S-->>B: 返回变更预览和一次性确认令牌
    U->>B: 核对并显式确认
    B->>S: 提交确认令牌
    S->>S: 复核身份、令牌和业务条件
    S->>A: 请求独立模型复核
    A->>D: 记录审计结果
    A-->>S: 返回结论、日志编号和模型标识
    alt 审计通过且凭据完整
        S->>D: 事务写入线索并记录操作
        S-->>B: 返回业务回执
    else 驳回、待复核或缺少有效凭据
        S-->>B: 阻止业务写入并提示原因
    end
```

正式路径调用 `POST /api/junjie/audit/check`。线索服务要求 `approved`、有效的 `audit_log_id` 和非空 `audit_model`。审计记录写入 `ai_audit_log`，业务结果另查操作日志。详见[写操作安全机制](docs/模块功能使用说明/M3-12_写操作安全机制_使用说明.md)。

## 功能模块与多端入口

| 默认端口 | 服务 | 网关路径 | 主要职责 |
| ---: | --- | --- | --- |
| 8000 | [gateway](backend/gateway/) | `/`、`/health`、`/api/{member}/*` | 静态站点、反向代理、上游健康汇总 |
| 8001 | [junqin_service](backend/junqin_service/) | `/api/junqin/*` | 身份上下文、微信与企微、学生综管、请假、投诉 |
| 8002 | [zenan_service](backend/zenan_service/) | `/api/zenan/*` | 客户研判、产品匹配、线索认领、CRM 和写操作安全 |
| 8003 | [lvqing_service](backend/lvqing_service/) | `/api/lvqing/*` | 模型降级、客服多意图、知识检索、推荐、报名与转人工 |
| 8004 | [wenhao_service](backend/wenhao_service/) | `/api/wenhao/*` | FAQ、RAG、渠道接待、质检、通知中心和待办催办 |
| 8005 | [junjie_service](backend/junjie_service/) | `/api/junjie/*` | 独立审计、AI 日志、组织、入职、日报与智能报告 |
| 8006 | [qimei_service](backend/qimei_service/) | `/api/qimei/*` | 学生关怀、学业考务、申请进度、生活支持与风险预警 |

本地浏览器以 `http://localhost:8000` 为起点。根路径自动跳转到 `/portal/`。

| 入口 | 用途 |
| --- | --- |
| `/portal/` | 官网咨询和学生中心，按身份展示个人服务 |
| `/workbench/` | 员工工作台，处理业务、审批与报告 |
| `/wechat_app/`、`/wechat_app/h5/` | 微信模拟器及移动表单，可用 `/wechat_app/h5/?view=leave` 查看请假入口 |
| `/arch/` | 交互式架构与业务链路全景 |
| `/junqin_web/`、`/zenan_web/` | 原有综合工作台和顾问工作台的静态入口 |
| `/api/wenhao/web/` | 经网关代理到接待、质检与待办工作台 |

## 技术栈与关键实现方式

| 层次 | 技术与实现 |
| --- | --- |
| 后端 | Python、FastAPI、Uvicorn、Pydantic。典型 JSON 响应为 `{"code":0,"message":"ok","data":{}}`。非零业务码需单独处理，微信验签等按平台协议响应。 |
| 身份与网关 | HTTPX 转发请求，每次请求隔离 Cookie。受保护接口使用 [auth_client.py](backend/shared/auth_client.py) 从 `X-Session-Token` 取令牌，调用 `POST /api/junqin/auth/verify-context`。上游不可达时网关返回 HTTP 502、业务码 5000。 |
| AI 编排 | 客服优先处理主意图，副意图按会话持久化，用户确认后按先进先出顺序续接。FAQ、检索增强问答和人工接待分别处理不同类型的问题。 |
| 数据与任务 | MySQL 8.0、InnoDB、`utf8mb4_unicode_ci`，服务分别使用 PyMySQL 或 SQLAlchemy。APScheduler 用于报告、学生提醒等定时任务。 |
| 消息可靠性 | 请假等[业务操作](backend/junqin_service/app/services/business.py)在真实模式下用 `system` 渠道本地入队，提交后由 worker 调用 `/api/wenhao/notify/send`。可恢复的入队错误只回滚至 `before_notice` 保存点，连接或事务丢失时继续抛错。入队、送达、已读是三个状态。 |
| 前端 | 门户与工作台采用原生 HTML、CSS、JavaScript，通过 CSS 变量统一纸色、墨绿、砖红和衬线标题。`visible_modules` 控制模块，`capabilities` 控制动作。独立报告看板采用 React 19、TypeScript、Vite。 |
| 测试 | pytest、unittest 覆盖接口、业务规则与工作流契约，Node.js 内置测试和 Vitest 覆盖界面逻辑，Playwright 用于浏览器冒烟。 |

## 仓库目录结构

```text
.
├── backend/
│   ├── gateway/             统一网关
│   ├── shared/              共享鉴权客户端
│   └── <name>_service/      六个业务服务，各自维护依赖和测试
├── frontend/
│   ├── <name>_web/          门户、工作台和各域前端
│   └── wechat_app/          微信模拟器与 H5
├── dify/                    各域 DSL、导入说明和 knowledge/ 目录
├── docs/                    协作指南、基础 SQL、模块功能使用说明
├── sql/                     基础脚本、增量 DDL 和可选测试数据
├── scripts/                 演示样例生成脚本
├── site/                    GitHub Pages 静态展示站、离线 Demo 与构建脚本
├── tools/                   协作规则检查工具
├── .github/workflows/       GitHub Pages 自动部署工作流（deploy-pages.yml）
├── .env.example             根环境模板
├── docker-compose.yml       本地 MySQL
├── AGENTS.md                编码与交付规范
└── LICENSE                  All Rights Reserved
```

统一启动器和反代脚本位于 [backend/junqin_service/scripts/](backend/junqin_service/scripts/)。

<a id="configuration"></a>

## 环境要求与配置说明

以下本地流程使用 **Python 3.11+、Docker Compose v2、PowerShell 和 Git Bash**。请确认 `python` 指向目标解释器，Compose 支持 `--wait`。门户静态资源由网关直接提供。运行前端测试或独立看板时另备 Node.js 和 npm，建议使用 Node.js 22 或更高版本。远程隧道需 OpenSSH。

`<...>` 均为待替换值。只在本地 `.env` 或部署环境中保存真实参数。根模板提供公共变量，具体应用的 Key、回调和权限开关以对应服务为准。

| 配置来源 | 核心变量 | 用法 |
| --- | --- | --- |
| [根模板](.env.example) | `MYSQL_HOST`、`MYSQL_PORT`、`MYSQL_USER`、`MYSQL_PASSWORD`、`MYSQL_DATABASE`、`DB_DSN` | Compose 将 `MYSQL_PASSWORD` 映射为 MySQL root 密码。统一启动器由 `MYSQL_*` 重建 DSN，同名进程变量优先。 |
| 根模板 | `GATEWAY_PORT`、`JUNQIN_PORT`、`ZENAN_PORT`、`LVQING_PORT`、`WENHAO_PORT`、`JUNJIE_PORT`、`QIMEI_PORT` | 默认端口见服务表。启动器支持 `-GatewayHost` 指定监听范围。 |
| 根模板 | `DIFY_BASE_URL`、`DIFY_API_KEY_JUNQIN`、`DIFY_API_KEY_ZENAN`、`DIFY_API_KEY_LVQING`、`DIFY_API_KEY_WENHAO`、`DIFY_API_KEY_JUNJIE`、`DIFY_API_KEY_QIMEI`、`PRIMARY_LLM_API_KEY`、`AUDIT_LLM_API_KEY`、`FALLBACK_LLM_API_KEY` | 模板提供各域和主、审计、备用模型的配置位。发布每个 App 后还需配置实际调用方读取的专用变量。 |
| 根模板与启动器 | `JWT_SECRET`、`JWT_EXPIRE_MINUTES`、`MOCK_BASE_SERVICES`、`DEMO_QUICK_LOGIN` | 替换签名密钥。启动器通过 `-Mock` / `-NoMock` 选择模式，默认开启快捷登录，需显式传 `-NoQuickLogin` 关闭。 |
| [集成服务](backend/junqin_service/.env.example) | `DIFY_API_KEY_JUNQIN`、`DIFY_CHAT_API_KEY`、`DIFY_ASSISTANT_API_KEY`、`DIFY_SUMMARY_API_KEY`、`PRIMARY_MODEL` | 区分会话路由、自然对话、摘要与主模型。未接入的应用清空示例 Key。 |
| [线索服务](backend/zenan_service/.env.example) | `ZENAN_AUTH_REQUIRED`、`ZENAN_WRITE_CONFIRM_TTL_SECONDS`、`DIFY_API_KEY_ZENAN_EXTRACT`、`DIFY_API_KEY_ZENAN_LEAD_INTAKE` | 控制鉴权、确认有效期、信息抽取和线索录入。 |
| [客服服务](backend/lvqing_service/.env.example) | `DIFY_API_BASE_URL`、`DIFY_APP_API_KEY`、`DIFY_M2_CHATFLOW_API_KEY`、`EMBEDDING_PROVIDER` | 配置模型应用、客服 Chatflow 和向量检索。 |
| [通知服务说明](backend/wenhao_service/README.md) | `DB_DSN`、`WENHAO_KB_DIR`、`WENHAO_SERVICE_KEY`、`WENHAO_NOTIFY_KEY`、`WENHAO_REMINDER_KEY`、`DIFY_WENHAO_REMINDER_API_KEY` | 该目录没有 `.env.example`。安装时显式提供 DSN，检查模块 `.env` 是否覆盖了目标库。服务、通知、扫描密钥应分权。 |
| [审计与报告](backend/junjie_service/.env.example) | `AUDIT_SERVICE_TOKEN`、`AUDIT_DIFY_BASE_URL`、`AUDIT_DIFY_API_KEY`、`AUDIT_DIFY_MODEL`、`NOTIFICATION_BASE_URL`、`NOTIFICATION_SERVICE_TOKEN` | 与调用方 `AUDIT_URL`、`JUNJIE_AUDIT_TOKEN`、`NOTIFICATION_URL`、`WENHAO_NOTIFY_KEY` 对齐。开发启动器会覆盖部分模型和密钥配置，联调时核对有效值。 |
| [学生服务](backend/qimei_service/.env.example) | `QIMEI_SHARED_AUTH_ENABLED`、`QIMEI_DEV_LOGIN`、`QIMEI_DIFY_KEY`、`QIMEI_WENHAO_NOTIFY_KEY`、`QIMEI_SCHEDULER_ENABLED` | 共享鉴权、本地登录、学生工作流、消息和调度。 |
| 企微与 CVM | `WECOM_ENABLED`、`WECOM_CORP_ID`、`WECOM_AGENT_ID`、`WECOM_SECRET`、`WECOM_TOKEN`、`WECOM_ENCODING_AES_KEY`、`WECOM_PUBLIC_URL`、`WECOM_API_BASE`、`WECOM_PROXY_TOKEN`、`CVM_SSH_TARGET` | 只在需要企微时补充企业应用凭据、回调地址、出站代理和 SSH 目标。 |

<a id="start"></a>

## 项目部署与快速启动

以下步骤面向**全新的本地测试库**。除标注为 Git Bash 或 CVM 的命令外，均在仓库根目录使用 PowerShell。仅验证本地网关和六个服务时，完成前三步即可。

### ① 克隆并准备环境

用仓库页面的克隆地址替换 `<REPOSITORY_URL>`。首次克隆可执行以下命令。

```powershell
git clone --branch dev "<REPOSITORY_URL>" mg-study
Set-Location mg-study
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
python --version
docker compose version
```

编辑 `.env`，本机 Docker 场景保留模板中的主机、端口、用户和库名 `education_service`，设置 `MYSQL_PASSWORD` 和 `JWT_SECRET`，同步替换 `DB_DSN`。未接入 Dify 时清空示例地址和 Key。不要把尖括号占位符原样用于启动。

```dotenv
MYSQL_PASSWORD=<YOUR_DB_PASSWORD>
DB_DSN=mysql+pymysql://<DB_USER>:<URL_ENCODED_DB_PASSWORD>@<DB_HOST>:<DB_PORT>/education_service?charset=utf8mb4
JWT_SECRET=<YOUR_JWT_SECRET>
```

网关使用 `junqin_service` 的解释器。网关固定 `httpx==0.29.0`，通知服务要求 `httpx<0.29`，请分开安装。下面同时补齐共享鉴权、Excel 和测试所需依赖。

```powershell
foreach ($name in 'junqin','zenan','lvqing','wenhao','junjie','qimei') {
    $dir = "backend/$($name)_service"
    python -m venv "$dir/.venv"
    if ($LASTEXITCODE) { throw "创建环境失败 $name" }
    $py = "$dir/.venv/Scripts/python.exe"
    $req = if ($name -eq 'wenhao') { 'requirements-dev.txt' } else { 'requirements.txt' }
    $deps = @('-r', "$dir/$req", 'python-dotenv', 'PyYAML')
    if ($name -eq 'junqin') { $deps += @('-r', 'backend/gateway/requirements.txt') }
    if ($name -in 'junqin','zenan') { $deps += 'openpyxl' }
    & $py -m pip install @deps
    if ($LASTEXITCODE) { throw "依赖安装失败 $name" }
}
```

### ② 初始化 MySQL

按 [SQL 指南第 4.2 节](sql/readme.md) 的 Docker 路径执行。[Compose](docker-compose.yml) 只启动 MySQL。首次使用空数据卷时，先执行 [db_init.sql](docs/db_init.sql)，再执行 [db_seed.sql](docs/db_seed.sql)。不要再叠加导入 `sql/base_sql` 和 `sql/base_seed`。

```powershell
docker compose config -q
if ($LASTEXITCODE) { throw "请检查 .env" }
docker compose up -d --wait mysql
docker compose ps mysql
```

确认容器健康后，在仓库根目录打开 **Git Bash**。以下循环先导入 [sql/](sql/) 中的六份 `*_ddl.sql`，再按文件名顺序执行[三份迁移](backend/junjie_service/migrations/)，遇错停止。请等循环成功结束再继续。

```bash
(
  set -e
  for file in sql/*_ddl.sql backend/junjie_service/migrations/20261221_*.sql; do
    echo "$file"
    docker compose exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql --default-character-set=utf8mb4 -uroot education_service' < "$file"
  done
)
```

回到 **PowerShell**。将根 `.env` 中已替换的 `DB_DSN` 读入当前进程，用户名和密码的特殊字符要做 URL 编码。确认服务目录没有指向其他库的覆盖项。运行 `--install` 检查表结构、初始化互斥记录并导入缺失 FAQ。

```powershell
$py = (Resolve-Path backend/wenhao_service/.venv/Scripts/python.exe).Path
$env:DB_DSN = & $py -c "from dotenv import dotenv_values; print(dotenv_values('.env').get('DB_DSN') or '')"
if (-not $env:DB_DSN -or $env:DB_DSN.Contains('<')) { throw "请先配置 DB_DSN" }
Push-Location backend
try {
    & $py -m wenhao_service --install
    if ($LASTEXITCODE) { throw "通知服务初始化失败" }
} finally {
    Pop-Location
}
```

缺少外部知识库时会告警并跳过 FAQ 导入，可按[知识库前置清单](dify/wenhao/preflight/README.md)补齐。回到 **Git Bash** 验证表数。

```bash
docker compose exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot education_service' <<'SQL'
SELECT COUNT(*) AS table_count FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE';
SQL
```

预期 **136 张基础表**。初始 35 张，六份 DDL 新增 97 张，三份迁移新增 4 张并调整字段。`--install` 负责模块初始化。测试种子的密码哈希是占位值，不能据此验证密码登录。

> **存量库升级**请先备份，逐表、逐列核对增量记录。已有数据卷不会重跑初始化，`CREATE TABLE IF NOT EXISTS` 也不会补齐旧表字段。只执行缺失变更，尤其避免重复加列。演示种子只在独立测试库按需导入，保留现有数据卷。

### ③ 一键启动与健康检查

```powershell
$stack = './backend/junqin_service/scripts/start_all_services.ps1'
& $stack -Action start -Mock -NoQuickLogin -NoCvm -NoDifyTunnel -GatewayHost localhost
& $stack -Action status -NoCvm -NoDifyTunnel
$health = Invoke-RestMethod 'http://localhost:8000/health'
$health.data.upstreams
```

[启动器](backend/junqin_service/scripts/dev_stack.py) 先启动六个业务服务，再启动网关。正常时七个服务显示 `HEALTHY`，`/health` 返回 `code=0`、`data.service=gateway`，且 `data.upstreams` 中六项均为 `true`。即使有上游离线，网关自身仍可能返回 `code=0`。

- 在浏览器打开 `http://localhost:8000/portal/`，也可直接查看 `http://localhost:8000/arch/` 或 `http://localhost:8000/workbench/`。受保护功能仍需有效账号。
- 查看日志用 `& $stack -Action logs -Tail 60`，停止用 `& $stack -Action stop`。开发启动器默认不启用定时任务，需要时增加 `-WithSchedulers`。
- 独立看板可先执行 `npm.cmd --prefix frontend/junjie_web ci`，再在启动命令中增加 `-WithJunjieWeb`，访问 `http://localhost:5178/`。

### ④ 按需接入 Dify

[dify/](dify/) 递归包含 **33 份 YAML**，其中 `junqin` 6 份、`zenan` 8 份、`lvqing` 2 份、`wenhao` 4 份、`junjie` 11 份、`qimei` 2 份。包含工作流、Chatflow 和兼容配置，可按业务选择导入。

1. 在 Dify 工作室从 DSL 文件导入应用。检查模型供应商、插件、知识库绑定和 HTTP 节点地址，确保 Dify 运行环境能访问授权的回调地址。
2. 按[集成导入顺序](dify/junqin/README.md)先发布鉴权、学生与员工工具，再重新绑定并发布路由 Chatflow。企业自然对话应用单独发布。真实审计按[报告与审计说明](dify/junjie/README.md)配置 [M0-04](dify/junjie/M0-04_audit_review.yml)。
3. 配置 `DIFY_BASE_URL=https://<DIFY_HOST>/v1`，将每个应用各自的 `<YOUR_DIFY_API_KEY>` 写入对应服务变量。启动器会区分站点根地址和 `/v1`。服务令牌留在后端，禁止写入提示词或导出的 DSL。
4. 配好真实鉴权、审计和通知后，执行 `& $stack -Action restart -NoMock -NoQuickLogin -NoCvm -NoDifyTunnel -GatewayHost localhost`。用测试会话核对一次只读问答、一次取消预览和一次审计拒绝，确认后两者都没有改动业务记录。

### ⑤ 可选接入腾讯云 CVM 反代

适用于内网服务经反向 SSH 隧道接入企微的场景。先准备可用的 SSH 密钥认证与已核验的主机指纹，私钥保留在本机 SSH 配置或代理中。CVM 使用 Debian / Ubuntu 风格的 Nginx 站点目录，部署前备份站点与 SSH 配置。

**CVM 端**在仓库根目录执行下列 Bash 命令。脚本会配置 Nginx、调整 SSH 保活并重载服务。通过隐藏输入传入代理令牌，避免出现在命令历史中。

```bash
read -rsp 'Proxy token: ' PROXY_TOKEN && echo
export PROXY_TOKEN
sudo --preserve-env=PROXY_TOKEN bash backend/junqin_service/scripts/setup_cvm_wecom_proxy.sh
unset PROXY_TOKEN
```

[企微代理脚本](backend/junqin_service/scripts/setup_cvm_wecom_proxy.sh) 默认监听 `LISTEN_PORT` 80，转发到 CVM 回环端口 `TUNNEL_PORT` 18000。默认 `PUBLIC_WEB_MODE` 为 0，仅开放指定的企微、H5、资源和探测路径。开启模式 1 会扩大到门户、工作台和 API，需先审查访问控制。脚本默认使用 HTTP，对外接入前请在入口配置可信 HTTPS。

**本机端**在根 `.env` 设置 `CVM_SSH_TARGET=<SSH_USER>@<CVM_PUBLIC_IP>` 或 SSH 别名。将 `WECOM_PUBLIC_URL` 指向 `https://<PUBLIC_HOST>`，`WECOM_API_BASE` 指向 `https://<PUBLIC_HOST>/qyapi`。`WECOM_PROXY_TOKEN` 与 CVM 的 `PROXY_TOKEN` 保持一致。填齐企微凭据并启用 `WECOM_ENABLED` 后，选择以下一种方式建隧道。

```powershell
& $stack -Action restart -NoMock -NoQuickLogin -WithTunnel -NoDifyTunnel -CvmTarget "<SSH_ALIAS>" -TunnelPort 18000 -GatewayHost localhost
```

已有本地网关时也可单独运行 `./backend/junqin_service/scripts/start_local_tunnel.ps1 -Target "<SSH_ALIAS>" -TunnelPort 18000`。两种方式不要同时占用同一端口。检查 `/proxy-health`，再核对 `/api/junqin/wecom/mode` 的 `enabled`、`configured` 和平台回调 `/api/junqin/wecom/callback`。受限模式下公网 `/health` 可返回 404。

如确需转发 Dify，另查 [Dify 反代脚本](backend/junqin_service/scripts/setup_cvm_dify_proxy.sh)。显式指定 `DIFY_SSL_HOST`、`DIFY_UPSTREAM_HOST`，对齐 `DIFY_LISTEN_PORT`（默认 8080）与 `DIFY_TUNNEL_PORT`（默认 18080）。本地将 `-NoDifyTunnel` 替换为 `-WithDifyTunnel -DifyTunnelPort 18080 -DifyUpstream "<DIFY_HOST>:<HTTP_PORT>"`。脚本生成的自签名证书仅供测试，限制来源并单独检查 `/dify-proxy-health`。

### ⑥ 生产上线前检查

- [ ] 关闭 `DEMO_QUICK_LOGIN`、`DEMO_ENABLED` 和 `QIMEI_DEV_LOGIN`，移除固定验证码、演示账号和测试数据。
- [ ] 关闭 `MOCK_BASE_SERVICES`，验证真实身份、行级权限、脱敏、确认令牌失效与审计拒绝路径。
- [ ] 替换模板密钥，分离服务、通知与扫描权限。核对主模型和审计模型确实不同，检查审计日志及投递回执。
- [ ] 使用最小权限数据库账号和独立生产数据卷，验证备份恢复。生产初始化跳过测试种子，避免直接套用本地 Compose。
- [ ] 限制网关和代理公开路径，启用可信 TLS，禁止暴露 MySQL、内部服务端口和隧道端口。检查日志、导出文件和 DSL 中的隐私信息。

## 开发流程与团队协作规范

### 分支、目录和交付

1. 先读 [AGENTS.md](AGENTS.md) 与[团队开发指南](docs/TEAM_DEV_GUIDE.md)。日常开发从 `dev` 建立 `feat/<name>`，每个分支对应独立 worktree。`dev` 用于联调，稳定版本合入 `main`。
2. 只修改和暂存本人负责的后端、前端、Dify 与获授权的交付文件。`backend/shared/`、`docs/db_init.sql` 等公共变更先同步团队，由负责人单独提 PR。禁止提交 `.env`、私钥、个人工具配置和真实业务数据。
3. 每张功能卡同步交付 `docs/模块功能使用说明/<功能编号>_<功能名称>_使用说明.md`，按规范写齐第 0–9 节，明确 Mock、未联调项、验收和回归方法。缺使用说明不得合并。
4. 采用 Conventional Commits，格式为 `<type>(<scope>): <描述>`，例如 `fix(gateway): preserve upstream cookies`。提交前检查 `git status --short` 和 `git diff --check`。
5. 在个人分支执行 `git pull --rebase origin dev`，解决冲突并重跑相关测试。推送个人分支后向 `dev` 提 PR，附变更范围、测试结果、迁移和回退说明，评审通过后合并。

新建个人工作区示例，已有分支时去掉 `-b` 和末尾的起点参数。

```powershell
$name = '<SERVICE_ID>'
git fetch origin dev
git worktree add -b "feat/$name" "../worktrees/$name" origin/dev
git worktree list
```

### 自动化测试与回归

以 `4529a61` 为基线，pytest 收集到 **1,548 项**后端用例，按 8001–8006 端口顺序分别为 **397、253、103、33、275、487**。这是收集规模，实际通过数以执行结果为准。前端实测通过 **162 项**，其中门户和工作台 90 项，独立报告前端 72 项。

在隔离测试环境从仓库根目录执行。`junqin_service` 夹具会创建和删除随机命名的 MySQL 测试库，须提供相应权限。不要连接生产库。下列命令沿用各模块的测试入口。

```powershell
Push-Location backend/junqin_service
try { ./.venv/Scripts/python.exe -X utf8 -m pytest -q } finally { Pop-Location }

./backend/zenan_service/.venv/Scripts/python.exe -X utf8 -m pytest backend/zenan_service/tests -q
./backend/lvqing_service/.venv/Scripts/python.exe -X utf8 -m pytest backend/lvqing_service/tests -q

Push-Location backend
try {
    ./wenhao_service/.venv/Scripts/python.exe -X utf8 -m pytest wenhao_service/tests wenhao_service/quality_codex -q -p no:cacheprovider
} finally { Pop-Location }

Push-Location backend/junjie_service
try { ./.venv/Scripts/python.exe -X utf8 -m unittest discover -s tests } finally { Pop-Location }

Push-Location backend/qimei_service
try { ./.venv/Scripts/python.exe -B -X utf8 -m unittest discover -s scripts -p "test_*.py" } finally { Pop-Location }
```

前端回归包括 Node.js 单测、Vitest 和 TypeScript 检查。

```powershell
node --test "frontend/junqin_web/portal/tests/*.test.mjs" "frontend/junqin_web/workbench/tests/*.test.mjs"
npm.cmd --prefix frontend/junjie_web ci
npm.cmd --prefix frontend/junjie_web test
npm.cmd --prefix frontend/junjie_web run typecheck
```

可选冒烟检查需单独准备演示环境，默认安全启动参数关闭了这些登录入口。

- [门户冒烟](frontend/junqin_web/portal/tests/hub-smoke.mjs)依赖本机 8000 网关、快捷登录和 Playwright Chromium。仅在隔离本机开启快捷登录，设置 `PLAYWRIGHT_PATH` 指向已安装的 Playwright 模块，执行 `node frontend/junqin_web/portal/tests/hub-smoke.mjs`。
- [学生服务冒烟](backend/qimei_service/scripts/smoke_test.py)请求 8006 的开发登录接口并执行写操作。仅在启用开发登录的独立测试库运行 `./backend/qimei_service/.venv/Scripts/python.exe -X utf8 backend/qimei_service/scripts/smoke_test.py`。

<a id="references"></a>

## 核心文档索引

| 需要了解 | 从这里开始 |
| --- | --- |
| 系统接入 | [网关与集成](docs/模块功能使用说明/M0-05_系统集成适配层与统一网关_使用说明.md) · [共享鉴权](backend/shared/README.md) · [企微接入](backend/junqin_service/README.md) |
| 客户与客服 | [CRM API](docs/zenan_service_API接入文档.md) · [多意图处理](docs/模块功能使用说明/M2-04_客服意图识别与多意图处理_使用说明.md) · [客服工作流](dify/lvqing/README.md) |
| 审计和消息 | [操作审计与 AI 日志](docs/模块功能使用说明/M0-04_操作审计与AI日志_使用说明.md) · [通知与待办](docs/模块功能使用说明/M0-08_M3-10_通知中心与待办推送_使用说明.md) |
| 学生服务与经营分析 | [请假审批](docs/模块功能使用说明/M4-01_请假申请与审批闭环_使用说明.md) · [学生服务](backend/qimei_service/README.md) · [报告看板](frontend/junjie_web/README.md) |
| 开发与交付 | [数据库初始化](sql/readme.md) · [团队规范](docs/TEAM_DEV_GUIDE.md) · [全部模块使用说明](docs/模块功能使用说明/) |

<a id="license"></a>

## 版权与许可声明（All Rights Reserved）

© 2026 Mg Study Project Team。保留所有权利。本项目仅供授权人员内部学习与评估使用。未经版权方事先书面许可，禁止复制、分发、公开传播、发布、修改、演绎、转授或用于任何商业用途。完整的中英文声明及免责条款见 [LICENSE](LICENSE)。

第三方依赖仍适用各自的原始许可证。新声明仅适用于本次变更及之后发布的版本，不追溯撤销已合法获得的旧版授权。
