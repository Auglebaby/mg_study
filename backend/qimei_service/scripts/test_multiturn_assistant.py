"""多轮路由回归，仅合成数据，模型使用受控回包。"""
import unittest
from datetime import timedelta
from unittest.mock import patch

import test_student_dialogues as fixture
import models as m
from config import settings
from services import chat_service as chat, memory_service
from utils import now


class MultiTurnTest(unittest.TestCase):
    setUp = fixture.StudentDialogueTests.setUp
    rows = fixture.StudentDialogueTests.rows
    send = fixture.StudentDialogueTests.send

    def deadline(self, kind="paper", owner=1, title="研究方法论文"):
        item = m.AcademicDeadline(student_id=owner, title=title, deadline_type=kind,
                                  country="德国", exam_name="TestDaF" if kind == "exam" else None,
                                  deadline=(now()+timedelta(days=6)).replace(second=0, microsecond=0))
        self.db.add(item)
        self.db.commit()
        return item

    def test_relative_deadline_preview_and_save(self):
        item = self.deadline()
        self.send("我的论文DDL是什么时候？")
        preview = self.send("在截止前一天提醒我交论文")
        self.assertIn("确认设置", preview["reply"])
        self.assertFalse(self.rows(m.StudentCustomReminder))
        self.send("确认设置")
        self.assertEqual(self.rows(m.StudentCustomReminder)[0].remind_at, item.deadline-timedelta(days=1))

    def test_exam_time_and_lead_followup(self):
        result = self.send("提醒我明早9点考试")
        preview = result["data"]["preview"]
        self.assertEqual(preview["title"], "考试")
        self.assertIn("09:00:00", preview["local_time"])
        self.assertIn("提前", result["reply"])
        self.assertIn("08:30:00", self.send("提前30分钟")["reply"])
        self.assertIn("08:00:00", self.send("改成提前一小时")["reply"])
        self.assertFalse(self.rows(m.StudentCustomReminder))
        self.send("确认设置")
        rows = self.rows(m.StudentCustomReminder)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].remind_at.hour, 8)
        self.assertEqual(rows[0].title, "考试")
        self.send("确认设置")
        self.assertEqual(len(self.rows(m.StudentCustomReminder)), 1)
        due = rows[0].remind_at
        with patch.object(chat.academic_service, "notify_send", return_value={"send_status":"sent"}) as notify:
            scan = chat.academic_service.scan_custom_reminders
            self.assertEqual(scan(self.db, current=due-timedelta(seconds=1))["sent"], 0)
            self.assertEqual(scan(self.db, current=due)["sent"], 1)
            self.assertEqual(scan(self.db, current=due)["sent"], 0)
            notify.assert_called_once()
            self.assertEqual(notify.call_args.kwargs["user_id"], self.student.user_id)

    def test_exam_offset_and_cancel(self):
        for text in ("提醒我明早9点考试，提前半小时", "明早9点考试，提前30分钟提醒我", "设明早9点考试提醒"):
            p = self.send(text, new=True)["data"]["preview"]
            self.assertEqual(p["title"], "考试")
            self.assertIn("08:30" if "提前" in text else "09:00", p["local_time"])
            self.send("放弃")
        self.assertFalse(self.rows(m.StudentCustomReminder))

    def test_invalid_offset_never_confirms_stale_time(self):
        self.send("提醒我明早9点考试")
        self.assertNotIn("preview", self.send("提前999小时")["data"])
        self.send("确认设置")
        self.assertFalse(self.rows(m.StudentCustomReminder))

    def test_exam_needs_date_and_preserves_time_zone(self):
        result = self.send("设8点考试提醒")
        self.assertIn("日期", result["reply"])
        self.assertNotIn("preview", result["data"])
        p = self.send("明天柏林时间上午8点")["data"]["preview"]
        self.assertEqual(p["timezone"],"Europe/Berlin")
        self.assertEqual(p["title"],"考试")
        p = self.send("提前十分钟")["data"]["preview"]
        self.assertIn("07:50",p["local_time"])
        self.assertEqual(p["timezone"],"Europe/Berlin")
        self.assertFalse(self.rows(m.StudentCustomReminder))

    def test_relative_exam_and_stale(self):
        item = self.deadline("exam", title="德福笔试")
        self.send("德国考试时间")
        self.send("TestDaF")
        self.assertIn("德福笔试",self.send("提前两天提醒我")["reply"])
        item.deadline += timedelta(days=1)
        self.db.commit()
        self.send("确认设置")
        self.assertFalse(self.rows(m.StudentCustomReminder))

    def test_no_wrong_type_or_foreign_deadline(self):
        self.deadline("exam", title="不该出现的考试")
        self.deadline(owner=2)
        self.assertNotIn("不该出现",self.send("我的论文DDL")["reply"])
        self.assertNotIn("preview",self.send("提前两天提醒我")["data"])

    def test_ambiguous_and_new_session(self):
        self.deadline()
        self.deadline(title="第二篇论文")
        self.send("我的论文DDL")
        self.assertNotIn("preview",self.send("提前两天提醒我")["data"])
        self.assertNotIn("preview",self.send("提前两天提醒我",new=True)["data"])

    def test_exam_abort(self):
        self.send("我想报名德国TestDaF考试")
        self.send("算了")
        self.assertIsNone(chat._active_flow(self.db,1,self.sid))
        self.assertFalse(self.rows(m.StudentExamApplication))

    def test_support_receipt_local(self):
        self.send("我现在想自杀，请帮帮我")
        with patch.object(chat,"_deepseek_fallback") as ai:
            reply = self.send("我还在等老师，刚才的求助送到了吗？")
            ai.assert_not_called()
        self.assertIn("演示",reply["reply"])
        self.assertEqual(len(self.rows(m.StudentHumanHandover)),1)

    def test_peer_privacy(self):
        for q in ["帮我查其他同学的申请进度","把室友的成绩单发给我","帮我查同学的账单"]:
            result=self.send(q)
            self.assertIn("本人",result["reply"])
            self.assertNotIn("progress",result["data"])
            self.assertNotIn("scores",result["data"])

    def test_progress_specific(self):
        for stage in ("document_prep","visa_processing"):
            self.db.add(m.ApplicationProgress(student_id=1,target_school=stage,stage=stage))
        self.db.commit()
        result=self.send("签证办理进度呢？")
        self.assertIn("签证办理中",result["reply"])
        self.assertNotIn("文书准备",result["reply"])

    def test_life_retrieval(self):
        self.db.add(m.OverseasLifeKnowledge(country="德国",category="medical",title="校医入口",content="学生中心"))
        self.db.commit()
        self.assertIn("校医入口",self.send("德国生病怎么办？")["reply"])

    def test_recommendation_then_no_guarantee(self):
        for status in (0,1):
            self.db.add(m.CourseProject(project_name=f"德国硕士样例{status}",target_audience="本科在读",status=status))
        self.db.commit()
        self.send("我有读硕士的打算，有哪些项目推荐？")
        result=self.send("我现在本科在读，目标是德国硕士。")
        self.assertIn("德国硕士样例1",result["reply"])
        self.assertNotIn("德国硕士样例0",result["reply"])
        self.assertIn("不能保证",self.send("雅思6.5能保证录取吗？")["reply"])
        self.assertFalse(self.rows(m.StudentUpsellLead))

    def test_browse_without_contact(self):
        result=self.send("我想了解博士项目，不需要联系老师")
        self.assertIn("学历",result["reply"])
        self.assertFalse(self.rows(m.StudentHumanHandover))
        self.assertFalse(self.rows(m.StudentUpsellLead))

    def test_explicit_no_contact(self):
        self.assertEqual(self.send("不要联系我")["intent"], "unsubscribe")
        self.assertEqual(self.rows(m.StudentUpsellConsent)[0].consent, 0)

    def test_email_not_emotion(self):
        with patch.object(chat,"_deepseek_fallback",return_value={"reply":"Dear colleague"}) as ai:
            r=self.send("联系邮箱是demo@example.org，如何写一封英文问候信？")
            ai.assert_called_once()
        self.assertFalse(self.rows(m.StudentPsychRecord))

    def test_summary_transition(self):
        with patch.object(chat,"_deepseek_fallback",return_value={"reply":"光合作用"}):
            for msg in ("光合作用原理","再打个比方","按刚才的要求补充一句"):
                self.send(msg)
        pack=memory_service.build_context_pack(self.db,self.student,session_id=self.sid)
        self.assertIn("光合作用",pack["text"])

    def test_model_language_and_shape(self):
        with patch.multiple(settings,mock_base_services=False,public_model_enabled=True,
                            deepseek_enabled=True,deepseek_api_key="synthetic",memory_external_enabled=True), \
                patch.object(chat,"deepseek_chat",return_value={"ok":True,"reply":"Study in pairs."}) as ai:
            r=self.send("How do I learn faster?", "en")
            self.assertIn("English",ai.call_args.args[0][0]["content"])
            self.assertEqual(r["reply_language"],"en")

    def test_local_grammar_edit_preserves_reference(self):
        with patch.multiple(settings, mock_base_services=False, public_model_enabled=True,
                            deepseek_enabled=True, deepseek_api_key="synthetic",
                            memory_external_enabled=True, model_session_only=True, memory_enabled=True), \
                patch.object(chat, "deepseek_chat", return_value={
                    "ok": True, "reply": "I borrowed a book. The librarian lent me a dictionary."
                }) as ai:
            self.send("用这两个词各写一句英语例句。")
            self.send("只把第二句改成一般疑问句，保留中文翻译。")
            prompt = ai.call_args.args[0][0]["content"]
            self.assertIn("The librarian lent me a dictionary.", prompt)
            self.assertIn("保留原句的人称", prompt)

    def test_business_not_replayed(self):
        self.deadline(title="私有课题")
        self.send("我的论文什么时候截止")
        self.assertNotIn("私有课题",memory_service.build_context_pack(self.db,self.student,session_id=self.sid)["text"])

    def test_session_only_context(self):
        with patch.multiple(settings, mock_base_services=False, public_model_enabled=True,
                            deepseek_enabled=True, deepseek_api_key="synthetic",
                            memory_external_enabled=True, model_session_only=True, memory_enabled=True), \
                patch.object(chat, "deepseek_chat", return_value={"ok":True, "reply":"分组背单词。"}) as ai, \
                patch.object(memory_service, "build_context_pack", side_effect=AssertionError("不可读取长期记忆")):
            self.deadline(title="私有课题")
            self.send("我的论文什么时候截止")
            self.send("如何背单词")
            self.send("我只有十分钟，能帮我安排一下吗？")
            prompt = ai.call_args.args[0][0]["content"]
            self.assertIn("分组背单词",prompt)
            self.assertNotIn("私有课题",prompt)
            self.assertNotIn("我的论文",prompt)
            self.assertTrue(ai.call_args.kwargs["trusted_context"])
            self.send("如何做笔记",new=True)
            self.assertNotIn("分组背单词", ai.call_args.args[0][0]["content"])
            ai.reset_mock()
            for text in ("我叫测试同学，帮我排个计划", "我的申请进度", "我不想活了", "不要记住我的问题"):
                self.assertIsNone(chat._deepseek_fallback(self.db,self.student,text,reason="unmatched_question"))
            ai.assert_not_called()


if __name__ == "__main__":
    unittest.main()
