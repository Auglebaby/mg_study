# 俊钦 Dify 接入

四份应用使用 DSL 0.7.0。先启动俊钦服务（8001）和网关（8000），在[工作台](http://localhost:8000/junqin_web/)确认测试账号能登录。Dify 容器须能访问 `http://host.docker.internal:8000/api/junqin/internal/dify/`。若回环监听导致容器访问失败，只向可信网络开放网关，或调整三个 HTTP 节点的地址。工作台链接应指向用户浏览器可达的网关地址。

## 导入顺序

在 [Dify 工作室](http://localhost:80/apps) 逐个导入。模型、工作流工具由工作区授权，导入文件不含密钥。

| 文件 | 发布前操作 |
| --- | --- |
| `M4-03_complaint_summary_workflow.yml` | 选择支持 JSON 输出的模型，测试 `content`，核对输出 `summary` 和 `category`，发布为 Workflow。 |
| `M4-01_student_workflow.yml` | 选择模型，发布为工作流，再发布为工具 `junqin_student`。 |
| `M3-08_enterprise_workflow.yml` | 选择模型，发布为工作流，再发布为工具 `junqin_enterprise`。 |
| `M0-05_pre_auth_router.yml` | 重新绑定上面两个工具，检查变量映射后发布 Chatflow。 |

主流程中 `provider_id` 尾号为 `0002`、`0003` 的工具为占位值，分别对应学生和企业工作流。导入后重新选择本工作区同名工具。若需要重建工具节点，保留原分支，将下游解析节点的 `raw` 绑定到新工具的 `text` 输出。两个工具均返回 `answer`、`pending_query`，输入映射相同。

| 参数 | 来源 | 用途 |
| --- | --- | --- |
| `query` | `sys.query` | 当轮原文 |
| `session_token` | `conversation.session_token` | 回调时作为 `X-Session-Token`，勿传入模型提示 |
| `role_code` | `conversation.role_code` | 限定可选动作 |
| `pending_query` | `conversation.pending_query` | 可选，保留上轮待补充内容 |

主流程每轮调用 `POST /api/junqin/internal/dify/verify-session`，仅在 `code == 0` 且 `data.valid` 为真时分派工具。会话或角色变化后清空上轮输入。子工作流将主意图的 `action`、`params` 和原文 `query` 交给 `POST /api/junqin/internal/dify/execute` 复核。成功读取 `data.answer`，业务错误显示 `message`，无有效回执时提示核对工作台。副意图按角色筛选并列出，等待用户单独办理。投诉摘要由后端直接调用 M4-03，使用 Dify 的 `data.outputs`，该流程无需回调网关。

## 连接后端

从 M0-05 和 M4-03 各自的「访问 API」页面获取应用级密钥。在仓库根目录的本机 `.env` 配置后重启俊钦服务。根目录配置优先，兼容 `backend/junqin_service/.env`。

```dotenv
DIFY_BASE_URL=http://localhost:80
DIFY_API_KEY_JUNQIN=
DIFY_SUMMARY_API_KEY=
```

`DIFY_API_KEY_JUNQIN` 对应主流程的 `/v1/chat-messages`（兼容旧变量 `DIFY_CHAT_API_KEY`），`DIFY_SUMMARY_API_KEY` 对应摘要的 `/v1/workflows/run`。仅允许可信人员查看运行日志和短期登录令牌。勿在网页、DSL 或提交中保存凭据。

## 联调验收

- 未登录时应引导登录。登录后通过后端代理传入 `inputs.session_token` 与 `query`。连续对话沿用同一 `conversation_id`，切换身份后开启新对话。
- 张明宇输入「我的请假进度和成绩」，确认先返回请假记录、列出查询成绩待办。输入「我要请事假」，确认提示补充起止时间与事由。
- 林班主任输入「同意编号为 N 的请假」，将 N 替换为本班待审批单号。核对预览后单独回复「确认」，改分同样需要二次确认。回执缺失时先核对工作台，避免重复写入。
- 用「签证预约已改期，仍未收到新的预约单」测试 M4-03。摘要最多 120 字，分类限签证办理、院校申请、生活服务、其他。模型缺失或超时时由后端切换到本地规则摘要。
