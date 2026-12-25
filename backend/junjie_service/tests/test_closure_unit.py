"""Offline contracts for the five closure flows; no real credentials, DB or model calls."""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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
from services import management_observation as observation  # noqa: E402
from services.report_permissions import Actor  # noqa: E402
from services.report_service import ReportServiceError  # noqa: E402
from services.voice_draft import (  # noqa: E402
    MAX_AUDIO_SECONDS, _LocalAsrError, _transcribe_local, asr_ready, asr_unavailable,
    normalize_draft, transcribe_audio, validate_audio,
)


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

    def test_local_asr_requires_model_and_explicit_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = settings(asr_provider="local_whisper", asr_model="small", asr_model_path=tmp)
            with patch("services.voice_draft.importlib.util.find_spec", return_value=object()):
                self.assertFalse(asr_ready(local))
                (Path(tmp) / "model.bin").write_bytes(b"model")
                self.assertTrue(asr_ready(local))
                self.assertFalse(asr_ready(replace(local, asr_device="cuda")))
                self.assertFalse(asr_ready(replace(local, asr_compute_type="float16")))
                self.assertFalse(asr_ready(replace(local, asr_cpu_threads=0)))
                self.assertFalse(asr_ready(replace(local, asr_ffmpeg_path=str(Path(tmp) / "missing.exe"))))
            with patch("services.voice_draft.importlib.util.find_spec", return_value=None):
                self.assertFalse(asr_ready(local))
        message, info = asr_unavailable(local)
        self.assertIn("本机语音转写尚未就绪", message)
        self.assertEqual(info["provider"], "local_whisper")
        self.assertFalse(info["available"])
        self.assertEqual(asr_unavailable(settings())[1]["available"], False)

    def test_local_asr_routes_audio_through_ffmpeg_pcm_then_whisper(self):
        actor = Actor(id=4, real_name="员工", user_type="employee", role_code="employee", role_status=1,
                      department="俊杰", status="normal")
        local = settings(asr_provider="local_whisper", asr_model_path="unused", asr_cpu_threads=4)
        seen = {}

        class Model:
            def transcribe(self, audio, **options):
                seen["audio"] = audio
                seen["options"] = options
                return iter([
                    SimpleNamespace(text="今天完成核对,", no_speech_prob=0.02, avg_logprob=-0.2, compression_ratio=1.1),
                    SimpleNamespace(text="明天继续跟进。", no_speech_prob=0.03, avg_logprob=-0.3, compression_ratio=1.2),
                ]), None

        completed = SimpleNamespace(returncode=0, stdout=b"\x00\x00\xff\x7f" * 16, stderr=b"")
        with patch("services.voice_draft.asr_ready", return_value=True), \
             patch("services.voice_draft.importlib.util.find_spec", return_value=object()), \
             patch("imageio_ffmpeg.get_ffmpeg_exe", return_value=r"C:\fake\ffmpeg.exe"), \
             patch("subprocess.run", return_value=completed) as run, \
             patch("services.voice_draft._local_model", return_value=Model()):
            text = transcribe_audio(local, actor, "speech.wav", "audio/wav", b"RIFF\x20\x00\x00\x00WAVEfmt ")
        self.assertEqual(text, "今天完成核对,明天继续跟进。")
        args, kwargs = run.call_args
        self.assertIn("pipe:0", args[0])
        self.assertIn(str(MAX_AUDIO_SECONDS + 1), args[0])
        self.assertEqual(args[0][-3:], ["-f", "s16le", "pipe:1"])
        self.assertEqual(kwargs["input"], b"RIFF\x20\x00\x00\x00WAVEfmt ")
        self.assertEqual(len(seen["audio"]), len(completed.stdout) // 2)
        self.assertAlmostEqual(float(seen["audio"][1]), 32767 / 32768)
        self.assertEqual(seen["options"]["language"], "zh")
        self.assertIn("简体中文", seen["options"]["initial_prompt"])
        self.assertFalse(seen["options"]["vad_filter"])

    def test_local_asr_does_not_turn_silence_or_prompt_echo_into_a_transcript(self):
        s = settings(asr_provider="local_whisper", asr_model_path="unused")
        completed = SimpleNamespace(returncode=0, stdout=b"\x00\x00\x10\x00" * 16, stderr=b"")
        quiet_or_repetitive = [
            [],
            [SimpleNamespace(text="请使用简体中文口语转写，", no_speech_prob=0.70, avg_logprob=-0.52, compression_ratio=0.77)],
            [SimpleNamespace(text="谢谢", no_speech_prob=0.65, avg_logprob=-0.45, compression_ratio=1.0)],
            [SimpleNamespace(text="重复重复重复重复重复重复", no_speech_prob=0.1, avg_logprob=-0.2, compression_ratio=3.2)],
        ]
        for fake_segments in quiet_or_repetitive:
            class Model:
                def transcribe(self, audio, **options):
                    return iter(fake_segments), None
            with patch("imageio_ffmpeg.get_ffmpeg_exe", return_value=r"C:\fake\ffmpeg.exe"), \
                 patch("subprocess.run", return_value=completed), \
                 patch("services.voice_draft._local_model", return_value=Model()):
                with self.assertRaises(_LocalAsrError) as caught:
                    _transcribe_local(s, b"RIFF\x20\x00\x00\x00WAVEfmt ")
            self.assertEqual(caught.exception.code, 422)
            self.assertIn("未识别到清晰语音", caught.exception.message)

    def test_local_asr_rejects_overlong_or_broken_audio_and_never_leaks_runtime(self):
        s = settings(asr_provider="local_whisper", asr_model_path="unused")
        oversize = SimpleNamespace(returncode=0, stdout=b"\x00\x00" * (16000 * (MAX_AUDIO_SECONDS + 1)), stderr=b"")
        with patch("imageio_ffmpeg.get_ffmpeg_exe", return_value=r"C:\fake\ffmpeg.exe"), \
             patch("subprocess.run", return_value=oversize):
            with self.assertRaises(_LocalAsrError) as caught:
                _transcribe_local(s, b"RIFF\x20\x00\x00\x00WAVEfmt ")
        self.assertEqual(caught.exception.code, 422)
        for bad in (SimpleNamespace(returncode=1, stdout=b"", stderr=b"secret"), SimpleNamespace(returncode=0, stdout=b"", stderr=b"")):
            with patch("imageio_ffmpeg.get_ffmpeg_exe", return_value=r"C:\fake\ffmpeg.exe"), patch("subprocess.run", return_value=bad):
                with self.assertRaises(_LocalAsrError) as caught:
                    _transcribe_local(s, b"RIFF\x20\x00\x00\x00WAVEfmt ")
            self.assertEqual(caught.exception.code, 502)
            self.assertNotIn("secret", caught.exception.message)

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

    def test_observation_list_applies_visibility_to_each_row(self):
        class Cursor:
            def execute(self, sql, params):
                self.sql, self.params = sql, params

            def fetchall(self):
                return [{"id": 1, "created_by": 7}, {"id": 2, "created_by": 8}]

        class Context:
            def __enter__(self):
                return Cursor()

            def __exit__(self, *args):
                return False

        actor = SimpleNamespace(id=7, user_type="employee", role_code="employee")
        with patch.object(observation, "db_cursor", return_value=Context()), \
                patch.object(observation, "_ensure_internal"), \
                patch.object(observation, "_public", side_effect=lambda row: {"id": row["id"]}), \
                patch.object(observation, "_can_read", side_effect=lambda settings, actor, row: row["created_by"] == actor.id):
            result = observation.list_management_observations(settings(), actor)
        self.assertEqual([item["id"] for item in result["items"]], [1])
        self.assertEqual(result["count"], 1)
        self.assertFalse(result["formal"])


if __name__ == "__main__":
    unittest.main()
