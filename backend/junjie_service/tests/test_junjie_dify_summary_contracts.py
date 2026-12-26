"""俊杰名下 7 个 Dify 报表规范化源稿的契约回归（不连接 Dify，不调用模型）。

直接执行导出 YAML 中的 Code 节点源码，确认“缺键显式失败、合法空集合放行”
已随源稿交付。真实 Dify 线上版本仍需重新发布后另做实跑验收。
"""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - 运行环境未装 PyYAML 时跳过
    yaml = None


ROOT = Path(__file__).resolve().parents[3]
YAML_DIR = ROOT / "dify" / "junjie"

TARGETS = {
    "M3-05": ("M3-05_management_daily_review.yml", "1797646722726"),
    "M3-07": ("M3-07_newcomer_onboarding.yml", "1797647039453"),
    "M5-01": ("M5-01_customer_operations.yml", "1797604885692"),
    "M5-02": ("M5-02_career_daily_report.yml", "1797647106793"),
    "M5-03": ("M5-03_weekly_employee_report.yml", "1797604201634"),
    "M5-04": ("M5-04_psych_weekly_report.yml", "1797603534806"),
    "M5-05": ("M5-05_complaint_weekly_report.yml", "1797604612261"),
}

STR_FIELDS = {
    "M3-05": ("summary",),
    "M3-07": ("answer", "handoff_summary"),
    "M5-01": ("brief_summary",),
    "M5-02": ("brief_summary",),
    "M5-03": ("brief_summary",),
    "M5-04": ("brief_summary",),
    "M5-05": ("brief_summary",),
}
ALLOW_BLANK = {"M3-07": ("handoff_summary",)}
LIST_FIELDS = {
    "M3-05": ("highlights", "risks", "coordination", "follow_ups"),
    "M3-07": ("citations",),
    "M5-01": ("operation_overview", "key_findings", "anomaly_attribution", "action_suggestions"),
    "M5-02": ("key_outputs", "risk_points", "coordination", "mentioned_employee_ids"),
    "M5-03": ("main_progress", "cross_week_risks", "management_focus"),
    "M5-04": ("overall_situation", "support_suggestions"),
    "M5-05": ("common_causes", "unresolved_focus", "improvement_suggestions"),
}
BOOL_FIELDS = {"M3-07": ("need_human_handoff",)}
OBJECT_FIELDS = {
    "M5-04": {"risk_group_profiles": ("group_tag", "characteristics")},
    "M5-05": {"complaint_classifications": ("ticket_ref", "standard_category", "attribution")},
}

SAMPLES = {
    "M3-05": {
        "summary": "今日管理事项已汇总。",
        "highlights": ["关键进展"],
        "risks": [],
        "coordination": ["跨部门事项"],
        "follow_ups": ["明日跟进"],
        "report_note": "内部草稿",
    },
    "M3-07": {
        "answer": "第一周请先完成入职手续并熟悉部门。",
        "citations": ["公司新人指南.docx"],
        "handoff_summary": "",
        "need_human_handoff": False,
        "report_note": "内部草稿",
    },
    "M5-01": {
        "brief_summary": "本月客户经营指标已汇总。",
        "operation_overview": ["经营概况"],
        "key_findings": ["关键发现"],
        "anomaly_attribution": [],
        "action_suggestions": ["行动建议"],
        "report_note": "内部草稿",
    },
    "M5-02": {
        "brief_summary": "今日员工日报已汇总。",
        "key_outputs": ["主要产出"],
        "risk_points": [],
        "coordination": ["协调事项"],
        "mentioned_employee_ids": ["3"],
        "report_note": "内部草稿",
    },
    "M5-03": {
        "brief_summary": "本周员工日报已汇总。",
        "main_progress": ["本周进展"],
        "cross_week_risks": [],
        "management_focus": ["管理关注"],
        "report_note": "内部草稿",
    },
    "M5-04": {
        "brief_summary": "本周学生心理健康情况已汇总。",
        "overall_situation": ["总体情况"],
        "support_suggestions": ["支持建议"],
        "risk_group_profiles": [{"group_tag": "new_students", "characteristics": "适应压力", "report_note": "内部草稿"}],
        "report_note": "内部草稿",
    },
    "M5-05": {
        "brief_summary": "本周投诉处理情况已汇总。",
        "common_causes": ["常见原因"],
        "unresolved_focus": [],
        "improvement_suggestions": ["改进建议"],
        "complaint_classifications": [
            {"ticket_ref": "T-001", "standard_category": "服务态度", "attribution": "沟通不足", "report_note": "内部草稿"}
        ],
        "report_note": "内部草稿",
    },
}


@unittest.skipUnless(yaml is not None, "需要 PyYAML 读取 Dify 导出源稿")
class DifySummaryContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.namespaces = {}
        for label, (filename, node_id) in TARGETS.items():
            document = yaml.safe_load((YAML_DIR / filename).read_text(encoding="utf-8"))
            nodes = document["workflow"]["graph"]["nodes"]
            node = next(node for node in nodes if node["id"] == node_id)
            assert node["data"]["type"] == "code"
            namespace = {}
            exec(compile(node["data"]["code"], f"{filename}:{node_id}", "exec"), namespace)
            cls.namespaces[label] = (namespace, node["data"]["code"])

    def normalize(self, label, payload):
        result = self.namespaces[label][0]["main"](payload)
        self.assertEqual(set(result), {"normalized_json"})
        return json.loads(result["normalized_json"])

    def test_yaml_source_is_the_guarded_hardening_version(self):
        for label, (_, code) in self.namespaces.items():
            with self.subTest(label=label):
                self.assertIn("_required(obj, key)", code)
                self.assertNotIn("obj.get(key, '')", code)
                self.assertNotIn("obj.get(key, [])", code)
                self.assertNotIn("obj.get(key, False)", code)

    def test_valid_output_is_rebuilt_from_whitelist_and_extra_keys_are_dropped(self):
        for label, sample in SAMPLES.items():
            with self.subTest(label=label):
                out = self.normalize(label, json.dumps(sample, ensure_ascii=False))
                expected_keys = set(STR_FIELDS[label]) | set(LIST_FIELDS[label]) | set(BOOL_FIELDS.get(label, ())) | set(OBJECT_FIELDS.get(label, {}))
                self.assertEqual(set(out), expected_keys)
                self.assertNotIn("report_note", json.dumps(out, ensure_ascii=False))
                self.assertEqual(out[STR_FIELDS[label][0]], sample[STR_FIELDS[label][0]])
                for key, fields in OBJECT_FIELDS.get(label, {}).items():
                    self.assertTrue(out[key])
                    for row in out[key]:
                        self.assertEqual(set(row), set(fields))

    def test_empty_lists_and_empty_object_list_are_valid(self):
        for label, sample in SAMPLES.items():
            with self.subTest(label=label):
                candidate = copy.deepcopy(sample)
                for key in LIST_FIELDS[label]:
                    candidate[key] = []
                for key in OBJECT_FIELDS.get(label, {}):
                    candidate[key] = []
                out = self.normalize(label, json.dumps(candidate, ensure_ascii=False))
                for key in LIST_FIELDS[label]:
                    self.assertEqual(out[key], [])
                for key in OBJECT_FIELDS.get(label, {}):
                    self.assertEqual(out[key], [])
                if label == "M3-07":
                    self.assertEqual(out["handoff_summary"], "")
                    self.assertIs(out["need_human_handoff"], False)

    def test_missing_top_level_key_fails_instead_of_defaulting(self):
        for label, sample in SAMPLES.items():
            keys = list(STR_FIELDS[label]) + list(LIST_FIELDS[label]) + list(BOOL_FIELDS.get(label, ())) + list(OBJECT_FIELDS.get(label, {}))
            for key in keys:
                candidate = copy.deepcopy(sample)
                candidate.pop(key)
                with self.subTest(label=label, key=key), self.assertRaisesRegex(ValueError, f"{key} is missing"):
                    self.normalize(label, json.dumps(candidate, ensure_ascii=False))

    def test_missing_nested_key_fails(self):
        for label, objects in OBJECT_FIELDS.items():
            for object_key, fields in objects.items():
                for field in fields:
                    candidate = copy.deepcopy(SAMPLES[label])
                    candidate[object_key][0].pop(field)
                    with self.subTest(label=label, field=field), self.assertRaisesRegex(ValueError, f"{field} is missing"):
                        self.normalize(label, json.dumps(candidate, ensure_ascii=False))

    def test_wrong_types_fail(self):
        for label, sample in SAMPLES.items():
            for key in STR_FIELDS[label]:
                candidate = copy.deepcopy(sample)
                candidate[key] = 123
                with self.subTest(label=label, key=key), self.assertRaises(TypeError):
                    self.normalize(label, json.dumps(candidate, ensure_ascii=False))
            for key in LIST_FIELDS[label]:
                for bad in ("not-a-list", ["ok", 1]):
                    candidate = copy.deepcopy(sample)
                    candidate[key] = bad
                    with self.subTest(label=label, key=key, bad=bad), self.assertRaises(TypeError):
                        self.normalize(label, json.dumps(candidate, ensure_ascii=False))
            for key in BOOL_FIELDS.get(label, ()):
                for bad in (0, "false"):
                    candidate = copy.deepcopy(sample)
                    candidate[key] = bad
                    with self.subTest(label=label, key=key, bad=bad), self.assertRaises(TypeError):
                        self.normalize(label, json.dumps(candidate, ensure_ascii=False))
            for key in OBJECT_FIELDS.get(label, {}):
                for bad in ("not-a-list", ["not-an-object"]):
                    candidate = copy.deepcopy(sample)
                    candidate[key] = bad
                    with self.subTest(label=label, key=key, bad=bad), self.assertRaises(TypeError):
                        self.normalize(label, json.dumps(candidate, ensure_ascii=False))

    def test_wrong_nested_type_fails(self):
        for label, objects in OBJECT_FIELDS.items():
            for object_key, fields in objects.items():
                candidate = copy.deepcopy(SAMPLES[label])
                candidate[object_key][0][fields[0]] = 123
                with self.subTest(label=label), self.assertRaises(TypeError):
                    self.normalize(label, json.dumps(candidate, ensure_ascii=False))

    def test_blank_core_strings_lists_and_nested_fields_fail_but_handoff_summary_may_be_blank(self):
        for label, sample in SAMPLES.items():
            allowed_blank = ALLOW_BLANK.get(label, ())
            for key in STR_FIELDS[label]:
                candidate = copy.deepcopy(sample)
                candidate[key] = "   "
                if key in allowed_blank:
                    with self.subTest(label=label, key=key):
                        out = self.normalize(label, json.dumps(candidate, ensure_ascii=False))
                        self.assertEqual(out[key], "   ")
                else:
                    with self.subTest(label=label, key=key), self.assertRaises(ValueError):
                        self.normalize(label, json.dumps(candidate, ensure_ascii=False))
            for key in LIST_FIELDS[label]:
                candidate = copy.deepcopy(sample)
                candidate[key] = ["ok", "   "]
                with self.subTest(label=label, key=key), self.assertRaises(ValueError):
                    self.normalize(label, json.dumps(candidate, ensure_ascii=False))
            for object_key, fields in OBJECT_FIELDS.get(label, {}).items():
                candidate = copy.deepcopy(sample)
                candidate[object_key][0][fields[-1]] = "   "
                with self.subTest(label=label, key=object_key), self.assertRaises(ValueError):
                    self.normalize(label, json.dumps(candidate, ensure_ascii=False))

    def test_no_json_or_think_only_fails_and_reasoning_prefix_is_isolated(self):
        for label, sample in SAMPLES.items():
            with self.subTest(label=label), self.assertRaises(ValueError):
                self.normalize(label, "只有说明文字，没有结构化结果")
            with self.subTest(label=label), self.assertRaises(ValueError):
                self.normalize(label, "<think>只有内部推理</think>")
            prefixed = "<think>内部推理草稿</think>\n" + json.dumps(sample, ensure_ascii=False)
            with self.subTest(label=label):
                out = self.normalize(label, prefixed)
                self.assertNotIn("内部推理草稿", json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
