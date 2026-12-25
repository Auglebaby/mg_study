"""批准设计的纯函数/契约回归：不连接数据库、不调用真实模型。"""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from config import Settings
from schemas.daily_management import ManagementSummaryRequest
from services import management_ai as ai
from services.daily_management import business_today, completeness
from services.report_permissions import Actor
from services.report_service import ReportServiceError


def actor(ident=1, role="employee", user_type="employee", dept="教务与学生服务部"):
    return Actor(ident, "测试用户", user_type, role, 1, dept, "normal")


def settings(**overrides):
    base = dict(mysql_host="127.0.0.1", mysql_port=3306, mysql_database="unused",
                mysql_user="unused", mysql_password="unused")
    base.update(overrides)
    return Settings(**base)


VALID = {
    "summary": "本日共 2 人应交，1 人按时提交，团队推进平稳。",
    "highlights": ["完成 3 份材料核对"],
    "risks": ["一项风险"],
    "coordination": [],
    "follow_ups": ["跟进明日计划"],
}
EVIDENCE = {
    "stats": {
        "due_count": 2, "submitted_count": 1, "unsubmitted_count": 1,
        "on_time_count": 1, "late_count": 0, "overdue_count": 1, "submission_rate": 50.0,
    },
    "reports": [{"employee_name": "甲", "submitted_at": "2026-12-21T09:30:00", "completed_today": "完成 3 份材料核对"}],
}


class SummaryValidationTests(unittest.TestCase):
    def test_valid_five_keys_and_grounding(self):
        result = ai.validate_normalized_summary(json.dumps(VALID, ensure_ascii=False))
        ai.check_numeric_grounding(result, EVIDENCE)
        self.assertEqual(set(result), ai._ALL_KEYS)

    def test_reject_missing_extra_bad_type_empty_and_control(self):
        for mutate in [
            lambda d: d.pop("risks"),
            lambda d: d.update({"extra": "x"}),
            lambda d: d.update({"highlights": ["ok", 1]}),
            lambda d: d.update({"follow_ups": [""]}),
            lambda d: d.update({"summary": "合法\n换行"}),
            lambda d: d.update({"summary": ""}),
            lambda d: d.update({"summary": "长" * (ai.MAX_SUMMARY_CHARS + 1)}),
        ]:
            item = json.loads(json.dumps(VALID, ensure_ascii=False))
            mutate(item)
            with self.subTest(item=item), self.assertRaises(ValueError):
                ai.validate_normalized_summary(json.dumps(item, ensure_ascii=False))

    def test_numbers_must_come_from_authority_and_reject_whole(self):
        ai.check_numeric_grounding(VALID, EVIDENCE)
        for text in ["本日新增 99 人", "提交率 88.8%", "第一组完成 3 份材料，另有 7 项"]:
            item = dict(VALID, highlights=[text])
            with self.subTest(text=text), self.assertRaises(ValueError):
                ai.check_numeric_grounding(item, EVIDENCE)


class SummaryCallTests(unittest.TestCase):
    def setUp(self):
        self.settings = settings(dify_m3_05_base_url="https://example.invalid/v1", dify_m3_05_api_key="test")
        self.requester = ManagementSummaryRequest(report_date="2026-12-21", target_type="department", target_id=3)

    def test_unavailable_fails_before_any_caller(self):
        called = []
        with patch.object(ai, "_build_authority", side_effect=AssertionError("must not query")):
            with self.assertRaises(ReportServiceError) as ctx:
                ai.generate_management_summary(settings(), actor(), self.requester, workflow_caller=lambda *a: called.append(1))
        self.assertEqual(ctx.exception.code, ai.CODE_UNAVAILABLE)
        self.assertEqual(called, [])

    def test_success_read_only_wrapper_whitelists_meta(self):
        supplied = {
            "data": {"status": "succeeded", "outputs": {"summary_report": json.dumps(VALID, ensure_ascii=False)},
                     "elapsed_time": 1.25, "total_tokens": 77},
            "workflow_run_id": "run-test",
        }
        captured = {}

        def fake_caller(settings, inputs, who):
            captured.update(inputs)
            return supplied

        with patch.object(ai, "_build_authority", return_value=("测试部", {"evidence": EVIDENCE, "meta": {
            "target": {"type": "department", "id": 3, "name": "测试部"}, "report_date": "2026-12-21",
            "stats": EVIDENCE["stats"], "submitted_employee_count": 1, "inputs_sha256": "abc"}}, {"period_type": "day"})):
            output = ai.generate_management_summary(self.settings, actor(), self.requester, workflow_caller=fake_caller)
        self.assertEqual(set(captured), {"period_type"})
        self.assertEqual(output["summary_report"], VALID)
        self.assertEqual(output["ai_run"]["workflow_run_id"], "run-test")
        self.assertFalse(output["ai_run"]["persisted"])
        self.assertEqual(output["ledger_summary"], EVIDENCE["stats"])
        self.assertNotIn("raw", output)
        self.assertNotIn("data", output)

    def test_upstream_non_success_or_bad_output_never_returns_body(self):
        bad_payloads = [
            {"data": {"status": "failed", "outputs": {"normalized_json": json.dumps(VALID)}}},
            {"data": {"status": "succeeded", "outputs": {"normalized_json": json.dumps(VALID)}}},
            {"data": {"status": "succeeded", "outputs": {"summary_report": "{bad"}}},
            {"data": {"status": "succeeded", "outputs": {"summary_report": json.dumps(dict(VALID, summary="新增 99 人"), ensure_ascii=False)}}},
        ]
        authority = ("测试部", {"evidence": EVIDENCE, "meta": {"target": {"type": "department", "id": 3, "name": "测试部"},
                     "report_date": "2026-12-21", "stats": EVIDENCE["stats"], "submitted_employee_count": 1,
                     "inputs_sha256": "abc"}}, {"period_type": "day"})
        for payload in bad_payloads:
            with patch.object(ai, "_build_authority", return_value=authority):
                with self.subTest(payload=payload), self.assertRaises(ReportServiceError) as ctx:
                    ai.generate_management_summary(self.settings, actor(), self.requester, workflow_caller=lambda *a: payload)
                self.assertIn(ctx.exception.code, {ai.CODE_UPSTREAM, ai.CODE_VALIDATION})
                self.assertNotIn("summary_report", ctx.exception.data or {})


class ClockAndCompletenessTests(unittest.TestCase):
    def test_static_personal_ledger_route_precedes_date_parameter(self):
        from main import app
        paths = list(app.openapi().get("paths", {}))
        self.assertLess(paths.index("/api/junjie/daily-reports/me/ledger"),
                        paths.index("/api/junjie/daily-reports/me/{report_date}"))

    def test_business_today_is_shanghai(self):
        from datetime import datetime, timezone
        self.assertEqual(business_today(settings(), now=datetime(2026, 12, 21, 15, 59, tzinfo=timezone.utc)).isoformat(), "2026-12-21")
        self.assertEqual(business_today(settings(), now=datetime(2026, 12, 21, 16, 0, tzinfo=timezone.utc)).isoformat(), "2026-12-22")

    def test_completeness_counts_three_real_blocks_not_derived_key_progress(self):
        row = {"content": "完成一项", "key_progress": ["完成一项", "又一项"], "risks": None, "next_plan": "明日跟进"}
        result = completeness(row)
        self.assertEqual(result["filled"], 2)
        self.assertEqual(result["total"], 3)
        self.assertEqual(completeness(None)["filled"], 0)


if __name__ == "__main__":
    unittest.main()
