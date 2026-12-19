"""AI 自由文本数值护栏的纯单元测试（不连接数据库、网络或 Dify）。"""

from __future__ import annotations

import unittest
from decimal import Decimal

from services.numeric_guard import SummaryNumberError, assert_summary_numbers_grounded


def evidence() -> dict:
    return {
        "report_date": "2026-11-18",
        "period": {
            "start_date": "2026-11-01",
            "end_date": "2026-11-30",
            "prev_start_date": "2026-10-01",
            "prev_end_date": "2026-10-31",
        },
        "metrics": [
            {"metric_key": "growth", "label": "线索环比增速", "value": 133.33, "unit": "%"},
            {"metric_key": "revenue", "label": "收入", "value": Decimal("12.50"), "unit": "万元"},
            {"metric_key": "delta", "label": "变化量", "value": -5.5, "unit": "%"},
            {"metric_key": "count", "label": "数量", "value": 12345, "unit": "条"},
            {"metric_key": "zero", "label": "零值指标", "value": 0, "unit": "件"},
            {"metric_key": "empty", "label": "暂无数据指标", "value": None, "unit": "元"},
        ],
    }


def summary(**overrides) -> dict:
    value = {"summary": "本期经营保持稳定。", "highlights": [], "risks": [], "suggestions": []}
    value.update(overrides)
    return value


class NumericGuardAcceptsGroundedNumbersTests(unittest.TestCase):
    def test_metric_values_in_all_four_text_fields(self):
        data = summary(
            summary="线索环比增速为133.33%，收入12.50万元。",
            highlights=["变化量为-5.5%。"],
            risks=["数量为12,345条。"],
            suggestions=["零值指标为0件，继续观察。"],
        )
        assert_summary_numbers_grounded(data, evidence())

    def test_equivalent_decimal_and_fullwidth_spelling(self):
        data = summary(
            summary="线索环比增速１３３．３３％，收入＋12.5 万元。",
            highlights=["变化量−5.5％。"],
        )
        assert_summary_numbers_grounded(data, evidence())

    def test_period_dates_are_allowed_only_in_date_context(self):
        data = summary(
            summary="2026-11-01至2026-11-30期间保持增长。",
            highlights=["2026年11月1日至11月30日表现稳定。"],
            risks=["与2026年10月相比需关注变化。"],
            suggestions=["11月持续跟踪。"],
        )
        assert_summary_numbers_grounded(data, evidence())

    def test_date_components_do_not_license_bare_counts(self):
        with self.assertRaisesRegex(SummaryNumberError, "未经服务端指标源授权"):
            assert_summary_numbers_grounded(summary(summary="本期共11条有效线索，保持增长。"), evidence())

    def test_text_without_numbers_is_unchanged_and_accepted(self):
        data = summary(
            summary="收入稳健，线索增速表现较好。",
            highlights=["继续保持"],
            risks=["需关注波动"],
            suggestions=["核实渠道质量"],
        )
        assert_summary_numbers_grounded(data, evidence())


class NumericGuardRejectsUntrustedNumbersTests(unittest.TestCase):
    def assert_rejected(self, data: dict, pattern: str) -> None:
        with self.assertRaisesRegex(SummaryNumberError, pattern):
            assert_summary_numbers_grounded(data, evidence())

    def test_invented_number(self):
        self.assert_rejected(summary(summary="线索环比增速为150%。"), "未经服务端指标源授权")

    def test_changed_or_rounded_number(self):
        self.assert_rejected(summary(highlights=["收入为12.51万元。"]), "未经服务端指标源授权")
        self.assert_rejected(summary(risks=["线索环比增速为133.3%。"]), "未经服务端指标源授权")

    def test_invented_zero_or_count(self):
        self.assert_rejected(summary(risks=["本期有3项风险。"]), "未经服务端指标源授权")

    def test_unit_mismatch_and_percent_swap(self):
        self.assert_rejected(summary(summary="收入为12.50元。"), "单位不一致")
        self.assert_rejected(summary(summary="收入为12.50%。"), "单位不一致")
        self.assert_rejected(summary(highlights=["线索环比增速为133.33个百分点。"]), "单位不一致")

    def test_chinese_numeral_claims_are_rejected(self):
        self.assert_rejected(summary(summary="线索环比增速百分之五十。"), "文字数字表述")
        self.assert_rejected(summary(risks=["收入约十二万元。"]), "文字数字表述")
        self.assert_rejected(summary(suggestions=["未来十余条线索继续跟进。"]), "文字数字表述")

    def test_date_outside_authoritative_period_is_rejected(self):
        self.assert_rejected(summary(summary="2025年11月经营保持稳定。"), "区间外")
        self.assert_rejected(summary(risks=["11月31日需要复核。"]), "区间外")

    def test_malformed_or_missing_evidence_fails_closed(self):
        self.assert_rejected(summary(summary="收入为12.50.01万元。"), "格式异常")
        broken = evidence()
        broken["metrics"] = None
        with self.assertRaisesRegex(SummaryNumberError, "缺少指标事实"):
            assert_summary_numbers_grounded(summary(summary="收入12.50万元。"), broken)

    def test_empty_or_null_metric_does_not_allow_a_number(self):
        self.assert_rejected(summary(highlights=["暂无数据指标为100元。"]), "未经服务端指标源授权")


if __name__ == "__main__":
    unittest.main()
