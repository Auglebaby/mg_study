"""合成账号、内存库、隔离 HTTP。"""
import json
import unittest
from unittest.mock import patch

import test_service_receipts as fixture
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, create_engine
from sqlalchemy.pool import StaticPool

import clients
from config import settings
from db import get_db
from deps import get_current_user
from models import StudentCustomReminder, StudentKnowledgeGap, StudentNotifyOutbox, SysUser
from routers import chat
from services import workflow_service
from exceptions import ApiError
from fastapi.responses import JSONResponse


class WecomStudentTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        with patch.object(fixture, "create_engine", return_value=engine):
            fixture.ReceiptTest.setUp(self)
        self.account = SysUser(id=11, username="one", real_name="One", user_type="student",
                               wecom_userid="wx-one")
        self.db.add(self.account)
        self.db.commit()
        for ctx in (patch.multiple(settings, mock_base_services=True, deepseek_enabled=False,
                                  translation_enabled=False, wecom_bridge_key="x"*36, wecom_push_enabled=False),
                    patch("urllib.request.urlopen", side_effect=OSError())):
            ctx.start()
            self.addCleanup(ctx.stop)
        app = FastAPI()
        app.include_router(chat.router)
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: self.user
        app.add_exception_handler(ApiError, lambda req, exc: JSONResponse({}, status_code=exc.http_status))
        self.http = TestClient(app)
        self.addCleanup(self.http.close)
        self.headers = {"X-Session-Token": "synthetic", "X-Qimei-Wecom-Key": "x"*36}

    def send(self, mid, text, **extra):
        body = dict(message_id=str(mid), sender="wx-one", binding_id="b1", content=text)
        body.update(extra)
        return self.http.post("/chat/wecom/messages", headers=self.headers, json=body)

    def ask(self, mid, text, **extra):
        response = self.send(mid, text, **extra)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["data"]

    def test_binding_and_auth(self):
        self.assertEqual(self.send(1, "你好", sender="wx-other").status_code, 403)
        self.assertEqual(self.send(2, "你好", student_id=7).status_code, 422)
        self.headers.pop("X-Session-Token")
        self.assertEqual(self.send(3, "你好").status_code, 401)
        self.headers = {"X-Session-Token": "test"}
        self.assertEqual(self.send(4, "你好").status_code, 403)

    def test_only_own_published_answers_returned(self):
        self.db.add_all([StudentKnowledgeGap(student_id=1, question="我的", answer="已确认", status="answered"),
                         StudentKnowledgeGap(student_id=1, question="草稿", answer="PRIVATE", status="pending"),
                         StudentKnowledgeGap(student_id=2, question="其他学生", answer="PRIVATE", status="answered")])
        self.db.commit()
        result = self.http.get("/chat/answers", headers=self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual([x["answer"] for x in result.json()["data"]], ["已确认"])
        self.assertNotIn("PRIVATE", result.text)

    def test_does_not_disclose_profile_preview_or_private_chat(self):
        with patch.object(chat.chat_service, "handle_chat", return_value={
            "intent": "profile_info", "reply": "PRIVATE", "data": {"preview":True, "confirm_command":"确认更新档案 8"}
        }):
            result = self.ask(1, "修改档案")
        self.assertNotIn("PRIVATE", result["answer"])
        self.assertEqual(result["view"], "chat")

    def test_multiturn_and_redelivery(self):
        start = self.ask(1, "帮我报名雅思，同时明天8点提醒我交材料")
        self.assertTrue(start["pending"])
        preview = self.ask(2, "2")
        self.assertTrue(preview["pending"])
        self.assertFalse(self.db.scalar(select(StudentCustomReminder)))
        self.ask(3, "确认设置")
        duplicate = self.ask(3, "确认设置")
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["answer"], "")
        self.assertEqual(self.send(3, "改写消息").status_code, 409)
        exam = self.ask(4, "继续第一项")
        self.assertEqual(exam["session_id"], start["session_id"])
        self.assertEqual(exam["view"], "academic")
        self.assertEqual(len(list(self.db.scalars(select(StudentCustomReminder)))), 1)

    def test_new_binding_cannot_confirm_old_flow(self):
        start = self.ask(1, "明天8点提醒我提交材料")
        other = self.ask(2, "确认设置", binding_id="b2")
        self.assertNotEqual(start["session_id"], other["session_id"])
        self.assertIsNone(self.db.scalar(select(StudentCustomReminder)))

    def test_safe_page_actions(self):
        for i, (word, view) in enumerate([("我的记忆","memory"), ("上传材料","workspace"),
                                          ("打开留学圈","forum"), ("消息中心","inbox"), ("费用明细","fees")]):
            result = self.ask(i, word)
            self.assertEqual(result["view"], view)
            self.assertNotIn("token", str(result))
            self.assertNotIn("risk", result)

    def test_no_resubmit_after_error(self):
        with patch.object(chat.chat_service, "handle_chat", side_effect=TimeoutError) as invoke:
            self.assertEqual(self.send(1, "你好").status_code, 503)
            self.assertTrue(self.ask(1, "你好")["duplicate"])
            invoke.assert_called_once()

    def test_urgent_overrides_menu_and_omits_internal_data(self):
        self.ask(1, "明天8点提醒我交材料")
        result = self.ask(2, "我现在想自杀，救命")
        self.assertTrue(result["answer"])
        self.assertIsNone(result["view"])
        self.assertNotIn("risk", result)
        self.assertNotIn("handover", result)
        self.assertFalse(result["pending"])

    def test_binding_changed_during_chat_blocks_reply(self):
        def changed(*args, **kwargs):
            self.account.wecom_userid = "another"
            self.db.commit()
            return {"reply": "PRIVATE"}
        with patch.object(chat.chat_service, "handle_chat", side_effect=changed):
            response = self.send(1, "我的学业进度")
            self.assertEqual(response.status_code, 403)
            self.assertNotIn("PRIVATE", response.text)

    def test_recurring_reminder_has_distinct_keys_and_no_private_text(self):
        events = []
        def deliver(payload):
            events.append(payload)
            n = len(events) * 2
            return {"log_id": n, "send_status": "sent", "retry_count": 0, "deliveries": [
                {"log_id": n, "channel": "system", "send_status": "sent", "mock": False},
                {"log_id": n+1, "channel": "wecom", "send_status": "sent", "mock": False}]}
        with patch.multiple(settings, mock_base_services=False, wecom_push_enabled=True,
                            m008_base_url="https://workflow.invalid", m008_api_key="synthetic"), patch.object(
                workflow_service, "send_notification", side_effect=deliver):
            for occurrence in ("2027-01-01", "2027-01-01", "2027-01-02"):
                clients.notify_send(self.db, user_id=11, notification_type="custom_reminder", title="PRIVATE",
                                    content="PRIVATE", related_type="student_custom_reminder", related_id=10,
                                    occurrence=occurrence)
        self.assertEqual(len(events), 2)
        self.assertNotEqual(events[0]["idempotency_key"], events[1]["idempotency_key"])
        self.assertNotIn("PRIVATE", str(events))
        self.post.assert_not_called()

    def test_unbound_and_urgent_do_not_add_channel(self):
        with patch.multiple(settings, mock_base_services=False, wecom_push_enabled=True), patch.object(
                workflow_service, "send_notification") as run:
            self.post.return_value = fixture.SENT
            clients.notify_send(self.db, user_id=11, notification_type="human_handover", title="help",
                                content="help", urgent=True, related_id=1)
            clients.notify_send(self.db, user_id=12, notification_type="custom_reminder", title="class",
                                content="class", related_id=1, occurrence="2027-01-01")
            run.assert_not_called()
            self.assertEqual([c.args[1]["channels"] for c in self.post.call_args_list], [["system"], ["system"]])

    def test_channel_receipts_do_not_resend_system(self):
        data = {"log_id": 32, "send_status": "partial", "retry_count": 0, "deliveries": [
            {"log_id": 32, "channel": "system", "send_status": "sent", "mock": False},
            {"log_id": 33, "channel": "wecom", "send_status": "failed", "mock": False}]}
        with patch.multiple(settings, mock_base_services=False, wecom_push_enabled=True,
                            m008_base_url="https://workflow.invalid", m008_api_key="synthetic"), patch.object(
                workflow_service, "_run_workflow", return_value={"status":"partial","result_json":json.dumps(data)}) as run:
            for _ in range(2):
                result = clients.notify_send(self.db, user_id=11, notification_type="document_pending",
                                             title="private", content="private", related_type="student_document", related_id=1)
                self.assertEqual(result["send_status"], "sent")
                self.assertEqual(result["channel_status"], {"system":"sent","wecom":"failed"})
            run.assert_called_once()
            payload = json.loads(run.call_args.args[2]["payload_json"])
            self.assertEqual(payload["channels"], ["system","wecom"])
            self.assertNotIn("private", str(payload))
            self.post.assert_not_called()
            self.assertEqual(self.db.scalar(select(StudentNotifyOutbox)).status, "sent")


if __name__ == "__main__":
    unittest.main()
