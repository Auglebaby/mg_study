"""M0-10 告警应在事件发生时产生，并可通过接口确认。"""

from __future__ import annotations

from backend.lvqing_service.services.monitor_service import Monitor


def test_api_error_rate_triggers_after_minimum_sample(settings):
    settings.alert_min_requests = 2
    settings.alert_error_rate = 0.5
    monitor = Monitor(settings)

    monitor.record_request("GET", "/health", 200, 20)
    monitor.record_request("POST", "/api/lvqing/llm/invoke", 503, 10)

    alerts = monitor.alerts()
    assert len(alerts) == 1
    assert alerts[0]["rule"] == "api_error_rate"


def test_alert_read_rechecks_rate_after_last_success(settings):
    settings.alert_min_requests = 2
    settings.alert_error_rate = 0.5
    monitor = Monitor(settings)

    monitor.record_request("GET", "/api/lvqing/example", 503, 10)
    monitor.record_request("GET", "/api/lvqing/example", 200, 10)

    alerts = monitor.alerts()
    assert [alert["rule"] for alert in alerts] == ["api_error_rate"]
    assert len(monitor.alerts(include_acked=True)) == 1


def test_degraded_fallback_is_counted(settings):
    monitor = Monitor(settings)

    monitor.record_llm_event(
        {
            "type": "degraded",
            "scene": "m2_customer_service",
            "model": "dify_customer_chatflow",
            "fallback": "local_rag",
        }
    )

    llm = monitor.metrics()["llm"]
    assert llm["degraded_count"] == 1
    assert llm["calls"] == 0


def test_slow_success_triggers_latency_alert(settings):
    settings.alert_min_requests = 2
    settings.alert_p95_latency_ms = 100
    monitor = Monitor(settings)

    monitor.record_request("GET", "/health", 200, 150)
    monitor.record_request("GET", "/health", 200, 200)

    assert [alert["rule"] for alert in monitor.alerts()] == ["api_p95_latency"]


def test_rate_limit_triggers_alert(settings):
    monitor = Monitor(settings)

    for _ in range(3):
        monitor.record_llm_event({"type": "rate_limited"})

    assert [alert["rule"] for alert in monitor.alerts()] == ["llm_rate_limited"]


def test_llm_failure_alert_can_be_acknowledged(client, app, settings):
    settings.alert_llm_min_calls = 2
    settings.alert_llm_failure_rate = 0.5
    monitor = app.state.monitor

    monitor.record_llm_event({"type": "call", "scene": "chat", "success": True})
    monitor.record_llm_event({"type": "call", "scene": "chat", "success": False})

    response = client.get("/api/lvqing/monitor/alerts")
    assert response.status_code == 200
    alerts = response.json()["data"]["alerts"]
    assert len(alerts) == 1
    assert alerts[0]["rule"] == "llm_failure_rate"

    alert_id = alerts[0]["id"]
    ack = client.post(f"/api/lvqing/monitor/alerts/{alert_id}/ack")
    assert ack.status_code == 200
    assert ack.json()["data"] == {"alert_id": alert_id, "acked": True}
    assert client.get("/api/lvqing/monitor/alerts").json()["data"]["alerts"] == []
    acked = client.get("/api/lvqing/monitor/alerts?include_acked=true").json()["data"]["alerts"]
    assert acked[0]["acked"] is True
