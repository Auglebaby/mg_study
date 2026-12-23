"""学生端常用查询，隔离数据库、合成记录、替代外部请求。"""
import io
import json
import unittest
from datetime import timedelta
from unittest.mock import patch

import test_event_skill as fixture
import test_multiturn_assistant as multi
import test_refund as refund
import models as m
from services import chat_service as chat, agent_tools_service as tools
from config import settings
from utils import now


class RefundReadOnly(unittest.TestCase):
    setUp = refund.Refund.setUp
    send = refund.Refund.send
    rows = refund.Refund.rows

    def test_pending_refund_lookup_does_not_notify_again(self):
        self.send("我要退费")
        before = {kind: len(self.rows(kind)) for kind in
                  (m.StudentHumanHandover, m.StudentHighRiskAlert, m.StudentNotifyOutbox)}
        self.assertEqual(before[m.StudentHumanHandover], 1)
        for text in ("查看我的退费进度", "帮我查一下退款申请状态"):
            result = self.send(text, fresh=True)
            self.assertIn("退费咨询记录", result["reply"])
            self.assertIn("无法据此确认退款到账", result["reply"])
            for kind, count in before.items():
                self.assertEqual(len(self.rows(kind)), count)


class StudentReadQueries(unittest.TestCase):
    rows = fixture.EventSkillTests.rows
    send = fixture.EventSkillTests.send
    catalog = fixture.EventSkillTests.catalog
    deadline = multi.MultiTurnTest.deadline

    def setUp(self):
        fixture.EventSkillTests.setUp(self)
        self.student.abroad_country = "德国"
        self.db.commit()
        local = patch.multiple(settings, model_session_only=True, memory_external_enabled=False)
        local.start()
        self.addCleanup(local.stop)

    def test_public_projects_only_and_no_registration(self):
        projects = [
            dict(id=1, status=1, project_name="中德双元制", category="双元制"),
            dict(id=2, status=1, project_name="新加坡衔接班", category="国际本科"),
            dict(id=3, status=0, project_name="已下架", category="本科"),
        ]

        def response(request, timeout):
            self.assertEqual(request.full_url, "http://127.0.0.1:8003/api/lvqing/projects")
            self.assertEqual(request.get_method(), "GET")
            return io.BytesIO(json.dumps({"code": 0, "data": {"projects": projects}}).encode())

        self.http.side_effect = response
        for text, expected in (("查看留学项目", [1, 2]), ("有哪些项目", [1, 2]),
                               ("查看德国的留学项目", [1]), ("帮我看看新加坡项目", [2]),
                               ("查看英国留学项目", [])):
            with self.subTest(text=text):
                answer = self.send(text, new=True)
                self.assertEqual(answer["intent"], "project_query")
                self.assertEqual([p["id"] for p in answer["data"]["projects"]], expected)
                self.assertFalse(answer["data"]["submitted"])
                self.assertNotIn("已下架", answer["reply"])
        self.http.side_effect = TimeoutError()
        self.assertFalse(self.send("查看项目列表")["data"]["available"])
        for text in ("推荐适合我的留学项目", "我的项目申请进度", "项目费用是多少", "我想报名雅思考试"):
            self.assertNotEqual(chat.classify_intent(text), "project_query", text)

    def test_date_scoped_reminders_do_not_leak_unrelated_rows(self):
        for sid, days in ((1, 1), (1, 2), (2, 1)):
            self.db.add(m.StudentCustomReminder(student_id=sid, title=f"事项{sid}-{days}",
                                               remind_at=now()+timedelta(days=days)))
        self.db.commit()
        result = self.send("查看明天的提醒")
        self.assertEqual([row["title"] for row in result["data"]["items"]], ["事项1-1"])
        self.assertIn("事项1-2", self.send("后天有哪些提醒")["reply"])
        self.assertEqual(self.send("明天上午提醒我看书")["intent"], "custom_reminder")

    def test_more_safety_and_time_questions(self):
        for question in ("查询人工客服", "上次转人工怎么样了", "帮我看看转人工有人接了吗",
                         "上次转人工有回复吗", "我上次申请的转人工进度呢", "转人工了吗"):
            with self.subTest(question=question):
                self.assertEqual(self.send(question, new=True)["intent"], "support_status")
        self.assertFalse(self.rows(m.StudentHumanHandover))
        for question in ("查看考试报名时间", "查询雅思考试报名截止日期", "什么时候可以报名雅思考试"):
            with self.subTest(question=question):
                self.assertEqual(self.send(question, new=True)["intent"], "academic_query")
        for question in ("我的考试报名成功了吗", "我报的考试有哪些", "我设置的提醒", "我还有什么提醒"):
            with self.subTest(question=question):
                self.assertIn("items", self.send(question, new=True)["data"])
        self.assertIsNone(tools.detect_tool("查看12 34+5"))
        self.assertFalse(self.rows(m.StudentExamApplication))

    def test_links_keep_the_student_on_their_own_pages(self):
        for question, page in (("查看我的待办", "overview"), ("查看站内通知", "overview"),
                               ("查看我的合同", "fees"), ("查看我的档案", "applications"),
                               ("查看我发的帖子", "forum")):
            answer = self.send(question, new=True)
            self.assertTrue(any(a.get("url", "").endswith("=" + page) for a in answer["actions"]), question)

    def test_student_query_phrasings(self):
        groups = {
            "event_query": "活动 讲座 活动和讲座 说明会",
            "academic_query": "考试 考试安排 考试时间 论文截止日期 签证截止日期 学业截止日期 "
                              "我的提醒 提醒列表 自定义提醒 我的报考 考试报名记录 考务申请记录",
            "progress_query": "申请进度 我的申请 申请状态 网申进度 文书进度 签证进度",
            "consultant_query": "顾问 我的顾问 申请负责人 顾问交接进度",
            "support_status": "求助进度 转接记录 转人工进度 人工客服处理状态 人工客服进度",
            "portal_query": "我的待办 站内通知 我的服务团队 我的档案 我的帖子 申请院校",
            "agent_weather": "柏林天气",
            "knowledge_query": "德国申请条件",
            "fees_query": "账单 费用明细 缴费记录 我的费用 我的合同 服务合同",
            "overseas_life": "海外生活 德国的交通 德国医疗 租房",
            "forum_query": "留学圈 留学圈帖子 德国的帖子 租房帖子",
            "referral": "邀请码 邀请记录 同学邀请",
            "upselling": "增值服务 语言班",
            "memory_recall": "我的记忆 我的偏好 我的目标",
            "agent_time": "柏林时间 北京时间",
            "agent_convert": "10公里等于多少英里",
            "agent_calc": "12+35",
        }
        for intent, topics in groups.items():
            for topic in topics.split():
                for prefix, suffix in (("查看", ""), ("查询", "？"), ("帮我查一下", "。"), ("我想看看", "")):
                    query = prefix + topic + suffix
                    with self.subTest(query=query):
                        a = self.send(query, new=True)
                        self.assertEqual(a["intent"], intent, query)
                        self.assertFalse(a["data"].get("submitted"))
                        self.assertNotIn("暂时没有可核实的答案", a["reply"])
        for model in (m.StudentHumanHandover, m.StudentExamApplication, m.StudentCustomReminder,
                      m.StudentHighRiskAlert, m.StudentUpsellLead):
            self.assertFalse(self.rows(model), model.__name__)

    def test_lists_retrieve_existing_records_and_keep_filters(self):
        self.deadline("exam", title="德福笔试")
        self.deadline("exam", owner=2, title="外部考试")
        self.deadline("paper", title="论文截止")
        for text in ("查看考试", "帮我查一下德国的考试时间", "我想看看最近的考试安排"):
            with self.subTest(text=text):
                result = self.send(text, new=True)
                self.assertIn("德福笔试", result["reply"])
                self.assertNotIn("外部考试", result["reply"])
                self.assertNotIn("论文截止", result["reply"])
        self.assertNotIn("德福笔试", self.send("查看英国的考试", new=True)["reply"])
        self.assertNotIn("德福笔试", self.send("查看雅思考试", new=True)["reply"])
        self.assertIn("德福笔试", self.send("查看testdaf考试", new=True)["reply"])

    def test_viewing_records_never_starts_a_write_flow(self):
        for text in ("查看考试报名记录", "查询我的雅思考试报名状态", "我报名的考试有哪些",
                     "帮我查一下我的报考", "查看自定义提醒", "我有哪些提醒？", "我的提醒有哪些"):
            with self.subTest(text=text):
                result = self.send(text, new=True)
                self.assertIn("items", result["data"])
                self.assertNotIn("preview", result["data"])
        self.assertFalse(self.rows(m.StudentChatFlow))
        for text in ("查看转人工进度", "我上次转人工有人接单吗？", "帮我查下人工客服进度",
                     "我的转人工申请到哪了", "查看退费进度", "退款申请状态"):
            with self.subTest(text=text):
                a = self.send(text, new=True)
                self.assertIn(a["intent"], ("support_status", "business_support"))
                self.assertIn("记录", a["reply"])
        self.assertFalse(self.rows(m.StudentHumanHandover))
        self.assertFalse(self.rows(m.StudentHighRiskAlert))
        self.assertFalse(self.rows(m.StudentNotifyOutbox))

    def test_existing_flows_do_not_consume_new_queries(self):
        for query, intent in (("查看活动", "event_query"), ("查看我的提醒", "academic_query"),
                              ("查看我的申请", "progress_query"), ("查看留学圈", "forum_query"),
                              ("查看柏林时间", "agent_time"), ("查看求助进度", "support_status")):
            with self.subTest(query=query):
                self.send("我要报名雅思考试", new=True)
                answer = self.send(query)
                self.assertEqual(answer["intent"], intent)
                self.assertNotIn("preview", answer["data"])
        self.assertFalse(self.rows(m.StudentExamApplication))

    def test_record_ownership_and_write_requests(self):
        for text in ("查看别人的成绩", "查询室友的账单", "查看同学的考试报名记录",
                     "查询朋友的提醒", "查看他人的合同", "帮我看看室友的申请进度"):
            self.assertEqual(chat.classify_intent(text), "record_privacy", text)
        for q, intent in (("我要转人工", "human_handover"), ("我要退费", "business_support"),
                          ("我要报名雅思考试", "exam_apply"), ("明早提醒我查看成绩", "custom_reminder"),
                          ("查看申请进度，然后提醒我明天复习", "custom_reminder")):
            self.assertEqual(chat.classify_intent(q), intent, q)
        self.assertIsNone(tools.detect_tool("查看明天的考试时间"))

    def test_forum_and_life_do_not_filter_on_generic_words(self):
        self.db.add(m.OverseasLifeKnowledge(country="德国", category="transport", title="如何坐车", content="车票"))
        for ident, country, title, visibility in [(1, "德国", "租房", "public"), (2, "德国", "读书", "public"),
                                                   (3, "德国", "租房", "private"), (4, "英国", "租房", "public")]:
            self.db.add(m.StudentLifeForumPost(id=ident, student_id=2, country=country, category="other",
                                               title=title, content=title, visibility=visibility, author_username="demo"))
        self.db.commit()
        self.assertIn("如何坐车", self.send("查看海外生活指南")["reply"])
        for question, expected in (("查看留学圈租房帖子", [1]), ("查看英国的租房帖子", [4]),
                                   ("帮我看看德国的读书帖子", [2]), ("查看德国的美食帖子", [])):
            result = self.send(question, new=True)
            self.assertEqual([r["id"] for r in result["data"].get("forum_recommendations", [])], expected, question)

    def test_memory_list_reads_only_confirmed_and_active(self):
        self.send("记住我喜欢简短回答")
        self.assertIn("简短回答", self.send("帮我查一下我的记忆", new=True)["reply"])
        self.assertIn("简短回答", self.send("查看我的偏好")["reply"])
        self.assertNotIn("简短回答", self.send("查看我的目标")["reply"])
