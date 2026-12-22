# 紫南学生中心（潜在客户池 + 单页工作台） —— 使用说明

> 版本：2026-12-22 v3（需求来源：紫南工作台整合、顾问潜在客户池、流程连贯 + 二次确认/审计弹窗、星图/报告排版优化）
> 一句话：一个页面完成「挑学员 → 看档案 → 快速录入 → 抽取确认 → 审计确认写入 → 编辑画像 / 认领 / 改线索状态 / 生成报告」整条流程，所有写入确认、审计结果、报告都用小弹窗展示，不再翻页找卡片。

## 0. 现在是什么状态

- **已完成**
  - 学生中心单页（`frontend/junqin_web/workbench/zenan.js`）：
    - 左栏「学员名单」：**星图 / 名单** 两种视图；颜色=级别，亮点大小=综合分；关键词/级别/认领状态筛选；点击学员在右栏显示完整档案。
    - 右栏「学员档案」：头部（姓名、级别、综合分、认领状态）+ 顶部标签页 **总览 / 画像字段 / AI 顾问 / 线索与推荐 / 研判报告**；操作按钮 **快速录入、更新线索状态、认领学员、生成报告、管理台**。
    - 所有写入统一走「弹窗展示 → 二次确认（显示变更、风险、审计说明）→ 确认执行」：快速录入、认领、编辑画像字段、更新线索状态、复核、规则修改、补偿。
    - 「管理台」弹窗承接原 6 个旧标签页内容（批量任务、人工复核、报告与导出、画像规则与维度、写操作记录、统计与合规），不再单独占页面。
  - 后端学生中心：`GET /api/zenan/students`、`GET /api/zenan/students/{subject_type}/{subject_id}`、`POST /api/zenan/students/{subject_type}/{subject_id}/chat`、`POST /api/zenan/students/quick-intake/text|file`、`GET /api/zenan/students/meta`。
  - 快速录入**草稿确认机制**：快速录入只把抽取结果写成草稿（暂不写画像/证据），前端弹窗逐字段展示（可增删改），点「确认写入」后由写操作 **`student.intake.confirm`** 执行——先弹确认卡显示变更与审计说明，确认后审计通过才真正写 `customer_source.parse_result`、`profile_evidence` 与画像缓存。
  - 新增写操作 `profile.fields.update`（编辑画像字段并锁定，高风险需 reason）、`student.intake.confirm`（确认快速录入）。
  - 真实 MySQL `education_service_demo` 已建 `potential_claim` 表；池数据 42 条潜在画像（高意向 6 / 可介入 9 / 待观察 14 / 未触达 13）。
  - 真实浏览器实测通过：快速录入（文本/PDF）→ 抽取草稿弹窗 → 确认写入弹窗 → 审计确认执行（写入画像+证据）→ 认领（弹窗确认）→ 更新线索状态（弹窗确认）→ 编辑画像字段（弹窗确认）→ 生成/查看报告 → 管理台 6 个折叠区。
  - 星图视图放大：左栏占约 62% 宽，地图高 34rem，亮点按黄金角螺旋排布、不再贴边裁切；颜色=级别，亮点大小=综合分。
  - 研判报告改为宽弹窗排版：头部结论标签 + 指标卡（匹配度/适配规则/命中通道/支撑证据）、深色「结论摘要」、两栏（详细解读与命中的培养通道 / 待补信息与下一步建议、产品概览）、证据与原始 JSON 折叠、导出本报告 Excel。
  - 画像字段没有 evidence 记录时，从画像主体的姓名、联系方式、来源回填，标签显示「· 来自档案」；有 evidence 时仍以证据为准。
  - 切换学员时自动重置报告列表（避免看到上一位学员的报告）。
  - 全量后端回归 250 passed。
- **现在能跑什么**
  - 本地演示模式（`MOCK_BASE_SERVICES=true`）下 8002 + 网关 8000 全部可用，写入审计返回 mock 放行。
- **还没做 / 未联调**
  - 真实审计（俊杰 M0-04）模式：`backend/zenan_service/.env` 需配 `ZENAN_JUNJIE_AUDIT_TOKEN`，并与俊杰服务的 `AUDIT_SERVICE_TOKEN` 一致，否则 confirm 会返回 `{"code":5000,"message":"审计服务未配置调用凭证"}`。
  - 池只做了顾问手动挑选；「主动推送匹配」未做。
  - 前端没有自动化端到端测试脚本（验证靠浏览器实测 + 后端 pytest）。
- **Mock 边界**
  - 演示模式下 M3-12 的审计由 mock 返回 `approved`，写库是真的（MySQL）；真实模式下审计改走俊杰服务，业务结果判断逻辑不变。

## 1. 文件在哪

| 内容 | 路径（相对仓库根） |
| --- | --- |
| 学生中心聚合服务 | `backend/zenan_service/services/student_service.py` |
| 学生中心路由 | `backend/zenan_service/routers/students.py` |
| 学生中心 schema | `backend/zenan_service/schemas/students.py` |
| 快速录入确认 / 字段修改写操作 | `backend/zenan_service/services/student_actions.py`、`services/profile_actions.py` |
| 池服务 / 认领写操作 / 池路由 | `backend/zenan_service/services/pool_service.py`、`pool_actions.py`、`routers/pool.py` |
| 模型 / 表 | `backend/zenan_service/models.py`（`PotentialClaim` 等）、`sql/zenan_ddl.sql`（`potential_claim`） |
| 测试 | `backend/zenan_service/tests/test_students.py`、`test_pool.py` |
| 学生中心前端 | `frontend/junqin_web/workbench/zenan.js`、`frontend/junqin_web/workbench/styles.css` |
| 网关挂载 | `backend/gateway/main.py`（`/workbench` 静态 + `/api/zenan` 代理到 8002） |
| API 文档 | `docs/zenan_service_API接入文档.md`（3.13 学生中心、2.3 Action 清单） |
| 开发 README | `backend/zenan_service/README.md`（学生中心一节） |
| 整合方案 | `docs/zenan_顾问工作台_整合方案_20261222.md` |

## 2. 怎么跑起来

前提：MySQL 8（`education_service_demo`）、Python 3.10 环境（仓库使用的解释器已装 fastapi/pytest/pymysql）。

1）建表（已建过的环境可跳过）：

```sql
-- 在 MySQL 中执行 sql/zenan_ddl.sql 末尾新增的 potential_claim 建表语句
-- 或整份执行（CREATE TABLE IF NOT EXISTS）
```

2）启动紫南服务（仓库根执行）：

```powershell
$env:MOCK_BASE_SERVICES="true"      # 演示模式；接真实审计时去掉并配好 .env
python -m uvicorn backend.zenan_service.main:app --host 127.0.0.1 --port 8002
```

健康检查（预期 `potential_pool` 为 `enabled`，并显示 `audit_mode`）：

```powershell
Invoke-RestMethod http://127.0.0.1:8002/health
```

3）启动网关（另开终端）：

```powershell
cd backend/gateway
python main.py        # 默认 127.0.0.1:8000
```

4）打开工作台：

- `http://127.0.0.1:8000/workbench/#zenan`
- 用员工账号（如演示登录「陈顾问」，employee）进入；左侧菜单「紫南客户运营」。

## 3. 怎么用

### 3.1 学生中心（页面）

- 顶部只有标题与一句说明；页面主体分左右两栏：
  - **左栏「学员名单」**：
    - 右上角「刷新」重拉名单。
    - 「星图 / 名单」切换视图：星图每个亮点是一位学员；名单是紧凑表格。
      - 星图视图下左栏会变宽（右侧仍保留学员档案），地图更高，方便点选；名单视图保持窄左栏。
    - 颜色=级别：高意向（红 `#A23D2C`）、可介入（金 `#B8791B`）、待观察（蓝 `#2F6F8F`）、未触达（灰绿 `#6B7A72`）；亮点越大综合分越高；已认领半透明，不可认领虚线。
    - 「全部/高意向/可介入/待观察/未触达」筛选、关键词搜索（姓名/联系方式/来源）、认领状态下拉（全部/可认领/已认领/我认领的）。
    - 点一个亮点 → 右栏显示该学员档案。
  - **右栏「学员档案」**：顶部姓名、级别+综合分、认领状态标签；指标行（综合评分、画像置信度、字段完整度、认领状态）；操作按钮；下面 5 个标签页：
    - **总览**：画像维度条、待补字段、警示（字段冲突等）。
    - **画像字段**：全部画像字段（label/value/来源/置信度/是否缺失）；底部「编辑画像字段」弹窗内改字段值（高风险写操作 `profile.fields.update`，提交后弹确认卡展示 before→after、风险、原因）。
    - **AI 顾问**：和「紫南辅导员」对话（`POST /api/zenan/students/{type}/{id}/chat`），回答基于当前学员画像与推荐结果；支持问题预设按钮。
    - **线索与推荐**：产品推荐卡片、推荐通道、下一步建议；若该学员已认领/已有线索，显示线索入口与线索操作（查看线索 → 线索详情弹窗，含跟进记录、状态历史、查重/合并）。
    - **研判报告**：生成报告（`POST /api/zenan/reports/generate`）并打开报告弹窗（人类可读 + 原始 JSON 折叠）。
      - 报告弹窗为宽弹窗：先看结论与指标，再看「详细解读 / 命中培养通道」与「待补信息 / 下一步建议 / 产品概览」，底部可展开证据和原始 JSON，也可直接导出 Excel。
  - **顶部操作按钮**：
    - **快速录入**：弹窗输入文本或选文件（txt/md/docx/pdf）；提交后调用 `quick-intake/text|file` 生成抽取草稿，弹窗进入「第 2 步：确认字段」——逐字段展示可增删改；补齐姓名后点「确认写入」→ 调 write-ops preview `student.intake.confirm` → 弹窗进入「第 3 步：二次确认与审计」确认卡（显示字段写入、风险、是否需原因）→ 点确认执行 → 成功后自动认领该潜在画像、刷新档案与名单。
    - **更新线索状态**（需已有线索）：选择目标状态、填写原因，弹窗提交后进入二次确认弹窗 → 确认执行。
    - **认领学员**：未认领且可认领时出现；点击弹窗 → 二次确认（写明生成线索、owner 变更、重复提示）→ 确认执行 → 提示「查看线索 #id」。
    - **生成报告**：弹窗选产品线后生成并查看。
    - **管理台**：弹窗内 6 个折叠区：批量任务、人工复核、报告与导出、画像规则与维度、写操作记录、统计与合规（每个折叠区里仍保留各自的数据列表与操作）。

### 3.2 学生中心接口

`GET /api/zenan/students`（`operator_role` 限 `admin/manager/team_leader/employee`）

查询参数：`keyword`（姓名/联系方式/来源）、`level`、`claim`（`available/claimed/mine/blocked`）、`operator_id`、`operator_role`、`limit`（1–200，默认 200）。

成功返回 `data` 含：`total`、`counts`（含 `by_level`）、`items[]`（含 `subject_type`、`subject_id`、`potential_id`、`customer_name`、`contact_info` 脱敏、`threshold_level/level_label/composite_score`、`claim_status`、`claim_block_reason`、`claimed_by/name/at`、`claim_id`、`lead_id`、`lead_status` 等）。

`GET /api/zenan/students/{subject_type}/{subject_id}`（`subject_type` ∈ `potential/formal`）：
返回 `data.student`：基础信息（含 `can_edit`、`fields`、`missing_fields`、`dimensions`、`portrait_confidence`、`warnings`）+ `recommendation`（`recommendations`、`other_products`、`next_questions`、`disclaimer`、`subject` 等）。

`POST /api/zenan/students/{subject_type}/{subject_id}/chat`，body：`{"operator_id": 4, "operator_role": "employee", "message": "...", "history": [{"role":"user","content":"..."}]}`。
返回 `data` 含 `reply` 与使用的画像/推荐摘要（以实际返回为准）。

`POST /api/zenan/students/quick-intake/text`，body：`{"content": "咨询文本", "operator_id": 4, "operator_role": "employee", "source_channel": "official_web"}`（可选）。

`POST /api/zenan/students/quick-intake/file`，multipart 表单字段：`file`（txt/md/docx/pdf；Excel 请走批量导入）、`operator_id`、`operator_role`、`source_channel`（可选）。

快速录入两种方式都返回抽取**草稿**（尚未写入画像）：
`{source_id, source_type, file_name, text_excerpt, fields:[{field_key,label,value,status,confidence,missing}], missing_fields, ambiguous_fields, warnings, needs_review, meta}`。

### 3.3 确认写入（写操作 `student.intake.confirm`）

前端在第 2 步「确认字段」后统一走 M3-12：

1. `POST /api/zenan/write-ops/preview`

```json
{
  "action_id": "student.intake.confirm",
  "params": { "source_id": 117, "fields": { "name": "张一凡", "phone": "13900139000" } },
  "conversation_id": "conv-demo",
  "turn_id": "turn-1",
  "operator_id": 4,
  "operator_role": "employee",
  "user_message": "确认快速录入并写入学生画像",
  "primary_model": "qwen-plus"
}
```

2. 弹窗确认卡展示 `summary`、`changes`、`warnings`、`risk_level` 后，用户点确认 → `POST /api/zenan/write-ops/confirm`（带 `request_id`、`confirm_token`、`confirm_turn_id`、`conversation_id`、`operator_id`、`operator_role`、`user_confirmation:"确认"`）。

3. 成功 `data.status="executed"`，`data.result` 含 `source_id`、`subject_type`（`potential`）、`subject_id`、`written`、`changed_fields`、`fields_total`、`cache`。若缺姓名会给出 warning；缺手机号/邮箱也会提示。

### 3.4 认领（写操作 `potential.claim`）

`preview` 的 `action_id="potential.claim"`、`params={potential_id}`（可选 `owner_employee_id`；员工只能是自己），确认后生成归属自己的 `crm_lead` 并记 `potential_claim`；成功 `data.result` 含 `claim_id`、`lead_id`、`receipt_no`、`potential_id`、`status`、`owner_employee_id`、`customer_name`、`created_at`。重复认领/已被他人认领 → 409；存在同名/同联系方式线索只在 `warnings` 提示，不阻断。

### 3.5 修改画像字段（写操作 `profile.fields.update`）

`action_id="profile.fields.update"`，`params={"subject_type":"potential","subject_id":54,"field_key":"phone","value":"13900139000"}`；高风险、需在 preview/confirm 请求体带 `reason`（弹窗内「变更原因」+ 写操作 reason），`reversible=false`；写入后该字段被人工锁定（`is_manual_lock`）。

### 3.6 管理员 / 团队视图

池与学生中心对 `admin/manager/team_leader/employee` 开放；`student` 角色会被拒绝（400/4001）。员工可见全池但只能认领 `available` 的学员；team_leader 及以上可见全部并查看认领人。学生中心 `_can_edit`：admin/manager 可编辑任意学员；team_leader 可编辑 `potential` 及同部门正式学员；employee 仅可编辑自己认领的学员（具体规则见 `student_service.py`）。

## 4. 接真实环境

1. 在 `backend/zenan_service/.env` 配置（示例占位符，勿照抄真实值）：

```
MOCK_BASE_SERVICES=false
ZENAN_DB_FALLBACK=false
ZENAN_JUNJIE_AUDIT_TOKEN=<与俊杰服务一致的审计令牌>
```

2. 确认俊杰服务端 `AUDIT_SERVICE_TOKEN` 与上值一致、服务已启动。
3. 重启 8002，`/health` 应显示 `audit_mode=junjie`（不再是 mock）。
4. 用一条 `potential.claim` 或 `student.intake.confirm` 走 preview→confirm，确认返回 `executed` 且 `audit_model` 为真实模型名。
5. 池接口与学生中心读取不依赖 Dify；只有写操作审计、报告/抽取等依赖 AI 的链路需要相应 Dify/Model 配置。

## 5. 业务代码怎么调用

```python
from backend.zenan_service.services.pool_service import PoolService

pool = app.state.pool_service
data = pool.list_pool(operator_id=4, operator_role="employee", level="intervene")
item = pool.get_pool_item(22, operator_id=4, operator_role="employee")

students = app.state.student_service
roster = students.roster(operator_id=4, operator_role="employee", keyword="张")
detail = students.get_student("potential", 54, operator_id=4, operator_role="employee")
```

约定：读取用 `PoolService` / `StudentService`；所有写入（认领、确认快速录入、编辑字段、状态更新等）必须走 `WriteOpsService.propose/confirm`，不要直接写 `crm_lead` / `potential_claim` / `profile_evidence`。

## 6. 常见问题

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| confirm 返回 `审计服务未配置调用凭证` | 8002 处于真实模式但未配 `ZENAN_JUNJIE_AUDIT_TOKEN`，或与俊杰令牌不一致 | 配好令牌并重启；演示可用 `MOCK_BASE_SERVICES=true` |
| 接口 401 / 403 | 未带登录令牌，或角色是 student | 带 `X-Session-Token`；用员工/主管/经理/管理员登录 |
| 接口返回 `potential_claim` 表不存在 | 该库未执行新增 DDL | 执行 `sql/zenan_ddl.sql` 中 `potential_claim` 建表语句 |
| 快速录入后名单里找不到学员 | 快速录入只生成草稿，必须点「确认写入」并完成二次确认才落库 | 在弹窗第 2 步确认字段后点确认写入，再在确认卡点「确认执行」 |
| 确认卡提示 `字段值不能为空` / 缺姓名 | 必填字段为空或抽取未识别到姓名 | 在第 2 步补齐姓名/相关字段后再提交 |
| 亮点点不动 | 该学员已被他人认领或已有未合并线索（虚线） | 点详情查看认领人/线索入口，不能重复认领 |
| 认领成功但名单里没有线索 | 页面未刷新或筛选条件不对 | 点「刷新」或切换认领状态筛选，或在档案里点「查看线索 #id」 |
| 认为重复客户被阻断 | 认领只在 `warnings` 提示疑似重复，不阻断 | 认领后在「线索与推荐」/管理台用 M1-07 查重/合并处理 |
| 报告弹窗内容太长 | 报告含通道、依据、缺失信息与原始 JSON | 原始 JSON 默认折叠，只展开需要的小节 |

## 7. 行为边界

- 已实现：学生中心单页（名单星图/列表切换、5 个档案标签页、弹窗二次确认与审计）、快速录入草稿确认、`student.intake.confirm`、`profile.fields.update`、认领、线索状态更新、报告生成/查看、管理台 6 个折叠区（批量/复核/报告/规则/写操作记录/统计合规）。
- 未实现：主动推送匹配、认领后自动合并重复线索、名单分页加载（一次最多 200 条）、前端自动化测试、正式学员与潜在学员统一认领。
- 安全：读取/写入都需登录；响应经全局脱敏中间件（联系方式默认掩码）；写入必须过确认与审计；`potential_claim` 唯一约束防并发重复认领。
- 禁止：绕过 `WriteOpsService` 直接改 `crm_lead`/`potential_claim`/`profile_evidence`；把令牌/密钥写进代码或文档。

## 8. 验收清单

- [ ] `/health` 中 `potential_pool` = `enabled`
- [ ] `GET /api/zenan/students` 返回 `counts` 与学员列表；星图/名单切换正常
- [ ] 点击学员，右栏 5 个标签页（总览/画像字段/AI 顾问/线索与推荐/研判报告）都有数据
- [ ] 「快速录入」粘贴文本 → 第 2 步字段弹窗 → 补姓名 → 确认写入 → 二次确认弹窗显示风险/审计说明 → 执行成功 → 名单与档案刷新
- [ ] 对未认领学员点「认领学员」→ 确认弹窗 → 执行成功 → 状态变「我已认领」并出现线索入口
- [ ] 在「画像字段」编辑一个字段 → 弹窗确认需原因 → 执行成功 → 字段值变化且标记人工锁定
- [ ] 更新线索状态 → 确认弹窗 → 执行成功 → 状态历史多一条
- [ ] 生成报告 → 打开报告弹窗 → 内容可读；导出 Excel 可用
- [ ] 研判报告弹窗宽屏排版正常：结论标签、指标卡、结论摘要、详细解读、培养通道、待补信息/下一步建议、原始 JSON 折叠都能看到
- [ ] 画像字段页：无 evidence 的学员「姓名/手机号/来源渠道」有值且标注「来自档案」
- [ ] 星图视图下左栏比名单视图宽，亮点放大且不贴边
- [ ] 管理台 6 个折叠区均能展开并加载数据
- [ ] 员工 token 调用正常；student token 被拒
- [ ] `python -m pytest backend/zenan_service/tests/test_students.py backend/zenan_service/tests/test_pool.py -q` 全过
- [ ] 全量后端回归通过

## 9. 改动后如何回归

仓库根执行：

```powershell
python -m pytest backend/zenan_service/tests -q
node --check frontend/junqin_web/workbench/zenan.js
```

改了 `student_service.py`、`student_actions.py`、`students.py`、`pool_service.py`、`pool_actions.py`、`models.py`、`sql/zenan_ddl.sql`、`main.py`、`zenan.js`、`styles.css` 后必须重跑上述命令，并在浏览器复点一次「快速录入→确认写入→认领→编辑字段→更新线索状态→生成报告」整条流程。
