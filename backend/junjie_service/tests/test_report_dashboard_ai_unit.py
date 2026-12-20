"""M5-08 看板 AI 解读与演示身份列表的纯单元测试（不连接数据库或 Dify）。"""

from __future__ import annotations

import json
import unittest
import urllib.error
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

from pydantic import ValidationError

from config import Settings
from schemas.report_dashboard import DashboardSummaryRequest
from services import dashboard_ai, dashboard_service
from services.report_permissions import Actor
from services.report_service import ReportServiceError

API_URL = "https://dify.invalid/v1/workflows/run"
TEST_KEY = "unit-test-placeholder-key"


def make_settings(**overrides) -> Settings:
    values = dict(
        mysql_host="127.0.0.1",
        mysql_port=3307,
        mysql_database="education_service",
        mysql_user="root",
        mysql_password="unit-test-db-placeholder",
        dify_m5_08_api_url=API_URL,
        dify_m5_08_api_key=TEST_KEY,
        dify_m5_08_timeout_seconds=12.5,
    )
    values.update(overrides)
    return Settings(**values)


def admin() -> Actor:
    return Actor(
        id=1,
        real_name="管理员",
        user_type="admin",
        role_code="admin",
        role_status=1,
        department="总经办",
        status="normal",
    )


def sample_evaluation() -> dict:
    return {
        "dashboard": {
            "id": 9,
            "title": "全域客户经营月报",
            "report_type": "customer_ops",
            "widgets": [{"widget_id": "w1", "metric_key": "customer_signed_leads"}],
            "refresh_interval_seconds": 300,
            "recipients": [1, 2],
        },
        "report_date": "2026-11-18",
        "period": {
            "start_date": "2026-11-01",
            "end_date": "2026-11-30",
            "prev_start_date": "2026-10-01",
            "prev_end_date": "2026-10-31",
            "timezone": "Asia/Shanghai",
        },
        "refreshed_at": "2026-11-18T10:00:00+08:00",
        "metrics": [
            {
                "metric_key": "customer_new_leads_mom_rate",
                "label": "线索环比增速",
                "value": 133.33,
                "unit": "%",
                "description": "本月新增线索相对上月的增速。",
                "formula": "（本月 − 上月）/ 上月 × 100",
                "source_tables": ["crm_lead"],
                "time_range": {"start": "2026-11-01"},
                "params": {"start_at": "2026-11-01 00:00:00"},
                "sql_template": "SELECT ? AS value -- never export raw SQL",
                "value_mode": "scalar",
                "widget_id": "w1",
                "widget_title": "线索环比",
                "chart_type": "number",
            },
            {
                "metric_key": "customer_revenue",
                "label": "收入",
                "value": Decimal("12.50"),
                "unit": "万元",
                "description": "脱敏样例。",
                "formula": "SUM(amount)",
                "source_tables": ["crm_contract"],
                "sql_template": "SELECT amount FROM private_table",
            },
        ],
    }


def summary_data(**overrides) -> dict:
    data = {
        "summary": " 本期线索规模扩大，原文数字按指标原样引用。 ",
        "highlights": [" 新增线索保持增长 "],
        "risks": [],
        "suggestions": ["继续核对渠道转化"],
    }
    data.update(overrides)
    return data


def summary_json(**overrides) -> str:
    return json.dumps(summary_data(**overrides), ensure_ascii=False)


def dify_payload(**data_overrides) -> dict:
    data = {
        "status": "succeeded",
        "workflow_run_id": "run-unit-001",
        "elapsed_time": 1.25,
        "total_tokens": 321,
        "outputs": {"summary_report": summary_json()},
    }
    data.update(data_overrides)
    return {"workflow_run_id": "run-unit-001", "data": data}


class FakeResponse:
    def __init__(self, payload):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.raw = raw

    def read(self):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class SummaryAvailabilityTests(unittest.TestCase):
    def test_both_url_and_key_required(self):
        self.assertFalse(dashboard_ai.summary_available(make_settings(dify_m5_08_api_url="", dify_m5_08_api_key="")))
        self.assertFalse(dashboard_ai.summary_available(make_settings(dify_m5_08_api_url="", dify_m5_08_api_key=TEST_KEY)))
        self.assertFalse(dashboard_ai.summary_available(make_settings(dify_m5_08_api_url=API_URL, dify_m5_08_api_key="")))
        self.assertFalse(dashboard_ai.summary_available(make_settings(dify_m5_08_api_url="  ", dify_m5_08_api_key="  ")))
        self.assertTrue(dashboard_ai.summary_available(make_settings()))

    def test_unconfigured_fails_closed_after_evaluation_without_calling_upstream(self):
        settings = make_settings(dify_m5_08_api_key="")
        with patch.object(dashboard_ai, "evaluate_dashboard", return_value=sample_evaluation()) as evaluate, patch.object(
            dashboard_ai, "_call_dify"
        ) as upstream:
            with self.assertRaises(ReportServiceError) as caught:
                dashboard_ai.generate_dashboard_summary(settings, admin(), 9, date(2026, 11, 18))
        error = caught.exception
        self.assertEqual(error.code, 4004)
        self.assertIn("尚未配置", error.message)
        self.assertEqual(error.data["available"], False)
        self.assertEqual(error.data["required_env"], ["DIFY_M5_08_API_URL", "DIFY_M5_08_API_KEY"])
        evaluate.assert_called_once_with(settings, admin(), 9, date(2026, 11, 18))
        upstream.assert_not_called()


class SummaryInputContractTests(unittest.TestCase):
    def test_inputs_are_five_strings_and_never_include_sql_or_config(self):
        inputs = dashboard_ai.build_summary_inputs(sample_evaluation(), 9)
        self.assertEqual(set(inputs), {"dashboard_title", "report_type", "date_range", "sql_stats", "metric_definitions"})
        self.assertTrue(all(isinstance(value, str) for value in inputs.values()))
        self.assertEqual(inputs["dashboard_title"], "全域客户经营月报")
        self.assertEqual(inputs["report_type"], "customer_ops")
        self.assertEqual(inputs["date_range"], "2026-11-01~2026-11-30")
        for serialized in (inputs["sql_stats"], inputs["metric_definitions"]):
            self.assertNotIn("private_table", serialized)
            self.assertNotIn("never export raw SQL", serialized)
            self.assertNotIn(TEST_KEY, serialized)

        facts = json.loads(inputs["sql_stats"])
        self.assertEqual(set(facts), {"dashboard_id", "report_type", "report_date", "period", "metrics"})
        self.assertEqual(facts["dashboard_id"], 9)
        self.assertEqual(facts["report_date"], "2026-11-18")
        self.assertEqual(facts["metrics"][0], {
            "metric_key": "customer_new_leads_mom_rate",
            "label": "线索环比增速",
            "value": 133.33,
            "unit": "%",
        })
        # Decimal 不是 JSON number；按字符串传值，避免私自转换口径。
        self.assertEqual(facts["metrics"][1]["value"], "12.50")
        self.assertNotIn("recipients", facts)
        self.assertNotIn("widgets", facts)

        definitions = json.loads(inputs["metric_definitions"])
        self.assertEqual(len(definitions), 2)
        self.assertEqual(set(definitions[0]), {"metric_key", "label", "unit", "description", "formula", "source_tables"})
        self.assertEqual(definitions[0]["formula"], "（本月 − 上月）/ 上月 × 100")
        self.assertNotIn("widget_title", definitions[0])

    def test_request_body_only_allows_report_date(self):
        self.assertIsNone(DashboardSummaryRequest().report_date)
        self.assertEqual(DashboardSummaryRequest(report_date="2026-11-18").report_date, date(2026, 11, 18))
        with self.assertRaises(ValidationError):
            DashboardSummaryRequest(report_date="2026-02-31")
        with self.assertRaises(ValidationError):
            DashboardSummaryRequest(report_date="2026-11-18", metric_keys=["customer_signed_leads"])


class UpstreamContractTests(unittest.TestCase):
    def test_extract_summary_success_and_token_fallback(self):
        text, meta = dashboard_ai._extract_summary(dify_payload())
        self.assertEqual(
            text,
            '{"summary":"本期线索规模扩大，原文数字按指标原样引用。","highlights":["新增线索保持增长"],"risks":[],"suggestions":["继续核对渠道转化"]}',
        )
        self.assertEqual(json.loads(text), summary_data(summary=summary_data()["summary"].strip(), highlights=["新增线索保持增长"]))
        self.assertEqual(meta, {"workflow_run_id": "run-unit-001", "elapsed_time": 1.25, "total_tokens": 321})

        payload = dify_payload(total_tokens=None, metadata={"usage": {"total_tokens": 99}})
        self.assertEqual(dashboard_ai._extract_summary(payload)[1]["total_tokens"], 99)
        payload = dify_payload()
        payload["data"].pop("workflow_run_id")
        payload["data"]["id"] = "fallback-id"
        self.assertEqual(dashboard_ai._extract_summary(payload)[1]["workflow_run_id"], "fallback-id")

    def test_extract_summary_rejects_unsuccessful_or_missing_output(self):
        cases = {
            "missing data": {"workflow_run_id": "x"},
            "failed": dify_payload(status="failed"),
            "running": dify_payload(status="running"),
            "missing outputs": dify_payload(outputs=None),
            "non-string output": dify_payload(outputs={"summary_report": summary_data()}),
            "blank output": dify_payload(outputs={"summary_report": "   "}),
            "missing summary key": dify_payload(outputs={"other": "x"}),
            "plain prose": dify_payload(outputs={"summary_report": "本期线索规模扩大。"}),
            "markdown fence": dify_payload(outputs={"summary_report": "```json\n" + summary_json() + "\n```"}),
            "trailing prose": dify_payload(outputs={"summary_report": summary_json() + " 以上为解读"}),
            "array root": dify_payload(outputs={"summary_report": "[]"}),
            "think prefix": dify_payload(outputs={"summary_report": "<think>内部推理</think>\n" + summary_json()}),
            "think in field": dify_payload(outputs={"summary_report": summary_json(summary="<THINK>先看指标</THINK>本期增长")}),
            "unclosed reasoning tag": dify_payload(outputs={"summary_report": summary_json(summary="<reasoning>先看指标")}),
            "missing field": dify_payload(outputs={"summary_report": json.dumps({k: v for k, v in summary_data().items() if k != "risks"}, ensure_ascii=False)}),
            "extra field": dify_payload(outputs={"summary_report": summary_json(reasoning="内部推理")}),
            "duplicate key": dify_payload(outputs={"summary_report": summary_json()[:-1] + ',"summary":"覆盖"}' }),
            "blank summary": dify_payload(outputs={"summary_report": summary_json(summary="   ")}),
            "null summary": dify_payload(outputs={"summary_report": summary_json(summary=None)}),
            "list instead of summary": dify_payload(outputs={"summary_report": summary_json(summary=["增长"])}),
            "wrong list type": dify_payload(outputs={"summary_report": summary_json(risks="无")}),
            "list item not string": dify_payload(outputs={"summary_report": summary_json(highlights=["增长", 3])}),
            "blank list item": dify_payload(outputs={"summary_report": summary_json(suggestions=["   "])}),
            "too many list items": dify_payload(outputs={"summary_report": summary_json(highlights=["x"] * 51)}),
            "overlong raw": dify_payload(outputs={"summary_report": summary_json(summary="长" * dashboard_ai.MAX_SUMMARY_REPORT_CHARS)}),
        }
        for label, payload in cases.items():
            with self.subTest(label=label), self.assertRaises((ValueError, TypeError)):
                dashboard_ai._extract_summary(payload)

    def test_extract_summary_accepts_empty_lists_and_rejects_non_object_types(self):
        text, _ = dashboard_ai._extract_summary(dify_payload(outputs={"summary_report": summary_json(highlights=[], risks=[], suggestions=[])}))
        self.assertEqual(json.loads(text), {"summary": "本期线索规模扩大，原文数字按指标原样引用。", "highlights": [], "risks": [], "suggestions": []})
        with self.assertRaises(ValueError):
            dashboard_ai._extract_summary(dify_payload(outputs={"summary_report": "null"}))

    def test_call_dify_uses_bearer_blocking_body_and_configured_timeout(self):
        response = FakeResponse(dify_payload())
        with patch.object(dashboard_ai.urllib.request, "urlopen", return_value=response) as opened:
            payload = dashboard_ai._call_dify(make_settings(), {"dashboard_title": "测试"}, admin())
        self.assertEqual(payload["data"]["status"], "succeeded")
        request = opened.call_args.args[0]
        self.assertEqual(request.full_url, API_URL)
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {TEST_KEY}")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        sent = json.loads(request.data.decode("utf-8"))
        self.assertEqual(sent, {"inputs": {"dashboard_title": "测试"}, "response_mode": "blocking", "user": "junjie-m5-08-1"})
        self.assertEqual(opened.call_args.kwargs["timeout"], 12.5)

    def test_call_dify_rejects_non_json_or_nonzero_code(self):
        with patch.object(dashboard_ai.urllib.request, "urlopen", return_value=FakeResponse(b"not-json")):
            with self.assertRaises(ValueError):
                dashboard_ai._call_dify(make_settings(), {}, admin())
        with patch.object(dashboard_ai.urllib.request, "urlopen", return_value=FakeResponse({"code": "provider_error"})):
            with self.assertRaises(ValueError):
                dashboard_ai._call_dify(make_settings(), {}, admin())


class GenerateSummaryTests(unittest.TestCase):
    def test_success_reuses_authorized_evaluation_and_returns_metadata(self):
        settings = make_settings()
        evaluation = sample_evaluation()
        with patch.object(dashboard_ai, "evaluate_dashboard", return_value=evaluation) as evaluate, patch.object(
            dashboard_ai, "_call_dify", return_value=dify_payload()
        ) as upstream:
            result = dashboard_ai.generate_dashboard_summary(settings, admin(), 9, "2026-11-18")
        evaluate.assert_called_once_with(settings, admin(), 9, "2026-11-18")
        sent_inputs = upstream.call_args.args[1]
        self.assertEqual(set(sent_inputs), {"dashboard_title", "report_type", "date_range", "sql_stats", "metric_definitions"})
        self.assertEqual(result["available"], True)
        self.assertEqual(json.loads(result["summary"]), summary_data(summary="本期线索规模扩大，原文数字按指标原样引用。", highlights=["新增线索保持增长"]))
        self.assertEqual(result["dashboard_id"], 9)
        self.assertEqual(result["report_date"], "2026-11-18")
        self.assertEqual(result["period"], evaluation["period"])
        self.assertEqual(result["workflow_run_id"], "run-unit-001")
        self.assertEqual(result["total_tokens"], 321)
        self.assertEqual(result["elapsed_time"], 1.25)
        self.assertEqual(result["number_guard"], {"passed": True, "basis": "server_metric_values"})
        triggered = datetime.fromisoformat(result["triggered_at"])
        self.assertIsNotNone(triggered.tzinfo)
        self.assertEqual(triggered.utcoffset().total_seconds(), 8 * 3600)

    def test_success_accepts_only_numbers_grounded_in_authorized_evaluation(self):
        evaluation = sample_evaluation()
        grounded = summary_json(
            summary="2026年11月线索环比增速为133.33%，收入12.5万元。",
            highlights=["收入保持稳定。"],
            risks=["线索增速变化需结合上月基数判断。"],
            suggestions=["继续核对线索渠道质量。"],
        )
        payload = dify_payload(outputs={"summary_report": grounded})
        with patch.object(dashboard_ai, "evaluate_dashboard", return_value=evaluation), patch.object(
            dashboard_ai, "_call_dify", return_value=payload
        ) as upstream:
            result = dashboard_ai.generate_dashboard_summary(make_settings(), admin(), 9, "2026-11-18")
        self.assertEqual(upstream.call_count, 1)
        self.assertEqual(json.loads(result["summary"])["summary"], "2026年11月线索环比增速为133.33%，收入12.5万元。")
        self.assertTrue(result["number_guard"]["passed"])

    def test_untrusted_number_retries_once_then_succeeds(self):
        first = dify_payload(outputs={"summary_report": summary_json(summary="收入为99.99万元。")})
        second = dify_payload(outputs={"summary_report": summary_json(summary="收入为12.50万元。")})
        with patch.object(dashboard_ai, "evaluate_dashboard", return_value=sample_evaluation()), patch.object(
            dashboard_ai, "_call_dify", side_effect=[first, second]
        ) as upstream:
            result = dashboard_ai.generate_dashboard_summary(make_settings(), admin(), 9, "2026-11-18")
        self.assertEqual(upstream.call_count, 2)
        self.assertEqual(json.loads(result["summary"])["summary"], "收入为12.50万元。")
        self.assertTrue(result["number_guard"]["passed"])

    def test_untrusted_number_twice_fails_closed_without_returning_model_text(self):
        cases = {
            "invented": "收入为99.99万元。",
            "rounded": "收入为12.5万元，线索增速为133.3%。",
            "wrong-unit": "线索环比增速为133.33万元。",
            "chinese-numeral": "线索环比增速百分之五十。",
            "outside-date": "2025年11月线索保持增长。",
        }
        for label, text in cases.items():
            with self.subTest(label=label):
                bad = dify_payload(outputs={"summary_report": summary_json(summary=text)})
                with patch.object(dashboard_ai, "evaluate_dashboard", return_value=sample_evaluation()), patch.object(
                    dashboard_ai, "_call_dify", return_value=bad
                ) as upstream:
                    with self.assertRaises(ReportServiceError) as caught:
                        dashboard_ai.generate_dashboard_summary(make_settings(), admin(), 9, "2026-11-18")
                self.assertEqual(upstream.call_count, 2)
                self.assertEqual(caught.exception.code, 5020)
                self.assertEqual(caught.exception.message, "AI 解读服务调用失败，请稍后重试")
                self.assertEqual(caught.exception.data, {"available": True, "reason": "SummaryNumberError"})
                self.assertNotIn(text, str(caught.exception))
                self.assertNotIn("99.99", str(caught.exception))

    def test_permission_error_takes_precedence_over_unconfigured_status_and_upstream(self):
        with patch.object(dashboard_ai, "evaluate_dashboard", side_effect=ReportServiceError(4003, "无权访问该看板")) as evaluate, patch.object(
            dashboard_ai, "_call_dify"
        ) as upstream:
            with self.assertRaises(ReportServiceError) as caught:
                dashboard_ai.generate_dashboard_summary(make_settings(dify_m5_08_api_url="", dify_m5_08_api_key=""), admin(), 12, None)
        self.assertEqual(caught.exception.code, 4003)
        evaluate.assert_called_once()
        upstream.assert_not_called()

    def test_upstream_failures_map_to_generic_5020_without_leaking_details(self):
        cases = [
            ("http", urllib.error.HTTPError(API_URL, 503, "provider busy", hdrs=None, fp=None), {"available": True, "upstream_status": 503}),
            ("url", urllib.error.URLError("secret internal hostname"), {"available": True, "reason": "URLError"}),
            ("timeout", TimeoutError("secret timeout detail"), {"available": True, "reason": "TimeoutError"}),
            ("bad-json", json.JSONDecodeError("secret raw body", "secret raw body", 0), {"available": True, "reason": "JSONDecodeError"}),
        ]
        for label, failure, expected_data in cases:
            with self.subTest(label=label), patch.object(dashboard_ai, "evaluate_dashboard", return_value=sample_evaluation()), patch.object(
                dashboard_ai, "_call_dify", side_effect=failure
            ):
                with self.assertRaises(ReportServiceError) as caught:
                    dashboard_ai.generate_dashboard_summary(make_settings(), admin(), 9, "2026-11-18")
                error = caught.exception
                self.assertEqual(error.code, 5020)
                self.assertEqual(error.message, "AI 解读服务调用失败，请稍后重试")
                self.assertEqual(error.data, expected_data)
                self.assertNotIn("secret", str(error).lower())
                self.assertNotIn(TEST_KEY, str(error))

    def test_invalid_output_retries_once_then_returns_success(self):
        first = dify_payload(outputs={"summary_report": "<think>内部推理</think>"})
        second = dify_payload()
        with patch.object(dashboard_ai, "evaluate_dashboard", return_value=sample_evaluation()), patch.object(
            dashboard_ai, "_call_dify", side_effect=[first, second]
        ) as upstream:
            result = dashboard_ai.generate_dashboard_summary(make_settings(), admin(), 9, "2026-11-18")
        self.assertEqual(upstream.call_count, 2)
        self.assertEqual(json.loads(result["summary"])["summary"], "本期线索规模扩大，原文数字按指标原样引用。")
        self.assertEqual(result["workflow_run_id"], "run-unit-001")

    def test_invalid_output_twice_fails_closed_after_two_attempts(self):
        bad = dify_payload(outputs={"summary_report": "<think>只有内部推理</think>"})
        with patch.object(dashboard_ai, "evaluate_dashboard", return_value=sample_evaluation()), patch.object(
            dashboard_ai, "_call_dify", return_value=bad
        ) as upstream:
            with self.assertRaises(ReportServiceError) as caught:
                dashboard_ai.generate_dashboard_summary(make_settings(), admin(), 9, "2026-11-18")
        self.assertEqual(upstream.call_count, 2)
        self.assertEqual(caught.exception.code, 5020)
        self.assertEqual(caught.exception.message, "AI 解读服务调用失败，请稍后重试")
        self.assertEqual(caught.exception.data, {"available": True, "reason": "ValueError"})
        self.assertNotIn("think", str(caught.exception).lower())

    def test_transport_errors_are_not_retried(self):
        with patch.object(dashboard_ai, "evaluate_dashboard", return_value=sample_evaluation()), patch.object(
            dashboard_ai, "_call_dify", side_effect=TimeoutError("secret timeout")
        ) as upstream:
            with self.assertRaises(ReportServiceError) as caught:
                dashboard_ai.generate_dashboard_summary(make_settings(), admin(), 9, "2026-11-18")
        self.assertEqual(upstream.call_count, 1)
        self.assertEqual(caught.exception.data, {"available": True, "reason": "TimeoutError"})


class SharedDashboardReadOnlyTests(unittest.TestCase):
    def test_non_management_readonly_roles_cannot_trigger_ai_summary(self):
        readonly_actors = [
            Actor(
                id=4,
                real_name="陈顾问",
                user_type="employee",
                role_code="employee",
                role_status=1,
                department="双元制与新加坡项目组",
                status="normal",
            ),
            Actor(
                id=12,
                real_name="杨老师",
                user_type="employee",
                role_code="team_leader",
                role_status=1,
                department="学生心理关怀中心",
                status="normal",
            ),
        ]
        for readonly in readonly_actors:
            with self.subTest(actor=readonly.id), patch.object(
                dashboard_ai, "evaluate_dashboard"
            ) as evaluate, patch.object(dashboard_ai, "_call_dify") as upstream:
                with self.assertRaises(ReportServiceError) as caught:
                    dashboard_ai.generate_dashboard_summary(make_settings(), readonly, 10, "2026-11-08")
                self.assertEqual(caught.exception.code, 4003)
                self.assertEqual(caught.exception.message, "当前账号只读查看看板，不能触发 AI 解读")
                evaluate.assert_not_called()
                upstream.assert_not_called()


class WorkspaceActorsTests(unittest.TestCase):
    def test_actor_list_has_only_safe_fields_and_filters_viewer_roles(self):
        captured = {}

        class Cursor:
            def execute(self, sql, params=None):
                captured["sql"] = sql
                captured["params"] = params

            def fetchall(self):
                return [
                    {"id": 1, "real_name": "系统管理员", "department": "总经办", "role_code": "admin", "role_name": "管理员"},
                    {"id": 2, "real_name": "张经理", "department": "国际留学与市场销售部", "role_code": "manager", "role_name": "经理", "password": "must-not-leak"},
                ]

        class Scope:
            def __enter__(self):
                return Cursor()

            def __exit__(self, exc_type, exc, tb):
                return False

        with patch.object(dashboard_service, "db_cursor", MagicMock(return_value=Scope())):
            actors = dashboard_service.list_dashboard_actors(make_settings())
        self.assertEqual(actors, [
            {"id": 1, "real_name": "系统管理员", "department": "总经办", "role_code": "admin", "role_name": "管理员"},
            {"id": 2, "real_name": "张经理", "department": "国际留学与市场销售部", "role_code": "manager", "role_name": "经理"},
        ])
        self.assertTrue(all(set(row) == {"id", "real_name", "department", "role_code", "role_name"} for row in actors))
        self.assertIsInstance(actors[0]["id"], int)
        sql = " ".join(captured["sql"].split())
        self.assertIn("FROM sys_user u", sql)
        self.assertIn("INNER JOIN sys_role r", sql)
        self.assertIn("r.status = 1", sql)
        self.assertIn("u.status = 'normal'", sql)
        self.assertIn("r.role_code IN ('admin', 'manager')", sql)
        self.assertIn("ORDER BY u.id ASC", sql)
        self.assertNotIn("password", sql.lower())
        self.assertIsNone(captured["params"])


if __name__ == "__main__":
    unittest.main()
