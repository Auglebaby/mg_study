# 远帆留学服务 Demo

[网页工作台](http://127.0.0.1:8000/junqin_web/) · [公众号模拟器](http://127.0.0.1:8000/wechat_app/) · [H5 请假中心](http://127.0.0.1:8000/wechat_app/h5/?view=leave) · [接口文档](http://127.0.0.1:8001/docs) · [Dify 导入步骤](../../dify/junqin/README.md)

## 本地启动

使用 Python 3.11+ 和 MySQL 8.0。在本目录打开 PowerShell，使用已有虚拟环境或新建一个。

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt -r ../gateway/requirements.txt
```

根目录本地 `.env` 优先，兼容本目录 `.env`。数据库使用 `MYSQL_HOST/PORT/DATABASE/USER/PASSWORD`，兼容 `DB_HOST/PORT/NAME/USER/PASSWORD`。启用本机演示时设置 `DEMO_ENABLED=true`、`DEMO_PASSWORD` 和六位 `SMS_TEST_CODE`。请勿将快捷登录和固定验证码暴露在公网。

```powershell
.venv/Scripts/python.exe init_db.py
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m uvicorn main:app --reload --port 8001
# 在本目录另开终端启动网关
.venv/Scripts/python.exe ../gateway/main.py
```

- 初始化空库依次执行 `docs/db_init.sql`、`docs/db_seed.sql`、`sql/01_junqin_patch.sql`、`sql/02_junqin_seed.sql`。已有完整基线且有用户时仅执行增量。脚本需要 DDL、创建过程及读写权限。设置了 `DEMO_PASSWORD` 会同步七个团队演示账号的密码哈希。仅用于本地开发，`--rebuild` 会清空本机 `education_service`，执行前请备份。
- 35 张团队表加 4 张本地表。独立重放两份增量 SQL 会保留业务进度、密码和通道配置。测试使用随机创建的 `jq_test_*` 临时库，结束后移除。
- 快捷身份为张明宇 `stu_zhangmingyu`、陈顾问 `sales_chen`、林班主任 `teacher_lin`、张经理 `manager_zhang`、系统管理员 `admin`。另可用 `stu_lixinyi`、`stu_wanghaoyu` 登录。验证码 5 分钟内一次有效，业务请求使用 `X-Session-Token`。
- `GET /api/junqin/auth/options` 仅公开演示开关。`POST /api/junqin/auth/verify-context` 供[共享客户端](../shared/README.md)校验身份与动作。学生摘要仅含最近更新的申请阶段和未来七天未完成的个人及通用截止事项数。`include_profile=false` 可跳过摘要查询。
- 本地助手按登录会话暂存后续查询主题，回复「继续」查询下一项，回复「取消」清除本地队列和聊天预览。队列存于单进程内存，重启后清空。
- `GET /health` 检查本服务，网关同路径聚合六个上游。业务路径为 `/api/junqin/*`，JSON 返回 `{code,message,data}`，成功码 0，输入或状态错误 4001，鉴权或审计驳回 4003，服务异常 5000。微信验签和回执按平台协议返回纯文本，OAuth 成功后重定向。

## 答辩演示顺序

1. 张明宇提交一张请假单。林班主任从「学生业务综管」审批，或在未绑定对话应用时向助手输入「同意请假 #单号」再单独发送「确认」。张明宇从铃铛或公众号消息查看结果并销假。待审单另可撤销。
2. 张明宇提交签证问题、预览分类并补充材料。林班主任接单、回填方案、结案。张明宇可在解决或结案后评价一次。列表的摘要来源区分 Dify 和本地规则。
3. 林班主任录入成绩，修改时填写原因。确认卡与当前会话、记录、版本和修改内容绑定，5 分钟内仅最新预览有效。审批和改分可在 `ai_audit_log` 查到审计记录。
4. 管理员打开「系统集成」，点「立即扫库」。林班主任从铃铛查看「我的待办」。已处理的业务自动结束待办。默认 300 秒扫描一次，冷却期 60 分钟。若自动扫描已先行提醒，再次手动扫描显示 0 属于预期。设置 `SCAN_INTERVAL=0` 可仅保留手动扫描。第二次超期催办转交同部门负责人，无负责人时由管理员接收。
5. 将 OA 调为「模拟报错」，触发同步或审批通过一张新假单。首次调用和三次退避重试均失败后出现差异。恢复正常再点「对账补偿」，同一条流水显示成功、已匹配。创建业务可传 `idempotency_key`，同一身份和类型的重复请求返回原记录。手动同步的重复键按通道去重。

## 接口与接入约定

- 五种身份按数据库复核。学生仅本人，班主任按名下学生或指派记录，普通员工仅指派工单，部门经理按班主任所在组织查看并处理二级升级工单。管理员可管理全部记录。学生端新申请须以学生本人提交。改分仅开放给班主任和管理员。
- `MOCK_BASE_SERVICES=true` 时打印 `[MOCK]`，本地规则审计写入 `ai_audit_log`，通知写入 `notification_log`，扫库维护 `todo_item`。微信、短信和邮件通过适配器投递。未设置该变量时兼容旧开关 `INTEGRATION_DEPENDENCY_MODE`。
- `MOCK_BASE_SERVICES=false` 时调用 `junjie:8005/api/junjie/audit/check`，要求独立模型批准并提供日志编号。未获批准时中止写入。通知在业务提交后由后台线程通过 `wenhao:8004/api/wenhao/notify/send` 投递，携带幂等键。可通过 `AUDIT_URL`、`NOTIFICATION_URL` 指定地址。联调模式不直接写上述三张团队表。
- `GET /api/junqin/integration/logs` 可查每次同步。外部 CRM、教务、OA 可在连接器表配置 `mode=REMOTE_HTTP` 和 `base_url`。使用 `auth_type=bearer` 时，在本机 `CONNECTOR_TOKENS` 中以 JSON 对象按通道编码提供令牌。默认使用模拟通道。
- 见 [Dify 导入指南](../../dify/junqin/README.md)。对话和摘要缺少配置时使用本地逻辑。远端调用超时后请先核对记录，避免重复提交。可通过 `AUDIT_MOCK_USE_DIFY` 和 `DIFY_AUDIT_API_KEY` 接入独立审计工作流，输入 `content`，输出 `decision`。
- 微信测试号需将 `WECHAT_MODE` 改为 `WECHAT_SANDBOX`，在本机填写 `WECHAT_APP_ID`、`WECHAT_APP_SECRET`、`WECHAT_TOKEN` 和 HTTPS 站点根地址 `WECHAT_PUBLIC_URL`。验签地址为 `/api/junqin/wechat/callback`。从公众号模拟器的账号菜单发起 OAuth，回调为 `/api/junqin/wechat/oauth/callback`。模板消息使用 `WECHAT_TEMPLATE_ID` 及字段 `title`、`content`，无模板时走客服文本。H5 菜单可指向 `/wechat_app/h5/?view=leave`、`?view=feedback` 或 `?view=scores`，通知附加 `&id=记录编号`。本地模拟无需微信配置。
