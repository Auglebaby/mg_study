# M0-06 模型调用与 Dify 降级 —— 使用说明

> 版本：2026-12-18 初版。吕庆负责；接口端口 8003。
> 作用：团队通过统一接口调用吕庆的 Dify Chatflow。

## 0. 现在是什么状态

- 已完成：`POST /api/lvqing/llm/invoke`、Dify 主模型异常转备用模型及备用异常固定提示的工作流配置、密钥从本地 `.env` 读取、统一响应与超时处理。
- 已验证：用户修正本地 Key 为合法 ASCII 后，服务已在 Conda `s_py311` 重启；`/api/lvqing/health` 返回 `code=0`、数据库正常。真实接口主模型调用返回 `code=0` 和 `LQ02_PRIMARY_OK`，Dify 日志为 SUCCESS（3.61 秒）。Edge 中备用模型节点单独试跑成功（1.059 秒、66 tokens）；主模型异常分支确实连到备用节点。
- 尚未验证（LQ-02 暂缓）：没有人为制造主模型故障，因此还不能证明一次真实请求自动经过异常分支并由备用模型回答；备用模型失败后的固定提示也未做故障注入。当前共享 Dify Workspace 只有已配置的真实模型，没有工作流级的可控故障注入；改供应商凭证会影响其他工作流，所以没有改共享凭证。已恢复 M0-06 主模型为 `deepseek-v4-flash`，LQ-02 自动切换端到端验证待隔离注入条件具备后再做。Dify 不向本接口返回实际使用的模型时，`is_fallback` 为 `null`。
- 部署核对：本地 Key 对应 Edge 当前打开的 M0-06 应用（真实调用已出现在该应用日志中）。已发布图中主模型为 DeepSeek `deepseek-v4-flash`，备用节点为 Tongyi `deepseek-v4.1-flash`；与仓库导出稿的模型节点配置一致。
- Mock 边界：本接口始终请求 Dify；测试中的模拟服务只用于离线检查，不代表真实模型可用。

## 1. 文件在哪

| 内容 | 路径（相对仓库根） |
| --- | --- |
| FastAPI 入口与路由 | `backend/lvqing_service/main.py`、`backend/lvqing_service/routers/llm.py` |
| Dify 请求与响应处理 | `backend/lvqing_service/services/dify_service.py` |
| 配置与请求字段 | `backend/lvqing_service/config.py`、`backend/lvqing_service/schemas/__init__.py` |
| 依赖和配置示例 | `backend/lvqing_service/requirements.txt`、`backend/lvqing_service/.env.example` |
| 工作流导出 | `dify/lvqing/M0-06_model_fallback.yml` |
| 测试与开发说明 | `backend/lvqing_service/tests/test_smoke.py`、`backend/lvqing_service/README.md` |

## 2. 怎么跑起来

以下命令均在仓库根目录 `D:\PythonProject\liuxue_study` 执行。先在 PowerShell 中激活项目 Python 3.11 环境，确认提示符显示 `(s_py311)`。

```powershell
python -m pip install -r backend/lvqing_service/requirements.txt
python -m uvicorn backend.lvqing_service.main:app --host 127.0.0.1 --port 8003
```

本地 `backend/lvqing_service/.env` 至少填写 `DIFY_APP_API_KEY`。可从 `.env.example` 复制字段名，但不要把真实密钥写入 Git。默认 Dify 地址为 `http://192.168.2.137/v1`，可用 `DIFY_API_BASE_URL` 覆盖；`DIFY_API_TIMEOUT_SECONDS` 默认 60 秒。

另开一个 PowerShell 窗口检查服务：

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8003/health"
```

预期看到 `code=0`、`message=ok`。

## 3. 怎么用

请求字段：`scene` 为调用场景；`prompt` 为当前问题；`messages` 为可选历史消息数组；`user_id`、`conversation_id` 为可选会话标识；`allow_fallback` 为团队兼容字段，实际模型降级由 Dify 工作流处理。`prompt` 和 `messages` 至少提供一项。

```powershell
$body = '{"scene":"team_check","prompt":"Reply OK only.","messages":[],"allow_fallback":true}'
Invoke-RestMethod -Uri "http://127.0.0.1:8003/api/lvqing/llm/invoke" -Method Post -ContentType "application/json" -Body $body
```

成功响应示意（`conversation_id` 以实际 Dify 返回为准）：

```json
{"code":0,"message":"ok","data":{"reply":"OK","model_used":"dify_chatflow","is_fallback":null,"conversation_id":"...","scene":"team_check"}}
```

失败示例：`prompt` 为空且 `messages` 为空时，HTTP 400，响应的 `code=4001`。Dify 超时为 HTTP 504；密钥错误或应用不可用可能返回 HTTP 503；这两类错误响应的 `code=5000`，`data=null`。

## 4. 接真实环境

1. 在 Dify 中确认应用 API Key 和已发布的 Chatflow 可调用。
2. 在本地 `backend/lvqing_service/.env` 设置 `DIFY_API_BASE_URL`、`DIFY_APP_API_KEY`、`DIFY_API_TIMEOUT_SECONDS`。密钥用自己的真实值，文档里的占位符不可照抄。
3. 重新启动 8003 服务，用第 3 节的命令调用。返回 `code=0` 且 `reply` 有内容，说明 Python 到 Dify 的链路可用。
4. 主模型和备用模型的单独可调用性及异常分支连线已验证。要完成自动降级验收，仍需在隔离的测试工作流中制造主模型故障，确认备用回答；再单独制造备用模型故障，确认固定提示。不要为此临时改动共享已发布工作流。

## 5. 业务代码怎么调用

其他服务只请求吕庆接口，不需要持有 Dify Key。下面的 Python 代码从仓库根目录运行（使用已安装的 `httpx`）：

```python
import httpx

response = httpx.post(
    "http://127.0.0.1:8003/api/lvqing/llm/invoke",
    json={"scene": "team_check", "prompt": "Reply OK only.", "messages": []},
    timeout=65,
)
response.raise_for_status()
reply = response.json()["data"]["reply"]
print(reply)
```

调用方按团队约定支持 `MOCK_BASE_SERVICES=true`；只有团队服务未连通时才在调用方使用 Mock，并记录 `[MOCK]` 日志。

## 6. 常见问题

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| 启动时报缺少 Python 包 | 未安装服务依赖或进入了错误的环境 | 激活 `s_py311`，执行第 2 节安装命令 |
| HTTP 503，提示 Dify 配置未就绪 | Key 无效、Dify 地址不对或应用不可用 | 检查本地 `.env` 与 Dify App API 页面，重启服务；不要把 Key 发到聊天里 |
| HTTP 504 | Dify 在设定时间内没有返回 | 检查 Dify 状态和模型节点耗时，再调整超时 |
| HTTP 503，提示密钥必须为 ASCII | `.env` 中密钥包含中文或非 ASCII 字符 | 在本地 `.env` 中重新粘贴 Dify App API Key，不要带说明文字、中文标点或占位符；重启后再调用 |
| `reply` 中没有 `<think>` | 接口会清理推理标签 | 这是给团队调用方的正常输出 |

## 7. 行为边界

- Python 负责转发、超时、错误格式和推理标签清理；主备模型切换与最终固定提示在 Dify 工作流内。
- `model_used=dify_chatflow` 表示调用了工作流，不表示具体模型；`is_fallback=null` 表示工作流未提供可核实的降级状态。
- 不在代码、文档、Git 提交中放真实 API Key。备用模型已改为 `deepseek-v4.1-flash`（通义供应商），与主模型 `deepseek-v4-flash`（DeepSeek 供应商）不同模型、不同供应商；但 Dify 实例整体不可用时仍无法回答。
- 本地导出稿 `dify/lvqing/M0-06_model_fallback.yml` 与本次核对的已发布 M0-06 模型节点配置一致。此次未修改或重新发布 Dify 工作流。

## 8. 验收清单

- [x] 服务能启动，健康检查返回统一格式（此前本机实测）。
- [x] 真实 Dify 调用返回 `code=0` 和可见的 `OK`（此前本机实测）。
- [x] `.env` 被 Git 忽略，代码从本地配置读取密钥。
- [x] Conda `s_py311` 环境下完整服务回归 80 项通过。
- [x] 真实主模型请求成功；备用模型节点独立试跑成功；已确认主模型异常分支连到备用节点。
- [ ] 主模型故障后自动切换至备用模型的端到端运行时验证。
- [ ] 备用模型故障返回固定提示的运行时验证。

## 9. 改动后如何回归

在仓库根目录运行：

```powershell
python -m compileall -q backend/lvqing_service
python -m pytest backend/lvqing_service/tests -q
```

修改 `config.py`、`dify_service.py`、`routers/llm.py` 或 Dify 工作流后，重跑第 3 节真实请求，并重新验证工作流失败分支。
