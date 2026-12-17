"""Unit tests for M0-04 (no database required).

Run from backend/junjie_service:
    python -m unittest discover -s tests -v

The audit decision is made by an external interface (zenan_service EX-01).
These tests use a local fake HTTP endpoint and never call any LLM provider.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import Settings, load_settings  # noqa: E402
from schemas.audit import AuditCheckRequest, AuditOverrideRequest  # noqa: E402
from services.audit_service import mask_snapshot  # noqa: E402
from services.external_audit import (  # noqa: E402
    AuditServiceUnavailable,
    call_external_audit,
    mock_outcome,
)


def make_settings(**overrides) -> Settings:
    values = dict(
        mysql_host="127.0.0.1",
        mysql_port=3306,
        mysql_database="education_service",
        mysql_user="root",
        mysql_password="",
        mock_base_services=True,
        audit_llm_base_url="",
        audit_llm_review_path="/api/zenan/audit/review",
        audit_llm_service_token="",
        audit_llm_timeout_seconds=3.0,
    )
    values.update(overrides)
    return Settings(**values)


class FakeAuditHandler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length)
        try:
            parsed = json.loads(raw_body.decode("utf-8"))
        except Exception:
            parsed = None
        self.server.requests.append(
            {
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "request_id": self.headers.get("X-Request-Id"),
                "content_type": self.headers.get("Content-Type"),
                "body": parsed,
            }
        )
        try:
            status, payload = self.server.responder(parsed)
        except Exception as exc:  # pragma: no cover - defensive
            status, payload = 500, {"error": str(exc)}
        data = (
            payload
            if isinstance(payload, (bytes, bytearray))
            else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):  # noqa: A002
        return


def approved_envelope(**overrides) -> dict:
    data = {
        "approved": True,
        "reason": "未发现越权、隐私泄露或未经确认的承诺。",
        "audit_model": "zenan-audit-llm",
        "audit_model_version": "zenan-2026.12",
        "risk_level": "low",
        "violations": [],
    }
    data.update(overrides)
    return {"code": 0, "message": "ok", "data": data}


SUBJECT = {
    "module_name": "M3_crm",
    "action_type": "db_write",
    "operator_id": 2,
    "target_table": "crm_lead",
    "target_id": 128,
    "primary_model": "glm-4-flash",
    "input": "客户线索 #128，联系电话 13800138000",
    "output": "建议标记为高意向客户。",
    "references": ["客户线索 #128"],
    "context": {"session_id": "s-1", "customer_id": 128},
    "human_confirmation": {"confirmed": True, "confirmed_by": 2},
}


class ExternalAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), FakeAuditHandler)
        cls.httpd.requests = []
        cls.httpd.responder = lambda body: (200, approved_envelope())
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def setUp(self):
        self.httpd.requests.clear()
        self.httpd.responder = lambda body: (200, approved_envelope())

    def settings(self, **overrides) -> Settings:
        values = {
            "audit_llm_base_url": self.base_url,
            "audit_llm_review_path": "/api/zenan/audit/review",
            "audit_llm_service_token": "svc-token",
        }
        values.update(overrides)
        return make_settings(**values)

    def test_interface_url_is_configurable(self):
        joined = make_settings(
            audit_llm_base_url="http://127.0.0.1:8002/",
            audit_llm_review_path="/api/zenan/audit/review",
        )
        self.assertEqual(joined.audit_interface_url, "http://127.0.0.1:8002/api/zenan/audit/review")
        self.assertTrue(joined.audit_interface_configured)

        full_url = make_settings(
            audit_llm_base_url=self.base_url,
            audit_llm_review_path="http://other-host.test/v2/review",
        )
        self.assertEqual(full_url.audit_interface_url, "http://other-host.test/v2/review")

        blank = make_settings(audit_llm_base_url="", audit_llm_review_path="/x")
        self.assertEqual(blank.audit_interface_url, "")
        self.assertFalse(blank.audit_interface_configured)

    def test_load_settings_exposes_only_external_interface_config(self):
        with patch.dict(
            os.environ,
            {
                "AUDIT_LLM_BASE_URL": "http://audit.test:8002/",
                "AUDIT_LLM_REVIEW_PATH": "/custom/review",
                "AUDIT_LLM_SERVICE_TOKEN": "secret-x",
                "AUDIT_LLM_TIMEOUT_SECONDS": "7.5",
                "MOCK_BASE_SERVICES": "false",
            },
            clear=False,
        ):
            settings = load_settings()
        self.assertEqual(settings.audit_interface_url, "http://audit.test:8002/custom/review")
        self.assertEqual(settings.audit_llm_service_token, "secret-x")
        self.assertEqual(settings.audit_llm_timeout_seconds, 7.5)
        self.assertFalse(settings.mock_base_services)
        self.assertFalse(hasattr(settings, "audit_llm_api_key"))
        self.assertFalse(hasattr(settings, "audit_model_configured"))

    def test_approved_unified_envelope_is_forwarded_as_http_request(self):
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-1", settings=self.settings())
        self.assertEqual(outcome.status, "approved")
        self.assertEqual(outcome.reason, "未发现越权、隐私泄露或未经确认的承诺。")
        self.assertEqual(outcome.model, "zenan-audit-llm")
        self.assertEqual(outcome.model_version, "zenan-2026.12")
        self.assertEqual(outcome.risk_level, "low")
        self.assertEqual(outcome.violations, [])
        self.assertFalse(outcome.mock)

        self.assertEqual(len(self.httpd.requests), 1)
        request = self.httpd.requests[0]
        self.assertEqual(request["path"], "/api/zenan/audit/review")
        self.assertEqual(request["authorization"], "Bearer svc-token")
        self.assertEqual(request["request_id"], "req-test-1")
        self.assertEqual(request["content_type"], "application/json")
        body = request["body"]
        self.assertEqual(body["request_id"], "req-test-1")
        self.assertEqual(body["module_name"], "M3_crm")
        self.assertEqual(body["action_type"], "db_write")
        self.assertEqual(body["operator_id"], 2)
        self.assertEqual(body["primary_model"], "glm-4-flash")
        self.assertEqual(body["input"], SUBJECT["input"])
        self.assertEqual(body["output"], SUBJECT["output"])
        self.assertEqual(body["references"], ["客户线索 #128"])
        self.assertEqual(body["context"]["session_id"], "s-1")
        self.assertEqual(body["human_confirmation"], {"confirmed": True, "confirmed_by": 2})
        # This is a decision-interface request, not an LLM provider chat call.
        self.assertNotIn("messages", body)
        self.assertNotIn("model", body)

    def test_rejected_direct_verdict_is_preserved(self):
        self.httpd.responder = lambda body: (
            200,
            {
                "status": "rejected",
                "reason": "输出含未经确认的价格承诺。",
                "audit_model": "zenan-audit-llm",
                "model_version": "zenan-2026.12",
                "risk_level": "high",
                "violations": ["价格承诺"],
            },
        )
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-2", settings=self.settings())
        self.assertEqual(outcome.status, "rejected")
        self.assertIn("价格承诺", outcome.reason)
        self.assertEqual(outcome.risk_level, "high")
        self.assertEqual(outcome.violations, ["价格承诺"])
        self.assertFalse(outcome.mock)

    def test_approved_false_is_rejected(self):
        self.httpd.responder = lambda body: (200, approved_envelope(approved=False, reason="缺少人工确认。"))
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-3", settings=self.settings())
        self.assertEqual(outcome.status, "rejected")
        self.assertEqual(outcome.reason, "缺少人工确认。")

    def test_nested_audit_object_is_supported(self):
        self.httpd.responder = lambda body: (
            200,
            {"code": 0, "message": "ok", "data": {"request_id": "req-test-4", "audit": {
                "audit_status": "approved", "reason": "通过", "audit_model": "zenan-audit-llm"
            }}},
        )
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-4", settings=self.settings())
        self.assertEqual(outcome.status, "approved")
        self.assertEqual(outcome.model, "zenan-audit-llm")
        self.assertEqual(outcome.reason, "通过")

    def test_conflicting_verdict_is_rejected_as_unavailable(self):
        self.httpd.responder = lambda body: (200, approved_envelope(approved=False, audit_status="approved"))
        with self.assertRaises(AuditServiceUnavailable) as ctx:
            call_external_audit(subject=SUBJECT, request_id="req-test-5", settings=self.settings())
        self.assertIn("不一致", str(ctx.exception))

    def test_missing_or_unknown_verdict_is_unavailable(self):
        for payload in (
            {"reason": "没有结论字段"},
            {"audit_status": "pending", "reason": "还在审核"},
            {"status": "maybe", "reason": "未知值"},
        ):
            self.httpd.responder = lambda body, p=payload: (200, {"code": 0, "message": "ok", "data": p})
            with self.subTest(payload=payload):
                with self.assertRaises(AuditServiceUnavailable):
                    call_external_audit(subject=SUBJECT, request_id="req-test-6", settings=self.settings())

    def test_nonzero_envelope_is_unavailable(self):
        self.httpd.responder = lambda body: (200, {"code": 4003, "message": "审计接口忙", "data": None})
        with self.assertRaises(AuditServiceUnavailable) as ctx:
            call_external_audit(subject=SUBJECT, request_id="req-test-7", settings=self.settings())
        self.assertIn("code=4003", str(ctx.exception))

    def test_invalid_json_is_unavailable(self):
        self.httpd.responder = lambda body: (200, b"<html>not json</html>")
        with self.assertRaises(AuditServiceUnavailable) as ctx:
            call_external_audit(subject=SUBJECT, request_id="req-test-8", settings=self.settings())
        self.assertIn("合法 JSON", str(ctx.exception))

    def test_http_error_is_unavailable(self):
        self.httpd.responder = lambda body: (503, {"code": 5000, "message": "zenan unavailable"})
        with self.assertRaises(AuditServiceUnavailable) as ctx:
            call_external_audit(subject=SUBJECT, request_id="req-test-9", settings=self.settings())
        self.assertIn("HTTP 503", str(ctx.exception))

    def test_unconfigured_interface_does_not_make_any_request(self):
        with self.assertRaises(AuditServiceUnavailable) as ctx:
            call_external_audit(
                subject=SUBJECT,
                request_id="req-test-10",
                settings=make_settings(audit_llm_base_url=""),
            )
        self.assertIn("未配置", str(ctx.exception))
        self.assertEqual(self.httpd.requests, [])

    def test_service_token_is_optional(self):
        outcome = call_external_audit(
            subject=SUBJECT,
            request_id="req-test-11",
            settings=self.settings(audit_llm_service_token=""),
        )
        self.assertEqual(outcome.status, "approved")
        self.assertIsNone(self.httpd.requests[0]["authorization"])

    def test_mock_outcome_is_always_marked(self):
        outcome = mock_outcome("[MOCK] external audit unavailable")
        self.assertEqual(outcome.status, "approved")
        self.assertTrue(outcome.mock)
        self.assertEqual(outcome.model, "MOCK")
        self.assertEqual(outcome.model_version, "MOCK")
        self.assertIn("MOCK", outcome.reason)


class PayloadTests(unittest.TestCase):
    def test_mask_snapshot_masks_pii_and_secrets(self):
        raw = {
            "input": "联系人 13800001234，邮箱 user@example.com，身份证 110101199001011234",
            "password": "plain-password",
            "nested": {"api_key": "sk-secret", "items": ["13912345678"]},
        }
        masked = mask_snapshot(raw)
        dumped = json.dumps(masked, ensure_ascii=False)
        self.assertNotIn("13800001234", dumped)
        self.assertNotIn("user@example.com", dumped)
        self.assertNotIn("110101199001011234", dumped)
        self.assertNotIn("plain-password", dumped)
        self.assertNotIn("sk-secret", dumped)
        self.assertIn("138****1234", masked["input"])
        self.assertIn("u***@example.com", masked["input"])
        self.assertEqual(masked["password"], "***")
        self.assertEqual(masked["nested"]["api_key"], "***")
        self.assertEqual(masked["nested"]["items"], ["139****5678"])


class SchemaTests(unittest.TestCase):
    def test_check_request_accepts_plan_and_guide_field_names(self):
        request = AuditCheckRequest(
            module="M3_crm",
            action="db_write",
            operator_id=2,
            primary_model="glm-4-flash",
            primary_output="主模型输出",
            input_snapshot="输入内容",
            reference="来源 A",
        )
        self.assertEqual(request.module_name, "M3_crm")
        self.assertEqual(request.action_type, "db_write")
        self.assertEqual(request.input, "输入内容")
        self.assertEqual(request.primary_output, "主模型输出")
        self.assertEqual(request.references, ["来源 A"])
        self.assertIsNone(request.output)

    def test_override_accepts_status_aliases(self):
        first = AuditOverrideRequest(status="approved", reason="人工复核通过")
        self.assertEqual(first.audit_status, "approved")
        second = AuditOverrideRequest(new_status="rejected", reason="承诺无依据")
        self.assertEqual(second.audit_status, "rejected")
        third = AuditOverrideRequest(audit_status="rejected", reason="原因")
        self.assertEqual(third.audit_status, "rejected")

    def test_override_rejects_missing_or_conflicting_status(self):
        with self.assertRaises(ValidationError):
            AuditOverrideRequest(reason="没有给出改判结果")
        with self.assertRaises(ValidationError):
            AuditOverrideRequest(audit_status="approved", status="rejected", reason="冲突")
        with self.assertRaises(ValidationError):
            AuditOverrideRequest(audit_status="approved", reason="   ")

    def test_check_request_rejects_bad_action(self):
        with self.assertRaises(ValidationError):
            AuditCheckRequest(
                module_name="M3_crm",
                action_type="delete_everything",
                operator_id=2,
                primary_model="glm-4-flash",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
