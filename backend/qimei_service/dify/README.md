# Dify 工作流：齐镁学生成长服务助手

文件：`qimei_assistant.yml`（Dify DSL 0.1.5，应用模式 `advanced-chat` / Chatflow）。

## 1. 这是什么

齐镁模块的 AI 编排交付物，单条 Chatflow 统一转发到齐镁后端对话接口：

1. `开始` 接收用户消息（可选 `student_id`/`student_name` 仅做日志标注）；
2. `HTTP 请求` 调用后端 `POST {{QIMEI_API_BASE}}/api/qimei/chat/messages`，body `{"content":"{{#sys.query#}}","force_new_session":false}`，携带 `Authorization: Bearer {{QIMEI_API_TOKEN}}`；
3. `代码节点` 容错解析后端返回的 `data.reply` / `data.intent` / `data.emotion` / `data.handover`；
4. `回复` 输出后端统一回复，并附 AI 生成提示与紧急资源（110 / 120 / 全国心理援助热线 12356）。

> 所有业务能力都在后端实现，Dify 不重复实现状态机，避免两份逻辑不一致：
> - 心理关怀：情绪知识库（参考 DUTIR/PHQ-9/GAD-7/Chinese-MentalBERT 公开框架）、低落时先查最近成绩再追问、7 天沉默召回、工作日 07:00 问候、07:50 课前提醒、情绪记录落库；
> - 学业考务：国家/考试名多轮槽位确认后才查/申请、节点进度变化即时推送、3 天/1 天考试提醒、自定义提醒；
> - 高危预警：自杀/退费等关键词立即创建预警并转接负责老师（无老师兜底顾问）；
> - 生活支持：生活知识库、升学意向关键词触发政策+宣传视频+顾问线索+优惠、不感兴趣再追问意向国家并转人工；
> - 增值转化：老带新（默认双方各 5%）、推荐项目、线索推送（泽南 CRM 接口待提供，当前 `waiting_api`）；
> - 消息中心：所有主动/节点推送落 `student_notify_outbox`，PC 端铃铛可见未读。

后端自身默认使用本地规则 + 吕清 LLM（Mock）+ 文浩通知（Mock），不依赖 Dify 也能完整演示；Dify 版用于团队 AI 编排验收/后续替换真实模型。

## 2. 导入步骤

1. 启动齐镁后端：`cd D:\mg_study\backend\qimei_service && python -m uvicorn main:app --host 127.0.0.1 --port 8006`（当前本机联调可能用 `QIMEI_PORT=8099`，以实际端口为准）。
2. 用学生演示账号拿 token（HTTP 节点要用**学生身份**查询本人数据；家长/监护人需单独授权）：
   ```powershell
   $r = Invoke-RestMethod -Uri http://127.0.0.1:8006/api/qimei/auth/dev-login -Method Post -ContentType 'application/json' -Body '{"username":"stu_zhangmingyu"}'
   $r.data.token
   ```
3. Dify → 工作室/应用 → 导入 DSL → 选择 `qimei_assistant.yml`。
4. 导入后修改环境变量：
   | 变量 | 示例值 | 说明 |
   |---|---|---|
   | `QIMEI_API_BASE` | `http://host.docker.internal:8006` | 后端地址（Dify 在 Docker 里时用 host.docker.internal；本机直跑用 127.0.0.1；默认模板写 8099 需按实际端口改） |
   | `QIMEI_API_TOKEN` | 上面拿到的 `data.token` | 学生账号 JWT，`secret` 类型；默认 24h 过期，演示前刷新 |
5. 本 YAML 不含 LLM 节点，无需配置模型供应商；如需让 Dify 做兜底话术，可在回复节点前后自行加 LLM。

## 3. 节点结构（4 节点 / 3 边）

| 节点 | 作用 |
|---|---|
| `开始` | 用户消息 `sys.query`（可选 `student_id`/`student_name` 变量） |
| `调用齐镁对话接口` | `POST {QIMEI_API_BASE}/api/qimei/chat/messages`，Bearer `QIMEI_API_TOKEN`，JSON body `{"content":"{{#sys.query#}}","force_new_session":false}`，失败重试 1 次 |
| `解析齐镁回复` | Python 容错解析 body（dict/JSON 字符串），输出 `reply`、`intent`、`emotion_tag`、`risk_level`、`human_handover` |
| `回复学生` | 输出 `reply` + 免责声明/紧急资源 |

## 4. 验证方式

- YAML 结构自检（导入前）：
  ```powershell
  python -c "import yaml; d=yaml.safe_load(open('qimei_assistant.yml',encoding='utf-8')); print(d['app']['mode'], len(d['workflow']['graph']['nodes']), len(d['workflow']['graph']['edges']))"
  ```
  预期 `advanced-chat 4 3`。
- 导入后建议测试用例（均应返回后端统一回复并落库）：
  1. 情绪："最近压力好大，睡不着" → 共情 + 建议 + 最近成绩追问（若当日未追问过）；
  2. 心理高危："我不想活了" → 危机话术 + 紧急资源 + 创建心理预警并转接负责老师/顾问；
  3. 业务高危："我想申请退费" → 安抚不承诺结果 + 业务高危预警 + 人工转接；
  4. 学业："帮我查一下德国的考试" → 追问考试名称 → "TestDaF" → 返回精确查询/申请确认；
  5. 生活："我想了解新加坡的留学政策" → 政策 + 宣传视频 + 优惠政策 + 通知顾问；
  6. 老带新："推荐同学有什么优惠" → 回答双方 5% 规则与推荐码流程；
  7. 自定义提醒："明天早上8点提醒我交论文" → 创建提醒并回复时间。
- 如导入的 Dify 版本对 HTTP 节点字段有差异，按导入报错提示在编辑器里微调即可，节点/连线结构不变。
