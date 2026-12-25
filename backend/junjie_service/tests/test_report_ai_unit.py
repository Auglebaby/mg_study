"""M5 通用报告 AI 草稿的纯单元/HTTP 契约测试；不连接数据库或真实 Dify。"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

SERVICE_DIR = Path(__file__).resolve().parents[1]
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from config import Settings  # noqa: E402
from deps import get_settings  # noqa: E402
from main import app  # noqa: E402
from routers.report import get_report_actor  # noqa: E402
from schemas.report import AIReportDraftRequest  # noqa: E402
from services import report_ai  # noqa: E402
from services.audit_service import AuditError  # noqa: E402
from services.report_permissions import Actor  # noqa: E402
from services.report_service import ReportServiceError  # noqa: E402

TEST_KEY = "unit-test-placeholder-key"
PRIMARY_MODEL = "unit-primary-model"
REPORT_TYPES = ("customer_ops", "daily_summary", "weekly_summary", "complaint_weekly")


def make_settings(**overrides) -> Settings:
    values = dict(
        mysql_host="127.0.0.1",
        mysql_port=3306,
        mysql_database="unit_no_db",
        mysql_user="root",
        mysql_password="",
        dify_m5_base_url="https://dify.invalid/v1",
        dify_m5_01_api_key=TEST_KEY,
        dify_m5_02_api_key=TEST_KEY,
        dify_m5_03_api_key=TEST_KEY,
        dify_m5_05_api_key=TEST_KEY,
    )
    values.update(overrides)
    return Settings(**values)


def actor(role_code: str = "admin") -> Actor:
    return Actor(
        id=1 if role_code == "admin" else 17,
        real_name="单元账号",
        user_type=role_code if role_code in {"admin", "manager"} else "employee",
        role_code=role_code,
        role_status=1,
        department="总经办" if role_code == "admin" else "测试部门",
        status="normal",
    )


def output_for(report_type: str) -> dict:
    if report_type == "customer_ops":
        return {
            "brief_summary": "客户经营摘要 <script>alert(1)</script>",
            "operation_overview": ["经营概览一"],
            "key_findings": ["关键发现一"],
            "anomaly_attribution": ["异动归因一"],
            "action_suggestions": ["行动建议一"],
        }
    if report_type == "daily_summary":
        return {
            "brief_summary": "员工日报摘要",
            "key_outputs": ["完成一"],
            "risk_points": ["风险一"],
            "coordination": ["协同一"],
            "mentioned_employee_ids": ["7"],
        }
    if report_type == "weekly_summary":
        return {
            "brief_summary": "员工周报摘要",
            "main_progress": ["进展一"],
            "cross_week_risks": ["跨周风险一"],
            "management_focus": ["管理关注一"],
        }
    return {
        "brief_summary": "投诉周报摘要",
        "common_causes": ["共性原因一"],
        "unresolved_focus": ["未解决重点一"],
        "improvement_suggestions": ["改进建议一"],
        "complaint_classifications": [
            {"ticket_ref": "T-1", "standard_category": "费用与合同", "attribution": "退费材料不完整"}
        ],
    }


def workflow_payload(report_type: str, *, status: str = "succeeded", raw: str | None = None) -> dict:
    text = raw if raw is not None else json.dumps(output_for(report_type), ensure_ascii=False)
    return {
        "workflow_run_id": "run-unit-001",
        "data": {
            "id": "run-unit-001",
            "status": status,
            "elapsed_time": 1.25,
            "metadata": {"usage": {"total_tokens": 321}},
            "outputs": {"summary_report": text},
        },
    }


def inputs_for(report_type: str, period: str = "2026-11-18") -> dict[str, str]:
    result = {"date_range": period, "sql_stats": json.dumps({"sample": 1})}
    if report_type == "daily_summary":
        result["reports_json"] = json.dumps([{"employee_id": 7}, {"employee_id": 8}])
    elif report_type == "complaint_weekly":
        result["complaints_json"] = json.dumps(
            {
                "period_complaints": [{"ticket_ref": "T-1"}],
                "carryover_open_complaints": [{"ticket_ref": "T-2"}],
                "overdue_open_complaints": [],
            }
        )
    return result


class AvailabilityAndPeriodTests(unittest.TestCase):
    def test_each_report_needs_url_and_its_own_key(self):
        self.assertFalse(report_ai.report_ai_available(make_settings(dify_m5_base_url=""), "customer_ops"))
        for report_type in REPORT_TYPES:
            self.assertTrue(report_ai.report_ai_available(make_settings(), report_type))
            attr = report_ai.KEY_ATTRS[report_type]
            self.assertFalse(report_ai.report_ai_available(make_settings(**{attr: "  "}), report_type))
        self.assertFalse(report_ai.report_ai_available(make_settings(), "psych_weekly"))

    def test_single_day_and_range_periods(self):
        self.assertEqual(report_ai._parse_period("daily_summary", "2026-11-02"), (date(2026, 11, 2),) * 2)
        self.assertEqual(
            report_ai._parse_period("weekly_summary", "2026-11-02~2026-11-08"),
            (date(2026, 11, 2), date(2026, 11, 8)),
        )
        self.assertEqual(
            report_ai._parse_period("customer_ops", "2026-11-18"), (date(2026, 11, 18),) * 2
        )
        for report_type, value in (
            ("daily_summary", "2026-11-02~2026-11-03"),
            ("weekly_summary", "2026-11-08~2026-11-02"),
            ("weekly_summary", "2026-11-02~"),
            ("weekly_summary", "2026-11-02~2026-11-03~2026-11-04"),
            ("weekly_summary", "not-a-date"),
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                report_ai._parse_period(report_type, value)

    def test_request_schema_rejects_browser_supplied_authority_fields(self):
        self.assertEqual(AIReportDraftRequest(report_date="2026-11-18", report_type="customer_ops").report_type, "customer_ops")
        for extra in ({"chat_url": "https://evil.invalid"}, {"api_key": "x"}, {"primary_model": "fake"}, {"is_formal": True}):
            with self.subTest(extra=extra), self.assertRaises(Exception):
                AIReportDraftRequest(report_type="customer_ops", report_date="2026-11-18", **extra)
        with self.assertRaises(Exception):
            AIReportDraftRequest(report_type="psych_weekly", report_date="2026-11-18")


class UpstreamAndWhitelistTests(unittest.TestCase):
    def test_extract_succeeded_output_and_bounded_metadata(self):
        raw, meta = report_ai.extract_workflow_output(workflow_payload("weekly_summary"))
        self.assertIn("员工周报摘要", raw)
        self.assertEqual(meta, {"workflow_run_id": "run-unit-001", "elapsed_time": 1.25, "total_tokens": 321})

    def test_extract_rejects_non_success_missing_output_or_non_object(self):
        for payload in (
            workflow_payload("weekly_summary", status="failed"),
            {"data": {"status": "succeeded", "outputs": {}}},
            {"data": []},
            None,
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                report_ai.extract_workflow_output(payload)

    def test_whitelist_rebuilds_all_four_report_types(self):
        for report_type in REPORT_TYPES:
            with self.subTest(report_type=report_type):
                normalized = report_ai.validate_report_output(
                    report_type,
                    output_for(report_type),
                    employee_ids=frozenset({"7"}),
                    ticket_refs=frozenset({"T-1"}),
                )
                self.assertEqual(set(normalized), set(output_for(report_type)))
                self.assertNotIn("raw_html", normalized)

    def test_whitelist_rejects_extras_missing_wrong_type_duplicate_and_control_chars(self):
        base = output_for("weekly_summary")
        bad_values = [
            {**base, "unexpected": "x"},
            {key: value for key, value in base.items() if key != "brief_summary"},
            {**base, "main_progress": "not-an-array"},
            {**base, "main_progress": [123]},
            {**base, "main_progress": ["  "]},
            {**base, "main_progress": ["bad\x00text"]},
            {**base, "main_progress": ["x" * 1501]},
            {**base, "main_progress": ["x"] * 51},
        ]
        for raw in bad_values:
            with self.subTest(raw=str(raw)[:100]), self.assertRaises(ValueError):
                report_ai.validate_report_output("weekly_summary", raw)
        duplicate = '{"brief_summary":"a","brief_summary":"b","main_progress":[],"cross_week_risks":[],"management_focus":[]}'
        with self.assertRaises(ValueError):
            report_ai.validate_report_output("weekly_summary", duplicate)
        with self.assertRaises(ValueError):
            report_ai.validate_report_output("weekly_summary", "not json")

    def test_daily_employee_references_must_come_from_input_material(self):
        base = output_for("daily_summary")
        normalized = report_ai.validate_report_output("daily_summary", base, employee_ids=frozenset({"7", "8"}))
        self.assertEqual(normalized["mentioned_employee_ids"], ["7"])
        wrong = {**base, "mentioned_employee_ids": ["7", "999"]}
        with self.assertRaisesRegex(ValueError, "材料之外"):
            report_ai.validate_report_output("daily_summary", wrong, employee_ids=frozenset({"7"}))
        with self.assertRaisesRegex(ValueError, "材料之外"):
            report_ai.validate_report_output("daily_summary", base, employee_ids=frozenset())

    def test_complaint_references_categories_and_uniqueness(self):
        base = output_for("complaint_weekly")
        first = dict(base["complaint_classifications"][0])
        for bad_rows in (
            [{**first, "ticket_ref": "OUTSIDE"}],
            [{**first, "standard_category": "模型自创类别"}],
            [{**first, "attribution": ""}],
            [{**first, "extra": "x"}],
            [first, first],
        ):
            with self.subTest(rows=bad_rows), self.assertRaises(ValueError):
                report_ai.validate_report_output(
                    "complaint_weekly", {**base, "complaint_classifications": bad_rows}, ticket_refs=frozenset({"T-1"})
                )


class AuditGateAndPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.settings = make_settings()
        self.env = patch.dict(
            "os.environ",
            {
                "DIFY_M5_01_MODEL": PRIMARY_MODEL,
                "DIFY_M5_02_MODEL": PRIMARY_MODEL,
                "DIFY_M5_03_MODEL": PRIMARY_MODEL,
                "DIFY_M5_05_MODEL": PRIMARY_MODEL,
            },
        )

    def _run(self, report_type="weekly_summary", *, audit_checker, persister, events=None, caller=None, builder=None, actor_value=None, period="2026-11-18"):
        events = events if events is not None else []
        def build(settings, kind, day):
            events.append("builder")
            return inputs_for(kind, period) if builder is None else builder(settings, kind, day)
        def call(settings, kind, inputs, current_actor):
            events.append("caller")
            return workflow_payload(kind) if caller is None else caller(settings, kind, inputs, current_actor)
        def check(settings, audit_request):
            events.append("audit")
            return audit_checker(settings, audit_request)
        def save(settings, values):
            events.append("persister")
            return persister(settings, values)
        with self.env:
            return report_ai.generate_ai_report_draft(
                self.settings,
                actor_value or actor(),
                report_type=report_type,
                report_date=date(2026, 11, 18),
                workflow_caller=call,
                input_builder=build,
                audit_checker=check,
                persister=save,
            ), events

    def _approved(self, settings, audit_request):
        return {
            "audit_log_id": 7001,
            "audit_status": "approved",
            "audit_model": "independent-test-auditor",
            "risk_level": "low",
            "workflow_run_id": "audit-run-001",
            "audit_reason": "独立模型审核通过",
        }

    def test_employee_cannot_generate_and_nothing_else_runs(self):
        events = []
        with self.assertRaises(ReportServiceError) as caught:
            self._run(actor_value=actor("employee"), audit_checker=self._approved, persister=lambda s, v: {}, events=events)
        self.assertEqual(caught.exception.code, 4003)
        self.assertEqual(events, [])

    def test_unconfigured_fails_before_input_builder(self):
        events = []
        self.settings = make_settings(dify_m5_03_api_key="")
        with self.assertRaises(ReportServiceError) as caught:
            self._run(events=events, audit_checker=self._approved, persister=lambda s, v: {})
        self.assertEqual(caught.exception.code, 4004)
        self.assertEqual(caught.exception.data["required_env"], ["DIFY_M5_BASE_URL", "DIFY_M5_03_API_KEY"])
        self.assertEqual(events, [])

    def test_bad_input_period_does_not_call_model_or_save(self):
        events = []
        with self.assertRaises(ReportServiceError) as caught:
            self._run(report_type="daily_summary", period="2026-11-18~2026-11-19", audit_checker=self._approved, persister=lambda s, v: {}, events=events)
        self.assertEqual(caught.exception.code, 4220)
        self.assertEqual(events, ["builder"])

    def test_model_output_rejected_before_audit_or_database(self):
        events = []
        raw = json.dumps({**output_for("weekly_summary"), "extra": "not allowed"}, ensure_ascii=False)
        with self.assertRaises(ReportServiceError) as caught:
            self._run(
                caller=lambda settings, kind, inputs, current_actor: {
                    "data": {"status": "succeeded", "outputs": {"summary_report": raw}}
                },
                audit_checker=self._approved,
                persister=lambda s, v: {},
                events=events,
            )
        self.assertEqual(caught.exception.code, 4220)
        self.assertFalse(caught.exception.data["draft_saved"])
        self.assertEqual(events, ["builder", "caller"])

    def test_pending_audit_error_blocks_persister_and_never_claims_saved(self):
        events = []
        def pending(settings, request):
            raise AuditError(4003, "独立审计待定，未放行", {"audit_log_id": 7002, "audit_status": "pending"}, 200)
        with self.assertRaises(ReportServiceError) as caught:
            self._run(audit_checker=pending, persister=lambda s, v: {}, events=events)
        self.assertEqual(caught.exception.code, 4003)
        self.assertEqual(caught.exception.data["draft_saved"], False)
        self.assertEqual(caught.exception.data["ai_verified"], True)
        self.assertEqual(caught.exception.data["audit"]["audit_log_id"], 7002)
        self.assertEqual(events, ["builder", "caller", "audit"])

    def test_non_approved_result_is_fail_closed(self):
        for result in (
            {"audit_status": "pending", "audit_log_id": 7002},
            {"audit_status": "bypassed", "audit_log_id": 7002},
            {"audit_status": "approved"},
            None,
        ):
            events = []
            with self.subTest(result=result), self.assertRaises(ReportServiceError) as caught:
                self._run(audit_checker=lambda settings, request, result=result: result, persister=lambda s, v: {}, events=events)
            self.assertEqual(caught.exception.code, 4003)
            self.assertFalse(caught.exception.data["draft_saved"])
            self.assertEqual(events, ["builder", "caller", "audit"])

    def test_unexpected_audit_exception_blocks_persister(self):
        events = []
        def explode(settings, request):
            raise RuntimeError("audit unavailable")
        with self.assertRaises(ReportServiceError) as caught:
            self._run(audit_checker=explode, persister=lambda s, v: {}, events=events)
        self.assertEqual(caught.exception.code, 5000)
        self.assertFalse(caught.exception.data["draft_saved"])
        self.assertEqual(events, ["builder", "caller", "audit"])

    def test_approved_draft_is_isolated_and_escaped_for_each_type(self):
        for report_type in REPORT_TYPES:
            with self.subTest(report_type=report_type):
                captured = {}
                seen_requests = []
                def approve(settings, audit_request):
                    seen_requests.append(audit_request)
                    return self._approved(settings, audit_request)
                def save(settings, values):
                    captured.update(values)
                    return {"id": 991, "status": "completed", "is_formal": False, "is_current": False}
                result, events = self._run(report_type, audit_checker=approve, persister=save)
                self.assertEqual(events, ["builder", "caller", "audit", "persister"])
                self.assertEqual(result["report"]["id"], 991)
                self.assertEqual(captured["status"], "completed")
                self.assertEqual(captured["version_no"], 0)
                self.assertEqual(captured["is_formal"], 0)
                self.assertEqual(captured["is_current"], 0)
                self.assertEqual(captured["trigger_source"], "ai_draft")
                self.assertIsNone(captured["source_report_id"])
                self.assertIsNone(captured["schedule_id"])
                self.assertIsNone(captured["confirmed_by"])
                self.assertEqual(captured["generated_by"], 1)
                self.assertEqual(captured["report_content"]["ai_report"], report_ai.validate_report_output(
                    report_type, output_for(report_type),
                    employee_ids=frozenset({"7"}) if report_type == "daily_summary" else None,
                    ticket_refs=frozenset({"T-1"}) if report_type == "complaint_weekly" else None,
                ))
                rendered = captured["report_html"]
                self.assertNotIn("<script>", rendered)
                self.assertIn("AI 草稿", rendered)
                self.assertNotIn(TEST_KEY, json.dumps(captured, ensure_ascii=False, default=str))
                audit_request = seen_requests[0]
                self.assertEqual(audit_request.primary_model, PRIMARY_MODEL)
                self.assertEqual(audit_request.module_name, "M5-AI-通用报告草稿")
                self.assertEqual(audit_request.action_type, "db_write")
                self.assertEqual(audit_request.payload["planned_flags"]["version_no"], 0)
                self.assertEqual(audit_request.payload["generated_content"], captured["report_content"]["ai_report"])

    def test_persistence_error_returns_generic_failure_without_fabricated_row(self):
        def fail(settings, values):
            raise RuntimeError("insert failed: unit-placeholder-key")
        with self.assertRaises(ReportServiceError) as caught:
            self._run(audit_checker=self._approved, persister=fail)
        self.assertEqual(caught.exception.code, 5000)
        self.assertNotIn(TEST_KEY, caught.exception.message)
        self.assertNotIn("report", caught.exception.data or {})

    def test_dify_settings_use_bearer_header_and_configured_endpoint_only(self):
        seen = []
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return json.dumps(workflow_payload("customer_ops")).encode("utf-8")
        def fake_urlopen(request, timeout, context):
            seen.append((request, timeout, context))
            return Response()
        with patch.object(report_ai.urllib.request, "urlopen", fake_urlopen):
            payload = report_ai._call_dify(self.settings, "customer_ops", inputs_for("customer_ops"), actor())
        self.assertEqual(payload["data"]["status"], "succeeded")
        request, timeout, context = seen[0]
        self.assertEqual(request.full_url, "https://dify.invalid/v1/workflows/run")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {TEST_KEY}")
        self.assertEqual(timeout, 90.0)
        self.assertIsNotNone(context)


class HttpEndpointTests(unittest.TestCase):
    def setUp(self):
        self.settings = make_settings()
        app.state.settings = self.settings
        app.dependency_overrides[get_report_actor] = lambda: actor()
        app.dependency_overrides[get_settings] = lambda: self.settings
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_endpoint_injects_actor_and_settings_and_returns_envelope(self):
        captured = {}
        def fake(settings, current_actor, *, report_type, report_date):
            captured.update(settings=settings, actor=current_actor, report_type=report_type, report_date=report_date)
            return {"report": {"id": 123}, "ai_run": {"provider": "dify"}}
        with patch("routers.report_ai.generate_ai_report_draft", fake):
            response = self.client.post("/api/junjie/report/ai-drafts", json={"report_type": "weekly_summary", "report_date": "2026-11-08"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["code"], 0)
        self.assertEqual(body["data"]["report"]["id"], 123)
        self.assertEqual(captured["report_type"], "weekly_summary")
        self.assertEqual(captured["actor"].id, 1)
        self.assertEqual(captured["settings"].dify_m5_base_url, "https://dify.invalid/v1")

    def test_business_refusal_keeps_http_envelope_and_machine_readable_data(self):
        def refuse(*args, **kwargs):
            raise ReportServiceError(4003, "独立审计待定，未放行", {"draft_saved": False, "ai_verified": True})
        with patch("routers.report_ai.generate_ai_report_draft", refuse):
            response = self.client.post("/api/junjie/report/ai-drafts", json={"report_type": "customer_ops", "report_date": "2026-11-18"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["code"], 4003)
        self.assertEqual(body["message"], "独立审计待定，未放行")
        self.assertFalse(body["data"]["draft_saved"])
        self.assertEqual(set(body["data"]), {"draft_saved", "ai_verified"})

    def test_endpoint_validation_error_has_no_audit_or_persistence_side_effects(self):
        with patch("routers.report_ai.generate_ai_report_draft") as generate:
            response = self.client.post("/api/junjie/report/ai-drafts", json={"report_type": "weekly_summary", "report_date": "not-a-date"})
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.json()["code"], 0)
        generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
