# 文浩模块 SQL 使用说明（`backend/wenhao_service/sql/`）

> 适用范围：文浩名下 `M0-08 通知中心`、`M2-02/07/08 FAQ 与文档型 RAG`、`M2-12 会话质检`、`M2-13 多渠道接待`、`M3-10 待办推送` 的增量 DDL / 测试数据。
> 上级规范：仓库根 [`sql/readme.md`](../../../sql/readme.md)。本目录只放文浩的增量脚本，**不改 `sql/base_sql`、`sql/base_seed`**；公共库的 35 张基础表以 `sql/base_sql` 为准。
> 数据库：MySQL 8.0+，库名 `education_service`，字符集 `utf8mb4`，排序规则 `utf8mb4_unicode_ci`，引擎 `InnoDB`，**禁止物理外键**。

## 1. 目录里有什么

| 文件 | 作用 | 是否可直接修改 |
| --- | --- | --- |
| `wenhao_ddl.sql` | 文浩模块增量建表：9 张 `wh_` 扩展表，单独可重复执行 | 本人维护；只增不改删 |
| `wenhao_seed.sql` | 文浩模块**独立测试库**的模拟测试数据（`INSERT IGNORE`，保留已有配置） | 本人维护；生产库不执行 |
| `README.md` | 本说明 | 本人维护 |

> 脚本保留在个人目录 `backend/wenhao_service/sql/`（`backend/wenhao_service/README.md`、运行代码 `store.py` 与 `tests/test_suite.py::test_incremental_sql` 均按此路径读取与校验），不复制到仓库根 `sql/`，避免两份漂移。

## 2. 表清单与归属

### 2.1 本模块新增的 9 张扩展表（全部 `wh_` 前缀，Owner：`wenhao`）

| # | 表名 | 说明 | 关键约束 / 用途 |
| ---: | --- | --- | --- |
| 1 | `wh_setting` | 模块配置与调度互斥记录 | `uk_name(name)`；`mutex` 行用于 MySQL 写操作串行化；质检/接待/提醒规则/模板都在此表 |
| 2 | `wh_task_info` | 待办扩展元数据 | `uk_todo_id(todo_id)`、`uk_business_key(business_key)`；`kind` 为业务待办类型，`last_reminder`、`daily_count` 记录提醒进度 |
| 3 | `wh_task_history` | 待办办理与推送历史 | `idx_todo_id`、`idx_assignee_id`；`log_ids` JSON 关联通知日志 |
| 4 | `wh_delivery` | 分渠道幂等投递与阅读状态 | `uk_log_id(log_id)`、`uk_event_key(event_key)`；`read_time`、`todo_ids`、`urgent`、`simulated`、`last_attempt` |
| 5 | `wh_quality_session` | 会话质检、评价与整改进度 | `uk_session_id(session_id)`；`channel`、`guest_hash`、`stars`、`resolved`、`stage`、`owner`、`version` 等 |
| 6 | `wh_quality_evidence` | 消息引用、审计与风险凭据 | `uk_message_id`、`uk_session_id_event_id(session_id,event_id)`；`source`、`citation`、`risk`、`blocked`、`audit_id` |
| 7 | `wh_quality_annotation` | 人工标注与质检流转记录 | `idx_session_id`、`idx_message_id`、`idx_operator_id`；`action`、`category`、`note` |
| 8 | `wh_faq_revision` | 人工审核问答版本历史 | `uk_faq_id_version(faq_id,version)`；`value` JSON 保存当时问答内容 |
| 9 | `wh_reception` | 待接入与正在接待的会话 | `uk_sid(sid)`（`chat_session.session_id`）、`idx_agent_phase(agent,phase)`、`idx_todo(todo)`；`phase` 取 `waiting` / `serving` |

### 2.2 复用的基础表（由 `sql/base_sql` 创建，本目录不改定义）

| 表名 | Owner | 本文浩模块用途 |
| --- | --- | --- |
| `faq_item` | `wenhao` | FAQ 主表；`--install` 从 `dify/wenhao/kb/faq/faq_master_v1.csv` 增量导入缺失问法；检索命中累加 `hit_count` |
| `chat_session` | `wenhao` | 会话主记录（`session_id`、访客名、状态、最后消息时间、关闭时间） |
| `chat_message` | `wenhao` | 会话消息（用户/客服/模型回复内容、意图、耗时、token） |
| `todo_item` | `wenhao` | 待办主表（负责人、类型、标题、状态、截止时间） |
| `notification_log` | `wenhao` | 通知日志（渠道、标题、内容、状态、发送时间、重试次数） |

> 审计日志 `ai_audit_log` 由 `junjie` 维护（Owner 非文浩），本模块只调用审计服务，不直接写该表。

## 3. 执行顺序与命令

### 3.1 新环境顺序（在仓库根目录执行）

```text
1. sql/base_sql                              （35 张基础表 + 基础字典）
2. sql/base_seed                             （基础测试数据，仅测试库）
3. backend/wenhao_service/sql/wenhao_ddl.sql （本模块 9 张 wh_ 表）
4. backend/wenhao_service/sql/wenhao_seed.sql（本模块测试数据，仅独立测试库）
```

```bash
# 工作目录：仓库根（Git Bash / cmd）
mysql -u root -p --default-character-set=utf8mb4 < sql/base_sql
mysql -u root -p --default-character-set=utf8mb4 < sql/base_seed
mysql -u root -p --default-character-set=utf8mb4 < backend/wenhao_service/sql/wenhao_ddl.sql
mysql -u root -p --default-character-set=utf8mb4 < backend/wenhao_service/sql/wenhao_seed.sql
```

Docker 容器（`docker-compose.yml` 中的 `education_service_mysql`）：

```bash
docker exec -i education_service_mysql mysql -u root -p --default-character-set=utf8mb4 < sql/base_sql
docker exec -i education_service_mysql mysql -u root -p --default-character-set=utf8mb4 < sql/base_seed
docker exec -i education_service_mysql mysql -u root -p --default-character-set=utf8mb4 < backend/wenhao_service/sql/wenhao_ddl.sql
```

PowerShell 不直接支持 `<` 重定向，请在 Git Bash / cmd 中执行，或用 `cmd /c "mysql ... < backend\wenhao_service\sql\wenhao_ddl.sql"`。

### 3.2 已有基础库的环境

只需核对基础表存在后执行 `wenhao_ddl.sql`；需要示例数据的独立测试库再执行 `wenhao_seed.sql`。**不要**对生产库执行 `wenhao_seed.sql`，它会写入模拟账号 1 的示例记录与 `faq_item` 测试题。

```sql
-- 执行前核对 5 张基础表都已在 education_service 中
SELECT table_name FROM information_schema.tables
WHERE table_schema = 'education_service'
  AND table_name IN ('faq_item','chat_session','chat_message','todo_item','notification_log');
```

### 3.3 导入后检查（预期）

```sql
USE education_service;

-- 1. 9 张文浩扩展表都在
SELECT COUNT(*) AS wh_table_count
FROM information_schema.tables
WHERE table_schema = 'education_service' AND table_name LIKE 'wh\_%';
-- 预期：9

-- 2. 关键表与初始化配置（执行 --install 后应存在 mutex）
SELECT name, value, updated_by FROM wh_setting;
-- 预期至少包含：mutex /（执行 --install 后生成），演示/测试库还可能有 quality、reception 等

-- 3. 测试数据抽查（仅执行了 wenhao_seed.sql 的测试库）
SELECT COUNT(*) AS seed_task_points FROM wh_task_info WHERE id BETWEEN 810001 AND 810003;
SELECT COUNT(*) AS seed_faq_revisions FROM wh_faq_revision WHERE id BETWEEN 810001 AND 810003;
```

`--install`（服务初始化）会校验 `faq_item`、`chat_session`、`chat_message` 存在，并校验 9 张 `wh_` 表结构完整（缺表或缺主键 `id` 会报错），随后补建 `wh_setting.mutex` 与导入缺失 FAQ；不会替代建表脚本自动建表。

## 4. 硬规则（MUST / NEVER）

### MUST

1. **只增不改删**：新增表一律 `CREATE TABLE IF NOT EXISTS`；新增字段/索引只能作为追加脚本，并先查 `information_schema` 确认不存在；不要修改 `wenhao_ddl.sql` 里已发布的既有列定义来"改类型/改长度"。
2. **主键与命名**：主键统一 `id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT`；表名 `wh_` 前缀；字段 `snake_case`；时间默认 `CURRENT_TIMESTAMP`，需要更新的表带 `update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP`；引擎/字符集/排序规则与 `base_sql` 一致。
3. **禁止物理外键**：`chat_session`、`chat_message`、`todo_item`、`notification_log` 等关联只建普通索引并在应用层校验（例如 `wh_quality_session.session_id`、`wh_quality_evidence.message_id`）。
4. **测试数据可重复执行**：写入 `wenhao_seed.sql` 用显式主键 + `INSERT IGNORE`，预留示例 ID 段 `810001`–`810003`，不占用正式主键区间；不含真实客户/学生隐私。
5. **变更后同步测试**：新增 `wh_` 表/字段时同步更新 ORM（`models.py`、`quality_codex/models.py`、`assistant/knowledge.py`、`assistant/reception.py` 中的表定义）与 `tests/test_suite.py::test_incremental_sql`，再跑回归。

### NEVER

- 禁止 `DROP`、`TRUNCATE`、`DELETE`、`UPDATE`、`ALTER TABLE … MODIFY/CHANGE/DROP/RENAME`；
- 禁止修改 `sql/base_sql`、`sql/base_seed`（公共底座，如需变更按团队流程走公共短分支 PR）；
- 禁止把数据库密码、Dify API Key、真实密钥写进 SQL 或提交 Git（统一放本地 `.env`）；
- 禁止在测试数据里写入真实手机号、邮箱、学生/客户隐私信息（使用虚构测试值；业务代码另有脱敏）。

## 5. 回滚与本地重置

本模块刻意不提供生产回滚脚本（禁止删改）。本地独立测试库需要重置时，由人工确认无人使用后删除 `wh_` 表或重建测试库，再重新执行 `sql/base_sql → base_seed → wenhao_ddl → wenhao_seed`；**AI 不得自动执行任何删表/重置命令**。

## 6. 变更记录

- 2026-12-18 建立本文浩模块 SQL 说明：登记 9 张 `wh_` 扩展表与 5 张基础依赖表；明确文件位于个人目录、执行顺序、验证 SQL 与"只增不改删"规则；与仓库根 `sql/readme.md` 规范保持一致。
