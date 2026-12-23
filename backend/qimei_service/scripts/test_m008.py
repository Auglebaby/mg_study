"""仅内存数据库与合成 Dify 回包，不访问真实通知、审计或学生数据。"""
import json
import unittest
from unittest.mock import patch

import test_service_receipts as fixture
import clients
from config import settings
from deps import AuthUser
from models import StudentGuardianAuthorization, StudentKnowledgeGap, StudentNotifyOutbox, SysUser
from services import academic_service, chat_service, progress_service, workflow_service

run_workflow = workflow_service._run_workflow


def receipt(log_id=1, status="sent", mock=False):
    data = dict(log_id=log_id, send_status=status, retry_count=0)
    data["deliveries"] = [dict(data, channel="system", mock=mock)]
    return {"status": status, "result_json": json.dumps(data)}


class M008Test(unittest.TestCase):
    def setUp(self):
        fixture.ReceiptTest.setUp(self)
        self.teacher = AuthUser(14, "teacher", "Teacher", "employee", "teacher", "teacher")
        self.db.add(SysUser(id=14, username="teacher", user_type="employee", real_name="Teacher"))
        self.db.commit()
        self.events = []
        self.post.return_value = fixture.APPROVED
        for ctx in (patch.multiple(settings, m008_api_key="synthetic",
                                   m008_base_url="https://workflow.invalid", m008_timeout=12),
                    patch.object(workflow_service, "_run_workflow", side_effect=self.run_flow)):
            self.flow = ctx.start()
            self.addCleanup(ctx.stop)

    def tearDown(self):
        self.assertFalse(any("/notify/send" in call.args[0] for call in self.post.call_args_list))

    def run_flow(self, base_url, api_key, inputs, *, user, timeout, **kwargs):
        self.events.append(json.loads(inputs["payload_json"]))
        return receipt(len(self.events))

    def send(self, uid=11, doc=1):
        return clients.notify_send(self.db, user_id=uid, notification_type="document_pending",
                                   title="PS", content="请确认", related_type="student_document", related_id=doc)

    def test_exam_repeat_one_per_recipient(self):
        def register():
            return academic_service.create_exam_application(
                self.db, self.student, country="英国", exam_name="雅思", notes="PRIVATE")
        result = register()
        self.assertTrue(register()["duplicate"])
        self.assertEqual([(p["notification_type"], p["user_id"]) for p in self.events],
                         [("human_handover", 14), ("exam_application_created", 11)])
        self.assertTrue(result["handover"]["notified"])
        self.assertNotIn("PRIVATE", str(self.events))

    def test_document_and_authorized_guardian(self):
        self.db.add_all([SysUser(id=22, username="parent", user_type="parent", real_name="Parent"),
                         StudentGuardianAuthorization(student_id=1, guardian_user_id=22,
                                                      visible_scopes=["documents"], scope="read_confirm")])
        self.db.commit()
        doc = progress_service.create_document(self.db, self.teacher, dict(
            student_id=1, title="文书", change_note="PRIVATE", content="PRIVATE"))
        progress_service.confirm_document(self.db, self.user, doc["id"], action="confirm")
        self.assertEqual([(p["notification_type"], p["user_id"]) for p in self.events],
                         [("document_pending", 11), ("document_pending_guardian", 22)])
        self.assertNotIn("PRIVATE", str(self.events))

    def test_reply_resubmit_and_correction(self):
        self.db.add(StudentKnowledgeGap(id=1, student_id=1, question="PRIVATE"))
        self.db.commit()
        for text in ["PRIVATE A", " PRIVATE A ", "PRIVATE B"]:
            self.assertTrue(chat_service.answer_knowledge_gap(self.db, 1, text, self.teacher)["notified"])
        self.assertEqual(len(self.events), 2)
        self.assertEqual(len({p["idempotency_key"] for p in self.events}), 2)
        self.assertNotIn("PRIVATE", str(self.events))

    def test_unique_per_record_and_recipient(self):
        original = self.send()
        self.db.commit()
        self.assertEqual(original["outbox_id"], self.send()["outbox_id"])
        self.send(uid=12)
        self.send(doc=2)
        self.assertEqual(len(self.events), 3)
        self.assertEqual(len({p["idempotency_key"] for p in self.events}), 3)
        self.assertEqual(self.db.query(StudentNotifyOutbox).count(), 3)

    def test_same_key_after_rollback(self):
        self.send()
        self.db.rollback()
        self.send()
        self.assertEqual(self.events[0]["idempotency_key"], self.events[1]["idempotency_key"])

    def test_timeout_no_resend(self):
        self.flow.side_effect = TimeoutError
        self.assertEqual(self.send()["send_status"], "unknown")
        self.db.commit()
        self.assertEqual(self.send()["send_status"], "unknown")
        self.assertEqual(self.flow.call_count, 1)

    def test_dify_request_and_workflow_failure(self):
        self.flow.side_effect = run_workflow
        with patch("urllib.request.urlopen") as http:
            response = http.return_value.__enter__.return_value
            for idx, state in enumerate(["failed", "", "succeeded"], 1):
                response.read.return_value = json.dumps({
                    "data": {"status": state, "outputs": receipt(idx)}
                }).encode()
                result = self.send(doc=idx)
                self.assertEqual(result["send_status"], "sent" if state == "succeeded" else "unknown")
            self.assertEqual(http.call_count, 3)
            request = http.call_args.args[0]
            self.assertEqual(request.full_url, "https://workflow.invalid/v1/workflows/run")
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.get_header("Authorization"), "Bearer synthetic")
            self.assertEqual(http.call_args.kwargs["timeout"], 12)
            body = json.loads(request.data)
            self.assertEqual(body["response_mode"], "blocking")
            event = json.loads(body["inputs"]["payload_json"])
            self.assertEqual(event["user_id"], 11)
            self.assertEqual(event["channels"], ["system"])
            self.assertTrue(event["idempotency_key"])

    def test_summary_workflows_keep_legacy_outputs(self):
        with patch("urllib.request.urlopen") as http:
            response = http.return_value.__enter__.return_value
            response.read.return_value = b'{"data":{"outputs":{"summary":"ok"}}}'
            result = run_workflow("https://workflow.invalid", "synthetic", {"content": "test"},
                                  user="test", timeout=2)
        self.assertEqual(result, {"summary": "ok"})

    def test_unconfigured_then_configured(self):
        with patch.object(settings, "m008_base_url", ""):
            self.assertEqual(self.send()["send_status"], "failed")
        self.assertEqual(self.send()["send_status"], "sent")
        self.flow.assert_called_once()

    def test_bad_receipts_and_pending(self):
        bad = [receipt(mock=True), dict(receipt(), status="mock_sent"), dict(receipt(), status="error"),
               dict(receipt(), result_json="{}"), dict(receipt(), result_json="bad"), receipt(status="pending")]
        self.flow.side_effect = bad
        for doc, output in enumerate(bad, 1):
            with self.subTest(output=output):
                self.assertNotEqual(self.send(doc=doc)["send_status"], "sent")
        self.assertEqual(self.flow.call_count, len(bad))

    def test_missing_key_never_calls_old_endpoint(self):
        with patch.object(settings, "m008_api_key", ""):
            self.assertNotEqual(self.send()["send_status"], "sent")
        self.flow.assert_not_called()

    def test_mock_is_local_only(self):
        with patch.object(settings, "mock_base_services", True):
            self.assertTrue(self.send()["is_mock"])
        self.flow.assert_not_called()
        self.assertEqual(self.send()["send_status"], "sent")
        self.flow.assert_called_once()

    def test_other_notifications_stay_direct(self):
        self.post.return_value = fixture.SENT
        for kind in ("custom_reminder", "knowledge_gap", "document_status", "human_handover"):
            clients.notify_send(self.db, user_id=11, title="标题", content="内容", notification_type=kind)
        self.flow.assert_not_called()
        self.assertEqual(self.post.call_count, 4)
        self.post.reset_mock()


if __name__ == "__main__":
    unittest.main()
