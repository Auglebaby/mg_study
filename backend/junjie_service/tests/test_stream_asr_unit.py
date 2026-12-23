"""Offline contracts for memory-only incremental ASR; uses a fake local model."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

SERVICE_DIR = Path(__file__).resolve().parents[1]
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from config import Settings  # noqa: E402
from services import stream_asr  # noqa: E402
from services.report_permissions import Actor  # noqa: E402
from services.report_service import ReportServiceError  # noqa: E402
from services.stream_asr import (  # noqa: E402
    MAX_STREAM_SECONDS, STREAM_SAMPLE_RATE, append_stream, cancel_stream, finish_stream, start_stream,
)


def settings(**overrides):
    return replace(Settings(
        mysql_host="127.0.0.1", mysql_port=3306, mysql_database="test", mysql_user="test", mysql_password="test",
        asr_provider="local_whisper", asr_model_path="unused",
    ), **overrides)


def actor(identity=4, user_type="employee", role_code="employee"):
    return Actor(id=identity, real_name="陈顾问", user_type=user_type, role_code=role_code, role_status=1,
                 department="俊杰", status="normal")


def segment(text, probability=0.95):
    return SimpleNamespace(text=text, no_speech_prob=1 - probability, avg_logprob=-0.2, compression_ratio=1.05)


class FakeModel:
    def __init__(self, interim=None, final=None):
        self.interim = interim or [segment("今天核对了学员日报，")]
        self.final = final or [segment("今天核对了学员日报，明天继续整理交接材料。")]
        self.calls = []

    def transcribe(self, audio, **options):
        self.calls.append((len(audio), options["beam_size"], audio.copy()))
        chosen = self.interim if options["beam_size"] == 1 else self.final
        return iter(chosen), None


class StreamingAsrContractTests(unittest.TestCase):
    def setUp(self):
        stream_asr._SESSIONS.clear()
        self.settings = settings()
        self.owner = actor()
        self.session = None

    def tearDown(self):
        if self.session:
            with stream_asr._REGISTRY_LOCK:
                stream_asr._SESSIONS.pop(self.session, None)

    def begin(self, model, day="2026-01-01", who=None):
        with patch("services.stream_asr.get_my_report", return_value=None) as lookup, \
             patch("services.stream_asr.asr_ready", return_value=True), \
             patch("services.stream_asr._local_model", return_value=model):
            self.session = start_stream(self.settings, who or self.owner, day)["session_id"]
        self.assertFalse(lookup.call_args.args[0].mysql_password != "test")
        return self.session

    def test_chunks_grow_only_in_memory_and_stop_rechecks_full_audio_with_beam_five(self):
        model = FakeModel(interim=[segment("今天核对")], final=[segment("今天核对了学员日报，明天继续整理交接材料。")])
        sid = self.begin(model)
        audio = b"\x11\x00" * (STREAM_SAMPLE_RATE * 2)
        with patch("services.stream_asr.asr_ready", return_value=True), \
             patch("services.stream_asr._local_model", return_value=model):
            first = append_stream(self.settings, self.owner, sid, audio[:24000])
            self.assertEqual(first["transcript"], "")
            self.assertEqual(model.calls, [])
            second = append_stream(self.settings, self.owner, sid, audio[24000:])
            self.assertEqual(second["transcript"], "今天核对")
            self.assertEqual(model.calls[0][0], len(audio) // 2)
            self.assertEqual(model.calls[0][1], 1)
            self.assertEqual(model.calls[0][2].dtype.kind, "f")
            done = finish_stream(self.settings, self.owner, sid)
        self.assertEqual(done["text"], "今天核对了学员日报，明天继续整理交接材料。")
        self.assertEqual(len(done["text"]), done["length"])
        self.assertEqual(model.calls[-1][0], len(audio) // 2)
        self.assertEqual(model.calls[-1][1], 5)
        self.assertEqual(done["duration_seconds"], 2.0)
        self.assertNotIn(sid, stream_asr._SESSIONS)

    def test_session_is_bound_to_owner_and_cannot_be_replayed_after_finish_or_cancel(self):
        model = FakeModel()
        sid = self.begin(model)
        with patch("services.stream_asr.asr_ready", return_value=True), \
             patch("services.stream_asr._local_model", return_value=model):
            with self.assertRaises(ReportServiceError) as denied:
                append_stream(self.settings, actor(5), sid, b"\x00\x00" * 1600)
            self.assertEqual(denied.exception.code, stream_asr.STREAM_NOT_FOUND)
            cancel_stream(actor(5), sid)
            self.assertIn(sid, stream_asr._SESSIONS)
            cancel_stream(self.owner, sid)
            self.assertNotIn(sid, stream_asr._SESSIONS)
            with self.assertRaises(ReportServiceError) as cancelled:
                finish_stream(self.settings, self.owner, sid)
            self.assertEqual(cancelled.exception.code, stream_asr.STREAM_NOT_FOUND)

    def test_invalid_fragments_and_excess_duration_fail_closed_without_model_or_disk(self):
        model = FakeModel()
        sid = self.begin(model)
        too_long = b"\x00\x00" * (STREAM_SAMPLE_RATE * (MAX_STREAM_SECONDS + 1))
        with patch("services.stream_asr.asr_ready", return_value=True), \
             patch("services.stream_asr._local_model", return_value=model), \
             patch("builtins.open", side_effect=AssertionError("stream must not write files")):
            for bad in (b"", b"\x00", too_long):
                with self.assertRaises(ReportServiceError) as rejected:
                    append_stream(self.settings, self.owner, sid, bad)
                self.assertEqual(rejected.exception.code, 422)
            self.assertEqual(model.calls, [])
            self.assertEqual(len(stream_asr._SESSIONS[sid].audio), 0)

    def test_low_confidence_prompt_or_noise_never_becomes_final_or_interim_text(self):
        noise = FakeModel(
            interim=[segment("请使用简体中文口语转写，", 0.2)],
            final=[segment("请使用简体中文口语转写，", 0.2), segment("谢谢", 0.25)],
        )
        sid = self.begin(noise)
        audio = b"\x00\x00" * (STREAM_SAMPLE_RATE * 2)
        with patch("services.stream_asr.asr_ready", return_value=True), \
             patch("services.stream_asr._local_model", return_value=noise):
            self.assertEqual(append_stream(self.settings, self.owner, sid, audio)["transcript"], "")
            with self.assertRaises(ReportServiceError) as quiet:
                finish_stream(self.settings, self.owner, sid)
        self.assertEqual(quiet.exception.code, 422)
        self.assertNotIn("请使用简体中文", quiet.exception.message)
        self.assertNotIn(sid, stream_asr._SESSIONS)

    def test_final_uses_whole_audio_even_when_interim_was_behind_or_empty(self):
        model = FakeModel(interim=[segment("明天整理交")], final=[segment("今天核对日报，明天整理交接材料。")])
        sid = self.begin(model)
        audio = b"\x01\x00" * (STREAM_SAMPLE_RATE * 3)
        with patch("services.stream_asr.asr_ready", return_value=True), \
             patch("services.stream_asr._local_model", return_value=model):
            append_stream(self.settings, self.owner, sid, audio)
            # Avoid waiting for the wall-clock CPU cooldown while retaining the
            # whole buffered PCM for the mandatory final pass.
            stream_asr._SESSIONS[sid].next_interim_at = 0
            done = finish_stream(self.settings, self.owner, sid)
        self.assertEqual(done["text"], "今天核对日报，明天整理交接材料。")
        self.assertEqual(model.calls[-1][0], len(audio) // 2)

    def test_start_fails_closed_for_nonlocal_provider_and_external_role(self):
        with patch("services.stream_asr._provider", return_value="dify"), \
             patch("services.stream_asr.get_my_report") as lookup:
            with self.assertRaises(ReportServiceError) as unavailable:
                start_stream(self.settings, self.owner, "2026-01-01")
            self.assertEqual(unavailable.exception.code, 4004)
            lookup.assert_not_called()
        with patch("services.stream_asr.asr_ready", return_value=True), \
             patch("services.stream_asr.get_my_report") as lookup:
            with self.assertRaises(ReportServiceError) as forbidden:
                start_stream(self.settings, actor(user_type="student", role_code="student"), "2026-01-01")
            self.assertEqual(forbidden.exception.code, 4003)
            lookup.assert_not_called()


if __name__ == "__main__":
    unittest.main()
