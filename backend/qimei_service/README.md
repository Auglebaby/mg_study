# 齐镁服务（qimei_service）

学生成长服务后台 + 学生/老师网页端 + Dify 工作流定义，覆盖六个模块：
**心理关怀 / 学业考务 / 进度追踪 / 生活支持 / 增值转化（含老带新）/ 高危预警（心理高危 + 业务高危）**。

> 本目录是齐镁独立模块的完整交付，不修改其他成员的模块目录与公共文件（仅按 `docs/TEAM_DEV_GUIDE.md` 约定使用统一数据、鉴权与跨组服务接口）。

## 1. 目录结构

```
backend/qimei_service/
├─ main.py                 FastAPI 入口：注册 /api/qimei 路由 + 托管前端静态页 /qimei/ + 定时任务生命周期
├─ config.py               环境变量配置（.env）
├─ db.py / models.py       SQLAlchemy 引擎与会话、ORM 模型（含 19 张齐镁扩展表）
├─ migrations.py           启动自动迁移（仅齐镁自有表：补列 + 建 19 张扩展表 + 种子数据）
├─ deps.py                 鉴权（JWT / 开发登录 / 网关头）、角色、数据范围、监护人授权判断
├─ clients.py              跨组服务客户端：俊钦审计 / 吕清 LLM / 文浩通知 / 泽南 CRM（默认 Mock 降级）
├─ routers/                按模块拆分的 API 路由（含 admin 后台、notify 消息提醒、guardian 监护人只读）
├─ services/               业务逻辑（规则 + 情绪知识库 + 多轮槽位 + 定时推送 + 人工转接）
├─ scripts/smoke_test.py   端到端冒烟测试（61 项，覆盖权限/越权/六大模块/老带新）
├─ dify/qimei_assistant.yml  Dify Chatflow 工作流 DSL（0.1.5，advanced-chat，统一转发到后端对话接口）
└─ .env.example            本地演示配置示例
frontend/qimei_web/
├─ index.html              登录 + 单页应用入口（学生/教师/顾问/经理/管理员 + 后台管理中心页签 + 消息铃铛）
├─ styles.css              页面样式
└─ app.js                  页面逻辑（纯原生 JS，无构建依赖）
```

## 2. 快速启动

前置：Python 3.10+、MySQL 8（本机 3306），数据库 `education_service` 已用 `docs/db_init.sql`、`docs/db_seed.sql` 初始化；本服务启动时会自动建库/补齐扩展表/补列/种子数据。

```powershell
cd D:\mg_study\backend\qimei_service
# 1) 准备配置（仓库中已有本地演示 .env，可直接修改；敏感值不要提交）
# 2) 启动（默认 8006 端口；也支持 QIMEI_PORT 环境变量）
python -m uvicorn main:app --host 127.0.0.1 --port 8006
```

访问：
- 网页端：`http://127.0.0.1:8006/qimei/`（若前端单独部署，可加 `?api=http://127.0.0.1:8006` 指定后端地址）
- 接口文档：`http://127.0.0.1:8006/docs`（接口前缀 `/api/qimei`）
- 冒烟测试：`python scripts\smoke_test.py`（需服务已启动）

演示账号（`QIMEI_DEV_LOGIN=true` 时在登录页一键登录，无需密码；也可 `POST /api/qimei/auth/dev-login {"username": "..."}` 获取 token，字段为 `data.token`）：

| 用户名 | 角色 | 说明 |
|---|---|---|
| `stu_zhangmingyu` | 学生 | 张明宇，留学申请中（班主任=林老师） |
| `stu_lixinyi` | 学生 | 李欣怡，国内考研 |
| `stu_wanghaoyu` | 学生 | 王浩宇，留学申请中 |
| `teacher_lin` | 教师/班主任 | 林老师，可看本班学生 |
| `sales_chen` | 顾问 | 陈顾问，增值线索/老带新/生活政策只读 |
| `manager_zhang` | 部门经理 | 张经理，可看全部学生 |
| `admin` | 管理员 | 全部权限 |

## 3. 角色与鉴权

- `Authorization: Bearer <token>`；**学生端仅可访问本人数据**，工作人员按班主任归属/顾问负责/经理/管理员范围访问；学生之间完全隔离。
- **监护人**：系统角色 `guardian`，默认无权访问任何学生数据；只有管理端为学生创建了 `active` 且未过期的 `student_guardian_authorization` 授权后，才能通过 `/guardian/children`、`/guardian/children/{id}/overview` 只读查看被监护人数据。
- 角色能力：
  - **学生**：学生智能助手对话（`/chat/messages`）、心理关怀（本人）、学业考务（本人节点/成绩/教务记录只读 + 考试申请 + 自定义提醒）、进度追踪（本人申请）、生活支持（只读查询 + 兴趣/政策/优惠联动）、增值转化（同意/退订、推荐项目、提交线索、发起老带新）、消息中心（`/notify`）。
  - **班主任/教师/经理/管理员**：心理预警跟进与误报、情绪记录与情绪知识库/日常问候内容/政策/视频维护、人工转接处理、业务高危预警登记与跟进、考务节点管理（创建/状态/立即扫描提醒）、考试申请管理、监护人授权、申请进度管理、生活知识增删改、增值线索推送与老带新状态登记。
  - **顾问**：增值线索/老带新/生活政策只读、被通知的升学兴趣线索、人工转接兜底处理。
- 开发登录仅用于本机演示，默认开启；生产请关闭 `QIMEI_DEV_LOGIN` 并接入统一认证网关（`QIMEI_TRUST_GATEWAY_HEADERS=true` 时可信读取 `X-User-Id` 等网关头）。

## 4. 环境变量（`.env.example`）

| 变量 | 默认 | 说明 |
|---|---|---|
| `MYSQL_HOST/PORT/USER/PASSWORD/DATABASE` 或 `QIMEI_DB_URL` | 本机 education_service | 统一库连接；`QIMEI_DB_URL` 优先级更高 |
| `QIMEI_PORT` | `8006` | 服务端口 |
| `MOCK_BASE_SERVICES` | `true` | 跨组服务（审计/LLM/通知/CRM）走本地 Mock 降级，不写别人库表 |
| `LVQING_BASE_URL` / `WENHAO_BASE_URL` / `JUNJIE_BASE_URL` / `ZENAN_BASE_URL` | 见示例 | 真实联调地址（`MOCK_BASE_SERVICES=false` 且配置后生效） |
| `ZENAN_LEAD_PUSH_PATH` | `/api/zenan/crm/lead` | 泽南 CRM 线索推送路径（**接口待泽南提供**） |
| `QIMEI_DEV_LOGIN` | `true` | 是否开启演示账号免密登录 |
| `JWT_SECRET` / `JWT_EXPIRE_MINUTES` | 演示值 / 1440 | JWT 签发 |
| `QIMEI_AUTO_MIGRATE` | `true` | 启动自动迁移 |
| `QIMEI_REMINDER_SCAN_ON_STARTUP` | `false` | 启动是否扫描考务提醒 |
| `QIMEI_UPSELL_COOLDOWN_DAYS` | `3` | 增值推荐询问冷却天数 |
| `REFERRAL_REFERRER_PERCENT` / `REFERRAL_REFEREE_PERCENT` | `5` / `5` | 老带新推荐人 / 新同学默认优惠比例（%） |
| `QIMEI_SCHEDULER_ENABLED` | `true` | 是否启动后台定时任务（工作日问候/课前提醒/沉默召回/考务与自定义提醒扫描） |
| `QIMEI_SCHEDULER_INTERVAL` | `60` | 定时任务扫描间隔（秒） |
| `QIMEI_MORNING_GREETING_TIME` | `07:00` | 工作日早间问候时间（HH:MM） |
| `QIMEI_CLASS_REMINDER_TIME` | `07:50` | 上课前打卡提醒时间（HH:MM） |
| `QIMEI_CLASS_START_TIME` | `08:00` | 上课开始时间（HH:MM） |
| `QIMEI_WORKDAYS` | `1,2,3,4,5` | 生效星期（ISO：1=周一 … 7=周日） |
| `QIMEI_SILENCE_RECALL_DAYS` | `7` | 超过多少天未互动触发主动召回 |

## 5. 六个模块功能与 API（前缀 `/api/qimei`）

### 5.1 心理关怀（`psych`）
- **对话入口**：`POST /chat/messages`（统一助手）或 `POST /psych/chat`。每次对话自动执行：情绪分析（关键词 + `emotion_knowledge` 知识库，参考 DUTIR 情感词汇本体 / PHQ-9 / GAD-7 / Chinese-MentalBERT 公开框架）→ 写入 `student_psych_record`（含情绪标签、程度 `emotion_degree`、0-100 分值、触发关键词、来源、会话/消息 id）→ 更新画像（最近情绪/风险/最近互动时间）→ 高危检测。
- **自杀/自残/伤害他人等危机词**：立即创建心理高危预警（`student_psych_alert`）+ 人工转接（`student_human_handover`，优先负责班主任，无老师兜底顾问），回复紧急资源（110/120/全国心理援助热线 12356）。
- **退费/退单/退学/辍学/家庭破产等业务高危词**：创建业务高危预警（`student_high_risk_alert`）+ 同样人工转接（班主任→顾问），不承诺退费结果。
- **情绪追问**：检测到心情低落时，先查该生最近考试成绩（最近两次是否下降 / 第一次是否未达标）再追问，如"最近一次《国际商务导论》91 分没有下降，是什么事让你有些低落呢？"；同一学生每日最多追问一次。
- **7 天沉默召回**：超过 7 天未互动的学生，主动推送问候（可带网络热梗/目标国家宣传短视频），并写入站内消息；由定时任务与登录后概览共同触发。
- **工作日定时**：工作日 `07:00` 主动发送早间正能量问候；`07:50` 发送上课打卡提醒（默认 08:00 上课），每生每日去重。
- **后台情绪记录**：`GET /admin/psych-records`（按时间、学生、情绪标签、程度筛选）、`GET /admin/psych-records/statistics`（分布统计）。
- **情绪知识库维护**：`GET/POST /admin/emotion-kb`、`PUT/DELETE /admin/emotion-kb/{id}`；日常问候内容 `GET/POST /admin/wellbeing-content`、`PUT/DELETE /admin/wellbeing-content/{id}`。
- **学生端**：`GET /psych/me/overview`（画像/本周小结/建议/资源/最近记录/待处理支持/沉默召回状态）。
- **教师端**：`GET /psych/students`、`GET /psych/students/{student_id}/overview`、`GET /psych/alerts`、`POST /psych/alerts/{id}/follow`、`POST /psych/alerts/{id}/false-positive`、`GET /psych/statistics`。
- **人工转接管理**：`GET /admin/handovers`（按 `status`/`target_role` 筛选）、`POST /admin/handovers/{id}/close`（填写处理说明关闭）；转接记录含学生、来源（危机/业务高危/考试申请/升学兴趣）、目标角色、目标人、状态、处理说明。

### 5.2 学业考务（`academic`）
- **多轮确认**：在助手对话里说"想查德国考试/申请德国 TestDaF"等，信息不全时逐一追问国家、考试名称，确认后从数据库精确查询/申请；查不到也能重新确认，不编造。
- **节点查询**：`GET /academic/deadlines`（支持 `country`、`exam_name`、`status`、`include_done` 筛选，含倒计时）、`GET /academic/deadlines/{id}`、`GET /academic/summary`、`PUT /academic/deadlines/{id}/status`、`PUT /academic/deadlines/{id}/settings`（提醒开关与提前天数）。
- **进度变化推送**：教师新建/修改节点（变更时自动重置提醒日志）立即通过文浩通知服务/站内消息推送给学生；进度追踪模块更新也立即推送。
- **自动提醒**：新报名节点自动配置"考前 3 天、考前 1 天"两次提醒（`DEFAULT_REMIND_DAYS=[3,1]`，可被学生设置覆盖）；`POST /academic/reminders/scan`（教师/系统手动触发）、`POST /academic/reminders/scan-all`（管理员/定时任务全量扫描），同步扫描自定义提醒。
- **考试申请**：`GET /academic/exam-applications`、`POST /academic/exam-applications`（国家+考试名必填）、`PUT /academic/exam-applications/{id}/status`（`submitted`/`confirmed`/`in_progress`/`completed`/`cancelled`）；创建时自动生成 3 天/1 天考试提醒，并通知顾问/负责人，转接记录 `exam_apply`。
- **自定义提醒**：`GET/POST /academic/custom-reminders`、`POST /academic/custom-reminders/{id}/cancel`；支持"明天早上 8 点提醒我交论文"等自然语言解析（`title`、`remind_at`、`repeat_daily`）。
- **成绩/教务只读**：`GET /academic/scores`（只读 `student_score`，平均分/不及格数/学业建议，<60 标签）、`GET /academic/service-records`（只读 `student_admin_service`）。
- **教师管理**：`POST/PUT /academic/deadlines`（含 `country`/`exam_name`），支持按学生筛选查询成绩与教务记录。

### 5.3 进度追踪（`progress`）
- `GET /progress`（学生本人 / 工作人员按 `student_id` 筛选，含 `summary` 统计与卡点计数）；
- `POST /progress`、`PUT /progress/{id}`（教师/经理/班主任在权限范围内更新阶段、进度说明、下一步与预计完成时间；`handler_id` 默认当前登录人；长时间未更新/下一步为空/文本含"等待/未收到/问题"等自动识别卡点并给出提示）；
- 阶段变化时通过站内消息/通知服务推送给学生（`progress_update`，PC 端消息提醒）。

### 5.4 生活支持（`life`）
- **知识库问答**：`GET /life/countries`、`GET /life/knowledge`（按国家/分类/关键词筛选）、`GET /life/knowledge/{id}`、`GET /life/emergency`（按国家的紧急求助电话与应急知识 + 声明）；覆盖医疗/交通/紧急求助/日常生活等。
- **升学意向触发**：对话中命中"升学政策/留学政策/移民政策/奖学金/申请条件/签证政策/留学规划/对外汉语/国际课程/升学"等关键词时，自动查询匹配国家的 `overseas_study_policy`（留学政策/奖学金/申请条件）、推荐该国 `overseas_promo_video` 宣传短视频，并生成 `student_life_interest` 兴趣线索通知对应顾问（`find_consultant` 兜底），同时给出默认优惠政策（`DEFAULT_DISCOUNT_POLICY`），激发二次学习意向。
- **不感兴趣**：`POST /life/interests/{id}/decision`（`interested`/`not_interested`）；选择不感兴趣时追问意向国家，`POST /life/interests/{id}/country` 生成个性化推荐并创建人工转接（`life_interest` → 顾问/老师），由顾问人工定制方案。
- **兴趣列表**：`GET /life/interests`（学生本人 / 工作人员筛选）。
- **政策/视频维护**：`GET /life/policies`、`GET /life/videos`；后台 `GET/POST/PUT/DELETE /admin/policies`、`/admin/videos`。
- **教师维护知识**：`POST /life/knowledge`、`PUT /life/knowledge/{id}`、`DELETE /life/knowledge/{id}`；顾问只读。

### 5.5 增值转化与老带新（`upsell`）
- 学生：
  - `GET/PUT /upsell/consent`（同意/退订接收推荐，退订后线索状态转为 `opted_out` 不再推送）；
  - `GET /upsell/recommendations`（按学生意向国家/专业匹配提升项目与课程，返回推荐语与同意状态）；
  - `POST /upsell/leads`（"感兴趣，联系我"：未同意则先落 `pending_consent` 占位并返回询问；同意后创建线索并尝试推送 CRM）；
  - `GET /upsell/leads`（本人线索与状态）；
  - `GET/POST /upsell/referrals`（老带新：学生只能以本人为推荐人，不能自设优惠比例；创建即生成推荐码与双方优惠码）。
- 教师/顾问/经理：
  - `GET /upsell/leads` 全量线索（含状态标签）、`POST /upsell/leads/{id}/push` 手动推送 CRM（当前 Mock 返回 `waiting_api`，线索保留本地台账等待泽南接口）、`GET /upsell/students`（推荐人/线索场景的学生下拉）；
  - `GET /upsell/referral-program`（方案与规则）、`GET /upsell/referrals`、`POST /upsell/referrals`（可自定双方优惠比例 0~100%）、`PUT /upsell/referrals/{id}/status`（`registered`/`enrolled`/`cancelled`；报名时自动发放双方优惠码与奖励状态，已报名不可再变更）。
- **老带新优惠**（默认各 5%，可配置）：推荐 1 名新同学成功报名，推荐人享推荐比例优惠、新同学享新同学比例优惠；报名后自动发放双方优惠码（`R...`/`N...`），同一推荐不可重复计奖；已报名不可撤销。
- **泽南 CRM 线索接口**：当前 `MOCK_BASE_SERVICES=true` 或无 `ZENAN_BASE_URL` 时返回 `waiting_api`（提示等待接口提供，不写 `crm_lead` 表）；接口待泽南提供后配置环境变量即可真实推送。

### 5.6 高危预警（`risk`）
- 两类汇总：心理高危（`student_psych_alert`，由对话/心理模块触发）与业务高危（`student_high_risk_alert`）。
- `GET /risk/summary`、`GET /risk/business-alerts`（状态/类型筛选）、`POST /risk/business-alerts`、`POST /risk/business-alerts/{id}/follow`、`POST /risk/business-alerts/{id}/false-positive`。
- 触发渠道：对话中命中"退费/退单/退学/辍学/破产/家庭变故"等关键词自动写入业务高危记录并转接负责老师/顾问；教师端可手工登记补充。
- 人工转接统一记录在 `student_human_handover`（来源 psych_crisis / business_risk / exam_apply / life_interest；目标优先负责老师，无老师兜底顾问）。

### 5.7 学生智能助手对话（学生端）
- `POST /chat/messages`：统一意图识别（情绪关怀/学业考务/申请进度/海外生活/增值服务/老带新/请假/反馈/考试申请/自定义提醒）+ 情绪知识库分析 + 多轮槽位（`student_chat_flow`：国家/考试名/提醒时间/申请确认）+ 心理/业务高危检测 + 人工转接 + 模块数据回答 + 危机话术与资源 + 通知老师；
- `GET /chat/sessions`、`GET /chat/sessions/{id}/messages`：会话与历史；
- 回复中包含 AI 生成提示、情绪标签与评分、风险徽章、可跳转动作（`/qimei/...`）。

### 5.8 站内消息提醒（`notify`）
- `GET /notify/messages`（`unread_only`、`limit`）、`GET /notify/unread-count`、`POST /notify/messages/{id}/read`、`POST /notify/read-all`；
- 所有主动推送（问候、课前提醒、沉默召回、考务/自定义提醒、进度更新、高危转接、兴趣线索、申请结果）都由通知服务落 `student_notify_outbox`（Mock 模式），PC 端右上角铃铛实时显示未读数并支持标记已读。

### 5.9 后台管理中心（`admin`）
- `GET /admin/overview`（各实体计数、未处理预警/转接/兴趣）、`POST /admin/seed-defaults`（补种默认情绪知识/问候内容/政策/视频）；
- 情绪记录/统计、情绪知识库、日常问候内容、留学政策、宣传视频、人工转接、升学兴趣、监护人授权的全部 CRUD 接口（见 5.1/5.4）。
- 前端"后台管理中心"页签（管理员/经理/教师可见）提供这些数据的可视化查看、新增/编辑/删除、转接关闭、监护人授权与撤销。

### 5.10 监护人只读（`guardian`）
- `GET /guardian/children`（已授权学生列表）、`GET /guardian/children/{student_id}/overview`（只读查看心理概况/记录/预警、考务节点/成绩/自定义提醒/考试申请、进度、生活兴趣）；
- 管理端授权接口：`GET /admin/guardians`、`POST /admin/guardians`（学生+监护人用户+关系+可选过期时间，创建时通知监护人）、`POST /admin/guardians/{id}/revoke`。

## 6. 数据表与跨模块关系

**复用公共库表（只读）**：`sys_user`、`sys_role`、`student_info`、`academic_deadline`、`student_psych_profile`、`student_psych_record`、`student_psych_alert`、`application_progress`、`overseas_life_knowledge`、`student_score`、`student_admin_service`、`course_project`、`intent_config`。

**本服务新增（自动创建 19 张）**：
- 对话与提醒：`student_chat_session`、`student_chat_message`、`student_chat_flow`、`student_notify_outbox`
- 心理与关怀：`emotion_knowledge`、`wellbeing_content`
- 考务与申请：`student_deadline_setting`、`student_deadline_reminder_log`、`student_exam_application`、`student_custom_reminder`
- 生活与政策：`overseas_study_policy`、`overseas_promo_video`、`student_life_interest`
- 风险与转接：`student_high_risk_alert`、`student_human_handover`
- 增值与老带新：`student_upsell_consent`、`student_upsell_lead`、`student_referral`
- 监护人授权：`student_guardian_authorization`

**对公共表的唯一结构改动**（幂等补列，不改他人代码/文件）：`student_psych_alert` 增加 `is_false_positive`、`emotion_degree`、`handover_user_id`、`handover_role`、`handover_at`；`student_psych_profile` 增加 `emotion_degree` 与定时推送去重时间列；`academic_deadline` 增加 `country`、`exam_name`；`student_psych_record` 增加 `emotion_degree`、`source`、`session_id`、`message_id`；`student_notify_outbox` 增加 `is_read`、`read_at`。

**跨组依赖（不直接写别人库表，全部走约定接口 + Mock 降级）**：
| 依赖方 | 用途 | 约定接口 | 当前状态 |
|---|---|---|---|
| 俊钦（审计） | 写操作审计校验 | `POST /api/junjie/audit/check` | 默认 Mock 通过 |
| 吕清（LLM） | 心理疏导/学业建议/增值话术生成 | `POST /api/lvqing/llm/invoke` | 默认 Mock 规则文案降级 |
| 文浩（通知） | 班主任/学生站内通知 | `POST /api/wenhao/notify/send` | 默认 Mock 落本地 outbox |
| 泽南（CRM 线索） | 增值线索推送 `crm_lead` | 待定（预留 `/api/zenan/crm/lead`） | **等待泽南提供 API** |
| 吕清（老学习/思政模块） | 共享老带新、咨询/意见反馈 | 见团队接口约定 | 本模块只记录"反馈"意图并回复，不调用其代码；如需真实落库由对方提供接口后接入 |

> 说明：本服务不修改任何其他成员模块文件；跨模块仅通过公共库表只读查询与上述 HTTP 契约协作。

## 7. 前端页面（`frontend/qimei_web`）

- 纯静态 SPA，登录页展示演示账号（`/meta` 返回），无构建步骤；由 `main.py` 通过 `/qimei` 挂载，也可任意静态服务器托管（`?api=` 指定后端）。
- 页面：
  - 学生：学生智能助手（会话列表/新对话/快捷问题）、心理关怀（情绪画像+资源+记录）、学业考务（节点倒计时/提醒设置/成绩/教务记录）、进度追踪（阶段步进/卡点提示）、生活支持（国家/分类/关键词+紧急求助+政策/视频/兴趣）、增值转化（同意开关/推荐项目/我的线索/老带新发起与记录）。
  - 教师/经理/管理员：心理关怀预警跟进、高危预警（业务+心理汇总/手工登记）、学业节点管理/提醒扫描/学生成绩查询、考试申请管理、申请进度管理/更新、生活知识维护、生活政策/视频维护、增值线索推送/老带新登记与状态流转、**后台管理中心**（情绪记录、情绪知识库、问候内容、政策、视频、人工转接、升学兴趣、监护人授权）。
  - 顾问：增值转化、生活支持（只读）、人工转接处理。
- 交互约定：`/chat` 回复里的动作按钮会跳转到对应页面；右上角消息铃铛显示未读与最新消息并支持标记已读；"感兴趣，联系我"在未同意时提示并落待同意线索；退订后线索显示已退订；老带新页面明确显示双方优惠比例、推荐码与双方优惠码。

## 8. Dify 工作流（`dify/qimei_assistant.yml`）

- 格式：Dify DSL 0.1.5，`advanced-chat`（Chatflow）；导入方式与说明见 `dify/README.md`。
- 结构：开始 → HTTP `POST /api/qimei/chat/messages`（Authorization Bearer `QIMEI_API_TOKEN`，body `{"content":"{{#sys.query#}}","force_new_session":false}`）→ Python 代码节点解析 `data.reply`/`data.intent`/`data.emotion` → 回复节点（附 AI 生成提示与紧急资源）。
- 统一由后端处理心理关怀/学业考务/进度/生活支持/增值/高危/人工转接/考试申请/自定义提醒/多轮槽位，Dify 不再重复实现状态机；回复与 PC 端消息提醒一致。
- 需配置环境变量：`QIMEI_API_BASE`（默认 `http://host.docker.internal:8099`，按部署端口调整；团队端口约定 8006）、`QIMEI_API_TOKEN`（**学生账号 token**，`POST /api/qimei/auth/dev-login` 返回的 `data.token`）。
- 说明：Dify 工作流是本组 AI 编排的交付物/可替换引擎；后端自身默认用本地规则 + 吕清 LLM（Mock）运行，不依赖 Dify 即可完成演示。

## 9. 测试与验收

- 冒烟测试：`python scripts\smoke_test.py`（覆盖基础权限/越权/六大模块/老带新；本机已验证通过）。
- 本轮新增能力已用接口/数据库直测验证：多轮槽位（查德国考试→补考试名 TestDaF→查询/申请）、自定义提醒、考前 3/1 天提醒、7 天沉默召回、工作日 07:00 问候 + 07:50 课前提醒、情绪关键词与成绩追问、高危→人工转接（老师→顾问兜底）、生活政策/视频/兴趣/顾问线索、情绪记录后台、监护人授权、PC 消息未读数/标记已读、19 张扩展表自动迁移与种子数据。
- 手工验证：`/qimei/` 页面登录各角色 → 逐页面操作；`/docs` 可查看全部接口。
- 前端 JS 已执行 `node --check` 语法校验。

## 10. 已知限制与待办

1. 泽南 CRM 线索接口尚未提供：线索保留本地 `student_upsell_lead` 台账，状态 `waiting_api`，接口提供后配置 `ZENAN_BASE_URL` 与 `MOCK_BASE_SERVICES=false` 即可真实推送。
2. 真实统一认证网关头模式需按部署网关联调（默认演示登录）；演示库暂无监护人与顾问兜底测试账号，需按 `sys_user` 角色创建。
3. 真实 LLM/审计/通知地址需在联调环境配置并回归（默认 Mock 降级可完整演示）。
4. Dify YAML 为 DSL 0.1.5：导入后请在目标 Dify 版本核对环境变量/HTTP 节点字段，并按实际部署端口修改 `QIMEI_API_BASE`。
5. 生活知识/政策/视频/网络热梗为演示内容，正式使用前请按国家/学校更新并补充权威来源。
