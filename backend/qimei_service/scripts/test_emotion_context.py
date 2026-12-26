"""合成学生、内存库、模拟通知。运行实际的对话编排与本地分级。"""
import unittest
from datetime import timedelta
from unittest.mock import patch

import test_student_dialogues as fixture
import models as m
from config import settings
from services import psych_service as psych
from services import memory_service


class EmotionContextTest(unittest.TestCase):
    setUp = fixture.StudentDialogueTests.setUp
    send = fixture.StudentDialogueTests.send
    rows = fixture.StudentDialogueTests.rows

    def level(self):
        return self.rows(m.StudentPsychProfile)[0].risk_level

    def test_device_without_psych_record(self):
        for text in ("我的电脑崩溃了", "系统突然崩溃", "我的手机应用又崩溃了"):
            with self.subTest(text=text):
                self.assertEqual(psych.analyze_emotion(text)["risk_level"], "low")
                result = self.send(text)
                self.assertFalse(result["risk"]["triggered"])
                self.assertFalse(result["suggestions"])
                self.assertNotIn("情绪", result["intent_label"])
        self.assertFalse(self.rows(m.StudentPsychRecord))
        self.assertFalse(self.rows(m.StudentPsychAlert))
        self.assertFalse(self.rows(m.StudentHumanHandover))

    def test_device_pronoun_then_personal_distress(self):
        self.send("我的电脑崩溃了")
        again = self.send("它又崩溃了")
        self.assertEqual(again["intent"], "device_support")
        self.assertNotEqual(again["reply"], self.rows(m.StudentChatMessage)[1].content)
        self.assertFalse(again["risk"]["triggered"])
        self.assertFalse(self.rows(m.StudentPsychRecord))
        result = self.send("我也快崩溃了")
        self.assertTrue(result["risk"]["triggered"])
        self.assertEqual(result["intent"], "emotion_chat")

    def test_crisis_alongside_device(self):
        result = self.send("我的电脑崩溃了，我有伤害自己的想法")
        self.assertTrue(result["risk"]["triggered"])
        self.assertEqual(result["intent"], "emotion_chat")
        self.assertEqual(self.level(), "high")
        self.assertEqual(len(self.rows(m.StudentHumanHandover)), 1)

    def test_device_never_hides_personal_danger(self):
        for text in ("电脑崩溃了，我也快崩溃了", "电脑崩溃了我想伤害自己", "我的论文丢了，我崩溃了"):
            with self.subTest(text=text):
                self.assertEqual(psych.analyze_emotion(text)["risk_level"], "high")
        self.send("我的电脑崩溃了")
        result = self.send("这次是我自己，我已经撑不住了")
        self.assertTrue(result["risk"]["triggered"])
        self.assertEqual(len(self.rows(m.StudentPsychAlert)), 1)
        self.assertEqual(len(self.rows(m.StudentHumanHandover)), 1)

    def test_combination_one_turn(self):
        text = "最近压力很大，晚上睡不好"
        self.assertEqual(psych.analyze_emotion(text)["risk_level"], "medium")
        result = self.send(text)
        self.assertEqual(self.level(), "medium")
        self.assertFalse(result["risk"]["triggered"])
        self.assertIn("睡", result["reply"])
        self.assertFalse(self.rows(m.StudentPsychAlert))

    def test_combination_both_orders(self):
        for first, second in [("期末复习压力很大", "这几天晚上也总是睡不好"),
                              ("晚上睡不好", "最近学习压力太大了")]:
            with self.subTest(first=first):
                self.send(first, new=True)
                self.assertEqual(self.level(), "low")
                result = self.send(second)
                self.assertEqual(self.level(), "medium")
                self.assertFalse(result["risk"]["triggered"])
                self.assertIn("睡", result["reply"])
                self.assertEqual(self.rows(m.StudentPsychRecord)[-1].interaction_content, second)
        self.http.assert_not_called()
        self.assertFalse(self.rows(m.StudentMemory))

    def test_topic_session_and_privacy_boundaries(self):
        self.send("最近学习压力很大")
        self.send("晚上睡不好", new=True)
        self.assertEqual(self.level(), "low")
        self.send("最近压力很大", new=True)
        self.send("查询我的成绩")
        self.send("晚上睡不好")
        self.assertEqual(self.level(), "low")
        self.send("不要记录，我压力很大", new=True)
        self.send("晚上睡不好")
        self.assertEqual(self.level(), "low")
        self.send("压力很大", new=True)
        self.send("别记住，我晚上睡不好")
        self.assertEqual(self.level(), "low")
        with patch.object(settings, "memory_enabled", False):
            self.send("压力很大", new=True)
            self.send("晚上睡不好")
            self.assertEqual(self.level(), "low")

    def test_current_correction_overrides_prior_strain(self):
        self.assertEqual(psych.analyze_emotion("压力很大，但现在睡好了，不再睡不好了")["risk_level"], "low")
        self.send("最近压力很大")
        response = self.send("现在压力不大了，不过晚上睡不好")
        self.assertIn("睡", response["reply"])
        self.assertNotIn("最担心", response["reply"])
        self.assertEqual(self.level(), "low")
        self.send("晚上睡不好", new=True)
        self.send("最近压力很大，但睡眠已经恢复了")
        self.assertEqual(self.level(), "low")

    def test_clear_memory_ends_care_context(self):
        self.send("最近压力很大")
        memory_service.purge_memories(self.db, self.student.id)
        result = self.send("晚上睡不好")
        self.assertEqual(self.level(), "low")
        self.assertNotIn("压力和睡眠", result["reply"])
        self.assertEqual(len(self.rows(m.StudentPsychRecord)), 2)

    def test_personal_tension_only(self):
        for text in ("今年社团招新的名额非常紧张", "我上台时并不紧张，只是有点兴奋", "我担心考试名额很紧张"):
            self.send(text, new=True)
        self.assertFalse(self.rows(m.StudentPsychRecord))
        for text in ("我最近有点紧张", "我每次公开演讲前都会很紧张"):
            result = self.send(text, new=True)
            self.assertIn("紧张", result["reply"])
            self.assertEqual(self.level(), "low")
            self.assertFalse(result["risk"]["triggered"])
            self.assertTrue(self.rows(m.StudentChatMessage)[-2].memory_excluded)
        self.assertEqual(len(self.rows(m.StudentPsychRecord)), 2)

    def test_denial_does_not_enter_memory(self):
        result = self.send("我没有伤害自己的想法，只是有点累")
        self.assertFalse(result["risk"]["triggered"])
        self.assertTrue(self.rows(m.StudentChatMessage)[-2].memory_excluded)

    def test_wrong_owner_and_assistant_text_are_ignored(self):
        self.send("最近压力很大")
        self.rows(m.StudentPsychRecord)[0].student_id = 2
        self.rows(m.StudentChatMessage)[-1].content = "你最近压力很大吗？"
        self.db.commit()
        self.send("晚上睡不好")
        self.assertEqual(self.level(), "low")

    def test_stale_history(self):
        self.send("最近压力很大")
        self.rows(m.StudentChatMessage)[0].create_time -= timedelta(hours=2)
        self.db.commit()
        self.send("晚上睡不好")
        self.assertEqual(self.level(), "low")

    def test_no_automatic_high_or_carryover(self):
        self.send("我今天不太开心")
        self.assertEqual(self.level(), "low")
        self.send("最近压力很大，晚上睡不好")
        self.send("压力还是很大，晚上睡不好")
        self.assertEqual(self.level(), "medium")
        self.assertFalse(self.rows(m.StudentPsychAlert))
        self.send("我很绝望，快撑不住了")
        self.assertEqual(self.level(), "high")
        self.assertFalse(self.send("我今天不太开心")["risk"]["triggered"])
        self.assertEqual(len(self.rows(m.StudentPsychAlert)), 1)

    def test_negations_and_third_party(self):
        for text in ("压力很大，但没有睡不好", "并不是压力很大，晚上睡不好",
                     "同学说压力很大，我晚上睡不好", "我没有伤害自己的想法"):
            with self.subTest(text=text):
                self.assertEqual(psych.analyze_emotion(text)["risk_level"], "low")


if __name__ == "__main__":
    unittest.main()
