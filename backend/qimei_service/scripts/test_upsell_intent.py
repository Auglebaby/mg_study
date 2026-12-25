"""M4-07 常见问法走真实分流，使用合成学生和内存库，不访问外部服务。"""
import unittest

import test_assistant_boundaries as fixture
from models import CourseProject, StudentHumanHandover, StudentUpsellLead, StudentUpsellConsent
from services import chat_service as chat


EXAMPLES = {
    "短问法": ("读研", "专升本", "专升硕", "读博", "申研", "选校", "语言培训", "暑校", "科研", "实习", "想看推荐", "增值转化"),
    "学历衔接": (
        "我在读大专，想专升本，有什么适合我的？", "大专毕业了想直接读硕士",
        "专科生可以直升硕士吗，有推荐吗", "想走专升硕", "有没有本硕连读的项目",
        "专科毕业能申请国外研究生吗", "想去国外读书", "有什么升学建议吗", "我想出国留学",
        "我想提升学历，有哪些途径？", "我想读个第二本科", "想了解一下硕士预科",
    ),
    "读研读博": (
        "我想读研，有适合我的学校吗", "本科毕业后想继续深造", "想跨专业申研",
        "我想去英国读研究生", "想申请一年制硕士", "我想申请博士", "想去德国读博",
        "硕士毕业打算申博", "想读个二硕", "本科在读，想去新加坡升硕",
    ),
    "选校和加申": (
        "能按我的背景帮我选校吗", "我能申请哪些学校", "有哪些适合我的专业",
        "想再加申两所学校", "能不能多申几个学校", "想再申请一所保底院校",
        "我想转学去国外读本科", "想跨专业申请商科硕士", "可以帮我做留学规划吗",
        "预算有限，有没有性价比高的留学项目", "推荐几个适合我的国家和学校",
        "我想申请英国硕士，雅思6.5，帮我选校", "我这个成绩能申什么学校",
        "我的均分80能申请什么学校", "我想出国留学，有什么推荐", "我能上什么大学",
        "想换个专业", "我想转校",
    ),
    "语言备考": (
        "我想报名雅思冲刺班", "雅思成绩上不去，有什么备考班推荐吗",
        "想找个托福一对一", "有口语陪练吗", "有没有德语强化班",
        "想报个 GRE 辅导班", "有没有 IELTS 提分课", "想找个语言预科",
        "我想学雅思", "我想考托福", "我想补习英语", "我想报个暑期班",
        "我想找个英语老师", "有没有适合我的培训", "有推荐的语言学校吗",
        "口语陪练多少钱", "想报个小班练口语", "我想学语言", "有雅思写作批改服务吗",
    ),
    "背景提升": (
        "有没有适合我的暑校", "想参加海外夏令营", "能帮我匹配一个科研项目吗",
        "有暑期实习机会吗", "想找一段远程实习", "有竞赛辅导吗",
        "我想做作品集辅导", "想参加交换生项目", "有没有短期访学的机会",
        "我想丰富一下申请背景", "可以帮我做模拟面试吗", "怎么提升我的背景",
        "我想提升一下自己的背景", "我的背景比较弱，能帮我补强吗", "想找人指导一下作品集",
        "哪里有实习机会", "有简历修改服务吗", "能帮我改一下文书吗",
    ),
    "加报和咨询": (
        "想再报一门课", "老学员能续报吗", "你们还有哪些增值服务",
        "有哪些项目适合我", "我想了解新加坡2+2项目", "有没有德国双元制项目推荐",
        "先不联系老师，帮我推荐几个读研项目", "我想看看有哪些课程可以选",
        "有没有适合我的项目", "我想学德语", "想再读个研究生", "有没有适合我的语言课程",
        "我对这个项目感兴趣", "想报班学雅思", "你们有奖学金申请指导吗",
        "有给老学员的优惠吗", "我想加报一门课", "续报有没有折扣", "加申一所学校多少钱",
    ),
}
INVITES = ("怎么邀请同学报名", "我的邀请码在哪里", "室友想报名，有推荐奖励吗",
           "怎么生成邀请链接", "邀请好友有什么优惠", "我想带朋友一起报名",
           "同学发了邀请码，怎么关联", "老带新规则是什么", "朋友想一起报名有什么优惠",
           "我有个朋友想留学，怎么推荐给你们", "怎么把同学介绍给你们", "我想推荐室友来报名")


class IntentTests(unittest.TestCase):
    def test_student_phrasing(self):
        for category, questions in EXAMPLES.items():
            for text in questions:
                with self.subTest(category=category, text=text):
                    self.assertEqual(chat.classify_intent(text), "upselling")
        for text in INVITES:
            with self.subTest(text=text):
                self.assertEqual(chat.classify_intent(text), "referral")

    def test_existing_routes(self):
        for intent, questions in {
            "academic_query": ("我的课程表在哪看", "期末成绩什么时候可以查", "雅思考试时间", "我的实习学分够吗"),
            "progress_query": ("我的加申进度怎么样", "文书老师改到第几版了", "我的硕士项目申请进度"),
            "exam_apply": ("我要报名雅思考试", "帮我报名托福"),
            "custom_reminder": ("提醒我明天报名语言班",),
            "profile_info": ("帮我更新档案，我想读研",),
            "admission_limits": ("推荐的硕士项目能保证录取吗",),
            "life_interest": ("德国升学政策有哪些", "想了解留学政策"),
            "fees_query": ("帮我查加申的账单",),
            "feedback_submit": ("我要投诉培训班",),
            "emotion_chat": ("我想读研但压力很大",),
        }.items():
            for text in questions:
                with self.subTest(text=text):
                    self.assertEqual(chat.classify_intent(text), intent)

    def test_no_sales_intent(self):
        for text in ("专升本一般要读几年", "专升硕申请条件是什么", "硕士项目学费是多少",
                     "英国硕士申请材料有哪些", "我上次雅思模考考了多少分", "课程已经报完了",
                     "不用给我推荐课程", "先别给我推荐项目", "我不想读研", "我不想加申了",
                     "不需要语言培训", "我打算自己申请博士，不要推荐项目", "怎么提升睡眠质量",
                     "我不想续报", "我不需要加报课程", "我不想邀请同学报名", "我不想再上语言班",
                     "怎么邀请同学来宿舍吃饭", "我想换个专业课教室", "我想报名参加运动会",
                     "我的实习报告怎么写", "怎么查我报名的语言班", "我想知道实习工资多少",
                     "想申请美国博士，需要什么条件", "我想了解下去新加坡留学的费用", "我的语言班有多少次课",
                     "我的学生折扣怎么用", "想推荐朋友去图书馆", "我不想报名雅思班", "已经报了雅思冲刺班",
                     "我想申请研究生，需要雅思吗", "我的雅思培训班什么时候上课",
                     "我想问问我的实习进度", "我想知道实习学分怎么查", "想读研，需要准备什么材料",
                     "我想申请英国的硕士项目，申请费多少", "我已经报名雅思培训班，进度如何"):
            with self.subTest(text=text):
                self.assertNotIn(chat.classify_intent(text), ("upselling", "referral"))


class ChatTests(unittest.TestCase):
    setUp = fixture.AssistantTest.setUp
    rows = fixture.AssistantTest.rows

    def send(self, text):
        result = chat.handle_chat(self.db, self.user, content=text, language="zh",
                                  session_id=getattr(self, "sid", None))
        self.sid = result["session_id"]
        return result

    def test_matching_with_followups(self):
        self.db.delete(self.rows(StudentUpsellConsent)[0])
        self.db.add(CourseProject(project_name="德国硕士示例", target_audience="本科在读", status=1))
        self.db.commit()
        self.assertEqual(self.send("我想读研")["intent"], "upselling")
        self.assertIn("目标国家", self.send("我现在大三")["reply"])
        result = self.send("德国")
        self.assertIn("德国硕士示例", result["reply"])
        self.assertIsNone(result["data"]["lead"])
        self.assertFalse(self.rows(StudentUpsellLead))
        self.assertFalse(self.rows(StudentUpsellConsent))
        self.assertFalse(self.rows(StudentHumanHandover))

    def test_stop_and_switch(self):
        self.send("想读博")
        self.assertEqual(self.send("不用推荐博士项目了")["intent"], "cancel")
        self.assertEqual([row.consent for row in self.rows(StudentUpsellConsent)], [1])
        self.assertEqual(self.send("想邀请同学一起报名")["intent"], "referral")
        self.assertFalse(self.rows(StudentUpsellLead))

    def test_service_questions_do_not_offer_unrelated_degrees(self):
        for question, expected in (("我想报名雅思冲刺班", "班次"), ("有暑期实习机会吗", "名额"),
                                   ("加申一所学校多少钱", "费用与授权"), ("续报有没有折扣", "优惠"),
                                   ("能帮我改一下文书吗", "修改轮次")):
            with self.subTest(question=question):
                result = self.send(question)
                self.assertEqual(result["intent"], "upselling")
                self.assertIn(expected, result["reply"])
                self.assertFalse(result["data"]["recommendations"])
                self.assertFalse(self.rows(StudentUpsellLead))

    def test_project_switches_to_facts(self):
        self.send("我想读研")
        self.assertEqual(self.send("英国硕士项目学费是多少")["intent"], "knowledge_query")
        self.assertEqual(self.send("我的硕士项目申请进度")["intent"], "progress_query")
        self.assertFalse(self.rows(StudentUpsellLead))


if __name__ == "__main__":
    unittest.main()
