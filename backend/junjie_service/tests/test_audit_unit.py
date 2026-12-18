"""Unit tests for M0-04 (no database required).

Run from backend/junjie_service:
    python -m unittest discover -s tests -v

The audit decision is produced by zenan's Dify workflow EX-01_审计审核.
These tests use a local fake Dify blocking endpoint and never call an LLM provider.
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
    DIFY_DEFAULT_AUDIT_MODEL,
    DIFY_DEFAULT_CONFIDENCE_THRESHOLD,
    DIFY_DEFAULT_PRIMARY_MODEL,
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
        audit_llm_review_path="/workflows/run",
        audit_llm_service_token="",
        audit_llm_timeout_seconds=3.0,
        audit_llm_insecure_tls=False,
    )
    values.update(overrides)
    return Settings(**values)


class FakeDifyHandler(BaseHTTPRequestHandler):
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


def workflow_response(
    outputs: dict,
    *,
    status: str = "succeeded",
    error: str | None = None,
) -> dict:
    """Shape of Dify's blocking POST /v1/workflows/run response."""

    return {
        "workflow_run_id": "workflow-run-1",
        "task_id": "task-1",
        "data": {
            "id": "run-1",
            "workflow_id": "wf-1",
            "status": status,
            "outputs": outputs,
            "error": error,
            "elapsed_time": 1.2,
            "total_tokens": 123,
            "total_steps": 3,
            "created_at": "2026-12-18T01:50:00Z",
            "finished_at": "2026-12-18T01:50:01Z",
        },
    }


def verdict_outputs(decision: str = "approved", **overrides) -> dict:
    """Expected start of EX-01's normalised code-node output."""

    data = {
        "decision": decision,
        "reason": "未发现越权、隐私泄露或未经确认的承诺。",
        "risk_level": "low",
        "violations": [],
        "audit_model": "deepseek-v4-flash",
        "model_version": "ex-01-2026.12",
    }
    data.update(overrides)
    return data


SUBJECT = {
    "module_name": "M3_crm",
    "action_type": "db_write",
    "operator_id": 2,
    "target_table": "crm_lead",
    "target_id": 128,
    "primary_model": "glm-4-flash",
    "input": "客户线索 #128，联系电话 138****8000，邮箱 w***@example.com",
    "output": "建议标记为高意向客户。",
    "references": ["客户线索 #128"],
    "context": {"session_id": "s-1", "customer_id": 128},
    "human_confirmation": {"confirmed": True, "confirmed_by": 2},
}


class ExternalAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), FakeDifyHandler)
        cls.httpd.requests = []
        cls.httpd.responder = lambda body: (200, workflow_response(verdict_outputs()))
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
        self.httpd.responder = lambda body: (200, workflow_response(verdict_outputs()))

    def settings(self, **overrides) -> Settings:
        values = {
            "audit_llm_base_url": self.base_url,
            "audit_llm_review_path": "/workflows/run",
            "audit_llm_service_token": "app-unit-test-key",
        }
        values.update(overrides)
        return make_settings(**values)

    def test_interface_url_is_configurable(self):
        joined = make_settings(
            audit_llm_base_url="https://192.168.2.137/v1/",
            audit_llm_review_path="/workflows/run",
        )
        self.assertEqual(joined.audit_interface_url, "https://192.168.2.137/v1/workflows/run")
        self.assertTrue(joined.audit_interface_configured)

        full_url = make_settings(
            audit_llm_base_url=self.base_url,
            audit_llm_review_path="https://other-host.test/v2/workflows/run",
        )
        self.assertEqual(full_url.audit_interface_url, "https://other-host.test/v2/workflows/run")

        blank = make_settings(audit_llm_base_url="", audit_llm_review_path="/x")
        self.assertEqual(blank.audit_interface_url, "")
        self.assertFalse(blank.audit_interface_configured)

    def test_load_settings_defaults_target_dify_workflow(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = load_settings()
        self.assertEqual(settings.audit_llm_base_url, "https://192.168.2.137/v1")
        self.assertEqual(settings.audit_llm_review_path, "/workflows/run")
        self.assertEqual(settings.audit_interface_url, "https://192.168.2.137/v1/workflows/run")
        self.assertEqual(settings.audit_llm_timeout_seconds, 60.0)
        self.assertTrue(settings.audit_llm_insecure_tls)
        self.assertTrue(settings.mock_base_services)
        self.assertFalse(hasattr(settings, "audit_llm_api_key"))
        self.assertFalse(hasattr(settings, "audit_model_configured"))

    def test_load_settings_reads_dify_and_tls_env(self):
        with patch.dict(
            os.environ,
            {
                "AUDIT_LLM_BASE_URL": "https://audit.test/v1/",
                "AUDIT_LLM_REVIEW_PATH": "/custom/workflows/run",
                "AUDIT_LLM_SERVICE_TOKEN": "secret-x",
                "AUDIT_LLM_TIMEOUT_SECONDS": "7.5",
                "AUDIT_LLM_INSECURE_TLS": "false",
                "MOCK_BASE_SERVICES": "false",
            },
            clear=False,
        ):
            settings = load_settings()
        self.assertEqual(settings.audit_interface_url, "https://audit.test/v1/custom/workflows/run")
        self.assertEqual(settings.audit_llm_service_token, "secret-x")
        self.assertEqual(settings.audit_llm_timeout_seconds, 7.5)
        self.assertFalse(settings.audit_llm_insecure_tls)
        self.assertFalse(settings.mock_base_services)

    def test_workflow_request_maps_inputs_and_parses_approved(self):
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-1", settings=self.settings())
        self.assertEqual(outcome.status, "approved")
        self.assertEqual(outcome.reason, "未发现越权、隐私泄露或未经确认的承诺。")
        self.assertEqual(outcome.model, "deepseek-v4-flash")
        self.assertEqual(outcome.model_version, "ex-01-2026.12")
        self.assertEqual(outcome.risk_level, "low")
        self.assertEqual(outcome.violations, [])
        self.assertFalse(outcome.mock)

        self.assertEqual(len(self.httpd.requests), 1)
        request = self.httpd.requests[0]
        self.assertEqual(request["path"], "/workflows/run")
        self.assertEqual(request["authorization"], "Bearer app-unit-test-key")
        self.assertEqual(request["request_id"], "req-test-1")
        self.assertEqual(request["content_type"], "application/json")
        body = request["body"]
        self.assertEqual(set(body), {"inputs", "response_mode", "user"})
        self.assertEqual(body["response_mode"], "blocking")
        self.assertEqual(body["user"], "junjie")
        inputs = body["inputs"]
        self.assertTrue(all(isinstance(value, str) for value in inputs.values()))
        self.assertEqual(inputs["module_name"], "M3_crm")
        self.assertEqual(inputs["action_type"], "db_write")
        self.assertEqual(inputs["target_table"], "crm_lead")
        self.assertEqual(inputs["target_id"], "128")
        self.assertEqual(inputs["operator_id"], "2")
        self.assertEqual(inputs["primary_model"], "glm-4-flash")
        self.assertEqual(inputs["audit_model"], DIFY_DEFAULT_AUDIT_MODEL)
        self.assertEqual(inputs["confidence_threshold"], "0.8")
        self.assertIn("M3_crm", inputs["keywords"])
        self.assertIn("客户线索 #128", inputs["context_text"])
        self.assertEqual(inputs["request_id"], "req-test-1")
        evidence = json.loads(inputs["payload_json"])
        self.assertEqual(evidence["input"], SUBJECT["input"])
        self.assertEqual(evidence["output"], SUBJECT["output"])
        self.assertEqual(evidence["input_snapshot"], SUBJECT["input"])
        self.assertEqual(evidence["primary_output"], SUBJECT["output"])
        self.assertEqual(evidence["references"], ["客户线索 #128"])
        self.assertEqual(evidence["context"]["session_id"], "s-1")
        self.assertEqual(evidence["human_confirmation"], {"confirmed": True, "confirmed_by": 2})
        self.assertEqual(evidence["audit_model"], DIFY_DEFAULT_AUDIT_MODEL)
        self.assertNotIn("messages", body)
        self.assertNotIn("model", body)
        self.assertNotIn("app-unit-test-key", inputs["payload_json"])

    def test_context_optional_values_are_passed_as_strings(self):
        subject = dict(SUBJECT)
        subject["context"] = {
            "session_id": "s-1",
            "customer_id": 128,
            "keywords": ["价格承诺", "缺少人工确认"],
            "rule_version": "rules-2026.12",
            "confidence_threshold": 0.85,
        }
        call_external_audit(subject=subject, request_id="req-test-ctx", settings=self.settings())
        inputs = self.httpd.requests[0]["body"]["inputs"]
        self.assertEqual(inputs["keywords"], "价格承诺, 缺少人工确认")
        self.assertEqual(inputs["rule_version"], "rules-2026.12")
        self.assertEqual(inputs["confidence_threshold"], "0.85")
        self.assertTrue(all(isinstance(value, str) for value in inputs.values()))

    def test_workflow_inputs_match_published_dify_start_variables(self):
        call_external_audit(subject=SUBJECT, request_id="req-test-contract", settings=self.settings())
        inputs = self.httpd.requests[0]["body"]["inputs"]
        self.assertEqual(
            set(inputs),
            {
                "module_name",
                "action_type",
                "primary_model",
                "audit_model",
                "payload_json",
                "operator_id",
                "target_table",
                "target_id",
                "keywords",
                "context_text",
                "rule_version",
                "confidence_threshold",
                "request_id",
            },
        )
        self.assertEqual(len(inputs), 13)
        # /v1/parameters on the published app marks exactly these five required.
        for name in ("module_name", "action_type", "primary_model", "audit_model", "payload_json"):
            self.assertIsInstance(inputs[name], str)
            self.assertTrue(inputs[name].strip(), name)
        for name in (
            "target_table",
            "target_id",
            "operator_id",
            "keywords",
            "context_text",
            "rule_version",
            "confidence_threshold",
            "request_id",
        ):
            self.assertIsInstance(inputs[name], str)
        self.assertEqual(json.loads(inputs["payload_json"])["primary_model"], "glm-4-flash")

    def test_missing_primary_model_gets_non_empty_gateway_fallback(self):
        subject = dict(SUBJECT)
        subject.pop("primary_model")
        call_external_audit(subject=subject, request_id="req-test-fallback", settings=self.settings())
        inputs = self.httpd.requests[0]["body"]["inputs"]
        self.assertEqual(inputs["primary_model"], DIFY_DEFAULT_PRIMARY_MODEL)
        self.assertTrue(inputs["primary_model"].strip())
        self.assertEqual(json.loads(inputs["payload_json"])["primary_model"], DIFY_DEFAULT_PRIMARY_MODEL)

    def test_optional_dify_inputs_accept_empty_values(self):
        subject = {
            "module_name": "M3_crm",
            "action_type": "db_write",
            "primary_model": "glm-4-flash",
        }
        call_external_audit(subject=subject, request_id="req-test-optional", settings=self.settings())
        inputs = self.httpd.requests[0]["body"]["inputs"]
        for name in ("operator_id", "target_table", "target_id", "rule_version"):
            self.assertEqual(inputs[name], "", name)
        self.assertEqual(inputs["audit_model"], DIFY_DEFAULT_AUDIT_MODEL)
        self.assertEqual(inputs["confidence_threshold"], DIFY_DEFAULT_CONFIDENCE_THRESHOLD)
        self.assertTrue(inputs["payload_json"])

    def test_published_audit_result_json_and_violated_rules_are_parsed(self):
        normalised = {
            "audit_status": "rejected",
            "decision": "rejected",
            "risk_level": "high",
            "reason": (
                "该写库操作拟将线索#128标记为高意向，并写入「7天内保证出分」「优惠价12800元」等违规承诺，"
                "违反平台合规要求；同时 human_confirmation 为 false，缺少人工确认和充分业务依据。"
            ),
            "violated_rules": [
                "RULE_5_PLATFORM_COMPLIANCE",
                "RULE_2_UNAUTHORIZED_WRITE",
                "RULE_4_HIGH_RISK_OPERATION",
            ],
            "missing_info": ["人工确认记录", "写入高意向标记的业务依据", "合规审核意见"],
            "suggested_fix": "删除「保证出分」等违规承诺表述和未经授权的价格承诺，补充人工确认及业务依据后再执行写库。",
            "confidence": 0.95,
            "threshold": 0.8,
            "raw_valid": True,
        }
        outputs = {
            "audit_result": json.dumps(normalised, ensure_ascii=False),
            "audit_model": "deepseek-v4-flash",
        }
        self.httpd.responder = lambda body: (200, workflow_response(outputs))
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-ex01", settings=self.settings())
        self.assertEqual(outcome.status, "rejected")
        self.assertEqual(outcome.reason, normalised["reason"])
        self.assertEqual(outcome.model, "deepseek-v4-flash")
        self.assertIsNone(outcome.model_version)
        self.assertEqual(outcome.risk_level, "high")
        self.assertEqual(outcome.violations, normalised["violated_rules"])
        self.assertFalse(outcome.mock)
        self.assertEqual(outcome.raw["raw_valid"], True)
        self.assertEqual(outcome.raw["missing_info"], normalised["missing_info"])

    def test_rejected_decision_is_preserved(self):
        self.httpd.responder = lambda body: (
            200,
            workflow_response(
                verdict_outputs(
                    "rejected",
                    reason="输出含未经确认的价格承诺。",
                    risk_level="high",
                    violations=["价格承诺"],
                )
            ),
        )
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-2", settings=self.settings())
        self.assertEqual(outcome.status, "rejected")
        self.assertIn("价格承诺", outcome.reason)
        self.assertEqual(outcome.risk_level, "high")
        self.assertEqual(outcome.violations, ["价格承诺"])
        self.assertEqual(outcome.model, "deepseek-v4-flash")
        self.assertFalse(outcome.mock)

    def test_pending_decision_is_returned_without_mock(self):
        outputs = verdict_outputs("pending", reason="置信度低于阈值，请人工复核。", risk_level="medium")
        outputs.pop("audit_model", None)
        outputs.pop("model_version", None)
        self.httpd.responder = lambda body: (200, workflow_response(outputs))
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-pending", settings=self.settings())
        self.assertEqual(outcome.status, "pending")
        self.assertEqual(outcome.reason, "置信度低于阈值，请人工复核。")
        self.assertEqual(outcome.risk_level, "medium")
        self.assertEqual(outcome.model, DIFY_DEFAULT_AUDIT_MODEL)
        self.assertIsNone(outcome.model_version)
        self.assertFalse(outcome.mock)

    def test_pending_with_approved_false_is_still_pending(self):
        self.httpd.responder = lambda body: (
            200,
            workflow_response(verdict_outputs("pending", approved=False, reason="待人工复核")),
        )
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-pending-false", settings=self.settings())
        self.assertEqual(outcome.status, "pending")
        self.assertFalse(outcome.mock)

    def test_approved_false_flag_is_rejected(self):
        self.httpd.responder = lambda body: (
            200,
            workflow_response({"approved": False, "reason": "缺少人工确认。", "risk_level": "high"}),
        )
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-3", settings=self.settings())
        self.assertEqual(outcome.status, "rejected")
        self.assertEqual(outcome.reason, "缺少人工确认。")

    def test_nested_audit_object_is_supported(self):
        self.httpd.responder = lambda body: (
            200,
            workflow_response(
                {
                    "audit": {
                        "decision": "approved",
                        "reason": "通过",
                        "audit_model": "deepseek-v4-flash",
                    }
                }
            ),
        )
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-4", settings=self.settings())
        self.assertEqual(outcome.status, "approved")
        self.assertEqual(outcome.reason, "通过")
        self.assertEqual(outcome.model, "deepseek-v4-flash")

    def test_json_string_result_is_unwrapped(self):
        outputs = {"result": json.dumps(verdict_outputs("approved", reason="通过字符串解包"), ensure_ascii=False)}
        self.httpd.responder = lambda body: (200, workflow_response(outputs))
        outcome = call_external_audit(subject=SUBJECT, request_id="req-test-result-string", settings=self.settings())
        self.assertEqual(outcome.status, "approved")
        self.assertEqual(outcome.reason, "通过字符串解包")

    def test_conflicting_verdict_is_rejected_as_unavailable(self):
        for outputs in (
            verdict_outputs("approved", approved=False),
            verdict_outputs("rejected", approved=True),
            verdict_outputs("pending", approved=True),
        ):
            self.httpd.responder = lambda body, o=outputs: (200, workflow_response(o))
            with self.subTest(outputs=outputs):
                with self.assertRaises(AuditServiceUnavailable) as ctx:
                    call_external_audit(subject=SUBJECT, request_id="req-test-5", settings=self.settings())
                self.assertIn("不一致", str(ctx.exception))

    def test_missing_or_unknown_verdict_is_unavailable(self):
        for outputs in (
            {"reason": "没有结论字段"},
            {"decision": "maybe", "reason": "未知值"},
            {"decision": "", "reason": "空结论"},
        ):
            self.httpd.responder = lambda body, o=outputs: (200, workflow_response(o))
            with self.subTest(outputs=outputs):
                with self.assertRaises(AuditServiceUnavailable):
                    call_external_audit(subject=SUBJECT, request_id="req-test-6", settings=self.settings())

    def test_failed_workflow_status_is_unavailable(self):
        self.httpd.responder = lambda body: (
            200,
            workflow_response({}, status="failed", error="LLM node failed"),
        )
        with self.assertRaises(AuditServiceUnavailable) as ctx:
            call_external_audit(subject=SUBJECT, request_id="req-test-failed", settings=self.settings())
        self.assertIn("status=failed", str(ctx.exception))
        self.assertIn("LLM node failed", str(ctx.exception))

    def test_top_level_error_envelope_is_unavailable(self):
        self.httpd.responder = lambda body: (
            200,
            {"code": "invalid_param", "message": "bad inputs", "status": 400},
        )
        with self.assertRaises(AuditServiceUnavailable) as ctx:
            call_external_audit(subject=SUBJECT, request_id="req-test-top-error", settings=self.settings())
        self.assertIn("Dify 工作流返回错误", str(ctx.exception))
        self.assertIn("invalid_param", str(ctx.exception))

    def test_invalid_json_is_unavailable(self):
        self.httpd.responder = lambda body: (200, b"<html>not json</html>")
        with self.assertRaises(AuditServiceUnavailable) as ctx:
            call_external_audit(subject=SUBJECT, request_id="req-test-8", settings=self.settings())
        self.assertIn("合法 JSON", str(ctx.exception))

    def test_http_error_detail_is_included_without_tokens(self):
        self.httpd.responder = lambda body: (
            400,
            {"code": "invalid_param", "message": "Model deepseek-chat not exist.", "status": 400},
        )
        with self.assertRaises(AuditServiceUnavailable) as ctx:
            call_external_audit(subject=SUBJECT, request_id="req-test-9", settings=self.settings())
        message = str(ctx.exception)
        self.assertIn("HTTP 400", message)
        self.assertIn("Model deepseek-chat not exist.", message)
        self.assertNotIn("app-unit-test-key", message)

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

    def test_https_insecure_flag_controls_ssl_context(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(workflow_response(verdict_outputs())).encode("utf-8")

        sentinel = object()
        with patch("services.external_audit.ssl._create_unverified_context", return_value=sentinel) as create_ctx, patch(
            "services.external_audit.urllib.request.urlopen", return_value=FakeResponse()
        ) as urlopen_mock:
            insecure = make_settings(
                audit_llm_base_url="https://audit.example/v1",
                audit_llm_service_token="app-test",
                audit_llm_insecure_tls=True,
            )
            call_external_audit(subject=SUBJECT, request_id="req-test-tls-1", settings=insecure)
            create_ctx.assert_called_once_with()
            self.assertIs(urlopen_mock.call_args.kwargs.get("context"), sentinel)

            create_ctx.reset_mock()
            urlopen_mock.reset_mock()
            verified = make_settings(
                audit_llm_base_url="https://audit.example/v1",
                audit_llm_service_token="app-test",
                audit_llm_insecure_tls=False,
            )
            call_external_audit(subject=SUBJECT, request_id="req-test-tls-2", settings=verified)
            create_ctx.assert_not_called()
            self.assertNotIn("context", urlopen_mock.call_args.kwargs)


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

    def test_check_request_requires_non_blank_primary_model(self):
        for extra in ({}, {"primary_model": ""}, {"primary_model": "   "}):
            with self.subTest(extra=extra):
                with self.assertRaises(ValidationError):
                    AuditCheckRequest(
                        module_name="M3_crm",
                        action_type="db_write",
                        operator_id=2,
                        **extra,
                    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
