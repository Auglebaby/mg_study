# 俊钦 Dify 接入

原有五份办理与摘要应用使用 DSL 0.7.0；另新增独立的企业对话工作流 `M3-08_enterprise_chat.yml`，只生成自然回复，不执行办理。先启动俊钦服务（8001）和网关（8000），在[工作台](http://localhost:8000/junqin_web/)确认测试账号能登录。Dify 容器须能访问网关回调地址：同机 Docker 默认用 `http://host.docker.internal:8000/api/junqin/`；若接入局域网远程 Dify 服务器（如团队共享实例），须在仓库根目录 `.env` 设置 `GATEWAY_HOST=0.0.0.0` 并重启网关，将 4 个 HTTP 回调节点（`5003`/`1003`/`2004`/`3004`）中的 `host.docker.internal:8000` 替换为本机局域网网关地址（`http://<本机局域网IP>:8000`），同时确保 Dify 服务端 SSRF 策略与本机防火墙放行对应网段与 `8000` 端口。工作台和 H5 链接应指向用户浏览器可达的网关地址。

## 导入顺序

在 Dify 工作室（本机 Docker 为 [http://localhost:80/apps](http://localhost:80/apps)，局域网共享实例用实际服务器地址）逐个导入。模型、工作流工具由工作区授权，导入文件不含密钥。

| 文件 | 发布前操作 |
| --- | --- |
| `M0-05_auth_verify_tool.yml` | 测试有效和失效会话，发布为工作流工具 `junqin_auth_verify`，可与 M4-03 同时导入。 |
| `M4-03_complaint_summary_workflow.yml` | 选择支持 JSON 输出的模型，测试 `content`，核对输出 `summary` 和 `category`，发布为 Workflow。 |
| `M4-01_student_workflow.yml` | 选择模型，发布为工作流，再发布为工具 `junqin_student`。 |
| `M3-08_enterprise_workflow.yml` | 选择模型，发布为工作流，再发布为工具 `junqin_enterprise`。 |
| `M3-08_enterprise_chat.yml` | 独立的纯文本自然对话应用，选择模型、检查提示词与 `query` / `history_json` / `assistant_scope` 输入后发布；不绑定业务工具，也不加入旧主流程。 |
| `M0-05_pre_auth_router.yml` | 重新绑定上面两个工具，检查变量映射后发布 Chatflow。 |

## 各组接入鉴权

泽楠、吕庆、文浩、俊杰、齐镁可单独挂载 `junqin_auth_verify`。将后端传入的 `session_token` 直接绑定到工具，禁止填入模型提示词。按需设置 `required_permission`（如 `leave.approve`，留空仅校验登录）和 `include_profile`（默认 `true`，无需摘要时选 `false`）。工具请求 `POST /api/junqin/auth/verify-context`。

仅当字符串 `authorized` 等于 `"true"` 才继续。成功时读取 `user_id`、`student_id`、`role_code`、`real_name`、`permissions_json`（动作码数组）、`basic_profile_json`、`profile_summary_json`。失败时仅展示 `fallback_message`，不向模型传递档案。业务服务仍须重新校验权限与数据归属。

## 主流程与子工具映射

主流程中 `provider_id` 尾号为 `0002`、`0003` 的工具为占位值，分别对应学生和企业工作流。导入后重新选择本工作区同名工具。若需要重建工具节点，保留原分支，将下游解析节点的 `raw` 绑定到新工具的 `text` 输出。两个工具均返回 `answer`、`intent_queue`、`active_slot`、`preview_action`，输入映射相同。

| 参数 | 来源 | 用途 |
| --- | --- | --- |
| `query` | `sys.query` | 当轮原文 |
| `session_token` | `conversation.session_token` | 回调时作为 `X-Session-Token`，勿传入模型提示 |
| `role_code` | `conversation.role_code` | 限定可选动作 |
| `permissions_json` | `conversation.permissions_json` | 每轮按最新动作码裁剪提示词和待办 |
| `intent_queue` | `conversation.intent_queue` | 副意图 JSON 数组，回复「继续」按序处理 |
| `active_slot` | `conversation.active_slot` | 当前动作、已填字段、缺项与轮次 |
| `preview_action` | `conversation.preview_action` | 记录待办动作，是否可确认由后端会话中的最新预览决定 |

主流程每轮调用 `POST /api/junqin/internal/dify/verify-session`，校验身份与对话权限，刷新 `basic_profile_json` 与 `permissions_json`。会话或角色变化后清空队列、槽位和待确认动作。明确查询及「确认」「取消」「继续」跳过模型。写操作置信度低于 0.75 时先澄清，连续三轮缺项时转到 H5 表单。取消或切换话题会清空槽位。

子工作流将 `action`、`params` 和原文 `query` 交给 `POST /api/junqin/internal/dify/execute` 复核。成功读取 `data.answer`，业务错误显示 `message`，无有效回执时提示核对工作台。投诉摘要由后端直接调用 M4-03，使用 Dify 的 `data.outputs`，该流程无需回调网关。

## M4-01 学生服务

学生工作流仍使用上表七个输入和四个输出。2007 生成北京时间、星期和未来七天对照表。2002 提取主副意图和参数，2003 对问候、感谢和能力咨询直接返回 `chat.reply`，不调用 2004。查询和写操作仍交给原有回调。仓库不保存远端模型及内网网关地址。

- 「我腿受伤了，明天请一天病假去医院看骨科」应直接预览病假。一天或全天为 09:00–18:00，上午为 09:00–12:00，下午为 14:00–18:00。「周五」取含今天在内最近的周五，「下周五」取下个自然周的周五。仅给日期时补问时段。
- 预览后可依次说「改成上午」「改成后天」「事由改成复查」。每次核对新卡片，五分钟内单独发「确认提交」「确认执行」「确认」之一，或发「取消操作」放弃。只有确认并通过业务审计后才提交申请、通知班主任。
- 工单保留 `content`，可带 `ticket_type`（`complaint`、`suggestion`、`consult`）。撤销、销假、补充、评价可以省略 `id`。明确最近时带 `latest: true`。服务端按本人和可办状态选单，有多条且未指定最近时先回复编号。成绩可按 `course_name`、`semester`、`keyword` 组合查询。

## M3-08 员工综管

3007 生成北京时间和未来七天对照表，按当前身份裁剪动作。3002 只接收可见能力和当前槽位。3003 直接返回闲聊的 `reply`，保留追问或预览，不经过 3004。员工只看本人负责的工单，经理只能跟进所管部门二级升级的工单。查询和写操作由后端复核权限。

| 试用语句 | 预期处理 |
| --- | --- |
| 查看张明宇已通过的请假、查已升级工单、查张明宇的商业统计成绩 | 按姓名、状态、关键词、升级标记、课程或学期组合查询，显示总数和最多 8 条 |
| 同意张明宇的请假 → 改为驳回，原因是材料不齐 | 仅待审单可选。驳回必填意见，改稿后重新核对 |
| 解决张明宇的班车工单，方案是已补班 | 仅选可转为已解决的工单，解决必填方案 |
| 给张明宇录入历史成绩，学期2027-1，85分 → 分数调到90 | 重名先按学号核对学生编号。改稿保留原学生 |
| 把张明宇的商业统计成绩改成89分，原因是复核 | 多条先按课程、学期、当前分核对成绩记录编号 |

多条候选回复列表中的 `#编号`。仅请假审批和工单跟进接受明确指定最近一条的 `latest: true`。预览中修改只透传原动作与变更字段，附 `preview: true`，旧版本失效。五分钟内单独回复「确认」「确认提交」「确认执行」或「取消」「取消操作」「取消提交」「取消本次操作」。本轮升级只在本机验证，远端需另行发布验收。

## 同步和回滚现有工作流

适用于 Dify 1.20.0 已绑定模型和回调的应用。先核对工作室中目标 **Workflow 的 App ID** 和未发布草稿，保存他人的待发布修改后再协调操作。请勿使用工具 ID、路由 App ID 或应用 API Key。脚本不新建应用、不重绑工具、不修改本地 DSL。

在仓库根目录 PowerShell 中运行。将占位符替换为本机实际值，凭据由安全渠道注入进程环境。设置 `DIFY_CONSOLE_TOKEN`，或在未提供令牌时设置 `DIFY_CONSOLE_EMAIL` 和 `DIFY_CONSOLE_PASSWORD`。普通会话若要求 CSRF 校验，还需同一会话的 `DIFY_CONSOLE_CSRF_TOKEN`。管理员令牌按需配 `DIFY_WORKSPACE_ID`。脚本不加载 `.env`，地址可从环境变量 `DIFY_BASE_URL` 回退读取。默认验证证书，仅自签名测试实例可加 `--insecure`。

```powershell
$env:DIFY_CONSOLE_URL = 'https://<Dify-host>'
$id = '<学生工作流 UUID>'
$tool = 'backend/junqin_service/scripts/sync_dify_workflow.py'
python $tool --app-id $id --dry-run
python $tool --app-id $id --backup-only
```

`--dry-run` 读取远端草稿并校验，同时只读检查已发布工具是否存在及其 `synced` 状态，不保存草稿、不发布、不写备份。`--backup-only` 导出 DSL 和草稿。省略 `--workflow` 默认使用 `m4-01`。员工应用在每条命令中指定 `--workflow m3-08`，自动加载员工 DSL。可选 `--dsl <路径>` 覆盖同组 DSL。确认预检通过、草稿可覆盖后再执行对应的同步命令。

```powershell
python $tool --app-id $id --sync
```

`--sync` 和 `--rollback` 在工作流发布成功后会自动刷新同一应用的 Workflow Tool 快照。刷新保留远端工具 ID、名称、标签、图标、说明、标签列表和隐私策略，并按七个输入重建参数。若应用尚未发布为工具，会提示跳过，不影响工作流发布。控制台更新后会重新读取并核对同步状态。

如果工作流已经发布，只需单独刷新工具快照，可运行 `--sync-tool-only`。该模式先读取并校验远端草稿契约，再更新工具，不改写草稿、不发布工作流、不写备份；要求应用已有已发布的 Workflow Tool。

```powershell
python $tool --app-id $id --sync-tool-only
```

员工应用预检和备份可单独执行。下方两条注释命令分别用于发布和恢复，按需选择一条，替换占位符后再去掉注释。

```powershell
$staff = '<员工工作流 UUID>'
python $tool --workflow m3-08 --app-id $staff --dry-run
python $tool --workflow m3-08 --app-id $staff --backup-only
# python $tool --workflow m3-08 --app-id $staff --sync
# python $tool --workflow m3-08 --app-id $staff --sync-tool-only
# python $tool --workflow m3-08 --app-id $staff --rollback 'tmp/dify_backups/<员工应用及时间戳>.draft.json'
```

同步和回滚都先在 `tmp/dify_backups/` 生成同名 `.yml`、`.draft.json`，仅在本机受限保存。同步沿用远端模型、回调（学生 2002、2004，员工 3002、3004）。校验同组 11 个节点、七入与两组四出后，携带草稿 hash 保存，再读取并比对 hash 才发布。员工版本标记为 `M3-08 sync` 或 `M3-08 rollback`。控制台请求禁用环境代理。保存成功但发布失败时线上仍可能是旧版。

如需回滚，选择目标操作**之前**打印的同一应用草稿路径。回滚会重新发布备份时的草稿，可能包含当时尚未上线的编辑。不会恢复历史环境变量。执行后在原路由验证问候、查询、请假预览及取消。

```powershell
python $tool --app-id $id --rollback 'tmp/dify_backups/<同一应用及时间戳>.draft.json'
```

## 连接后端

从 M0-05 和 M4-03 各自的「访问 API」页面获取应用级密钥。在仓库根目录的本机 `.env` 配置后重启俊钦服务。根目录配置优先，兼容 `backend/junqin_service/.env`。

```dotenv
DIFY_BASE_URL=http://localhost:80
DIFY_API_KEY_JUNQIN=
DIFY_ASSISTANT_API_KEY=
DIFY_VERIFY_TLS=true
ASSISTANT_TIMEOUT_SECONDS=20
DIFY_SUMMARY_API_KEY=
DIFY_TIMEOUT=20
```

`DIFY_API_KEY_JUNQIN` 对应主流程的 `/v1/chat-messages`（兼容旧变量 `DIFY_CHAT_API_KEY`）；`DIFY_ASSISTANT_API_KEY` 只对应独立自然对话工作流的 `/v1/workflows/run`，由后端调用，不返回浏览器。`DIFY_SUMMARY_API_KEY` 对应摘要工作流；接入真实远程大模型时建议将 `DIFY_TIMEOUT` 设为 `20`（`.env.example` 缺省 `4` 秒用于本地未配模型时快速降级）。`DIFY_VERIFY_TLS` 默认 `true`，只在明确受控的本机自签证书联调环境临时设置；`ASSISTANT_TIMEOUT_SECONDS` 默认 20 秒且不超过 45 秒。仅允许可信人员查看运行日志和短期登录令牌。勿在网页、DSL 或提交中保存凭据。

## 联调验收

- 未登录时应引导登录。登录后通过后端代理传入 `inputs.session_token` 与 `query`。连续对话沿用同一 `conversation_id`，切换身份后开启新对话。
- 张明宇输入「我的请假进度和成绩」，确认先返回请假记录，再回复「继续」查询成绩。输入「我要请事假」，确认提示补充起止时间与事由。连续三轮缺项后检查 H5 请假链接。
- 林班主任输入「同意编号为 N 的请假」，将 N 替换为本班待审批单号。核对预览后单独回复「确认」，改分同样需要二次确认。回执缺失时先核对工作台，避免重复写入。
- 用「签证预约已改期，仍未收到新的预约单」测试 M4-03。摘要最多 120 字，分类限签证办理、院校申请、生活服务、其他。模型缺失或超时时由后端切换到本地规则摘要。
- 自然对话：工作台问「你好，今天有点累」应显示「企业对话助手 · AI 自然回复」，回复简短自然；接着问「你还记得我刚才说今天怎么样吗？」应引用前面的疲惫。点「清空会话」后再问同样问题，应明确没有旧上下文，不得引用前一对话。问「公司有班车吗？」不得编造公司具体政策；问「教务与学生服务部的负责人是谁？」应仍显示「真实组织目录 · 数据库查询」。
- 自然对话失败：未配置专用密钥、上游不可用、超时或输出不符合 `{"mode":"chat|enterprise","reply":"..."}` 严格契约时，页面应显示「AI 暂不可用 · 本地说明」，不显示模型半截文本。办理中的工单、请假、成绩、待确认操作仍走原流程；自然对话不创建审批、工单、通知或审计写入。实测记录见 [M3-08 企业助手自然对话与短期上下文使用说明](../../docs/模块功能使用说明/M3-08_企业助手自然对话与短期上下文_使用说明.md)。
