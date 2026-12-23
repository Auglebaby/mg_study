"""M4-07 CRM 写入回执，不使用真实学生资料。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import zenan_crm as crm


class ReceiptTest(unittest.TestCase):
    def test_contact_mask_receipt(self):
        for original, masked in [("13812345678", "138****5678"), ("demo@example.invalid", "d***@example.invalid")]:
            params = dict(contact_info=original, owner_employee_id=2, intended_major="德国硕士")
            received = {**params, "contact_info": masked}
            self.assertTrue(crm._matches_params(received, params))
            self.assertFalse(crm._matches_params({**received, "owner_employee_id": 3}, params))
            self.assertFalse(crm._matches_params({**received, "contact_info": "***"}, params))

    def test_strict_receipt(self):
        result = dict(lead_id=7, created=True, owner_employee_id=2)
        data = dict(request_id="r1", operator_id=2, action_id="crm.lead.create",
                    conversation_id="qimei-upsell-1", status="executed", audit_status="approved", audit_log_id=19,
                    confirmed_by=2, target_table="crm_lead", target_id=7, result=result)
        def check(**changes):
            return crm.executed_id({**data, **changes}, "r1", 1, 2)
        self.assertEqual(check(), 7)
        for case in [dict(request_id="r2"), dict(status="pending_audit"), dict(result={}),
                     dict(audit_status="rejected"), dict(audit_model="mock-audit"),
                     dict(audit_log_id=None), dict(target_id=6), dict(operator_id=3),
                     dict(conversation_id="qimei-upsell-2"), dict(action_id="crm.lead.update"),
                     dict(confirmed_by=3), dict(result={**result, "lead_id": True}),
                     dict(result={**result, "owner_employee_id": 3})]:
            with self.subTest(case=case), self.assertRaises(ValueError):
                check(**case)


if __name__ == "__main__":
    unittest.main()
