# lvqing_service（教育机构 AI 客服服务）

对应任务卡：M0-06 模型接入、M0-10 监控告警、M2-01/03/04/05/06/09/10/11/13/14。
负责人：lvqing；端口：`8003`；所有接口统一返回 `{"code":0,"message":"ok","data":...}`。

## M0-06 共享模型调用接口

`POST /api/lvqing/llm/invoke` 会调用吕庆的 Dify Chatflow。主模型、备用模型和固定失败提示由 Dify 工作流处理；该接口不会在 Python 中切换模型。Dify Key 从本地 `.env` 读取，示例见 `.env.example`。

请求示例：

```json
{"scene":"team_check","prompt":"Reply OK only.","messages":[],"allow_fallback":true}
```

成功响应的 `data` 包含 `reply`、`model_used`、`is_fallback` 和 `conversation_id`。Dify 不返回所用模型的降级状态时，`is_fallback` 为 `null`。

## 目录结构

```
backend/lvqing_service/
├── main.py              # FastAPI 入口，lifespan 自动建表 + 种子配置 + 知识库入库
├── config.py            # 环境变量配置（不硬编码密钥）
├── db.py                # MySQL 连接；连不上时按 LVQING_DB_FALLBACK 降级 SQLite
├── models.py            # SQLAlchemy 模型（知识库、会话、项目、活动、工单等）
├── errors.py / utils.py # 统一错误与脱敏/时间工具
├── deps.py              # DB 依赖与响应封装
├── schemas/             # Pydantic 请求模型
├── routers/             # chat / llm / knowledge / projects / events / intents / handoff / monitor
├── services/
│   ├── chat_service.py      # 多轮对话编排（意图、槽位、RAG、推荐、报名、转人工）
│   ├── llm_service.py       # 内部客服流程使用的模型配置与监控
│   ├── dify_service.py      # M0-06 共享接口的 Dify Chatflow 调用
│   ├── knowledge_service.py # 文档切片入库、检索、问答
│   ├── embedding.py         # 轻量哈希向量（不依赖外部 embedding 服务）
│   ├── recommend_service.py # 项目推荐打分
│   ├── event_service.py     # 活动列表、报名、取消、候补
│   ├── handoff_service.py   # 转人工工单与线索沉淀
│   ├── intent_service.py    # 7 大意图 + 特殊意图 + 多意图/指代消解
│   ├── slot_service.py      # 学历/国家/联系方式等槽位抽取
│   ├── external.py          # zenan 线索 / wenhao 通知调用（可 Mock）
│   └── monitor_service.py   # 请求指标与告警
├── scripts/
│   ├── ingest_knowledge.py  # 手工入库知识库
│   └── seed_demo.py         # SQLite 演示数据（项目/活动）
└── tests/                   # pytest，SQLite 隔离
```

## 启动

```bash
# 方式一（与团队文档一致）：进入服务目录
cd backend/lvqing_service
pip install -r requirements.txt
uvicorn main:app --reload --port 8003

# 方式二（在仓库根目录执行）
pip install -r backend/lvqing_service/requirements.txt
python -m uvicorn backend.lvqing_service.main:app --host 127.0.0.1 --port 8003 --reload
```

启动后访问：

- Swagger：`http://127.0.0.1:8003/docs`
- 健康检查：`http://127.0.0.1:8003/health`、`http://127.0.0.1:8003/api/lvqing/health`

默认会自动建表、写入默认模型/意图配置，并在知识库为空时入库 `docs/` 下 7 个文档
（企业信息、公司新人指南、问答对文本版、新加坡/德国项目文档、新加坡/德国留学政策指南）。

## 常用环境变量（根目录 `.env` 可放，代码不硬编码密钥）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `DB_DSN` | 由 MYSQL_* 拼装 | 完整数据库 DSN；不填则使用 `mysql+pymysql://root:@127.0.0.1:3306/education_service` |
| `LVQING_DB_FALLBACK` | `1` | MySQL 连接失败时是否降级 `data/lvqing_dev.db`（SQLite） |
| `MOCK_BASE_SERVICES` | `1` | zenan 线索 / wenhao 通知 / junjie 审计走 Mock |
| `MOCK_LLM` | `0` | 强制 LLM 走本地 Mock（离线演示/测试） |
| `LVQING_PORT` | `8003` | 服务端口（仅用于启动脚本参考） |
| `LVQING_DATA_DIR` | `backend/lvqing_service/data` | 工单、清单、向量、降级 SQLite 的存放目录 |
| `LVQING_AUTO_INGEST` | `1` | 启动时知识库为空则自动入库 |
| `LVQING_AUTO_SEED` | `1` | 启动时写入默认模型/意图配置 |
| `HUMAN_ONLINE_HOURS` | `工作日 9:00-18:00` | 人工在线时段 |
| `KNOWLEDGE_EFFECTIVE_DATE` | `2026-12-15` | 知识库默认生效日期 |
| `ZENAN_BASE_URL` / `WENHAO_BASE_URL` / `JUNJIE_BASE_URL` | `http://127.0.0.1:8002` / `8004` / `8005` | 跨组服务地址 |
| `DIFY_API_BASE_URL` | `http://192.168.2.137/v1` | M0-06 Dify API 地址 |
| `DIFY_APP_API_KEY` | 空 | M0-06 Dify 应用密钥，仅放在本地 `.env` |
| `DIFY_API_TIMEOUT_SECONDS` | `60` | M0-06 Dify 调用超时秒数 |
| `LLM_TIMEOUT_SECONDS` / `LLM_RATE_LIMIT_PER_MINUTE` | `15` / `60` | LLM 超时与限流 |

内部客服流程使用的模型 API Key 通过 `llm_model_config.api_key_env` 指向的环境变量读取；模型管理接口不会返回明文 Key。

## 主要接口（前缀 `/api/lvqing`）

| 模块 | 方法 | 路径 | 任务卡 |
| --- | --- | --- | --- |
| 模型接入 | POST | `/llm/invoke` | M0-06 |
| 模型接入 | GET | `/llm/models`、`/llm/models/health` | M0-06 |
| 模型接入 | PUT/POST | `/llm/models/{code}`、`/llm/models/{code}/reset` | M0-06 |
| 模型接入 | GET/PUT | `/llm/scenes`、`/llm/scenes/{scene}` | M0-06 |
| 监控 | GET | `/monitor/metrics`、`/monitor/alerts` | M0-10 |
| 监控 | POST | `/monitor/alerts/{id}/ack` | M0-10 |
| 知识库 | POST | `/knowledge/ingest`、`/knowledge/reindex`、`/knowledge/answer` | M2-01/05 |
| 知识库 | GET | `/knowledge/stats`、`/knowledge/manifest`、`/knowledge/search` | M2-01/05 |
| 意图 | POST | `/intent/classify` | M2-04 |
| 意图 | GET | `/intents` | M2-04 |
| 对话 | POST | `/chat/message` | M2-04/05/06/09/10/11/13/14 |
| 对话 | GET/DELETE | `/chat/history/{session_id}`、`/chat/session/{session_id}` | M2-05 |
| 项目 | GET | `/projects`、`/projects/{id}` | M2-03 |
| 推荐 | POST | `/recommend` | M2-06 |
| 活动 | GET/POST | `/events`、`/events/{id}`、`/events/{id}/register` | M2-09 |
| 活动 | POST/GET | `/events/registrations/{id}/cancel`、`/registrations` | M2-09 |
| 转人工 | GET/POST | `/handoff/status`、`/handoff/tickets`、`/handoff/tickets/{id}/ack`、`/handoff/tickets/{id}/contact` | M2-11 |

说明：
- `/chat/message` 请求体：`{"message":"...","session_id":"可选","user_id":可选,"channel":"web"}`。`channel` 支持 `web`、`h5`、`wechat_official_account`、`wecom`、`mini_program`；跨渠道续聊需复用同一 `session_id`。
- 对话输出包含 `reply/intents/intent_codes/recommendations/citations/handoff/slots/clarify` 等。
- 联系方式（手机号、邮箱）在回复、历史记录、报名信息、工单中都做脱敏（如 `138****5678`）。
- 活动报名重复 -> HTTP 409；活动不存在 -> HTTP 404；参数错误 -> HTTP 400，`code=4001`。
- 知识库切片存 `knowledge_base` 表，同时把向量写入 `data_dir/knowledge_vectors.json`（文件存储），
  文档清单写入 `data_dir/knowledge_manifest.json`。

## 手工操作

```bash
# 重新 / 指定入库（仓库根目录执行）
python backend/lvqing_service/scripts/ingest_knowledge.py
python backend/lvqing_service/scripts/ingest_knowledge.py --keys "docs/公司信息/企业信息.docx" --version v2

# SQLite 演示数据（表为空时才写）
python backend/lvqing_service/scripts/seed_demo.py
```

## 测试

```bash
# 仓库根目录
python -m pytest backend/lvqing_service/tests -q
```

当前 25 个用例全部通过（SQLite + Mock LLM + Mock 跨组服务，每个用例独立临时目录）。
覆盖：健康检查/OpenAPI、模型列表与调用、场景配置、监控告警、意图识别（含指代/多意图）、
知识库入库/检索/问答/重建索引、多轮对话（推荐/报名/脱敏/转人工/危机）、项目查询推荐、
活动报名取消与校验、工单与线索（含脱敏）。

## 与前端/其他组对接约定

- 统一响应：`{"code":0,"message":"ok","data":...}`；业务错误 `code != 0` 且带 HTTP 状态码。
- 跨组调用（Mock 可关）：
  - `POST /api/wenhao/notify/send`：活动报名成功通知。
  - `POST /api/zenan/leads`：转人工/留资沉淀线索。
  - `POST /api/junjie/audit/check`：AI 对话触发报名/取消前的审计校验（未参与联调时 Mock 返回 approved）。
- 数据脱敏：联系方式全链路脱敏；LLM Key 永不明文返回。
- 演示/离线：内部客服流程可通过 `MOCK_LLM=1` 使用本地模板；M0-06 的 `/llm/invoke` 始终调用 Dify，由 Dify 工作流处理模型降级。

## 已知边界

- 向量检索使用 512 维哈希向量 + 词面重合分，未接入真实 embedding；后续可替换 `embedding.py`。
- 工单与向量以 `data_dir` 下 JSON/JSONL 持久化，便于联调；与主库表 `ai_audit_log` 等后续可迁移。
- 内部客服流程真实调用需要配置模型 Key 与 endpoint；M0-06 共享接口需要配置 Dify App Key。
