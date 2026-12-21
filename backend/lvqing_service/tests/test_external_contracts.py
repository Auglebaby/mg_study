"""跨模块契约调用测试：通知请求必须带服务凭证头，且 target_url 使用站内相对路径。"""
from __future__ import annotations

from backend.lvqing_service.config import Settings
from backend.lvqing_service.services import external as external_module
from backend.lvqing_service.services.external import ExternalClients


class _FakeResp:
    def __init__(self, body):
        self._body = body

    def raise_for_status(self):
        return None

    def json(self):
        return self._body


def test_notify_send_uses_service_key_header_and_relative_target(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured.update({"url": url, "json": json, "headers": headers or {}})
        return _FakeResp({"code": 0, "message": "ok", "data": {"send_status": "sent", "retry_count": 0, "log_id": 7}})

    monkeypatch.setattr(external_module.httpx, "post", fake_post)

    settings = Settings(
        mock_base_services=False,
        wenhao_base_url="http://127.0.0.1:8004",
        wenhao_service_key="svc-key",
    )
    res = ExternalClients(settings).notify_send(
        user_id=1,
        notification_type="event_confirm",
        title="报名成功",
        content="您已成功报名。",
        related_type="event_registration",
        related_id=3,
    )

    assert res["send_status"] == "sent"
    assert captured["url"].endswith("/api/wenhao/notify/send")
    assert captured["headers"].get("X-Service-Key") == "svc-key"
    # 文浩契约要求 target_url 为站内相对路径，空值必须补默认值，否则 422
    assert captured["json"]["target_url"] == "/api/wenhao/web/"
    assert captured["json"]["related_id"] == 3


def test_notify_send_reports_failure_when_service_down(monkeypatch):
    def fake_post(url, json=None, headers=None, timeout=None):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(external_module.httpx, "post", fake_post)

    settings = Settings(mock_base_services=False, wenhao_base_url="http://127.0.0.1:8004")
    res = ExternalClients(settings).notify_send(
        user_id=1, notification_type="event_confirm", title="t", content="c"
    )
    # 请求抛错时不得抛出异常，返回 failed 由业务降级
    assert res["send_status"] == "failed"


def test_required_live_audit_without_credentials_stays_pending():
    settings = Settings(
        mock_base_services=True,
        audit_service_token="",
        junjie_audit_operator_id=0,
    )
    result = ExternalClients(settings).audit_check(
        module_name="M2_knowledge",
        action_type="db_write",
        target_table="knowledge_base",
        payload={"action": "knowledge_ingest"},
        require_live=True,
    )

    assert result["audit_status"] == "pending"
    assert "凭证或有效操作人" in result["audit_reason"]
