"""Offline contracts for the five closure flows; no real credentials, DB or model calls."""
from __future__ import annotations

import copy
import sys
import unittest
from dataclasses import replace
from pathlib import Path

from pydantic import ValidationError

SERVICE_DIR = Path(__file__).resolve().parents[1]
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from config import Settings  # noqa: E402
from main import app  # noqa: E402
from schemas.closure import (  # noqa: E402
    AuditManualReviewRequest, HandoffCreateRequest, ObservationInvalidateRequest, VoiceDraftRequest,
)
from services.management_observation import (  # noqa: E402
    ObservationIntegrityError, build_candidate, candidate_sha256, check_candidate_safety, verify_audit_record,
)
from services.report_permissions import Actor  # noqa: E402
from services.report_service import ReportServiceError  # noqa: E402
from services.voice_draft import asr_ready, normalize_draft, validate_audio  # noqa: E402


def settings(**overrides):
    return replace(Settings(
        mysql_host="127.0.0.1", mysql_port=3306, mysql_database="test", mysql_user="test", mysql_password="test",
    ), **overrides)


class ClosureContractTests(unittest.TestCase):
    def test_new_routes_are_registered(self):
        paths = set(app.openapi()["paths"])
        for path in (
            "/api/junjie/audit/logs", "/api/junjie/audit/logs/{log_id}/review",
            "/api/junjie/daily-reports/me/ai-draft", "/api/junjie/daily-reports/me/ai/transcribe",
            "/api/junjie/assistant/onboarding/handoffs", "/api/junjie/daily-reports/manage/ai-observations",
        ):
            self.assertIn(path, paths)

    def test_request_contracts_reject_blank_or_privilege_fields(self):
        with self.assertRaises(ValidationError):
            AuditManualReviewRequest(decision="rejected", reason="   ", idempotency_key="x")
        with self.assertRaises(ValidationError):
            AuditManualReviewRequest(decision="pending", reason="说明", idempotency_key="x")
        with self.assertRaises(ValidationError):
            AuditManualReviewRequest(decision="rejected", reason="说明", idempotency_key="x", reviewer_id=1)
        with self.assertRaises(ValidationError):
            VoiceDraftRequest(report_date="2026-12-21", text=" \n ")
        with self.assertRaises(ValidationError):
            HandoffCreateRequest(summary=" ", idempotency_key="12345678")
        with self.assertRaises(ValidationError):
            ObservationInvalidateRequest(reason=" ")

    def test_report_draft_is_whitelist_rebuilt(self):
        raw = '{"completed_today":["  完成核对  ",""],"key_progress":[],"issues_and_risks":[],"coordination_needed":["等院方回复"],"tomorrow_plan":["继续跟进"]}'
        self.assertEqual(normalize_draft(raw), {
            "completed_today": ["完成核对"], "key_progress": [], "issues_and_risks": [],
            "coordination_needed": ["等院方回复"], "tomorrow_plan": ["继续跟进"],
        })
        for bad in (
            '{"completed_today":[],"completed_today":[],"key_progress":[],"issues_and_risks":[],"coordination_needed":[],"tomorrow_plan":[]}',
            '{"completed_today":["x"],"key_progress":[],"issues_and_risks":[],"coordination_needed":[]}',
            '{"completed_today":["x"],"key_progress":[],"issues_and_risks":[],"coordination_needed":[],"tomorrow_plan":[],"extra":[]}',
            '{"completed_today":"x","key_progress":[],"issues_and_risks":[],"coordination_needed":[],"tomorrow_plan":[]}',
            '{"completed_today":["x\\u0007"],"key_progress":[],"issues_and_risks":[],"coordination_needed":[],"tomorrow_plan":[]}',
        ):
            with self.subTest(bad=bad[:70]), self.assertRaises(ValueError):
                normalize_draft(bad)

    def test_audio_is_fail_closed_before_any_upstream_request(self):
        self.assertFalse(asr_ready(settings()))
        self.assertFalse(asr_ready(settings(dify_asr_base_url="https://example.invalid/v1")))
        self.assertEqual(validate_audio("note.webm", "audio/webm;codecs=opus", b"\x1a\x45\xdf\xa3data"), ("audio/webm", "webm"))
        for name, mime, content in (
            ("note.webm", "audio/webm", b"not-webm"),
            ("note.exe", "audio/webm", b"\x1a\x45\xdf\xa3data"),
            ("note.mp3", "audio/wav", b"RIFF\x00\x00\x00\x00WAVEx"),
            ("note.wav", "audio/wav", b""),
            ("note.wav", "audio/wav", b"RIFF\x00\x00\x00\x00WAVE" + b"x" * (10 * 1024 * 1024)),
        ):
            with self.subTest(name=name), self.assertRaises(ReportServiceError) as caught:
                validate_audio(name, mime, content)
            self.assertEqual(caught.exception.code, 422)

    def test_observation_audit_binding_is_exact_and_requires_distinct_models(self):
        normalized = {"summary": "仅观察", "highlights": ["完成一项"], "risks": [], "suggestions": []}
        authority = {"meta": {
            "target": {"type": "employee", "id": 4, "name": "员工"}, "report_date": "2026-12-21", "stats": {"submitted": 1},
            "roster_employee_ids": [4], "submitted_employee_count": 1, "inputs_sha256": "a" * 64,
        }}
        candidate = build_candidate(
            draft_uuid="draft-1", actor_id=7, authority=authority, normalized=normalized,
            workflow_run_id="run-1", primary_model="business-model", audit_model="independent-model",
            snapshot_at="2026-12-21T20:00:00+08:00",
        )
        check_candidate_safety(candidate)
        self.assertEqual(candidate_sha256(candidate), candidate_sha256(copy.deepcopy(candidate)))
        row = {
            "audit_status": "approved", "module_name": "M3-05", "action_type": "llm_audit",
            "target_table": "daily_management_ai_observation", "operator_id": 7,
            "primary_model": "business-model", "audit_model": "independent-model",
            "payload_snapshot": {"request_id": "req-1", "operator_id": 7, "payload": copy.deepcopy(candidate)},
        }
        verify_audit_record(row=row, actor_id=7, candidate=candidate, request_id="req-1",
                            primary_model="business-model", audit_model="independent-model")
        for field, value in (("audit_status", "pending"), ("operator_id", 8), ("audit_model", "business-model"),
                             ("target_table", "report_generation")):
            tampered = copy.deepcopy(row)
            tampered[field] = value
            with self.subTest(field=field), self.assertRaises(ObservationIntegrityError):
                verify_audit_record(row=tampered, actor_id=7, candidate=candidate, request_id="req-1",
                                    primary_model="business-model", audit_model="independent-model")
        changed = copy.deepcopy(candidate)
        changed["summary"]["summary"] = "已被改写"
        with self.assertRaises(ObservationIntegrityError):
            verify_audit_record(row=row, actor_id=7, candidate=changed, request_id="req-1",
                                primary_model="business-model", audit_model="independent-model")


if __name__ == "__main__":
    unittest.main()
