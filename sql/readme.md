# `sql/` 目录使用规范（给 AI 与开发者）

> 本文件是 `sql/` 目录的唯一读取入口。AI 在生成、修改、执行任何 SQL 之前，必须先读完本文件。
> 项目数据库：MySQL 8.0+，库名 `education_service`，字符集 `utf8mb4`，排序规则 `utf8mb4_unicode_ci`，引擎 `InnoDB`。
> 表设计全员可见：[docs/db_init.sql](../docs/db_init.sql)；本目录是实际落地与版本管理的 SQL。

---

## 1. 目录里有什么

| 文件 | 作用 | 是否可直接修改 |
| --- | --- | --- |
| `base_sql` | 基础库 DDL：35 张表的建表语句 + `sys_role`、`intent_config` 基础数据 | **否**，只能走公共审核 |
| `base_seed` | 基础测试数据：33 张业务表的测试数据（其余 2 张由 `base_sql` 写入） | **否**，只能走公共审核 |
| `<成员拼音>_*.sql` | 成员自己的增量 DDL / 增量测试数据 | 仅本人可改 |
| `readme.md` | 本规范 | 仅维护者 / 经团队确认后修改 |

成员拼音固定为：`junqin`、`junjie`、`lvqing`、`wenhao`、`zenan`、`qimei`。

**执行顺序（新环境）**：

```text
1. sql/base_sql          （基础表 + 基础字典）
2. sql/base_seed         （基础测试数据）
3. sql/<成员>_ddl.sql    （按需，成员增量建表/加字段）
4. sql/<成员>_seed.sql   （按需，成员增量测试数据）
```

`base_sql` 和 `base_seed` 都是幂等的：建表用 `CREATE TABLE IF NOT EXISTS`，数据用 `INSERT IGNORE` + 显式主键，可重复执行。
**注意：只保证“只增不改删”下的幂等，不会覆盖已有行。** 如果某行已被改过，再次执行不会恢复原值。

---

## 2. 给 AI 的硬规则（MUST / NEVER）

### MUST

1. **先判断归属**：写任何表之前，先在第 6 节表清单中确认 Owner。只能改自己 Owner 的表。
2. **只增不改删**：
   - 新增表：`CREATE TABLE IF NOT EXISTS ...`
   - 新增字段：在**自己的** `sql/<成员>_ddl.sql` 中写 `ALTER TABLE <自己的表> ADD COLUMN ...`
   - 新增索引：在**自己的** `sql/<成员>_ddl.sql` 中写 `ALTER TABLE <自己的表> ADD INDEX ...`
   - 新增测试数据：写在**自己的** `sql/<成员>_seed.sql`，用显式主键 + `INSERT IGNORE`，不要写进 `base_seed`。
3. **新表风格与 base 一致**：`id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT` 主键、`create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP`、需要更新语义的表加 `update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP`，`ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci`。
4. **不建物理外键**：关联字段只建普通索引（`KEY idx_xxx`），关联关系在应用层维护。
5. **跨成员表只读**：需要其他成员的表数据时，用 `SELECT` 或调用 Owner 的 API，不要直接 `INSERT/UPDATE/DELETE`。
6. **AI 参与写库要落审计**：涉及 AI 建议被采纳/人工确认的操作，通过审计接口写 `ai_audit_log`（Owner 是 `junjie`），不要绕过审计直接改业务表。
7. **写完自检**：字段类型、长度、ENUM 取值、NOT NULL、唯一键、JSON 合法性都要对得上 DDL；表清单以第 6 节和 `base_sql` 为准。

### NEVER

- 禁止 `DROP TABLE`、`DROP DATABASE`、`TRUNCATE`、`DELETE`、`UPDATE`、`ALTER TABLE ... MODIFY/CHANGE/DROP/RENAME`。
- 禁止修改 `base_sql`、`base_seed` 来满足个人需求；公共底座改动必须先同步团队，由负责人提交。
- 禁止修改他人目录文件、禁止覆盖他人数据、禁止在业务表里写真实客户/学生隐私数据。
- 禁止把数据库密码、API Key、Dify App Key 写进 SQL 文件或提交到 Git（统一放本地 `.env`）。
- 禁止用 `base_seed` 的占位数据做“密码登录成功”的验收（见第 5 节密码说明）。

---

## 3. 命名与字段约定

| 对象 | 规范 | 示例 |
| --- | --- | --- |
| 表名 | `snake_case`，单数名词，带业务前缀 | `sys_` / `crm_` / `student_` |
| 字段名 | `snake_case` | `create_time`, `student_id` |
| 主键 | 统一 `id BIGINT UNSIGNED AUTO_INCREMENT` | 每张表都有 |
| 索引 | `pk_` / `uk_` / `idx_` / `ft_` | `uk_username`, `idx_student_id` |
| 时间 | `DATETIME`，默认 `CURRENT_TIMESTAMP`；测试数据统一北京时间（`Asia/Shanghai`） | `2026-12-17 09:00:00` |
| JSON | 用 MySQL `JSON` 类型，SQL 中写入合法 JSON 字符串 | `{"score": 85}` |
| 枚举 | 用 `ENUM('a','b')`，取值以 `base_sql` 的列注释和实际定义为唯一来源 | `sys_user.user_type` |

MySQL 8.0 没有 `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`（这是 MariaDB 语法）。个人增量加字段前，先查 `information_schema.COLUMNS` 是否已存在；AI 不要自动重复执行加字段语句。

```sql
SELECT COUNT(*) AS cnt
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = 'education_service'
  AND TABLE_NAME = 'crm_lead'
  AND COLUMN_NAME = 'my_new_column';
```

---

## 4. 文件怎么用、怎么执行

### 4.1 本地 MySQL 执行（Git Bash / WSL / cmd）

```bash
mysql -u root -p --default-character-set=utf8mb4 < sql/base_sql
mysql -u root -p --default-character-set=utf8mb4 < sql/base_seed

# 个人增量（示例）
mysql -u root -p --default-character-set=utf8mb4 < sql/<成员>_ddl.sql
mysql -u root -p --default-character-set=utf8mb4 < sql/<成员>_seed.sql
```

PowerShell 不直接支持 `<` 重定向，可在 cmd 里执行，或使用：

```powershell
cmd /c "mysql -u root -p --default-character-set=utf8mb4 < sql\base_sql"
```

### 4.2 Docker MySQL 执行

仓库的 `docker-compose.yml` 启动的是容器 `education_service_mysql`；首次启动会自动按顺序执行 `docs/db_init.sql` 和 `docs/db_seed.sql`。
首次部署时，在仓库根目录复制 `.env.example` 为 `.env`，填写 `MYSQL_PASSWORD`，使用与建库脚本一致的 `MYSQL_DATABASE=education_service`。确认 `MYSQL_PORT` 可用。如单独配置 `DB_DSN`，请同步用户、密码、端口和库名，连接串中的特殊字符需要 URL 编码。运行 `docker compose config -q` 和 `docker compose up -d --wait mysql`。

**仅用于刚完成上述基础初始化的新库**。在仓库根目录打开 Git Bash，补齐六个服务的表结构、日报修订、结构化建议、审计复核与入职交接。以下命令从容器内读取凭据，遇错即停。

```bash
(
  set -e
  for file in sql/*_ddl.sql backend/junjie_service/migrations/20261221_*.sql; do
    echo "$file"
    docker compose exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql --default-character-set=utf8mb4 -uroot education_service' < "$file"
  done
)
```

已有数据卷不会重复执行初始化。升级旧库时先备份并核对已执行的增量，尤其是 `ALTER TABLE` 加列脚本，避免重复执行。遇错时先检查已建表和列，再从缺失部分继续。成员演示种子按需单独导入，不能在已有业务数据的库上重灌基础种子。

Compose 只负责 MySQL。安装网关与六个服务的依赖后，先初始化文浩模块的互斥记录。请在已激活文浩服务 Python 环境的 PowerShell 中从仓库根目录执行，确保当前进程的 `DB_DSN` 环境变量指向上述库。该命令直接读取进程环境，不会自动加载根目录的 `.env`。缺少外部知识库时会跳过 FAQ 导入，详见 `backend/wenhao_service/README.md`。

```powershell
if (-not $env:DB_DSN) { throw "请先为当前会话设置 DB_DSN" }
Push-Location backend
try {
    python -m wenhao_service --install
    if ($LASTEXITCODE -ne 0) { throw "文浩模块初始化失败" }
} finally {
    Pop-Location
}
```

回到仓库根目录，用 PowerShell 执行 `./backend/junqin_service/scripts/start_all_services.ps1 -Action start -Mock -NoQuickLogin -NoCvm -NoDifyTunnel` 做本地验证。统一启动器支持用同名环境变量覆盖根目录的 `MYSQL_*` 参数。真实联调按各服务 README 配置鉴权、审计、通知及 Dify，再切换到 `-NoMock`。CVM 目标按需通过 `-CvmTarget` 传入，密钥留在部署环境。

### 4.3 导入后检查

```sql
USE education_service;

-- 1. 表数量应为 35
SELECT COUNT(*) AS table_count
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = 'education_service' AND TABLE_TYPE = 'BASE TABLE';

-- 2. 基础字典
SELECT COUNT(*) AS role_count FROM sys_role;      -- 5
SELECT COUNT(*) AS intent_count FROM intent_config; -- 24

-- 3. 测试数据抽查
SELECT COUNT(*) AS user_count FROM sys_user;                 -- 70
SELECT COUNT(*) AS student_count FROM student_info;          -- 45
SELECT COUNT(*) AS chat_message_count FROM chat_message;     -- 240
SELECT COUNT(*) AS registration_count FROM event_registration; -- 100
```

---

## 5. 测试数据说明（`base_seed`）

- 规模：`base_seed` 写入 33 张表共 **2347 行**；`base_sql` 另写入 `sys_role` 5 行、`intent_config` 24 行。合计 **2376 行**测试数据，覆盖全部 35 张表。
- 生成方式：脚本生成，固定随机种子 `20261217`，可复现；日期集中在 2026-10 至 2027-01，均为北京时间。
- 人物信息、手机号、邮箱、微信 openid 均为虚构测试数据，不得用于生产或对外展示。
- 账号基线：`sys_user` 70 个（1 admin + 11 employee + 58 student），保留原始 `docs/db_seed.sql` 中的 7 个用户 id：1 `admin`、2 `manager_zhang`、3 `teacher_lin`、4 `sales_chen`、5 `stu_zhangmingyu`、6 `stu_lixinyi`、7 `stu_wanghaoyu`。其余员工 id 为 8–15，学生 id 为 16–70。
- **密码说明**：`sys_user.password_hash` 目前是测试占位字符串，**不是可校验的 bcrypt/argon2 哈希**。做登录接口验收前，需要用真实的 `bcrypt`/`argon2` 哈希替换测试账号密码，不要直接把占位值交给密码校验库。
- 各表测试数据行数：

| 表 | 行数 | 表 | 行数 |
| --- | ---: | --- | ---: |
| `sys_organization` | 15 | `sys_user` | 70 |
| `profile_rule` | 8 | `customer_source` | 60 |
| `customer_profile` | 50 | `potential_customer_profile` | 35 |
| `crm_lead` | 80 | `crm_follow_up` | 180 |
| `knowledge_base` | 40 | `faq_item` | 50 |
| `chat_session` | 60 | `chat_message` | 240 |
| `course_project` | 24 | `event_lecture` | 20 |
| `event_registration` | 100 | `student_info` | 45 |
| `student_score` | 200 | `academic_deadline` | 60 |
| `student_admin_service` | 80 | `student_psych_profile` | 45 |
| `student_psych_record` | 150 | `student_psych_alert` | 40 |
| `student_feedback_ticket` | 50 | `application_progress` | 65 |
| `employee_daily_report` | 120 | `onboarding_guide` | 20 |
| `todo_item` | 100 | `report_generation` | 30 |
| `report_schedule` | 8 | `overseas_life_knowledge` | 40 |
| `notification_log` | 150 | `ai_audit_log` | 100 |
| `llm_model_config` | 12 | `sys_role` | 5（在 `base_sql`） |
| `intent_config` | 24（在 `base_sql`） | | |

---

## 6. 全库 35 张表清单与 Owner

> Owner 拥有该表的写权限（`INSERT/UPDATE/DELETE`）；其他人只读或调 Owner 的 API。
> 目前后端只落地了 `backend/lvqing_service/`，其余服务目录为空；这不影响 SQL 层的归属约定。

| # | 表名 | 中文名 | 域 | Owner |
| ---: | --- | --- | --- | --- |
| 1 | `sys_role` | 系统角色字典表 | 基础底座 | 公共底座（`junqin` 维护） |
| 2 | `sys_user` | 统一用户表 | 基础底座 | 公共底座（`junqin` 维护） |
| 3 | `sys_organization` | 组织架构表 | 基础底座 | `junjie` |
| 4 | `ai_audit_log` | 操作审计与 AI 日志表 | 基础底座 | `junjie`（写入须走审计接口） |
| 5 | `llm_model_config` | 大模型接入与降级配置表 | 基础底座 | `lvqing` |
| 6 | `notification_log` | 提醒通知记录表 | 基础底座 | `wenhao`（通过通知接口触发） |
| 7 | `profile_rule` | 用户画像研判规则表 | 客户研判 | `zenan` |
| 8 | `customer_source` | 客户信息来源记录表 | 客户研判 | `zenan` |
| 9 | `customer_profile` | 正式客户画像研判结果表 | 客户研判 | `zenan` |
| 10 | `potential_customer_profile` | 潜在客户画像表 | 客户研判 | `zenan` |
| 11 | `crm_lead` | 意向客户表 | CRM 线索 | `zenan` |
| 12 | `crm_follow_up` | 客户跟进记录表 | CRM 线索 | `zenan` |
| 13 | `knowledge_base` | 核心文档知识库表 | 客服 Agent | `lvqing` |
| 14 | `faq_item` | FAQ 高频问答库表 | 客服 Agent | `wenhao` |
| 15 | `chat_session` | 客服会话表 | 客服 Agent | `wenhao` |
| 16 | `chat_message` | 客服消息记录表 | 客服 Agent | `wenhao` |
| 17 | `intent_config` | AI 意图识别配置表 | 客服 Agent | `lvqing` |
| 18 | `course_project` | 课程与项目表 | 客服 Agent | `lvqing` |
| 19 | `event_lecture` | 活动与讲座表 | 客服 Agent | `lvqing` |
| 20 | `event_registration` | 活动报名表 | 客服 Agent | `lvqing` |
| 21 | `student_info` | 学生信息扩展表 | 学生业务 | `qimei` |
| 22 | `student_score` | 学生成绩表 | 学生业务 | `junqin` |
| 23 | `student_admin_service` | 学生行政服务表（请假/考务） | 学生业务 | `junqin` |
| 24 | `academic_deadline` | 学业关键节点/DDL 表 | 学生业务 | `qimei` |
| 25 | `student_psych_profile` | 心理健康画像表 | 学生业务 | `qimei` |
| 26 | `student_psych_record` | 心理健康记录表 | 学生业务 | `qimei` |
| 27 | `student_psych_alert` | 心理预警表 | 学生业务 | `qimei` |
| 28 | `student_feedback_ticket` | 售后反馈工单表 | 学生业务 | `junqin` |
| 29 | `application_progress` | 留学申请进度追踪表 | 学生业务 | `qimei` |
| 30 | `overseas_life_knowledge` | 海外生活知识库表 | 学生业务 | `qimei` |
| 31 | `employee_daily_report` | 员工日报表 | 员工与报告 | `junjie` |
| 32 | `onboarding_guide` | 新人入职指引知识库 | 员工与报告 | `junjie` |
| 33 | `todo_item` | 待办事项表 | 员工与报告 | `wenhao` |
| 34 | `report_generation` | 报告生成记录表 | 员工与报告 | `junjie` |
| 35 | `report_schedule` | 报告定时任务配置表 | 员工与报告 | `junjie` |

---

## 7. 成员新增内容模板

### 7.1 新增表（示例，放在 `sql/<成员>_ddl.sql`）

```sql
-- 文件: sql/zenan_ddl.sql
-- 说明: zenan 的增量 DDL（只增不改删）
USE `education_service`;
SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `crm_visit_log` (
    `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    `lead_id`         BIGINT UNSIGNED NOT NULL COMMENT '关联 crm_lead.id（逻辑外键，不建约束）',
    `visit_time`      DATETIME NOT NULL COMMENT '访问时间',
    `content`         VARCHAR(500) DEFAULT NULL COMMENT '访问记录',
    `create_time`     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `update_time`     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    KEY `idx_lead_id` (`lead_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='客户访问记录表';
```

### 7.2 新增字段（只加不改）

```sql
-- 仅 Owner 可对自有表执行；执行前先查询 information_schema.COLUMNS 确认字段不存在
ALTER TABLE `crm_lead`
    ADD COLUMN `wechat_remark` VARCHAR(64) DEFAULT NULL COMMENT '微信备注';
```

### 7.3 新增测试数据（示例，放在 `sql/<成员>_seed.sql`）

```sql
USE `education_service`;
SET NAMES utf8mb4;

INSERT IGNORE INTO `crm_visit_log`
    (`id`, `lead_id`, `visit_time`, `content`, `create_time`, `update_time`)
VALUES
    (1, 1, '2026-12-17 10:00:00', '首次到访咨询', '2026-12-17 10:00:00', '2026-12-17 10:00:00');
```

---

## 8. 重置 / 重建（仅限本地测试）

> 以下操作会清空数据库，**AI 不允许自动执行**；只在本地开发环境、确认无人依赖后由人工执行。

```bash
# Docker 方式：会删除 mysql_data 卷并重新跑容器初始化脚本
docker compose down -v
docker compose up -d
```

或本地 MySQL（注意核对库名）：

```bash
mysql -u root -p -e "DROP DATABASE education_service;"
mysql -u root -p --default-character-set=utf8mb4 < sql/base_sql
mysql -u root -p --default-character-set=utf8mb4 < sql/base_seed
```

---

## 9. AI 回答前的检查清单

- [ ] 是否先确认了表 Owner？是否只改了自己的文件？
- [ ] 是否只用了新增（CREATE / ADD COLUMN / ADD INDEX / INSERT），没有修改或删除既有结构/数据？
- [ ] 是否没有物理外键，索引命名正确？
- [ ] 是否没有修改 `base_sql` / `base_seed`？
- [ ] 如果新增了字段/表，是否补了对应测试数据并登记到自己的 `_seed.sql`？
- [ ] 是否没有把密码、密钥、真实个人信息写进 SQL？
- [ ] 是否提醒了正确的执行顺序和验证 SQL？

---

## 10. 变更记录

- 2026-12-17 建立本规范；补充 `base_sql`（35 表幂等建表 + `sys_role`/`intent_config` 基础数据）与 `base_seed`（2347 行测试数据）；登记 35 张表 Owner；明确“只增不改删”与个人增量文件规则。
