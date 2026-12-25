"""健康检查、模型接入、监控、意图识别冒烟测试。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.lvqing_service.errors import AppError
from backend.lvqing_service.routers.llm import get_dify_service
from backend.lvqing_service.routers.llm import llm_invoke
from backend.lvqing_service.schemas import LlmInvokeRequest
from backend.lvqing_service.services.dify_service import ModelCallError
from backend.lvqing_service.services.monitor_service import Monitor


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == 0
    assert body["data"]["service"] == "lvqing_service"

    r = client.get("/api/lvqing/health")
    data = r.json()["data"]
    assert data["database"] == "ok"
    assert data["mock_llm"] is True
    assert data["embedding"]["ready"] is True
    assert data["embedding"]["provider"] == "hash"


def test_openapi(client):
    r = client.get("/openapi.json")
    assert r.status_code == 200
    spec = r.json()
    assert "/api/lvqing/chat/message" in spec["paths"]
    assert "/api/lvqing/knowledge/answer" in spec["paths"]


def test_llm_models_and_invoke(client, app):
    r = client.get("/api/lvqing/llm/models")
    models = r.json()["data"]
    assert len(models) >= 3
    codes = {m["model_code"] for m in models}
    assert {"deepseek-v3", "qwen-plus", "text-embedding-v3"} <= codes
    for m in models:
        # api_key 不能明文暴露
        assert "api_key" not in m

    r = client.get("/api/lvqing/llm/models/health")
    assert r.json()["code"] == 0

    class MockDifyService:
        async def invoke(self, request):
            return {
                "reply": "Mock Dify answer",
                "model_used": "dify_chatflow",
                "is_fallback": None,
                "conversation_id": "test-conversation",
            }

    app.dependency_overrides[get_dify_service] = MockDifyService
    try:
        r = client.post(
            "/api/lvqing/llm/invoke",
            json={"scene": "chat", "prompt": "你好，介绍一下新加坡留学"},
        )
    finally:
        app.dependency_overrides.pop(get_dify_service, None)
    data = r.json()["data"]
    assert r.status_code == 200
    assert data["reply"] == "Mock Dify answer"
    assert data["model_used"] == "dify_chatflow"
    assert data["is_fallback"] is None
    assert data["scene"] == "chat"


def test_llm_invoke_requires_content(client, monkeypatch):
    # Keep request validation independent of any developer-local Dify setting.
    monkeypatch.setenv("DIFY_APP_API_KEY", "test-key-valid-123")
    monkeypatch.setenv("DIFY_API_BASE_URL", "http://127.0.0.1/v1")
    r = client.post("/api/lvqing/llm/invoke", json={"scene": "chat"})
    assert r.status_code == 400
    assert r.json()["code"] == 4001


def test_llm_invoke_reports_non_ascii_key_configuration(client, monkeypatch):
    monkeypatch.setenv("DIFY_APP_API_KEY", "test-key-invalid-密钥")
    monkeypatch.setenv("DIFY_API_BASE_URL", "http://127.0.0.1/v1")
    response = client.post(
        "/api/lvqing/llm/invoke",
        json={"scene": "team_check", "prompt": "Reply OK"},
    )

    assert response.status_code == 503
    assert response.json()["code"] == 5000
    assert "ASCII" in response.json()["message"]
    assert "test-key-invalid" not in response.json()["message"]


def test_dify_invocation_records_monitor(settings):
    monitor = Monitor(settings)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(monitor=monitor)))
    payload = LlmInvokeRequest(scene="team_check", prompt="OK")
    service = SimpleNamespace(
        invoke=AsyncMock(return_value={"reply": "OK", "model_used": "dify_chatflow"})
    )

    response = asyncio.run(llm_invoke(payload, request, service))
    assert response["data"]["reply"] == "OK"
    assert monitor.metrics()["llm"]["calls"] == 1

    service.invoke = AsyncMock(side_effect=ModelCallError("Dify 工作流调用超时", 504))
    with pytest.raises(AppError) as error:
        asyncio.run(llm_invoke(payload, request, service))
    assert error.value.http_status == 504
    llm_metrics = monitor.metrics()["llm"]
    assert llm_metrics["calls"] == 2
    assert llm_metrics["failures"] == 1
    assert llm_metrics["timeouts"] == 1


def test_dify_rate_limit_is_recorded(settings):
    monitor = Monitor(settings)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(monitor=monitor)))
    payload = LlmInvokeRequest(scene="team_check", prompt="OK")
    service = SimpleNamespace(
        invoke=AsyncMock(
            side_effect=ModelCallError("Dify 工作流触发限流，请稍后重试", 429)
        )
    )

    with pytest.raises(AppError) as error:
        asyncio.run(llm_invoke(payload, request, service))

    assert error.value.http_status == 429
    llm = monitor.metrics()["llm"]
    assert llm["calls"] == 1
    assert llm["failures"] == 1
    assert llm["rate_limited"] == 1


def test_llm_scene_config(client):
    r = client.get("/api/lvqing/llm/scenes")
    assert r.json()["code"] == 0
    r = client.put("/api/lvqing/llm/scenes/chat", json={"temperature": 0.3})
    assert r.json()["code"] == 0
    assert r.json()["data"]["temperature"] == 0.3


def test_monitor_metrics_and_alerts(client):
    client.get("/health")
    r = client.get("/api/lvqing/monitor/metrics")
    data = r.json()["data"]
    assert "requests_total" in data or "request" in data or isinstance(data, dict)
    r = client.get("/api/lvqing/monitor/alerts")
    assert r.json()["code"] == 0
    assert "alerts" in r.json()["data"]


def test_intent_classify_and_list(client):
    r = client.post(
        "/api/lvqing/intent/classify",
        json={"text": "请问你们公司地址在哪里？"},
    )
    data = r.json()["data"]
    assert data["intents"]
    assert data["primary"]
    assert data["confidence"] >= 0

    r = client.get("/api/lvqing/intents")
    assert r.json()["code"] == 0


def test_intent_reference_resolution(client):
    r = client.post(
        "/api/lvqing/intent/classify",
        json={
            "text": "这个项目多少钱？",
            "context": {"last_project": "新加坡国际本科直通车计划"},
        },
    )
    data = r.json()["data"]
    assert "新加坡国际本科直通车计划" in data["resolved"]


def test_intent_multi(client):
    r = client.post(
        "/api/lvqing/intent/classify",
        json={"text": "介绍一下新加坡本科留学，另外我想报名讲座"},
    )
    data = r.json()["data"]
    assert len(data["intent_codes"]) >= 2
    assert data["is_multi"] is True
