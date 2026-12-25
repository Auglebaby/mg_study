"""顾问交接查询使用临时库和模拟通知，交接由工作人员调用真实服务函数。"""
import unittest
from unittest.mock import patch

import test_student_dialogues as fixture
import models as m
from config import settings
from deps import AuthUser
from services import chat_service as chat, progress_service as progress


class ConsultantQueryTest(unittest.TestCase):
    send = fixture.StudentDialogueTests.send
    rows = fixture.StudentDialogueTests.rows

    def setUp(self):
        fixture.StudentDialogueTests.setUp(self)
        self.db.add(m.SysRole(id=9, role_code="sales", role_name="顾问"))
        for key, name in [(21, "陈老师"), (22, "李老师"), (23, "周老师"), (24, "他人顾问")]:
            self.db.add(m.SysUser(id=key, username=f"staff{key}", user_type="employee",
                                  real_name=name, role_id=9, contact_info="内部号码"))
        self.db.add_all([
            m.StudentTeamMember(student_id=1, user_id=21, team_role="main_consultant", is_primary=1),
            m.ApplicationProgress(id=1, student_id=1, handler_id=21, target_school="星海大学",
                                  target_major="金融", stage="under_review"),
            m.ApplicationProgress(id=2, student_id=1, handler_id=23, target_school="松林大学",
                                  target_major="设计", stage="document_prep"),
            m.ApplicationProgress(id=3, student_id=2, handler_id=24, target_school="他人院校",
                                  stage="submitted"),
            m.StudentConsultantHandover(id=1, student_id=1, from_user_id=21, to_user_id=22,
                                        risk_notes="内部批注", reason="内部原因"),
            m.StudentConsultantHandover(id=2, student_id=2, from_user_id=21, to_user_id=24,
                                        status="accepted"),
        ])
        self.db.commit()
        self.receiver = AuthUser(22, "staff22", "李老师", "employee", "sales", "顾问")

    def query(self, text):
        with patch.object(chat, "_deepseek_fallback", side_effect=AssertionError("不应调用模型")):
            r = self.send(text)
        self.assertEqual(r["intent"], "consultant_query")
        for private in ("他人院校", "他人顾问", "内部批注", "内部原因", "内部号码"):
            self.assertNotIn(private, str(r))
        return r["reply"]

    def test_wording(self):
        for text in ("换了顾问，谁来跟进申请？", "我现在的顾问是哪位？", "我的申请谁管",
                     "哪位老师接手我的申请了", "后续申请我找谁", "顾问换人了吗",
                     "顾问交接到哪一步了？", "新顾问接收了没", "我的主顾问是王老师吗",
                     "星海大学的申请负责人是谁", "换老师之后谁跟我的案子", "谁在跟我的申请",
                     "接替原顾问的是谁", "我的申请转给谁了", "刚转给李老师了，他那边收到了吗？",
                     "新老师接手了吗", "顾问交接取消了吗", "我提交的转接，顾问点确认了吗？",
                     "我的顾问", "谁在对接我", "新顾问叫什么", "我的申请还有人管吗", "负责顾问变更了吗",
                     "我的新顾问接单了吗？", "新顾问接了吗", "现在是哪个顾问在带我？", "接下来哪位老师负责我",
                     "之前那个老师不在了，谁帮我跟进？", "我的留学老师换了没", "我的主顾问现在是哪个", "新的对接人是谁"):
            with self.subTest(text=text):
                self.assertEqual(chat.classify_intent(text), "consultant_query")

    def test_pending_then_accept(self):
        reply = self.query("换了顾问，谁来跟进申请？")
        self.assertIn("待接收", reply)
        self.assertIn("陈老师", reply)
        self.assertNotIn("李老师", reply)
        self.assertIn("待接收", self.query("那他确认了吗？"))
        progress.accept_consultant_handover(self.db, self.receiver, 1)
        reply = self.query("现在呢？")
        self.assertIn("已接收", reply)
        self.assertIn("李老师", reply)
        self.assertNotIn("陈老师", reply)
        self.assertIn("周老师", self.query("松林大学呢？"))
        self.assertNotIn("星海大学", self.query("这所学校还是他负责吗？"))
        self.assertIn("李老师", self.query("那星海大学呢？"))
        self.assertTrue(all(x.memory_excluded for x in self.rows(m.StudentChatMessage)))
        self.assertFalse(self.rows(m.StudentHumanHandover))

    def test_cancel_and_change_are_read_only(self):
        self.assertIn("未办理", self.query("帮我取消顾问交接"))
        self.assertEqual(self.db.get(m.StudentConsultantHandover, 1).status, "pending")
        progress.cancel_consultant_handover(self.db, self.receiver, 1)
        reply = self.query("顾问交接取消了吗？")
        self.assertIn("已取消", reply)
        self.assertIn("陈老师", reply)
        self.assertIn("未办理", self.query("我想换个顾问"))
        self.assertEqual(len(self.rows(m.StudentConsultantHandover)), 2)

    def test_no_records_or_inactive(self):
        self.db.delete(self.db.get(m.StudentConsultantHandover, 1))
        self.db.get(m.SysUser, 21).status = "disabled"
        self.db.commit()
        reply = self.query("星海大学谁负责？")
        self.assertNotIn("陈老师", reply)
        self.assertIn("暂无", reply)
        self.assertIn("待核实", reply)
        self.assertNotIn("周老师", reply)
        self.assertIn("未找到", self.query("那远山大学呢？"))

    def test_boundaries(self):
        self.assertEqual(self.send("我室友的顾问是谁？")["intent"], "record_privacy")
        self.query("谁负责我的申请？")
        self.assertEqual(self.send("刚才的求助老师收到了吗？")["intent"], "support_status")
        self.assertEqual(self.send("请转人工")["intent"], "human_handover")
        self.assertEqual(self.send("我的申请进度")["intent"], "progress_query")
        self.assertNotEqual(self.send("他确认了吗？")["intent"], "consultant_query")
        self.query("我的顾问是谁？")
        self.assertNotEqual(self.send("现在呢？", new=True)["intent"], "consultant_query")
        self.assertTrue(self.send("顾问换人了，我想自杀")["risk"]["triggered"])

    def test_no_unrelated_matches(self):
        for text in ("我想换宿舍", "小组作业谁负责", "怎么联系顾问", "我的签证申请进度",
                     "我想投诉顾问", "课程交接表怎么做", "我的求助有人接手了吗", "同学交接社团工作",
                     "社团交接完成了吗", "谁处理退费申请", "怎么申请学校宿舍"):
            with self.subTest(text=text):
                self.assertNotEqual(chat.classify_intent(text), "consultant_query")

    def test_missing_assignment(self):
        self.db.get(m.ApplicationProgress, 1).handler_id = None
        self.db.commit()
        self.assertIn("待核实", self.query("星海大学谁跟进？"))
        with patch.object(settings, "memory_enabled", False):
            self.assertNotEqual(self.send("他确认了吗")["intent"], "consultant_query")

    def test_recheck_pending_and_no_data(self):
        self.query("星海大学的申请现在找谁？")
        self.assertIn("陈老师", self.query("现在我该联系谁？"))
        self.assertIn("待接收", self.query("还要等多久？"))
        self.assertNotIn("松林大学", self.query("他接手了吗？"))
        for cls in (m.StudentConsultantHandover, m.ApplicationProgress, m.StudentTeamMember):
            for row in self.rows(cls):
                if row.student_id == 1:
                    self.db.delete(row)
        self.db.commit()
        reply = self.query("我的顾问是谁？")
        self.assertIn("暂无顾问交接记录", reply)
        self.assertIn("暂无可核实的申请记录", reply)
        self.assertNotIn("陈老师", reply)

    def test_no_wrong_role_or_contact(self):
        self.db.get(m.SysUser, 21).user_type = "student"
        self.db.commit()
        self.assertNotIn("陈老师", self.query("换了顾问，谁来跟进申请？"))
        self.assertEqual(self.send("我想联系顾问")["intent"], "human_handover")
        self.assertEqual(self.send("我想投诉顾问")["intent"], "feedback_submit")

    def test_short_questions_and_school_switch(self):
        self.query("换了顾问，谁来跟进申请？")
        for text in ("我接下来找谁", "那我这边找谁", "现在换到谁了？", "怎么联系他", "对方接单了没"):
            self.assertIn("待接收", self.query(text))
        self.assertIn("周老师", self.query("松林大学呢？"))
        self.assertIn("星海大学", self.query("其他学校呢？"))
        self.assertEqual(self.send("老师收到了我的求助吗？")["intent"], "support_status")

    def test_query_interrupts_academic_flow(self):
        self.send("我想查德国考试时间")
        self.assertIn("陈老师", self.query("现在是哪个顾问在带我？"))
        self.assertFalse(self.rows(m.StudentHumanHandover))

    def test_contact_and_pending_receipt(self):
        reply = self.query("我的两所大学谁跟进？")
        self.assertIn("星海大学", reply)
        self.assertIn("松林大学", reply)
        self.assertIn("待接收", self.query("他接了吗？"))
        self.assertIn("未发送", self.query("帮我催一下顾问交接"))
        self.assertIn("进度追踪页", self.query("怎么联系他？"))
        self.assertFalse(self.rows(m.StudentNotifyOutbox))

