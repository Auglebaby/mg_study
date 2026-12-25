"""Read-only daily analysis: strict structure, numeric grounding and fail-closed IO."""
from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from services.daily_analysis import (
    _numeric_tokens,
    build_daily_analysis,
    normalize_analysis,
    validate_numeric_grounding,
)
from services.report_permissions import Actor
from services.report_service import ReportServiceError


def analysis(**overrides):
    value = {
        "overall": "原文说明了已完成的工作，但对结果和后续安排着墨较少，可补充具体情况。",
        "completed": ["核对了学员日报。"],
        "risks_or_gaps": ["家长反馈的处理结果原文未说明。"],
        "manager_brief": "已核对学员日报，后续结果原文未说明。",
        "suggestions": ["补充家长反馈的处理结果。"],
    }
    value.update(overrides)
    return value


def settings(**overrides):
    value = dict(
        report_timezone="Asia/Shanghai",
        dify_daily_analysis_base_url="https://analysis.invalid/v1",
        dify_daily_analysis_api_key="unit-test-key",
        dify_daily_analysis_timeout_seconds=60.0,
        dify_daily_analysis_insecure_tls=False,
    )
    value.update(overrides)
    return SimpleNamespace(**value)


ACTOR = Actor(4, "陈顾问", "employee", "employee", 1, "双元制与新加坡项目组", "normal")
DAY = "2026-12-19"
SOURCE = "今天核对了学员日报，跟进3位家长反馈。发现两名学员缺语言成绩证明，已提醒同事。明天继续整理交接材料。"


class DailyAnalysisUnitTests(unittest.TestCase):
    def test_strict_contract_accepts_model_limits_and_rejects_shape_changes(self):
        parsed = normalize_analysis(json.dumps(analysis(), ensure_ascii=False))
        self.assertEqual(set(parsed), {"overall", "completed", "risks_or_gaps", "manager_brief", "suggestions"})
        extended = analysis(
            completed=[f"完成事项{i}" for i in range(12)],
            risks_or_gaps=[f"原文未说明事项{i}" for i in range(8)],
            suggestions=[f"建议{i}" for i in range(4)],
        )
        self.assertEqual(len(normalize_analysis(json.dumps(extended, ensure_ascii=False))["completed"]), 12)
        bad_values = [
            {**analysis(), "score": 80},
            {k: v for k, v in analysis().items() if k != "manager_brief"},
            analysis(completed=[f"完成事项{i}" for i in range(13)]),
            analysis(risks_or_gaps=[f"缺项{i}" for i in range(9)]),
            analysis(suggestions=[f"建议{i}" for i in range(5)]),
            analysis(overall="太短"),
            analysis(completed=[1]),
            analysis(overall="含\x00非法字符的足够长分析文字"),
            "not-json",
        ]
        for value in bad_values:
            raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            with self.subTest(value=raw[:60]):
                with self.assertRaises((ValueError, TypeError)):
                    normalize_analysis(raw)

    def test_numeric_grounding_compares_values_and_percents_without_rewriting(self):
        self.assertEqual(_numeric_tokens("跟进3位家长，三份材料，完成50%"), {"n:3", "p:50"})
        validate_numeric_grounding(SOURCE, normalize_analysis(json.dumps(analysis(), ensure_ascii=False)))
        for grounded in ("已跟进3位家长反馈。", "已跟进三位家长反馈。", "两名学员需要补材料。"):
            with self.subTest(grounded=grounded):
                validate_numeric_grounding(SOURCE, analysis(completed=[grounded]))
        for fabricated in ("已跟进4位家长反馈。", "材料补齐率达到50%。", "预计明天完成5项。", "2026年12月完成交接。"):
            with self.subTest(fabricated=fabricated):
                with self.assertRaises(ValueError):
                    validate_numeric_grounding(SOURCE, analysis(completed=[fabricated]))
        with self.assertRaises(ValueError):
            # Percent sign is a different claim from a bare number.
            validate_numeric_grounding("跟进3位家长", analysis(completed=["跟进完成率3%。"]))
        # Function words containing 一 are not counted as fabricated quantities.
        validate_numeric_grounding(SOURCE, analysis(suggestions=["保持一致并统一口径。"]))

    def test_success_is_nonpersistent_and_sends_only_whitelisted_inputs(self):
        calls = []
        outer = {
            "workflow_run_id": "run-unit-1",
            "data": {
                "status": "succeeded",
                "elapsed_time": 1.2,
                "total_tokens": 345,
                "outputs": {"report_analysis": json.dumps(analysis(), ensure_ascii=False)},
            },
        }

        def caller(cfg, inputs, actor):
            calls.append((cfg, inputs, actor))
            return outer

        result = build_daily_analysis(settings(), ACTOR, "  " + SOURCE + "  ", DAY, workflow_caller=caller)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], {"raw_text": SOURCE, "work_date": DAY, "employee_name": "陈顾问"})
        self.assertEqual(result["analysis"], analysis())
        self.assertEqual(result["source"], "daily_ai_analysis")
        self.assertIs(result["persisted"], False)
        self.assertIs(result["formal"], False)
        self.assertEqual(result["workflow_run_id"], "run-unit-1")
        self.assertEqual(result["total_tokens"], 345)
        self.assertIn("未保存", result["notice"])

    def test_missing_configuration_fails_closed_before_caller_or_database(self):
        touched = []
        for cfg in (
            settings(dify_daily_analysis_base_url=""),
            settings(dify_daily_analysis_api_key=""),
            settings(dify_daily_analysis_base_url="http://analysis.invalid/v1"),
            settings(dify_daily_analysis_api_key="non-ascii-密钥"),
        ):
            with self.assertRaises(ReportServiceError) as missing:
                build_daily_analysis(cfg, ACTOR, SOURCE, DAY, workflow_caller=lambda *a: touched.append(a))
            self.assertEqual(missing.exception.code, 4004)
            self.assertEqual(missing.exception.data["required_env"], ["DIFY_DAILY_ANALYSIS_BASE_URL", "DIFY_DAILY_ANALYSIS_API_KEY"])
        self.assertEqual(touched, [])

    def test_bad_outputs_status_and_numbers_show_no_analysis(self):
        def with_outputs(outputs, status="succeeded"):
            def caller(_cfg, _inputs, _actor):
                return {"workflow_run_id": "run-unit-bad", "data": {"status": status, "outputs": outputs}}
            return caller

        for caller in (
            with_outputs({"report_analysis": json.dumps(analysis(), ensure_ascii=False)}, "failed"),
            with_outputs({"report_analysis": json.dumps(analysis(completed=["新增4项工作。"]), ensure_ascii=False)}),
            with_outputs({"report_analysis": json.dumps({**analysis(), "score": 90}, ensure_ascii=False)}),
            with_outputs({"report_analysis": json.dumps(analysis(), ensure_ascii=False), "raw_text": "leak"}),
            with_outputs({}),
        ):
            with self.subTest(caller=caller):
                with self.assertRaises(ReportServiceError) as rejected:
                    build_daily_analysis(settings(), ACTOR, SOURCE, DAY, workflow_caller=caller)
                self.assertEqual(rejected.exception.code, 502)
                self.assertNotIn("data", rejected.exception.data)
        with self.assertRaises(ReportServiceError) as missing_actor:
            build_daily_analysis(settings(), Actor(9, "访客", "student", None, None, None, "normal"), SOURCE, DAY, workflow_caller=lambda *a: {})
        self.assertEqual(missing_actor.exception.code, 4003)


if __name__ == "__main__":
    unittest.main()
