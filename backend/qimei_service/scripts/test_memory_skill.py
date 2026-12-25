"""学生记忆 Skill 的对话边界。仅使用内存数据库和合成学生。"""
import unittest
from unittest.mock import patch

import test_student_dialogues as fixture
from config import settings
from exceptions import ApiError
from models import StudentChatMessage, StudentChatSession, StudentMemory
from services import chat_service as chat, memory_service, memory_skill


class MemorySkillTest(unittest.TestCase):
    send = fixture.StudentDialogueTests.send
    rows = fixture.StudentDialogueTests.rows

    def test_memory_questions_only_recall_confirmed_content(self):
        first = self.send("你记住了什么")
        self.assertEqual(first["intent"], "memory_recall")
        self.assertFalse(self.rows(StudentMemory))
        self.assertEqual(self.send("记住我喜欢简短回答")["intent"], "memory_save")
        for question in ("你记住了什么？", "你记住了关于我的哪些信息", "你都记住了啥",
                         "你记住了我的哪些偏好？", "你还记得我喜欢什么吗", "你记住了吗？", "你记住我的偏好了吗？"):
            with self.subTest(question=question):
                result = self.send(question, new=True)
                self.assertEqual(result["intent"], "memory_recall")
                self.assertIn("简短回答", result["reply"])
                self.assertEqual(len(self.rows(StudentMemory)), 1)
        self.http.assert_not_called()

    def setUp(self):
        fixture.StudentDialogueTests.setUp(self)
        switches = patch.multiple(
            settings, memory_enabled=True, memory_curator_enabled=True, memory_curator_every_messages=1,
            session_summary_enabled=True, memory_summary_every_messages=2, memory_external_enabled=False,
        )
        switches.start()
        self.addCleanup(switches.stop)

    def test_previous_turn_is_local_even_after_smalltalk_and_repeated_questions(self):
        with patch.object(chat, "_deepseek_fallback", wraps=chat._deepseek_fallback) as model:
            self.send("你好")
            for question in ("我刚说了什么", "我刚才问了你什么？", "我上一句说的是什么",
                             "你还记得我刚刚说了啥吗？", "上一条我发了什么", "复述一下我上条消息"):
                with self.subTest(question=question):
                    result = self.send(question)
                    self.assertEqual(result["intent"], "memory_recall")
                    self.assertIn("「你好」", result["reply"])
            model.assert_not_called()
        self.assertFalse(self.rows(StudentMemory))
        for text in ("你把你刚才那句再说一遍", "你把我上条再说一遍，顺便查下这单状态。",
                     "我刚说的德国大学是什么排名？", "你刚才说了什么"):
            self.assertFalse(memory_service.is_recall_query(text), text)

    def test_preference_recall_uses_current_dialogue_before_confirmation(self):
        with patch.object(settings, "memory_curator_every_messages", 100), patch.object(
                settings, "memory_summary_every_messages", 100):
            self.send("我喜欢喝咖啡")
            self.send("你好")
            with patch.object(chat, "_deepseek_fallback", wraps=chat._deepseek_fallback) as model:
                for question in ("我喜欢什么", "我喜欢喝什么？", "你还记得我喜欢什么吗", "我喜欢啥呢"):
                    answer = self.send(question)
                    self.assertEqual(answer["intent"], "memory_recall")
                    self.assertIn("喝咖啡", answer["reply"])
                model.assert_not_called()
            self.assertFalse(self.rows(StudentMemory))
            self.assertNotIn("咖啡", self.send("我喜欢什么", new=True)["reply"])

    def test_preference_respects_privacy_and_corrections(self):
        self.send("我喜欢喝咖啡")
        self.assertNotIn("咖啡", self.send("查看我的偏好")["reply"])
        self.send("我现在喜欢喝红茶")
        self.assertIn("红茶", self.send("我喜欢什么")["reply"])
        memory_service.purge_memories(self.db, self.student.id)
        self.db.commit()
        self.send("我喜欢喝果汁，这次不要保存")
        self.send("我朋友喜欢喝可乐")
        self.assertNotRegex(self.send("我喜欢什么")["reply"], "咖啡|红茶|果汁|可乐")
        self.send("记住我喜欢喝牛奶")
        self.assertIn("牛奶", self.send("我喜欢什么", new=True)["reply"])
        for text in ("我喜欢喝咖啡", "我喜欢什么专业比较好", "我喜欢喝咖啡吗"):
            self.assertFalse(memory_service.is_recall_query(text))

    def test_previous_turn_uses_original_text_even_after_summary(self):
        self.send("你好")
        self.send("如何背单词？")
        memory_service.refresh_session_summary(self.db, self.sid, force=True)
        result = self.send("我刚才说了什么？")
        self.assertIn("「如何背单词？」", result["reply"])
        self.assertNotIn("你好", result["reply"])

    def test_previous_turn_has_no_cross_session_or_long_term_fallback(self):
        self.send("记住我喜欢简短回答")
        self.send("早上好")
        with self.assertRaises(ApiError):
            memory_skill.handle_command(self.db, StudentChatMessage(
                session_id=self.sid, student_id=2, role="user", content="我刚说了什么"
            ), query="我刚说了什么", intent="emotion_chat", care=False)
        result = self.send("我刚说了什么", new=True)
        self.assertIn("没有上一条", result["reply"])
        self.assertNotIn("简短回答", result["reply"])
        self.assertNotIn("早上好", result["reply"])

    def test_previous_turn_respects_exclusion_purge_and_disabled_memory(self):
        self.send("你好")
        self.send("我的水杯是紫色的，这次不要保存")
        result = self.send("我上一条消息是什么")
        self.assertIn("不复述", result["reply"])
        self.assertNotIn("紫色", result["reply"])
        self.assertNotIn("你好", result["reply"])
        self.send("晚安")
        memory_service.purge_memories(self.db, self.student.id)
        self.assertIn("没有上一条", self.send("我刚说了啥？")["reply"])
        self.send("你好")
        with patch.object(settings, "memory_enabled", False):
            self.assertEqual(self.send("我刚说了什么")["intent"], "memory_disabled")

    def test_preference_requires_confirmation_before_cross_session_recall(self):
        self.send("我喜欢在晚上学习英语")
        item, = self.rows(StudentMemory)
        self.assertEqual(item.status, "proposed")
        self.assertNotIn("晚上学习英语", self.send("你还记得我喜欢什么吗", new=True)["reply"])
        memory_service.confirm_memory(self.db, self.student.id, item.id)
        self.db.commit()
        self.assertIn("晚上学习英语", self.send("你还记得我喜欢什么吗", new=True)["reply"])

    def test_save_failure_rolls_back_only_memory(self):
        original = memory_service.remember

        def fail_after_flush(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("synthetic")

        with patch.object(memory_service, "remember", side_effect=fail_after_flush) as save:
            result = self.send("记住我喜欢简短回答")
        self.assertFalse(result["data"]["memory_saved"])
        self.assertEqual(save.call_count, 1)
        self.assertEqual(self.rows(StudentMemory), [])
        self.assertEqual({row.role for row in self.rows(StudentChatMessage)}, {"user", "assistant"})

    def test_no_memory_survives_normalization_and_later_curation(self):
        with patch.object(chat.language_service, "normalize_input", return_value="记住我喜欢紫色钢笔"), \
                patch.object(chat, "_deepseek_fallback") as model:
            self.send("记住我喜欢紫色钢笔，算了不要保存")
        model.assert_not_called()
        self.assertTrue(all(m.memory_excluded for m in self.rows(StudentChatMessage)))
        memory_service.curate_session(self.db, self.sid, force=True)
        summary = memory_service.refresh_session_summary(self.db, self.sid, force=True)
        self.assertNotIn("紫色钢笔", summary.summary if summary else "")
        self.assertEqual(self.rows(StudentMemory), [])

    def test_neither_translation_nor_assistant_can_issue_save(self):
        with patch.object(chat.language_service, "normalize_input", return_value="记住我喜欢红茶"):
            self.send("如何背单词")
        self.assertEqual(self.rows(StudentMemory), [])
        reply = next(m for m in self.rows(StudentChatMessage) if m.role == "assistant")
        reply.content = "记住我喜欢红茶"
        self.db.flush()
        self.assertIsNone(memory_skill.handle_command(
            self.db, reply, query=reply.content, intent="emotion_chat", care=False,
        ))
        memory_service.curate_session(self.db, self.sid, force=True)
        self.assertEqual(self.rows(StudentMemory), [])

    def test_context_is_not_loaded_when_disabled_or_local_only(self):
        with patch.object(memory_service, "build_context_pack") as pack, \
                patch.object(memory_service, "get_recent_turns") as recent:
            for enabled, external, query in (
                (True, False, "如何背单词"), (False, True, "如何背单词"),
                (True, True, "这轮不要保存"), (True, True, "我的申请进度"),
            ):
                with patch.multiple(settings, memory_enabled=enabled, memory_external_enabled=external):
                    self.assertEqual(memory_skill.model_context(
                        self.db, self.student, session_id=999, current_message_id=7,
                        query=query, ordinary_text=chat._ordinary_text,
                    ), {})
        pack.assert_not_called()
        recent.assert_not_called()

    def test_both_context_modes_reject_another_students_session(self):
        other = StudentChatSession(student_id=2, title="另一名学生")
        self.db.add(other)
        self.db.flush()
        for session_only in (True, False):
            with patch.multiple(settings, model_session_only=session_only, memory_external_enabled=True), \
                    self.assertRaises(ApiError):
                memory_skill.model_context(
                    self.db, self.student, session_id=other.id, current_message_id=7,
                    query="如何背单词", ordinary_text=chat._ordinary_text,
                )

    def test_pending_tasks_and_sensitive_turns_are_excluded(self):
        msg = StudentChatMessage(role="user", content="我喜欢在晚上学习英语")
        for data, sensitive in (({"pending_requests": ["事项"]}, False),
                                ({"remaining_requests": ["事项"]}, False), ({}, True)):
            rule = memory_skill.retention(msg, query=msg.content, intent="emotion_chat",
                                          data=data, sensitive=sensitive)
            self.assertTrue(rule.excluded)
            self.assertFalse(rule.collect or rule.summarize)


if __name__ == "__main__":
    unittest.main()
