# 吕庆 M0-06：Dify 模型降级工作流

## 当前 Dify 工作流

工作流在团队 Dify 的 Chatflow 应用 **M0-06 模型降级基类** 中配置。2026-12-21 用户修正本地 Key 后，服务已在 Conda `s_py311` 重启；真实主模型调用成功并出现在该应用 Dify 日志中。Edge 中备用模型节点单独试跑也成功，自动故障切换仍待端到端故障注入。

```text
开始 → 主模型（DeepSeek / deepseek-v4-flash） ─ 成功 → 直接回复（LLM / text）
                         └ 失败 → 备用模型（Tongyi / deepseek-v4.1-flash）
                                      └ 输出 → 备用模型回复（备用模型 / text）
```

- 主模型的异常处理设为 **异常分支**，连接备用模型。
- 备用模型的用户提示词绑定 `用户输入 / query`，与主模型使用同一个用户问题。
- 备用模型的异常处理设为 **默认值**，默认 `text` 输出为：`抱歉，智能服务暂时不可用，请稍后重试或联系工作人员。`
- 备用回复节点读取 `备用模型 / text`，因此备用调用成功时返回模型结果，失败时返回上面的固定提示。
- 仓库导出稿中的主模型 provider 为 DeepSeek，备用模型 provider 为 Tongyi，能覆盖主供应商故障；需在团队 Dify 实例确认 Tongyi 供应商凭证已配置并发布对应工作流。密钥只保存在 Dify，不写入本目录或 Git。

## 验证状态

- 已在本地 FastAPI 接口真实调用主模型，返回 `LQ02_PRIMARY_OK`，对应 Dify 运行日志状态为 SUCCESS。
- 已单独运行备用模型节点，状态成功（1.059 秒、66 tokens）；节点输入元数据确认备用模型是 Tongyi provider 的 `deepseek-v4.1-flash`。
- 已核对主模型失败连到备用模型、备用模型连到回复节点，备用模型失败设置为固定提示。
- LQ-02 暂缓：当前共享 Dify Workspace 没有工作流级可控故障注入；更改供应商凭证会影响其他工作流，因此没有改共享配置。主模型已恢复为 `deepseek-v4-flash`。自动降级路径和备用模型失败固定提示尚未完成端到端故障注入验证，待隔离注入条件具备后继续。

## 导出工作流

已从 Dify 导出的 `.ifpkg` 应用包中提取 `app.yaml`，保存为 `dify/lvqing/M0-06_model_fallback.yml`。导出内容包含模型节点、异常分支、默认固定提示和回复连接；未发现 API Key 字段。

## Python 单模型接口

`POST /api/lvqing/llm/invoke` 现在作为转发接口调用本 Dify Chatflow。Python 不切换模型；备用选择与固定兜底仍由 Dify 工作流处理。服务端需要在本地 `.env` 配置 `DIFY_APP_API_KEY`，调用方不需要拿到 Dify 密钥。
