# 留学服务机构 AI 系统（EducationService）

面向留学服务机构（粤教服务）的智能化业务与服务平台，涵盖**对外客服 Agent**、**企业智能助手**、**学生智能助手**、**客户研判**与**智能报告**五大板块，支持 **Web 端**与**微信端（小程序 / 公众号）**接入。

> **AI 助手与开发者必读**：开始编码前，请先阅读 [AGENTS.md](AGENTS.md) 与 [docs/TEAM_DEV_GUIDE.md](docs/TEAM_DEV_GUIDE.md)，严格遵守目录隔离、命名规范、表归属与 Git 分支约定。

---

## 1. 技术栈与架构概览

- **数据库**：MySQL 8.0（`education_service`，字符集 `utf8mb4_unicode_ci`，共 35 张表，**严禁物理外键**）
- **后端**：Python 3.11+ / FastAPI（独立端口微模块 + 统一网关 `8000`） + Dify Workflow（团队共享实例，各自导出 DSL）
- **前端**：Web 端（对外官网 / 内部管理系统按权限“隐藏接口”） + 微信端（小程序与公众号适配 `frontend/wechat_app/`）
- **安全与审计机制**：AI 触发的写库操作须先经独立审计模型校验并记录 `ai_audit_log`；支持 `MOCK_BASE_SERVICES=true` 本地降级联调。

---

## 2. 仓库目录结构

```text
EducationService/
├── AGENTS.md                   # AI 编码助手全局规范（公共只读，禁止私改）
├── README.md                   # 项目总览与快速入门
├── docker-compose.yml          # MySQL 8.0 一键容器化环境（自动初始化建表与测试数据）
├── .env.example                # 环境变量与密钥模板
├── .gitignore                  # 屏蔽 .env、依赖缓存及个人 AI Agent 本地配置
├── .agent/                     # 本地 Agent 目录（内容已被 .gitignore 忽略）
├── backend/
│   ├── shared/                 # 公共底座（连接池/鉴权/脱敏/统一响应规范）
│   ├── gateway/                # 统一网关（Port 8000，junqin 维护）
│   └── <name>_service/         # 个人独立 FastAPI 服务（routers / services / schemas）
├── dify/
│   ├── knowledge/              # 公共知识库文档切片目录
│   └── <name>/                 # 个人 Dify Workflow 导出目录（<card_id>_<slug>.yml）
├── frontend/
│   ├── wechat_app/             # 微信小程序与公众号适配端
│   └── <name>_web/             # 个人独立 Web 前端模块
└── docs/
    ├── TEAM_DEV_GUIDE.md       # 团队协作与开发指导总文档（含表分配与契约）
    ├── db_init.sql             # MySQL 建表脚本（35 张表）
    ├── db_seed.sql             # 测试种子数据
    └── ...                     # 甲方需求、会议纪要、功能认领板与业务资料
```

---

## 3. 团队成员分工与工作区隔离

每人仅在自己名下的 `backend/<name>_service/`、`frontend/<name>_web/`、`dify/<name>/` 目录及 `feat/<name>` 分支内开发，互不干涉：

| 成员 | 标识 (`<name>`) | 后端端口 | 分支 | 核心负责模块 |
| :--- | :--- | :--- | :--- | :--- |
| **俊钦** | `junqin` | `8001` (及网关 `8000`) | `feat/junqin` | 系统集成适配层(网关/微信)、学生业务综管、请假审批、售后工单 |
| **杨泽楠** | `zenan` | `8002` | `feat/zenan` | 客户研判全套、CRM 意向客户录入/查询/状态更新与写安全 |
| **吕庆** | `lvqing` | `8003` | `feat/lvqing` | 模型接入与降级、客服 Agent 核心（知识库/多意图/推荐/报名/兜底） |
| **文浩** | `wenhao` | `8004` | `feat/wenhao` | 通知中心、FAQ 秒回与 RAG 问答、会话质检、渠道接入、主动待办推送 |
| **俊杰** | `junjie` | `8005` | `feat/junjie` | 审计 LLM 与 AI 日志、员工日报/组织架构/入职指引、智能报告全套 |
| **齐镁** | `qimei` | `8006` | `feat/qimei` | 学生端心理关怀/高危预警、学业考务、进度追踪、海外生活支持、增值转化 |

---

## 4. 快速开始

### 4.1 配置环境变量
```bash
cp .env.example .env
# 根据实际情况填写 MYSQL_PASSWORD、共享 DIFY_API_KEY_<NAME> 与大模型 API Key
```

### 4.2 初始化 MySQL 8.0 数据库
**方式一：Docker 一键启动（推荐，自动建表并导入测试数据）**
```bash
docker compose up -d
# 若需清空重置测试数据：
# docker compose down -v && docker compose up -d
```

**方式二：本地 MySQL 手动导入**
```bash
mysql -u root -p < docs/db_init.sql
mysql -u root -p < docs/db_seed.sql
```

### 4.3 启动个人 FastAPI 服务
进入各自服务目录编写 `main.py` 后启动（以 `junqin` 为例，端口对照上表）：
```bash
cd backend/junqin_service
uvicorn main:app --reload --port 8001
```
- 统一健康检查约定：`GET /health` 返回 `{"code": 0, "message": "ok", "data": ...}`。
- 单模块开发未联调其他基类服务时，保持 `.env` 中 `MOCK_BASE_SERVICES=true` 即可走约定 Mock 降级。

---

## 5. Git 协作与 Worktree 开发流程

1. **分支结构**：`main`（稳定演示）← `dev`（联调集成）← `feat/<name>`（个人开发分支）。
2. **创建本地隔离工作区（可选 `git worktree`）**：
   ```bash
   # 在仓库根目录初始化后，为个人切出独立目录与分支
   git worktree add -b feat/<name> ../worktrees/<name> dev
   ```
3. **日常提交规范**：
   - 提交前运行 `git status`，确保仅改动自己负责目录的文件。
   - Commit 格式：`<type>(<name>): <描述>`（如 `feat(zenan): add lead scoring endpoint`）。
   - 严禁提交 `.env` 及个人 AI 工具配置（`.agent/*`、`.gemini/`、`.claude/`、`.cursor/` 等已由 [.gitignore](.gitignore) 屏蔽）。
   - 每日同步 `dev` 分支解决冲突后，再发起 PR 合并。

---

## 6. 核心文档索引

- **AI 助手必读规范**：[AGENTS.md](AGENTS.md)
- **团队开发与表分配总纲**：[docs/TEAM_DEV_GUIDE.md](docs/TEAM_DEV_GUIDE.md)
- **数据库建表与测试脚本**：[docs/db_init.sql](docs/db_init.sql) / [docs/db_seed.sql](docs/db_seed.sql)
- **环境与容器配置**：[.env.example](.env.example) / [docker-compose.yml](docker-compose.yml) / [.gitignore](.gitignore)
