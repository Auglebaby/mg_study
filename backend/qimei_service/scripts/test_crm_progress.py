"""公开跟进只读与意图回归。不访问真实业务库。"""
import unittest
from unittest.mock import patch

import test_service_receipts  # 初始化隔离环境
from services import inquiry_progress as progress


class ProgressTest(unittest.TestCase):
    def test_intents(self):
        for question, previous, expected in [
            ("帮我查一下升学咨询的最新进度", False, True),
            ("我上次的升学咨询跟进现在什么情况了", False, True),
            ("刚才说的升学咨询进度，能再详细讲一下吗", True, True),
            ("上轮进度我已经看到了，接下来还需要我做什么", True, True),
            ("我申请的那所院校现在审核到哪一步了", False, False),
            ("我想把孩子的升学顾问换成另一位", False, False),
            ("我还没咨询过，想预约一次新的升学咨询", False, False),
            ("进度上次查过了不用再查，我是想问新咨询怎么预约", True, False),
            ("最近一次跟进是什么时候？", True, True),
            ("老师联系我了吗？", True, True),
            ("最近一次考试什么时候？", True, False),
            ("换了顾问，谁来跟进申请？", True, False),
        ]:
            with self.subTest(question=question):
                self.assertEqual(progress.matches(question, previous), expected)

    def test_not_pushed_and_unavailable(self):
        rows = [{"id": 1, "status": "pending_push"}]
        with patch.object(progress.zenan_crm, "_request", side_effect=ValueError) as request:
            progress.enrich(rows, "")
            request.assert_not_called()
            rows[0]["status"] = "pushed"
            progress.enrich(rows, "")
            self.assertEqual(rows[0]["progress_label"], progress.UNAVAILABLE)

    def test_only_public_fields(self):
        rows = [{"id": i, "status": "pushed"} for i in (1, 2, 3)]
        items = [{"registration": 1, "events": []}, {"registration": 2, "events": [
            {"stage": "ready", "sample": False, "time": "2026-12-02 11:10:00", "note": "PRIVATE"},
            {"stage": "reviewing", "sample": True, "time": "2026-12-01 10:04:03"}]}]
        with patch.object(progress.zenan_crm, "_request", return_value={"items": items}):
            progress.enrich(rows, "fixture")
            self.assertEqual(rows[0]["progress_label"], progress.WAITING)
            self.assertEqual(rows[1]["progress_label"], "升学方案已备好")
            self.assertIn("未实际联系", str(rows[1]["progress_history"]))
            self.assertNotIn("PRIVATE", str(rows))
            self.assertEqual(rows[2]["progress_label"], progress.UNAVAILABLE)
