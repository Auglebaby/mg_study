"""M4-07 × M3-12，隔离 SQLite，使用受控审计回包，无线上写入。"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import test_service_receipts as fixture
from backend.zenan_service.config import Settings
from backend.zenan_service.db import Database
from backend.zenan_service.errors import WriteOpsError
from fastapi.responses import JSONResponse
from backend.zenan_service.models import CrmFollowUp, CrmLead, SysUser as Owner, WriteOperationLog
from backend.zenan_service.routers.write_ops import router
from backend.zenan_service.services.pii_mask import mask_output
from backend.zenan_service.services.audit_service import AuditService
from backend.zenan_service.services.audit_dify_client import AuditModelResult
from backend.zenan_service.services.write_ops_service import WriteOpsService
from deps import AuthUser
from exceptions import ApiError
from models import SysUser
from services import upsell_service as upsell, zenan_crm as crm


class AuditFixture:
    expected_creator_is_owner = False

    def evaluate(self, inputs, timeout):
        assert "测试同学" not in inputs["payload_json"]
        assert "测试员工" not in inputs["payload_json"]
        assert "example.invalid" not in inputs["payload_json"]
        if inputs["target_table"] == "crm_follow_up":
            import json
            proof = json.loads(inputs["payload_json"])
            assert proof["locked_customer"]["status"] == "signed"
            assert proof["locked_customer"]["creator_is_owner"] is self.expected_creator_is_owner
            assert proof["after"]["employee_id"] == proof["operator"]["actor_ref"]
            assert proof["after"]["lead_id"] == proof["locked_customer"]["ref"]
            assert proof["after"]["employee_id"].startswith("actor-")
            assert proof["after"]["lead_id"].startswith("customer-")
            assert proof["runtime"]["persistent_write"] is True
            assert proof["runtime"]["development_stack_with_demo_login"] is False
            assert "owner_employee_id" not in proof["after"]
            assert "[QIMEI-" not in inputs["payload_json"]
        return AuditModelResult(audit_status="approved", decision="approved", risk_level="low",
                                reason="fixture", violations=[], missing_info=[], confidence=1,
                                audit_model="test-independent", latency_ms=1, audit_log_id=101)


class IntegrationTest(unittest.TestCase):
    def setUp(self):
        fixture.ReceiptTest.setUp(self)
        self.post.return_value = fixture.APPROVED
        self.staff = AuthUser(14, "employee", "测试员工", "employee", "employee", "员工")
        self.db.add(SysUser(id=11, username="student11", real_name="测试同学", user_type="student",
                            contact_info="test@example.invalid"))
        self.db.commit()
        self.lid = upsell.create_lead(self.db, self.user, self.student, interest_type="研究生咨询",
                                      intended_country="德国", note="DO_NOT_SEND")["lead"]["id"]
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)
        settings = Settings(database_url="sqlite:///" + (path / "crm.db").as_posix(),
                            db_fallback_to_sqlite=False, data_dir=path)
        self.crm_db = Database(settings)
        self.addCleanup(self.crm_db.close)
        with self.crm_db.session() as db:
            db.add(Owner(id=14, real_name="测试员工", user_type="employee", status="normal"))
            db.commit()
        app = FastAPI()
        app.include_router(router)
        @app.exception_handler(WriteOpsError)
        async def error_handler(request, exc):
            return JSONResponse(status_code=exc.http_status, content=exc.to_body())

        app.state.write_ops_service = WriteOpsService(settings, self.crm_db, AuditService(settings, AuditFixture()))
        self.write_ops = app.state.write_ops_service
        self.routes = []
        self.lose_reply = False
        def request(path, session, payload=None):
            self.assertEqual(session, "fixture-session")
            self.routes.append(path)
            with TestClient(app) as client:
                url = "/api/zenan/write-ops/" + path
                res = client.post(url, json=payload) if payload else client.get(url)
                if path == "confirm" and self.lose_reply:
                    raise httpx.ReadTimeout("timeout")
                # TestClient 可使用 httpx2，按线上 httpx 客户端复原 HTTP 状态。
                httpx.Response(res.status_code, json=res.json(),
                               request=httpx.Request('GET', 'http://testserver/')).raise_for_status()
                return crm._receipt(mask_output(res.json()))
        mocked = patch.object(crm, "_request", side_effect=request)
        mocked.start()
        self.addCleanup(mocked.stop)

    def push(self, request_id=None, session="fixture-session"):
        return upsell.manual_push_lead(self.db, self.staff, self.lid, session=session, request_id=request_id)

    def test_confirm_and_replay(self):
        result = self.push()
        proof = self.post.call_args.args[1]["payload"]
        self.assertTrue(proof["ownership_check"]["matched"])
        self.assertEqual(proof["after"]["profile"], proof["preconditions"]["profile"])
        self.assertEqual(proof["after"]["profile"], proof["ownership_check"]["profile"])
        self.assertTrue(proof["preconditions"]["contact_permission_valid"])
        self.assertNotIn("student_id", proof)
        self.assertNotIn("德国", str(proof))
        self.assertNotIn("DO_NOT_SEND", str(proof))
        self.assertNotIn("confirm_token", str(result))
        self.assertNotIn("test@example.invalid", str(result))
        rid = result["preview"]["request_id"]
        with self.crm_db.session() as db:
            self.assertIsNone(db.scalar(select(CrmLead)))
        with self.assertRaises(ApiError):
            self.push(rid, "other-session")
        first = self.push(rid)
        self.assertEqual(first["lead"]["status"], "pushed", first["message"])
        self.assertEqual(first["push_result"], self.push(rid)["push_result"])
        self.assertEqual(self.routes, ["preview", "confirm"])
        with self.crm_db.session() as db:
            lead = db.scalars(select(CrmLead)).one()
            log = db.scalars(select(WriteOperationLog)).one()
            self.assertEqual(lead.id, first["lead"]["zenan_lead_id"])
            self.assertEqual((lead.owner_employee_id, lead.intended_country, lead.intended_major),
                             (14, "德国", "研究生咨询"))
            self.assertEqual((log.status, log.audit_status), ("executed", "approved"))
            self.assertNotIn("DO_NOT_SEND", str(log.params_json))
            print("SQLite: local=%d CRM=%d count=1 status=%s replay=%s" %
                  (self.lid, lead.id, log.status, self.routes))

    def test_revoke_between_steps(self):
        rid = self.push()["preview"]["request_id"]
        upsell.set_consent(self.db, self.user, self.student, consent=False)
        with self.assertRaises(ApiError):
            self.push(rid)
        self.assertEqual(self.routes, ["preview"])

    def test_lost_receipt_only_reads_original(self):
        rid = self.push()["preview"]["request_id"]
        self.lose_reply = True
        self.assertTrue(self.push(rid)["push_result"]["success"])
        self.assertEqual(self.routes, ["preview", "confirm", rid])

    def test_unknown_blocks_second_write(self):
        rid = self.push()["preview"]["request_id"]
        with patch.object(crm, "_request", side_effect=httpx.ReadTimeout("lost")) as remote:
            self.assertEqual(self.push(rid)["lead"]["status"], "push_unknown")
            self.assertFalse(self.push(rid)["push_result"]["success"])
            self.assertEqual([c.args[0] for c in remote.call_args_list], ["confirm", rid, rid])

    def test_existing_crm_number_cannot_be_reused(self):
        rid = self.push()["preview"]["request_id"]
        self.db.add(fixture.StudentUpsellLead(student_id=1, status="pushed", zenan_lead_id=1))
        self.db.commit()
        self.assertEqual(self.push(rid)["lead"]["status"], "push_unknown")
        self.assertFalse(self.push()["push_result"]["success"])
        self.assertEqual(self.routes, ["preview", "confirm", rid])

    def test_denied_audit_never_reports_success(self):
        rid = self.push()["preview"]["request_id"]
        with patch.object(AuditFixture, "evaluate", side_effect=TimeoutError("test")):
            result = self.push(rid)
        self.assertFalse(result["push_result"]["success"])
        with self.crm_db.session() as db:
            self.assertIsNone(db.scalar(select(CrmLead)))
            self.assertEqual(db.scalars(select(WriteOperationLog)).one().status, "pending_audit")

    def existing(self, owner_id=14, count=1):
        self.db.get(SysUser, 11).contact_info = "13800001122"
        self.db.commit()
        with self.crm_db.session() as db:
            db.add_all([CrmLead(customer_name="测试同学", contact_info="13800001122",
                                owner_employee_id=owner_id, status="signed") for _ in range(count)])
            db.commit()

    def test_demo_retention_requires_exact_preview_and_manager(self):
        self.existing()
        from models import StudentUpsellLead
        self.db.get(StudentUpsellLead, self.lid).interest_type = "研究生咨询（联调样例）"
        self.db.commit()
        def confirm(rid, customer):
            return upsell.manual_push_lead(self.db, self.staff, self.lid, session="fixture-session",
                                           request_id=rid, retain_demo_follow_up_for=customer)
        with patch.object(crm.settings, "local_demo_stack", True):
            with self.assertRaises(ApiError):
                confirm(self.push()["preview"]["request_id"], 1)
            self.staff = AuthUser(14, "manager", "测试员工", "employee", "manager", "经理")
            rid = self.push()["preview"]["request_id"]
            with self.assertRaises(ApiError):
                confirm(rid, 2)
            with patch.object(crm.settings, "local_demo_stack", False), self.assertRaises(ApiError):
                confirm(rid, 1)
            self.assertNotIn("confirm", self.routes)
            with patch.object(AuditFixture, "expected_creator_is_owner", True):
                self.assertTrue(confirm(rid, 1)["push_result"]["success"])
        with self.crm_db.session() as db:
            op = db.scalars(select(WriteOperationLog).where(WriteOperationLog.status == "executed")).one()
            self.assertIn("非生产演示", op.user_confirmation)
            self.assertEqual(len(db.scalars(select(CrmFollowUp)).all()), 1)

    def test_same_customer_append_once(self):
        self.existing(owner_id=17)
        self.staff = AuthUser(14, "manager", "测试员工", "employee", "manager", "经理")
        preview = self.push()["preview"]
        self.assertEqual(preview["existing_lead_id"], 1)
        self.assertEqual(self.routes, ["preview", "preview"])
        with self.crm_db.session() as db:
            self.assertIsNone(db.scalar(select(CrmFollowUp)))
        result = self.push(preview["request_id"])
        self.assertTrue(result["push_result"]["success"], result)
        self.assertEqual(result["lead"]["zenan_lead_id"], 1)
        self.push(preview["request_id"])
        with self.crm_db.session() as db:
            row = db.scalars(select(CrmLead)).one()
            self.assertEqual((row.owner_employee_id, row.status), (17, "signed"))
            follow = db.scalars(select(CrmFollowUp)).one()
            self.assertEqual((follow.lead_id, follow.employee_id), (1, 14))
            self.assertIn("研究生咨询", follow.content)
        self.assertEqual(self.routes.count("confirm"), 1)

    def test_public_progress_bound_to_student_and_audited_registration(self):
        from backend.zenan_service.services.inquiry_progress import student_progress, ACTION
        from backend.zenan_service.schemas.write_ops import ProposeWriteRequest, ConfirmWriteRequest
        from models import StudentInfo, StudentUpsellLead, StudentUpsellConsent

        self.existing(owner_id=17)
        self.staff = AuthUser(14, "manager", "测试员工", "employee", "manager", "经理")
        self.push(self.push()["preview"]["request_id"])
        with self.crm_db.session() as db:
            for model in (StudentInfo, StudentUpsellConsent, StudentUpsellLead):
                model.__table__.create(db.get_bind())
            db.add_all([StudentInfo(id=1, user_id=11, student_no="T1"),
                        StudentUpsellConsent(id=1, student_id=1, consent=1),
                        StudentUpsellLead(id=self.lid, student_id=1, status="pushed", zenan_lead_id=1,
                            push_response=self.db.get(StudentUpsellLead, self.lid).push_response),
                        CrmFollowUp(lead_id=1, employee_id=17, content="PRIVATE")])
            db.commit()
            self.assertEqual(student_progress(db, 12), [])
            self.assertEqual(student_progress(db, 11), [{"registration": self.lid, "events": []}])
        identity = dict(operator_id=14, operator_role="manager", conversation_id=f"qimei-upsell-{self.lid}")
        proposal = ProposeWriteRequest(**identity, action_id=ACTION, turn_id="first", params={"stage":"reviewing"})
        with self.assertRaises(WriteOpsError):
            self.write_ops.propose(proposal.model_copy(update={"operator_role":"employee"}))
        with self.assertRaises(WriteOpsError):
            self.write_ops.propose(proposal.model_copy(update={"params":{"stage":"ready","note":"PRIVATE"}}))
        preview = self.write_ops.propose(proposal).data
        confirmation = ConfirmWriteRequest(**identity, request_id=preview["request_id"],
            confirm_token=preview["confirm_token"], confirm_turn_id="next", user_confirmation="确认更新")
        result = self.write_ops.confirm(confirmation)
        self.assertEqual(result.data["status"], "executed", result)
        self.write_ops.confirm(confirmation)
        with self.assertRaises(WriteOpsError):
            self.write_ops.propose(proposal.model_copy(update={"turn_id":"again"}))
        with self.crm_db.session() as db:
            output = student_progress(db, 11)
            self.assertNotIn("PRIVATE", str(output))
            self.assertEqual([e["stage"] for e in output[0]["events"]], ["reviewing"])
            db.scalar(select(StudentUpsellConsent)).consent = 0
            db.commit()
        with self.assertRaises(WriteOpsError):
            self.write_ops.propose(proposal.model_copy(update={"turn_id":"later","params":{"stage":"ready"}}))
        with self.crm_db.session() as db:
            db.get(StudentUpsellLead, self.lid).push_response = "{}"
            db.commit()
            self.assertEqual(student_progress(db, 11), [])

    def test_employee_cannot_append_for_other_owner(self):
        self.existing(owner_id=17)
        with self.assertRaises(ApiError) as err:
            self.push()
        self.assertEqual(err.exception.http_status, 403)

    def test_ambiguous_match_cannot_append(self):
        self.existing(count=2)
        with self.assertRaises(ApiError) as err:
            self.push()
        self.assertEqual(err.exception.http_status, 409)

    def test_changed_project(self):
        rid = self.push()["preview"]["request_id"]
        self.db.get(fixture.StudentUpsellLead, self.lid).interest_type = "其他项目"
        self.db.commit()
        with self.assertRaises(ApiError):
            self.push(rid)
        self.assertEqual(self.routes, ["preview"])


if __name__ == "__main__":
    unittest.main()
