# 吕庆服务：单模型调用接口

本服务提供 `POST /api/lvqing/llm/invoke` 和 `GET /health`。`/invoke` 将请求转发到吕庆的 Dify Chatflow；模型选择、备用模型和失败提示都由 Dify 工作流负责。

## 1. 配置

在本目录 `.env` 中配置 Dify 应用 API：

```dotenv
DIFY_API_BASE_URL=http://192.168.2.137/v1
DIFY_APP_API_KEY=你的Dify应用API密钥
DIFY_API_TIMEOUT_SECONDS=60
```

可以复制 `.env.example` 后填入 Dify 应用 API 密钥。配置优先级是：系统环境变量、本目录 `.env`、仓库根目录 `.env`。密钥只保存在本地 `.env`，不要发到聊天或提交到 Git。

## 2. 启动

在 `backend/lvqing_service` 目录运行：

```powershell
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8003
```

## 3. 调用示例

请求地址为 `http://127.0.0.1:8003/api/lvqing/llm/invoke`：

```json
{
  "scene": "customer_service",
  "prompt": "你好，请介绍一下你们的服务。",
  "messages": [],
  "allow_fallback": true
}
```

成功时返回 `code=0`，`data` 包含 `reply`、`model_used="dify_chatflow"`、`is_fallback=null` 和 Dify 的 `conversation_id`。Dify Chatflow API 不说明最终走了主模型还是备用模型，因此 `is_fallback` 为 `null`。接口会从答案里移除 DeepSeek 的 `<think>` 推理标签和 Dify 推理标记；`allow_fallback` 字段保留团队请求结构兼容性，Python 不据此做模型切换。

请求中的 `prompt` 和 `messages` 会转换成 Dify 的 `query` 字段；`user_id`、`conversation_id` 可选，用于关联 Dify 用户和会话。Dify 官方聊天接口要求应用 API Key，并支持阻塞式响应；此服务使用阻塞模式并设置 60 秒超时。
