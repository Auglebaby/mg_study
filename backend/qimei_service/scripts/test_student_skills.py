"""M4 adapted skills. Synthetic accounts, SQLite in memory, network disabled."""
import unittest
from datetime import timedelta
from unittest.mock import patch

import test_memory_skill as fixture
from config import settings
import models as m
from services import chat_service as chat, memory_service as memory
from utils import now
from fastapi import Request
from routers import chat as routes
from services import student_skills
from exceptions import ApiError


class StudentSkillsTest(unittest.TestCase):
    setUp = fixture.MemorySkillTest.setUp
    send = fixture.MemorySkillTest.send
    rows = fixture.MemorySkillTest.rows

    def test_memory_snapshot_only_current_owned_and_confirmed(self):
        for text in ("记住我的目标专业是金融学", "记住我喜欢简短回答"):
            saved = self.send(text)
            self.assertEqual(saved["data"]["skill"], "project-memory")
            self.assertTrue(saved["data"]["memory_saved"])
        for owner, value, extra in [
            (2, "其他学生", {}), (1, "过期目标", {"expires_at": now() - timedelta(days=1)}),
            (1, "历史记录", {"status": "superseded"}), (1, "敏感", {"sensitivity": "restricted"}),
            (1, "未确认内容", {"status": "proposed"}), (1, "私人事实", {"kind": "fact"}),
        ]:
            self.db.add(m.StudentMemory(student_id=owner, kind=extra.pop("kind", "goal"), content=value, **extra))
        self.db.commit()
        res = self.send("查看我的目标和偏好", new=True)
        self.assertEqual(res["data"]["skill"], "project-memory")
        self.assertIn("金融学", res["reply"])
        self.assertIn("简短回答", res["reply"])
        self.assertNotRegex(res["reply"], "其他学生|过期目标|历史记录|敏感|未确认内容|私人事实")
        self.assertEqual(res["data"]["pending_count"], 1)
        self.http.assert_not_called()

    def test_replace_requires_confirmation_and_reject_does_not_overwrite(self):
        self.send("记住我的目标专业是金融学")
        for subject, accept in [("会计学", False), ("统计学", True)]:
            r = self.send("我的目标专业改为" + subject, new=True)
            self.assertEqual(r["data"]["skill"], "project-memory")
            pending = r["data"]["candidate_id"]
            before = self.send("查看我的目标和偏好", new=True)["reply"]
            self.assertIn("金融学", before)
            self.assertNotIn(subject, before)
            (memory.confirm_memory if accept else memory.reject_memory)(self.db, 1, pending)
        after = self.send("查看我的目标和偏好", new=True)["reply"]
        self.assertIn("统计学", after)
        self.assertNotRegex(after, "金融学|会计学")
        memory.purge_memories(self.db, 1)
        self.assertNotIn("统计学", self.send("查看我的目标和偏好", new=True)["reply"])

    def test_disabled_and_forbidden(self):
        self.send("记住我的目标专业是金融学")
        with patch.object(settings, "memory_enabled", False):
            self.assertNotIn("金融学", self.send("查看我的目标和偏好", new=True)["reply"])
        self.send("我的目标专业改为统计学，不要记住", new=True)
        self.assertFalse(memory.list_memories(self.db, 1, status="proposed"))

    def test_cross_session_exam_collect_preview_confirm_once(self):
        self.send("帮我报名英国雅思考试")
        old = self.sid
        result = self.send("继续上次的考试申请", new=True)
        self.assertEqual(result["data"]["skill"], "session-handoff")
        self.assertIn("雅思", result["reply"])
        self.assertIn("日期", result["reply"])
        self.assertIsNone(chat._active_flow(self.db, 1, old))
        self.assertIn("确认提交", self.send("待定")["reply"])
        self.assertFalse(self.rows(m.StudentExamApplication))
        self.send("确认提交")
        self.assertEqual(len(self.rows(m.StudentExamApplication)), 1)
        self.assertFalse(self.send("继续上次的考试申请", new=True)["data"]["restored"])
        self.assertEqual(len(self.rows(m.StudentExamApplication)), 1)

    def test_reminder_preserves_time_and_old_session_is_invalid(self):
        original = self.send("明天柏林时间上午8点提醒我交材料")["data"]["preview"]
        old = self.sid
        self.send("确认设置", new=True)
        self.assertFalse(self.rows(m.StudentCustomReminder))
        r = self.send("继续上次的提醒", new=True)
        self.assertEqual(r["data"]["preview"]["remind_at"], original["remind_at"])
        self.assertIn("Europe/Berlin", r["reply"])
        chat.handle_chat(self.db, self.user, content="确认设置", language="zh", session_id=old)
        self.assertFalse(self.rows(m.StudentCustomReminder))
        self.send("确认设置")
        self.send("确认设置")
        self.assertEqual(len(self.rows(m.StudentCustomReminder)), 1)

    def test_no_leak_or_revival(self):
        for state in ("expired", "closed", "wrong_owner", "cancelled", "past", "mismatched"):
            with self.subTest(state=state):
                self.send("明天上午8点提醒我交材料", new=True)
                flow = chat._active_flow(self.db, 1, self.sid)
                session = self.db.get(m.StudentChatSession, self.sid)
                if state == "expired":
                    flow.expires_at = now() - timedelta(minutes=1)
                if state == "closed":
                    session.status = "closed"
                if state == "wrong_owner":
                    flow.student_id = session.student_id = 2
                if state == "cancelled":
                    flow.status = "cancelled"
                if state == "past":
                    flow.slots = {**flow.slots, "remind_at": "2000-01-01 08:00:00"}
                if state == "mismatched":
                    session.student_id = 2
                self.db.commit()
                r = self.send("继续上次的提醒", new=True)
                self.assertFalse(r["data"]["restored"])
                self.assertNotIn("交材料", r["reply"])
                self.assertIsNone(chat._active_flow(self.db, 1, self.sid))
        self.assertFalse(self.rows(m.StudentCustomReminder))

    def test_ambiguous_tasks_select_by_id_and_keep_current(self):
        self.send("帮我报名英国雅思考试")
        key = chat._active_flow(self.db, 1, self.sid).id
        self.send("明天上午8点提醒我交材料", new=True)
        self.assertFalse(self.send("继续上次的考试申请")["data"]["restored"])
        self.assertEqual(chat._active_flow(self.db, 1, self.sid).flow_type, "custom_reminder")
        choices = self.send("继续上次的任务", new=True)
        self.assertFalse(choices["data"]["restored"])
        self.assertIn("#" + str(key), choices["reply"])
        self.assertNotIn("交材料", choices["reply"])
        self.assertTrue(self.send(f"继续上次的任务 #{key}")["data"]["restored"])
        self.assertEqual(chat._active_flow(self.db, 1, self.sid).flow_type, "exam_apply")

    def test_student_router_uses_both_skills_and_requires_explicit_confirmation(self):
        def post(text):
            response = routes.send_message(
                routes.ChatRequest(content=text, language="zh"),
                Request({"type": "http", "headers": []}), self.user, self.db,
            )
            self.assertEqual(response["code"], 0)
            return response["data"]

        post("记住我的目标国家是英国")
        change = post("我的目标国家改为德国")
        self.assertEqual(change["data"]["skill"], "project-memory")
        pending = change["data"]["candidate_id"]
        self.assertNotIn("德国", post("我的目标和偏好")["reply"])
        with self.assertRaises(ApiError):
            memory.confirm_memory(self.db, 2, pending)
        routes.confirm_memory(pending, self.user, self.db)
        self.assertIn("德国", post("我的目标和偏好")["reply"])
        post("帮我报名英国雅思考试")
        resume = post("继续上次的雅思报名")
        self.assertEqual(resume["data"]["skill"], "session-handoff")
        self.assertTrue(resume["data"]["restored"])
        self.assertFalse(self.rows(m.StudentExamApplication))
        self.http.assert_not_called()

    def test_multiple_goals_and_non_commands_do_not_replace(self):
        self.send("记住我的目标院校是甲大学")
        self.send("记住我的目标院校是乙大学")
        result = self.send("我的目标院校改为丙大学")
        self.assertNotIn("candidate_id", result["data"])
        self.assertFalse(memory.list_memories(self.db, 1, status="proposed"))
        for phrase in ("我的目标国家改为英国？", "帮我继续上次的任务并确认提交",
                       "不要记住我的目标专业是会计学", "继续第一项", "确认提交"):
            self.assertIsNone(student_skills.match(phrase))

    def test_handoff_rechecks_deadline_and_preserves_expiry(self):
        self.send("明天上午8点提醒我交材料")
        row = chat._active_flow(self.db, 1, self.sid)
        before = row.expires_at
        original = dict(row.slots)
        row.slots = dict(original, deadline_id=999999, deadline_title="失效节点", deadline_time="invalid")
        self.db.commit()
        self.assertFalse(self.send("继续上次的提醒", new=True)["data"]["restored"])
        row.slots = original
        self.db.commit()
        with patch.object(settings, "memory_enabled", False):
            self.assertNotIn("交材料", self.send("继续上次的提醒", new=True)["reply"])
        self.assertTrue(self.send("继续上次的提醒", new=True)["data"]["restored"])
        self.assertEqual(row.expires_at, before)
        self.assertEqual(row.session_id, self.sid)
        self.assertFalse(self.rows(m.StudentCustomReminder))

    def test_exam_preview_is_reissued_without_submitting_or_reusing_past_dates(self):
        self.send("帮我报名英国托福考试")
        self.send("待定")
        row = chat._active_flow(self.db, 1, self.sid)
        self.assertFalse(self.send("继续上次的雅思报名", new=True)["data"]["restored"])
        resumed = self.send("继续上次的考试申请", new=True)
        self.assertIn("托福", resumed["reply"])
        self.assertIn("确认提交", resumed["reply"])
        row.slots = dict(row.slots, exam_date="2001-01-01")
        self.db.commit()
        self.assertFalse(self.send("继续上次的考试申请", new=True)["data"]["restored"])
        self.assertFalse(self.rows(m.StudentExamApplication))

    def test_packaged_rules_are_executed_and_private_responses_excluded(self):
        self.send("记住我的目标专业是金融学")
        with patch.dict(student_skills.MEMORY, snapshot="测试规划命令"), patch.dict(
                student_skills.HANDOFF, resume="测试接续(?P<task>任务)"):
            self.assertIsNone(student_skills.match("查看我的目标和偏好"))
            self.assertIn("金融学", self.send("测试规划命令", new=True)["reply"])
            self.assertEqual(self.send("测试接续任务")["data"]["skill"], "session-handoff")
        self.assertTrue(all(r.memory_excluded for r in self.rows(m.StudentChatMessage)))
        self.http.assert_not_called()


if __name__ == "__main__":
    unittest.main()

