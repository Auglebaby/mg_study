"""M4-03 / EX-02 接入回归：内存数据库 + 合成工作流输出，不请求真实平台。"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import Integer, MetaData, create_engine, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import settings
from db import Base
from deps import AuthUser
from models import (
    StudentChatFeedback, StudentComplaint, StudentInfo, StudentNotifyOutbox,
    StudentProfileDetail,
)
from services import chat_service, complaint_service, workflow_service


def field(value, quote, confidence=0.92, raw_value=None):
    return {
        "value": value,
        "raw_value": raw_value if raw_value is not None else value,
        "confidence": confidence,
        "evidence": [{"quote": quote}],
    }


class WorkflowIntegrationTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        schema = MetaData()
        for table in Base.metadata.sorted_tables:
            copy = table.to_metadata(schema)
            if "id" in copy.c and copy.c.id.primary_key:
                copy.c.id.type = Integer()
        schema.create_all(engine)
        self.db = Session(engine, autoflush=False, expire_on_commit=False)
        self.addCleanup(self.db.close)
        self.user = AuthUser(11, "one", "One", "student", "student", "student")
        self.student = StudentInfo(id=1, user_id=11, student_no="S1")
        self.db.add(self.student)
        self.db.commit()
        ctx = patch.multiple(
            settings,
            mock_base_services=True,
            translation_enabled=False,
            deepseek_enabled=False,
        )
        ctx.start()
        self.addCleanup(ctx.stop)

    def test_intent_recognition(self):
        self.assertEqual(chat_service.classify_intent("我要投诉顾问没有回复我"), "feedback_submit")
        self.assertEqual(chat_service.classify_intent("帮我更新档案：目标国家德国，GPA 3.7，雅思 7.0"), "profile_info")
        self.assertNotEqual(chat_service.classify_intent("我的GPA是多少"), "profile_info")
        self.assertEqual(chat_service.classify_intent("我雅思7分"), "profile_info")
        self.assertNotEqual(chat_service.classify_intent("我雅思7分能申请德国吗"), "profile_info")

    def test_complaint_m4_summary_and_notify(self):
        with patch.object(workflow_service, "summarize_complaint", return_value={
            "summary": "顾问长期未回复申请进度", "category": "院校申请",
        }), patch.object(complaint_service, "notify_send") as notify:
            res = complaint_service.submit_from_chat(
                self.db, self.student, content="我投诉顾问一直不回我消息，申请进度也不告诉我。",
                session_id=None, message_id=None,
            )
        self.assertTrue(res["data"]["submitted"])
        row = self.db.scalar(select(StudentComplaint))
        self.assertEqual(row.summary_source, "m4_03")
        self.assertEqual(row.category, "院校申请")
        self.assertEqual(row.summary, "顾问长期未回复申请进度")
        self.assertEqual(notify.call_count, 0)  # 无班主任/团队成员，不通知
        self.assertIn("已收到你的反馈", res["reply"])

    def test_complaint_fallback_masks_contact(self):
        with patch.object(workflow_service, "summarize_complaint", return_value=None), \
                patch.object(complaint_service, "notify_send"):
            res = complaint_service.submit_from_chat(
                self.db, self.student,
                content="签证被拒了，请打13812345678或发a@b.com联系我。",
                session_id=None, message_id=None,
            )
        row = self.db.scalar(select(StudentComplaint))
        self.assertEqual(row.summary_source, "rule")
        self.assertEqual(row.category, "签证办理")
        self.assertNotIn("13812345678", row.summary)
        self.assertNotIn("a@b.com", row.summary)
        self.assertTrue(res["data"]["submitted"])

    def test_profile_mapping_requires_evidence_and_drops_pii(self):
        content = "帮我更新档案：目标国家德国，GPA 3.7，雅思 7.0，我电话13812345678"
        fields = {
            "gpa": field("3.7", "GPA 3.7"),
            "ielts": field("7.0", "雅思 7.0"),
            "intended_country": field("德国", "目标国家德国"),
            "phone": field("13812345678", "我电话13812345678"),
            "target_major": field("计算机", "想读计算机"),
        }
        updates, labels, skipped = workflow_service.profile_updates_from_fields(fields, content)
        self.assertEqual(updates["gpa"], "3.7")
        self.assertEqual(updates["language_scores"], {"IELTS": "7.0"})
        self.assertEqual(updates["target_country"], "德国")
        self.assertNotIn("target_major", updates)
        self.assertIn("phone", skipped)
        self.assertNotIn("13812345678", str(updates))
        self.assertIn("GPA", labels)
        self.assertIn("语言成绩", labels)

    def test_profile_low_confidence_or_fake_quote_ignored(self):
        content = "帮我更新档案：GPA 3.7"
        fields = {
            "gpa": field("3.7", "GPA 3.7", confidence=0.5),
            "intended_country": field("德国", "目标国家德国", confidence=0.95),
        }
        updates, labels, _ = workflow_service.profile_updates_from_fields(fields, content)
        self.assertEqual(updates, {})
        self.assertEqual(labels, [])

    def test_profile_reply_updates_pending_confirmation(self):
        content = "帮我更新档案：目标国家德国，GPA 3.7，雅思 7.0"
        fields = {
            "gpa": field("3.7", "GPA 3.7"),
            "ielts": field("7.0", "雅思 7.0"),
            "intended_country": field("德国", "目标国家德国"),
        }
        with patch.object(workflow_service, "extract_profile_fields", return_value=fields):
            preview = self.chat(content)
            self.assertIsNone(self.db.scalar(select(StudentProfileDetail)))
            self.assertIn("3.7", preview["reply"])
            command = preview["data"]["confirm_command"]
            res = self.chat(command, preview["session_id"])
            self.assertFalse(self.chat(command, preview["session_id"])["data"]["submitted"])
        row = self.db.scalar(select(StudentProfileDetail))
        self.assertEqual(row.gpa, "3.7")
        self.assertEqual(row.target_country, "德国")
        self.assertEqual(row.language_scores, {"IELTS": "7.0"})
        self.assertEqual(row.confirmed_by_student, 0)
        self.assertIn("待确认", res["reply"])
        self.assertTrue(res["data"]["profile_update"]["pending_confirmation"])

    def chat(self, text, sid=None):
        return chat_service.handle_chat(self.db, self.user, content=text, language="zh", session_id=sid)

    def test_refusal_inquiry_third_party_are_read_only(self):
        with patch.object(workflow_service, "summarize_complaint") as summary, \
                patch.object(workflow_service, "extract_profile_fields") as extract, \
                patch.object(complaint_service, "_notify_staff") as send:
            for text in ("我只想了解投诉流程，先别提交", "我不想投诉，只想问问服务时间",
                         "我不是要投诉，只是想问一下投诉流程怎么走", "我朋友说他想投诉接待老师",
                         "我室友的 GPA 3.7", "别更新档案，我的 GPA 3.7 只是举例",
                         "帮我更新档案，我同学的 GPA 3.7", "我雅思7分能申请德国吗？"):
                with self.subTest(text=text):
                    self.assertFalse(self.chat(text)["data"].get("preview"))
            for mock in (summary, extract, send):
                mock.assert_not_called()
            self.assertIsNone(self.db.scalar(select(StudentComplaint)))
            self.assertIsNone(self.db.scalar(select(StudentProfileDetail)))

    def test_repeat_cancel_stale_and_confirmation_scope(self):
        text = "我要投诉顾问三天没有回复"
        with patch.object(workflow_service, "summarize_complaint", return_value=None), \
                patch.object(complaint_service, "_notify_staff") as notify:
            first = self.chat(text)
            sid = first["session_id"]
            old = first["data"]["confirm_command"]
            new = self.chat(text, sid)["data"]["confirm_command"]
            self.assertNotEqual(old, new)
            self.chat(old, sid)
            self.chat(new)
            self.assertIsNone(self.db.scalar(select(StudentComplaint)))
            cancelled = self.chat("取消", sid)
            self.assertTrue(cancelled["data"]["had_requests"])
            self.chat(new, sid)
            self.assertIsNone(self.db.scalar(select(StudentComplaint)))
            cmd = self.chat(text, sid)["data"]["confirm_command"]
            self.assertTrue(self.chat(cmd, sid)["data"]["submitted"])
            self.assertFalse(self.chat(cmd, sid)["data"]["submitted"])
            self.chat(text, sid)
            self.assertEqual(len(self.db.scalars(select(StudentComplaint)).all()), 1)
            notify.assert_called_once()

    def test_ex02_normalized_score_preserves_verified_decimal(self):
        for value, raw, expected in [(7, "7.0", "7.0"), (7, "7.5", None), (True, "1", None)]:
            with self.subTest(value=value, raw=raw):
                quote = "雅思 " + raw
                fields = {"ielts": field(value, quote, raw_value=raw)}
                updates, _, _ = workflow_service.profile_updates_from_fields(fields, "帮我更新档案，" + quote)
                self.assertEqual(updates.get("language_scores", {}).get("IELTS"), expected)

    def test_evidence_cannot_authorize_different_values(self):
        fields = {
            "gpa": field("3.9", "GPA 3.7", raw_value="3.7"),
            "ielts": field("7", "雅思 7.5"),
            "intended_country": field("美国", "目标国家德国", raw_value="德国"),
        }
        updates, _, _ = workflow_service.profile_updates_from_fields(
            fields, "帮我更新档案，GPA 3.7，雅思 7.5，目标国家德国")
        self.assertEqual(updates, {})

    def test_sensitive_input_does_not_start_a_preview(self):
        with patch.object(workflow_service, "summarize_complaint", return_value=None) as summary:
            result = self.chat("我要投诉顾问索要我的银行卡密码")
            self.assertFalse(result["data"].get("preview"))
            summary.assert_not_called()

    def test_write_audit_denial_blocks_both_confirmations(self):
        from clients import AuditError
        with patch("clients.audit_check", return_value={"audit_status": "rejected"}) as audit, \
                patch.object(workflow_service, "summarize_complaint", return_value=None), \
                patch.object(workflow_service, "extract_profile_fields", return_value={"gpa": field("3.7", "GPA 3.7")}), \
                patch.object(complaint_service, "_notify_staff") as notify:
            for text in ("我要投诉顾问三天没有回复", "帮我更新档案，GPA 3.7"):
                p = self.chat(text)
                with self.assertRaises(AuditError):
                    self.chat(p["data"]["confirm_command"], p["session_id"])
                self.db.rollback()
            self.assertEqual(audit.call_count, 2)
            notify.assert_not_called()
            self.assertIsNone(self.db.scalar(select(StudentComplaint)))
            self.assertIsNone(self.db.scalar(select(StudentProfileDetail)))

    def test_changed_profile_cannot_be_overwritten(self):
        with patch.object(workflow_service, "extract_profile_fields", return_value={"gpa": field("3.7","GPA 3.7")}):
            preview = self.chat("帮我更新档案，GPA 3.7")
            self.db.add(StudentProfileDetail(student_id=self.student.id, gpa="3.9"))
            self.db.commit()
            result = self.chat(preview["data"]["confirm_command"], preview["session_id"])
            self.assertFalse(result["data"]["submitted"])
            self.assertEqual(self.db.scalar(select(StudentProfileDetail)).gpa, "3.9")

    def test_submit_complaint_stores_and_notifies_team(self):
        self.student.class_teacher_id = 77
        self.db.add(StudentNotifyOutbox(
            user_id=77, notification_type="seed", title="seed", content="seed", target_url="/qimei/",
        ))
        self.db.commit()
        with patch.object(workflow_service, "summarize_complaint", return_value={
            "summary": "投诉摘要", "category": "生活服务",
        }), patch.object(complaint_service, "notify_send", return_value={"send_status": "sent"}) as notify:
            complaint_service.submit_from_chat(
                self.db, self.student, content="住宿安排有问题", session_id=None, message_id=None,
            )
        self.assertEqual(notify.call_count, 1)
        kwargs = notify.call_args.kwargs
        self.assertEqual(kwargs["user_id"], 77)
        self.assertEqual(kwargs["notification_type"], "qimei_complaint")
        self.assertEqual(kwargs["related_type"], "student_complaint")


if __name__ == "__main__":
    unittest.main()
