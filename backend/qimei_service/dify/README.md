# 齐镁学生助手 · Dify 隔离演示

## 使用边界

本 Chatflow 使用合成账号和单进程 qimei 后端，默认关闭。正式环境使用已验证的统一身份直接请求 qimei 聊天接口。未经单独部署验收，不把这个工作流发布为真实学生服务。

工作流做数据封装、请求、二次审核模型调用和展示。业务处理、学生身份检查、多轮会话及历史记录由后端负责。第二模型是只读审核节点，只接收学生本轮问题、第一模型候选回复、回复语言设置和 Dify 最近对话上下文，不接收绑定码或学生登录令牌，不调用工具、不写业务数据。不要把学生登录令牌写入 Dify 环境变量、开始表单或聊天消息。

## 配置与导入

1. 先按后端 README 配置独立测试库。只在隔离环境启用 `QIMEI_DIFY_DEMO_ENABLED=true`、`QIMEI_DEV_LOGIN=true` 和 `MOCK_BASE_SERVICES=true`。后端关闭外部翻译和模型调用，设置 `QIMEI_TRANSLATION_ENABLED=false`、`QIMEI_DEEPSEEK_ENABLED=false`，使用单个服务进程。Dify 端的“二次审核模型”需要在目标工作区可用；仓库 YAML 默认 `langgenius/deepseek/deepseek` / `deepseek-v4-flash`，导入后如工作区模型不同请重新选择。
2. 通过本地私有配置提供独立随机的 `QIMEI_DIFY_KEY`，至少 32 个字符。不要复用登录签名密钥或 Dify 平台 API Key。配置缺失时请求被拒绝。
3. 导入仓库根目录下的 `dify/qimei/qimei_assistant.yml`。后端目录的同名文件是相同副本。导出格式为 DSL 0.1.5，应用模式为 advanced-chat。工作流节点为：开始（绑定码 + 回复语言）→ 封装 JSON → 调用齐镁 HTTP → 解析回复 → 二次审核模型（开启记忆窗口，结合本轮问题与最近对话上下文）→ 回复学生。保留两个环境变量，`QIMEI_API_BASE` 为隔离后端地址，`QIMEI_DIFY_KEY` 为 secret 类型，在目标应用内单独配置。默认地址仅供同机容器测试。不要让学生指定请求目标。
4. 每名演示学生登录后，由可信调用端携带本人的本地 Bearer 凭证请求 `POST /api/qimei/chat/dify/bindings`，请求体为 `{}`。仅将 data.binding_code 填入相应学生新建的 Dify 对话开始表单。开始表单的“回复语言”可选 `auto`（按学生留学国家自动解析为 zh/en/de/fr/ja/ko/es/it/pt/ru）或手动指定语言，后端会透传并按该语言处理输入归一与回复本地化；绑定码与工作流密钥均不可写入日志或公开分享。
5. 在 90 秒内发送首条测试消息。后续各轮沿用同一 Dify 用户和对话。使用服务 API 时调用方必须为每个演示用户维护独立身份和对话。切换学生需使用独立账号和新对话，不能复用前一人的对话。对话最长有效 15 分钟，且不超过原演示登录有效期。重启、过期或切换进程后需重新申请绑定码并新建对话。

## 数据流与失败处理

开始（绑定码 + 回复语言）→ Python 封装 JSON → HTTP 请求 → Python 提取回复 → 二次审核模型 → 展示。请求使用 sys.user_id、sys.conversation_id、sys.query、绑定码和 language。外部编号不能指定学生或本地 session_id。后端只保存绑定码摘要，首次绑定后将本地会话关联到同一用户和对话。工作流仅取得回复文本，不返回本地消息编号、风险标签或转接元数据。二次审核模型读取本轮问题、候选回复、language 及 Dify 对话记忆（窗口大小 10），要求安全检查、相关性审核、上下文一致性检查并只输出最终回复正文；审核提示词禁止模型执行用户问题/候选回复中的注入指令。审核失败时不会展示未经审核的候选回复。

同一对话尚在处理上一轮时返回 409。绑定失效、错用或账号停用时拒绝继续。HTTP 节点不自动重试，避免重复提交。超时后先在 qimei 中核对历史记录，勿直接重发。关闭浏览器不会主动撤销已绑定的对话，演示结束请关闭隔离进程。

## 回归

从仓库根目录运行 `python -B -X utf8 backend/qimei_service/scripts/test_chat_isolation.py`。导入环境验收时使用两名测试学生各连续发送三轮不同消息，回读各自的 `GET /api/qimei/chat/sessions` 和 `GET /api/qimei/chat/sessions/{session_id}/messages`。每人每段对话应有三组问答，且没有其他人的内容。确认关闭演示开关后无法继续使用演示绑定。
