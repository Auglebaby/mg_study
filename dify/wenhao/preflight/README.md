# 文浩 · Dify 接入准备

本目录提供离线检查与请求样例。检查脚本不会创建应用、导入 DSL、发送消息或发布流程。

## 四个应用的联调顺序

1. 先确认 Dify 所在网络能访问部署了文浩服务的团队网关。三份带 HTTP 节点的 YAML（`M0-08_notification_center.yml`、`M2-13_channel_reception.yml`、`M3-10_todo_reminder.yml`）已统一使用应用环境变量 `GATEWAY_API_BASE` 作为网关基址（不带结尾 `/`；默认 `http://host.docker.internal:8000` 仅同宿主机开发可用）。在共享 Dify 导入后，到每个应用的环境变量把 `GATEWAY_API_BASE` 改成 Dify 容器可访问的受控网关地址（如 `http://<网关主机内网IP>:8000`）。不要填写个人电脑回环地址，不能对公网开放演示服务。
2. **共享 Dify API Key**：导入并发布 `M0-08`、`M2-13`、`M3-10` 后，还需在 Dify 应用管理页分别为三个应用生成 API Key。真实 Key 只写入后端本地 `.env` 或密钥管理，**不写进 YAML、文档、截图或 Git**（仓库不存放真实 Key）：`M2-13` 填后端 `DIFY_WENHAO_CHAT_API_KEY`，`M3-10` 填 `DIFY_WENHAO_REMINDER_API_KEY`，`M0-08` 的 Key 由经授权调用方/管理员保管。
3. [联调通知](../M0-08_notification_center.yml) 时在应用环境变量配置 `WENHAO_NOTIFY_KEY` 与 `GATEWAY_API_BASE`。payload_json 为序列化的单次请求，先用隔离测试库和站内渠道。发送后核对 deliveries。
4. [待办推送](../M3-10_todo_reminder.yml) 使用 `WENHAO_REMINDER_KEY` 与 `GATEWAY_API_BASE`。先用 preview 和 all。实际执行由 FastAPI 发起，按数据库规则复核后复用同一通知服务，不在 Dify 添加第二套定时器。
5. [辅助质检](../quality_codex/M2-12_quality_review.yml) 使用已授权的聊天模型，输入经过脱敏的 transcript，返回 advice。输出仅供人工复核。
6. [多渠道接待](../M2-13_channel_reception.yml) 预览选择 pc、h5、wechat 或 mini，ticket 留空会走安全提示。正式接入时 Dify 和后端共用独立 `WENHAO_CHATFLOW_KEY`，并配置 `GATEWAY_API_BASE`；FastAPI 单独保存至少 32 字符的随机 `WENHAO_TURN_SECRET`。应用发布后仅在后端配置 `DIFY_WENHAO_CHAT_API_KEY`。

客服与历史记录统一使用业务会话。网关完成身份校验后，FastAPI 先存访客消息，再按单条消息生成有效期 90 秒的签名凭据并调用 Chatflow。每次调用会新建一个 Dify 对话，跨轮历史由业务库管理。流程通过 /api/wenhao/chatflow/turns 回调，仅处理已存在且来源匹配的原消息。重复返回按事件号去重，已接待时停止自动回复。未配置、超时或回调未成功则由原本地服务继续处理。不要把 WENHAO_AGENT_URL 指回本 Chatflow 或回调自身。真实联调前应确认对话内容已获准进入对应模型及日志环境。

## 在仓库根目录检查

~~~powershell
backend/wenhao_service/.venv/Scripts/python.exe dify/wenhao/preflight/check.py
backend/wenhao_service/.venv/Scripts/python.exe dify/wenhao/preflight/check.py --strict
~~~

第一条验证本地 v1 资料、有效期和四个请求体。第二条还要求后台联调配置齐全。两者均不联网，无法证明远程授权或连通性。应用发布后才会分配的 Key 不在检查范围内。

## 外置知识库资料（`dify/wenhao/kb/`，默认不入库）

- **路径**：代码默认读取仓库内 `dify/wenhao/kb/`（**不是** `backend/wenhao_service/kb/`）；也可设置环境变量 `WENHAO_KB_DIR` 指向外部挂载目录（绝对路径）。该目录属文浩单独维护的外置知识资产，因源资料含联系方式和收款信息，不提交到仓库；新工作区需从授权来源复制到服务运行机器。
- **最小文件清单**：`kb_catalog_v1.csv`、`faq/faq_master_v1.csv`、`rag_md/01_*.md` 至 `rag_md/05_*.md`。`rag_md/internal/06_*` 内部指南只能留在内部库，禁止挂接到对客应用。
- **缺失时行为**：服务仍可正常启动；`--install` 会打印告警并跳过 FAQ 导入（返回 0）；知识检索降级为兜底话术/转人工；`preflight/check.py` 会提示缺少资料并返回失败。补齐文件后重启服务刷新缓存；FAQ 主表只在初始化时增量导入，线上人工修改以 MySQL 版本为准。

## 接口交接

从 Dify 所在网络经团队网关访问 /api/wenhao，不能把开发机回环地址当成远端地址。请求头 X-Service-Key 从服务端密钥变量注入，各工具分开授权。请求体参照 [四份示例](examples.json)。返回先判断 code 为 0，再读 data。示例 ID 仅用于隔离库，发送与接待会写库。

| 场景 | POST 路径 | 变量 | 结果 |
| --- | --- | --- | --- |
| 客服找依据 | /knowledge/search | WENHAO_KNOWLEDGE_KEY | source 为 faq、excerpt 或 fallback，引用取 citation，fallback 进入澄清或人工。score 是文本匹配分 |
| 业务事件通知 | /notify/send | WENHAO_NOTIFY_KEY | 阅读 send_status 及各渠道 deliveries。每次业务事件复用同一个幂等键 |
| 到期扫描 | /reminders/run | WENHAO_REMINDER_KEY | dry_run=true 预览 task_count 和 batch_count，调度器才可执行推送 |
| 客服请求接待 | /chat-sessions/{sid}/handoff | WENHAO_CHAT_KEY | 先由访客确认，使用实际会话和配置名单中的 agent，返回待办 ID 和阶段。接口已通知，避免另发一次 |

- 知识库 API 仅配置业务政策库 ID 至 WENHAO_PUBLIC_DATASET，检索密钥为 WENHAO_DATASET_KEY，DIFY_BASE_URL 以 /v1 结尾。未接入时按公开目录本地检索，原文失效或证据不足会降级。远程片段仍需符合本地公开文件名和原文校验。
- 质检辅助仅接收 transcript 并返回 advice，人工确认后通过质检页面处理。后续发布才设置 DIFY_WENHAO_QUALITY_API_KEY。生成式客服通过 WENHAO_AGENT_URL 适配器接入，模型输出须经独立审计。
- 通知与待办保持独立。未发布时由 Python 定时扫描，发布后才配置 DIFY_WENHAO_REMINDER_API_KEY。避免再添加第二个并行定时触发器。
- 不给模型传业务总密钥、访客身份令牌、数据库连接或人员清单。需要写操作时由可信业务服务执行确认与审计。
