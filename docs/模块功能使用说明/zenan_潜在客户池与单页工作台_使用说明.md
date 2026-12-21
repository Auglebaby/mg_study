# 潜在客户池与单页工作台 —— 使用说明

> 版本：2026-12-22 初版（需求来源：紫南工作台整合 + 顾问潜在客户池，用户 2026-12-21 提出）
> 一句话：把紫南客户运营的 8 个旧标签页整合成一个页面，并新增「潜在客户池」星图——每个亮点是一位潜在学员，颜色=级别，点击看信息，可认领成自己的线索。

## 0. 现在是什么状态

- **已完成**
  - 单页工作台：`潜在客户池 / 线索与推荐 / 信息录入 / 更多工具（批量任务、人工复核、报告与导出、画像规则与维度、写操作记录、统计与合规）`。
  - 潜在客户池后端：`GET /api/zenan/pool`、`GET /api/zenan/pool/{potential_id}`。
  - 认领：新增写操作 `potential.claim`（走 M3-12 网关 preview→confirm→audit→execute），执行时生成归属顾问的 `crm_lead` 并写 `potential_claim`。
  - 真实 MySQL `education_service_demo` 已建 `potential_claim` 表，池内置 42 条潜在画像（高意向 6 / 可介入 9 / 待观察 14 / 未触达 13）。
  - 真实浏览器已走通：星图 → 点亮点 → 看学员信息 → 认领（确认卡显示变更与重复提示）→ 提醒已认领 + 查看线索入口；冒烟产生的认领与线索已清理。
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
| 池服务 | `backend/zenan_service/services/pool_service.py` |
| 认领写操作 | `backend/zenan_service/services/pool_actions.py` |
| 池路由 | `backend/zenan_service/routers/pool.py` |
| 模型 / 表 | `backend/zenan_service/models.py`（`PotentialClaim`）、`sql/zenan_ddl.sql`（`potential_claim`） |
| 测试 | `backend/zenan_service/tests/test_pool.py` |
| 单页前端 | `frontend/junqin_web/workbench/zenan.js`、`frontend/junqin_web/workbench/styles.css` |
| 网关挂载 | `backend/gateway/main.py`（`/workbench` 静态 + `/api/zenan` 代理到 8002） |
| API 文档 | `docs/zenan_service_API接入文档.md`（3.12 节） |
| 开发 README | `backend/zenan_service/README.md`（潜在客户池一节） |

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

### 3.1 单页工作台（页面）

- 顶部四个定位按钮：**潜在客户池 / 线索与推荐 / 信息录入 / 更多工具**。
- **潜在客户池**：深绿星图里每个亮点是一位学员。
  - 颜色 = 级别：高意向（红 `#A23D2C`）、可介入（金 `#B8791B`）、待观察（蓝 `#2F6F8F`）、未触达（灰绿 `#6B7A72`）；亮点越大综合分越高。
  - 已认领的亮点半透明并标「已认领」；不可认领的显示为虚线。
  - 点图例可筛选级别；可输入姓名/联系方式筛选，或按认领状态下拉筛选；「刷新潜在池」重拉数据。
  - 点一个亮点 → 右侧详情：姓名、级别、综合分、联系方式（脱敏）、来源渠道、竞品接触、入库时间、能力维度条、已关联线索入口。
  - `可认领` 的点亮显示「认领该学员（需确认）」：点击后页面下方出现确认卡（写明变更：线索状态→new、负责人→你自己、客户姓名、重复提示等）→ 再点「确认执行」；成功后详情显示「我已认领 / 认领人 / 时间 / 查看线索 #id」。
- **线索与推荐**：线索搜索/筛选、查看详情与推荐、新建线索（先预览再确认）、状态更新、查重/合并、生成报告、跟进记录。
- **信息录入**：粘贴文本或语音输入（浏览器录音转文字）；上传 PDF/Word/Excel；查看抽取结果；下载模板。
- **更多工具**：六个折叠区，点标题展开：批量任务、人工复核、报告与导出、画像规则与维度、写操作记录、统计与合规。

### 3.2 池接口

`GET /api/zenan/pool`（`operator_role` 限 `admin/manager/team_leader/employee`）

查询参数：`level`（`high_intent/intervene/watch/unreached`）、`keyword`（姓名/联系方式）、`claim_status`（`available/claimed/mine/blocked`）、`mine`（true/false）、`operator_id`、`operator_role`、`limit`（1–200，默认 60）、`offset`。

成功示例（预期结构）：

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "counts": { "total": 42, "by_level": { "high_intent": 6, "intervene": 9, "watch": 14, "unreached": 13 }, "available": 12, "claimed": 22, "mine": 4 },
    "levels": [ { "key": "high_intent", "label": "高意向", "color": "#A23D2C", "description": "..." } ],
    "items": [
      {
        "potential_id": 22, "customer_name": "赵雪晴",
        "contact_info": "139****1522", "source_channel": "customer_agent",
        "threshold_level": "intervene", "level_label": "可介入", "composite_score": 81,
        "claim_status": "available", "claim_block_reason": null,
        "claimed_by": null, "claimed_by_name": null, "claimed_at": null,
        "claim_id": null, "lead_id": null, "lead_status": null
      }
    ]
  }
}
```

`GET /api/zenan/pool/{potential_id}`：在列表字段基础上增加 `fields`（画像证据字段）、`lead`（关联线索入口）、`dimensions`（维度分值与标签）、`claim`（认领记录）。

### 3.3 认领（写操作）

不直接 POST 认领，统一走 M3-12：

1. `POST /api/zenan/write-ops/preview`

```json
{
  "action_id": "potential.claim",
  "params": { "potential_id": 22 },
  "conversation_id": "conv-demo",
  "turn_id": "turn-1",
  "operator_id": 4,
  "operator_role": "employee",
  "user_message": "从潜在客户池认领该学员",
  "primary_model": "qwen-plus"
}
```

2. 用户点确认后 `POST /api/zenan/write-ops/confirm`（带 `request_id`、`confirm_token`、`confirm_turn_id`、`conversation_id`、`operator_id`、`operator_role`、`user_confirmation`）。

成功 `data.status="executed"`，`data.result` 含：

```json
{ "claim_id": 3, "lead_id": 102, "receipt_no": "RL-000102", "potential_id": 22, "status": "new", "owner_employee_id": 4, "customer_name": "赵雪晴", "created_at": "2026-12-22T01:20:00" }
```

失败返回（示例）：

- 已被他人认领 / 重复认领 → HTTP 409，`{"code":4090,"message":"...","data":null}`
- 员工指定他人为 owner → HTTP 403，`code=4030`
- `operator_role=student` → HTTP 400，`code=4001`
- 审计不可用 → HTTP 503，`code=5000`（`status=pending_audit`，不算成功）

## 4. 接真实环境

1. 在 `backend/zenan_service/.env` 配置（示例占位符，勿照抄真实值）：

```
MOCK_BASE_SERVICES=false
ZENAN_DB_FALLBACK=false
ZENAN_JUNJIE_AUDIT_TOKEN=<与俊杰服务一致的审计令牌>
```

2. 确认俊杰服务端 `AUDIT_SERVICE_TOKEN` 与上值一致、服务已启动。
3. 重启 8002，`/health` 应显示 `audit_mode=junjie`（不再是 mock）。
4. 用一条 `potential.claim` 走 preview→confirm，确认返回 `executed` 且 `audit_model` 为真实模型名。
5. 池接口本身不依赖 Dify；只有写操作审计、报告/抽取等依赖 AI 的链路需要相应 Dify/Model 配置。

## 5. 业务代码怎么调用

```python
from backend.zenan_service.services.pool_service import PoolService

pool = app.state.pool_service
data = pool.list_pool(operator_id=4, operator_role="employee", level="intervene")
item = pool.get_pool_item(22, operator_id=4, operator_role="employee")
```

约定：读取用 `PoolService`；认领必须走 `WriteOpsService.propose/confirm`（`action_id="potential.claim"`），不要直接写 `crm_lead` / `potential_claim`。

## 6. 常见问题

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| confirm 返回 `审计服务未配置调用凭证` | 8002 处于真实模式但未配 `ZENAN_JUNJIE_AUDIT_TOKEN`，或与俊杰令牌不一致 | 配好令牌并重启；演示可用 `MOCK_BASE_SERVICES=true` |
| 池接口 401 / 403 | 未带登录令牌，或角色是 student | 带 `X-Session-Token`；用员工/主管/经理/管理员登录 |
| 池接口返回 `potential_claim` 表不存在 | 该库未执行新增 DDL | 执行 `sql/zenan_ddl.sql` 中 `potential_claim` 建表语句 |
| 亮点点不动 | 该学员已被他人认领或已有未合并线索（虚线） | 点详情查看认领人/线索入口，不能重复认领 |
| 认领成功但线索列表没有 | 页面未刷新或筛选条件不对 | 点「刷新潜在池」/「搜索线索」，或在详情点「查看线索 #id」 |
| 认为重复客户被阻断 | 认领只在 `warnings` 提示疑似重复，不阻断 | 认领后到线索里用 M1-07 查重/合并处理 |

## 7. 行为边界

- 已实现：单页展示、池列表/详情、级别/关键字/认领状态筛选、认领生成线索、重复认领 409、员工 owner 限制、M3-12 审计留痕。
- 未实现：主动推送匹配、认领后自动合并重复线索、池数据分页加载（一次最多 200 条）、前端自动化测试。
- 安全：读取/认领都需登录；响应经全局脱敏中间件（联系方式默认掩码）；写入必须过确认与审计；`potential_claim` 唯一约束防并发重复认领。
- 禁止：绕过 `WriteOpsService` 直接改 `crm_lead`/`potential_claim`；把令牌/密钥写进代码或文档。

## 8. 验收清单

- [ ] `/health` 中 `potential_pool` = `enabled`
- [ ] `GET /api/zenan/pool` 返回 `counts.total` 与 `levels` 4 项
- [ ] 星图亮点颜色与级别对应，点击后右侧显示学员信息与维度
- [ ] 对 `available` 亮点认领 → 确认卡 → 执行成功 → 状态变「我已认领」并出现线索入口
- [ ] 重复认领 / 已认领亮点 → 409 / 不可认领
- [ ] 员工 token 调用正常；student token 被拒
- [ ] `python -m pytest backend/zenan_service/tests/test_pool.py -q` 全过
- [ ] 全量后端回归通过

## 9. 改动后如何回归

仓库根执行：

```powershell
python -m pytest backend/zenan_service/tests/test_pool.py -q
python -m pytest backend/zenan_service/tests -q
node --check frontend/junqin_web/workbench/zenan.js
```

改了 `pool_service.py`、`pool_actions.py`、`models.py`、`sql/zenan_ddl.sql`、`main.py`、`zenan.js`、`styles.css` 后必须重跑上述命令，并在浏览器复点一次星图与认领流程。
