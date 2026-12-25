"""M2 客服 Dify 调用需进入 M0-10 指标。"""
from __future__ import annotations

import httpx
import pytest

from backend.lvqing_service.config import DifySettings
from backend.lvqing_service.services.customer_service_dify import (
    CustomerDifyError,
    CustomerServiceDify,
)
from backend.lvqing_service.services.monitor_service import Monitor


def test_customer_chatflow_success_is_recorded(settings):
    monitor = Monitor(settings)

    def respond(_request):
        return httpx.Response(
            200,
            json={"answer": "欢迎咨询。", "conversation_id": "c-1", "metadata": {}},
        )

    service = CustomerServiceDify(
        DifySettings("test-key", "http://dify/v1", 1),
        transport=httpx.MockTransport(respond),
        monitor=monitor,
    )
    result = service.invoke("你好", session_id="s-1")

    assert result["reply"] == "欢迎咨询。"
    llm = monitor.metrics()["llm"]
    assert llm["calls"] == 1
    assert llm["failures"] == 0
    assert llm["by_model"]["dify_customer_chatflow"]["calls"] == 1


def test_customer_chatflow_timeout_is_recorded(settings):
    monitor = Monitor(settings)

    def timeout(_request):
        raise httpx.ReadTimeout("timed out")

    service = CustomerServiceDify(
        DifySettings("test-key", "http://dify/v1", 1),
        transport=httpx.MockTransport(timeout),
        monitor=monitor,
    )

    with pytest.raises(CustomerDifyError, match="超时"):
        service.invoke("你好", session_id="s-2")

    llm = monitor.metrics()["llm"]
    assert llm["calls"] == 1
    assert llm["failures"] == 1
    assert llm["timeouts"] == 1
