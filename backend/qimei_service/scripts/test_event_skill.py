"""M4-02 活动查询。SQLite 隔离会话，替换公开活动接口的 HTTP 回包。"""
import io
import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import test_student_dialogues as fixture
from config import settings
from models import StudentChatFlow, StudentMemory
from services import chat_service as chat, memory_service
from utils import today


def event(ident, name, days=0, seats=5, mode="offline", location="广州市报告厅"):
    day = today() + timedelta(days=days)
    return dict(id=ident, event_name=name, event_type=mode, location=location,
                start_time=f"{day} 14:00", end_time=f"{day} 23:59", remaining=seats,
                is_full=seats == 0, status="upcoming", description="公开活动")


class EventSkillTests(unittest.TestCase):
    send = fixture.StudentDialogueTests.send
    rows = fixture.StudentDialogueTests.rows

    def setUp(self):
        fixture.StudentDialogueTests.setUp(self)
        switches = patch.multiple(settings, memory_enabled=True, lvqing_base_url="http://127.0.0.1:8003")
        switches.start()
        self.addCleanup(switches.stop)
        self.items = [event(20, "英国留学讲座", 9, 0, "online", "直播间"),
                      event(11, "中德双元制说明会", 0, 12)]
        clock = patch("services.event_skill.now", return_value=datetime.combine(today(), datetime.min.time()))
        clock.start()
        self.addCleanup(clock.stop)
        self.http.side_effect = self.catalog

    def catalog(self, request, timeout):
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.full_url, "http://127.0.0.1:8003/api/lvqing/events?include_ended=false")
        return io.BytesIO(json.dumps({"code": 0, "data": {"events": self.items}}).encode())

    def test_student_questions_read_live_catalog(self):
        for question in ("最近有什么讲座", "最近有什么活动？", "近期有哪些讲座可以报名？"):
            with self.subTest(question=question):
                result = self.send(question, new=True)
                self.assertEqual(result["intent"], "event_query")
                self.assertIn("中德双元制说明会", result["reply"])
                self.assertIn("广州市报告厅", result["reply"])
                self.assertIn("12", result["reply"])
                self.assertIn("14:00", result["reply"])
                self.assertEqual(result["data"]["events"][0]["id"], 11)
        self.assertEqual(self.http.call_count, 3)
        self.assertFalse(self.rows(StudentMemory))
        self.assertFalse(memory_service.get_recent_turns(self.db, self.sid))

    def test_browse_commands_do_not_become_keywords(self):
        self.items.append(event(23, "校园开放日", 2))
        for text, expected in (
            ("查看活动", [11, 23, 20]), ("查看讲座", [11, 20]),
            ("查看活动和讲座", [11, 23, 20]), ("查看活动与讲座", [11, 23, 20]),
            ("请帮我查看一下近期的讲座和活动列表", [11, 23, 20]),
            ("查看广州的线下讲座", [11]), ("查看英国线上活动", [20]),
            ("查看上海的活动和讲座", []), ("查看明天的讲座", []),
            ("查看线上可以报名的活动", []),
        ):
            with self.subTest(text=text):
                result = self.send(text)
                self.assertEqual(result["intent"], "event_query")
                self.assertEqual([e["id"] for e in result["data"]["events"]], expected)
                self.assertFalse(result["data"]["submitted"])

    def test_category_joiners_do_not_strip_place_names(self):
        self.items = [event(42, "公开讲座", 1, location="和田市"),
                      event(43, "公开讲座", 2, location="田园报告厅")]
        answer = self.send("查看和田的活动和讲座")
        self.assertEqual([e["id"] for e in answer["data"]["events"]], [42])

    def test_filters_are_combined_and_empty_differs_from_failure(self):
        for question in ("广州最近有什么线下活动？", "这周有什么活动可以参加？", "有没有关于德国留学的讲座？"):
            self.assertEqual([row["id"] for row in self.send(question)["data"]["events"]], [11])
        self.assertEqual(self.send("上海的活动有哪些？")["data"]["events"], [])
        self.items = []
        self.assertIn("暂无", self.send("最近有什么活动")["reply"])
        for error in (TimeoutError(), lambda *a, **k: io.BytesIO(b'{"code":500}'),
                      lambda *a, **k: io.BytesIO(b'{"code":0,"data":{"events":[{}]}}')):
            self.http.side_effect = error
            answer = self.send("最近有什么活动")
            self.assertIn("稍后", answer["reply"])
            self.assertFalse(answer["data"]["available"])

    def test_follow_up_refreshes_original_id_and_never_enrolls(self):
        first = self.send("最近有什么活动")
        self.assertIn("已满", first["reply"])
        self.items[0]["remaining"], self.items[0]["is_full"] = 3, False
        self.items.append(event(17, "新增场次", 3))
        second = self.send("第二场还有名额吗？")
        self.assertEqual([e["id"] for e in second["data"]["events"]], [20])
        self.assertIn("3", second["reply"])
        self.assertIn("直播间", self.send("在哪里举办？")["reply"])
        self.assertIn("报名", self.send("怎么报名？")["reply"])
        self.assertFalse(self.rows(StudentChatFlow))
        self.assertNotEqual(self.send("还有名额吗？", new=True)["intent"], "event_query")

    def test_signup_after_one_result_uses_real_id_without_posting(self):
        for text in ("我要报名", "帮我报名！", "我想参加", "报名", "帮我报个名", "我要报名这场活动"):
            with self.subTest(text=text):
                self.send("查看广州活动", new=True)
                result = self.send(text)
                self.assertEqual(result["intent"], "event_query")
                self.assertEqual(result["data"].get("signup_event_id"), 11)
                self.assertFalse(result["data"]["submitted"])
                self.assertIn("确认", result["reply"])
        self.assertEqual(self.http.call_count, 12)

    def test_signup_select_or_waitlist_by_original_number(self):
        self.send("查看活动")
        ask = self.send("我要报名")
        self.assertIn("第几场", ask["reply"])
        self.assertNotIn("signup_event_id", ask["data"])
        self.items.append(event(8, "新增活动", 2))
        pick = self.send("报名第二场")
        self.assertEqual(pick["data"].get("signup_event_id"), 20)
        self.assertIn("候补", pick["reply"])
        self.assertFalse(pick["data"]["submitted"])

    def test_signup_choice_and_ongoing_event(self):
        self.items[0]["status"] = "ongoing"
        self.send("查看活动")
        self.send("我要报名")
        self.assertEqual(self.send("第二场")["data"].get("signup_event_id"), 20)

    def test_no_wrong_signup_or_cross_session(self):
        for text in ("怎么报名？", "我不想报名", "这个讲座大概什么时候结束？", "还有名额吗？",
                     "上次报名的课程可以退款吗？", "我要报名雅思考试", "帮我报名德语班"):
            self.send("查看广州活动", new=True)
            self.assertNotIn("signup_event_id", self.send(text)["data"], text)
        self.send("查看广州活动", new=True)
        self.assertNotIn("signup_event_id", self.send("我要报名", new=True)["data"])
        self.send("查看广州活动", new=True)
        self.items = [event(42, "替代活动", 2)]
        stale = self.send("我要报名")
        self.assertNotIn("signup_event_id", stale["data"])
        self.assertNotIn("替代活动", stale["reply"])

    def test_upcoming_with_elapsed_start_cannot_be_booked(self):
        self.items = [event(11, "广州讲座")]
        with patch("services.event_skill.now", return_value=datetime.combine(today(), datetime.min.time()) + timedelta(hours=15)):
            listing = self.send("查看活动")
            self.assertIn("已开始", listing["reply"])
            result = self.send("我要报名")
            self.assertIn("已开始", result["reply"])
            self.assertNotIn("signup_event_id", result["data"])
            self.assertFalse(result["data"]["events"][0]["registration_open"])

    def test_unavailable_selection_cannot_silently_switch(self):
        self.send("有哪些活动")
        self.items = [event(12, "替代场次", 1)]
        answer = self.send("我想参加第二场")
        self.assertNotIn("替代场次", answer["reply"])
        self.assertEqual(answer["data"]["events"], [])

    def test_expiry_and_new_filters_do_not_reuse_stale_selections(self):
        from models import StudentChatMessage
        self.send("广州最近有什么线下活动？")
        second = self.send("英国讲座还有名额吗")
        self.assertEqual([e["id"] for e in second["data"]["events"]], [20])
        for message in self.rows(StudentChatMessage):
            message.create_time -= timedelta(minutes=31)
        self.db.commit()
        self.assertNotEqual(self.send("还有名额吗")["intent"], "event_query")

    def test_started_cancelled_and_personal_data_are_handled(self):
        self.items = [event(31, "留学讲座", 1, None, location="报告厅 13800138000"),
                      event(32, "英国留学讲座", -1), dict(event(33, "其他讲座"), status="cancelled")]
        result = self.send("近期有哪些活动？")
        self.assertEqual([r["id"] for r in result["data"]["events"]], [31])
        self.assertIn("余位未公布", result["reply"])
        self.assertNotIn("13800138000", str(result))

    def test_time_and_topic_are_not_discarded(self):
        self.assertIn("暂无", self.send("明天有讲座吗？")["reply"])
        self.assertIn("暂无", self.send("有法语讲座吗？")["reply"])
        self.assertIn("中德双元制", self.send("这周还有什么活动可以参加？")["reply"])
        self.assertIn("英国留学", self.send("最近有没有线上讲座？")["reply"])

    def test_private_turn_cannot_start_followup(self):
        self.send("查一下最近的活动，这次不要保存")
        self.assertNotEqual(self.send("还有名额吗")["intent"], "event_query")

    def test_does_not_hijack_other_requests(self):
        for text in ("我要报名雅思考试", "我想在留学圈发帖找活动", "提醒我明天参加讲座",
                     "申请进度怎么样", "讲座内容怎么写", "我不想参加活动了", "我想转人工咨询活动"):
            self.assertNotEqual(chat.classify_intent(text), "event_query", text)


if __name__ == "__main__":
    unittest.main()
