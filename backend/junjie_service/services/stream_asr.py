"""Bounded, local-only incremental speech sessions for the employee daily report.

PCM is kept in process memory only. There is no ffmpeg upload, database write,
audio file, or remote ASR call on this path. The final pass re-reads the whole
bounded session so the last words are not lost when the employee stops.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import threading
import time
import uuid
from typing import Any

from config import Settings
from services.voice_draft import (
    UNAVAILABLE, VALIDATION, UPSTREAM, ReportServiceError, _LocalAsrError,
    _LOCAL_MODEL_LOCK, _LOCAL_PROMPT, _LocalAsrError as LocalError, _MAX_COMPRESSION_RATIO,
    _MIN_AVG_LOGPROB, _MIN_SPEECH_PROB, _checked_day, _ensure_internal, _local_model,
    _provider, asr_ready, asr_unavailable, get_my_report,
)

STREAM_SAMPLE_RATE = 16000
MAX_STREAM_SECONDS = 45
MIN_FIRST_INFERENCE_SECONDS = 1.8
MAX_CHUNK_BYTES = 2 * 1024 * 1024
SESSION_IDLE_SECONDS = 180
STREAM_NOT_FOUND = 4040


@dataclass
class _Session:
    session_id: str
    actor_id: int
    report_date: str
    created: float = field(default_factory=time.monotonic)
    touched: float = field(default_factory=time.monotonic)
    audio: bytearray = field(default_factory=bytearray)
    last_text: str = ""
    last_inferred_at: float = 0.0
    next_interim_at: float = 0.0
    inferences: int = 0
    cancelled: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)


_SESSIONS: dict[str, _Session] = {}
_REGISTRY_LOCK = threading.RLock()


def _expire_sessions(now: float | None = None) -> None:
    moment = time.monotonic() if now is None else now
    with _REGISTRY_LOCK:
        stale = [key for key, session in _SESSIONS.items() if moment - session.touched > SESSION_IDLE_SECONDS]
        for key in stale:
            _SESSIONS.pop(key, None)


def _get_session(actor_id: int, session_id: str) -> _Session:
    with _REGISTRY_LOCK:
        session = _SESSIONS.get(session_id)
        if session is None or session.actor_id != actor_id:
            raise ReportServiceError(STREAM_NOT_FOUND, "本次录音会话已结束或已过期，请重新开始录音；已显示的文字仍可核对和手工修改")
        return session


def _require_local_ready(s: Settings) -> None:
    if _provider(s) != "local_whisper" or not asr_ready(s):
        message, info = asr_unavailable(s)
        raise ReportServiceError(UNAVAILABLE, message + "；实时转写仅使用本机 Whisper", info)


def _infer_local(s: Settings, audio_bytes: bytes, *, beam_size: int, allow_empty: bool) -> str:
    if not audio_bytes:
        return ""
    try:
        import numpy as np
        audio = np.frombuffer(audio_bytes, dtype="<i2").astype(np.float32) / 32768.0
        with _LOCAL_MODEL_LOCK:
            model = _local_model(s)
            language = s.asr_language or None
            options: dict[str, Any] = {
                "language": language, "beam_size": beam_size, "vad_filter": False, "condition_on_previous_text": False,
            }
            if language and language.lower().startswith("zh"):
                options["initial_prompt"] = _LOCAL_PROMPT
            segments, _ = model.transcribe(audio, **options)
            parts: list[str] = []
            for segment in segments:
                text = (getattr(segment, "text", "") or "").strip()
                if not text:
                    continue
                speech_prob = 1.0 - float(getattr(segment, "no_speech_prob", 1.0))
                avg_logprob = float(getattr(segment, "avg_logprob", float("-inf")))
                compression = float(getattr(segment, "compression_ratio", float("inf")))
                if speech_prob < _MIN_SPEECH_PROB or avg_logprob <= _MIN_AVG_LOGPROB or compression > _MAX_COMPRESSION_RATIO:
                    continue
                parts.append(text)
            text = "".join(parts).strip()
    except Exception:
        raise ReportServiceError(UPSTREAM, "本机实时语音识别暂时失败，已保留完整原文；可稍后重试或继续手工输入") from None
    if not text and not allow_empty:
        raise ReportServiceError(VALIDATION, "未识别到清晰语音，未生成转写文本；请靠近麦克风重试，或改用文字输入")
    return text


def start_stream(s: Settings, actor: Any, report_date: str) -> dict[str, Any]:
    _ensure_internal(actor)
    _require_local_ready(s)
    day = _checked_day(s, report_date)
    existing = get_my_report(s, actor, day)
    if existing and existing.get("status") == "submitted":
        raise ReportServiceError(4090, "该日期日报已提交，只能查看，不能再录音追加")
    _expire_sessions()
    now = time.monotonic()
    session = _Session(session_id=uuid.uuid4().hex, actor_id=int(actor.id), report_date=day.isoformat(), created=now, touched=now)
    with _REGISTRY_LOCK:
        _SESSIONS[session.session_id] = session
    return {
        "session_id": session.session_id, "max_seconds": MAX_STREAM_SECONDS, "sample_rate": STREAM_SAMPLE_RATE,
        "notice": "本机流式转写只更新本人日报框，不保存音频、不保存或提交日报；停止后可核对并手工修改。",
    }


def _interim(s: Settings, session: _Session) -> str:
    now = time.monotonic()
    duration = len(session.audio) / (STREAM_SAMPLE_RATE * 2)
    with session.lock:
        if session.cancelled:
            raise ReportServiceError(STREAM_NOT_FOUND, "本次录音已取消，音频会话已清除")
        if duration < MIN_FIRST_INFERENCE_SECONDS or now < session.next_interim_at:
            return session.last_text
        started = time.monotonic()
        text = _infer_local(s, bytes(session.audio), beam_size=1, allow_empty=True)
        elapsed = time.monotonic() - started
        if text:
            session.last_text = text
        session.last_inferred_at = time.monotonic()
        # Give CPU back between passes; queued PCM remains bounded and is included
        # in the next pass. A delayed pass never drops the end of a sentence.
        cooldown = min(2.0, max(0.25, elapsed * 0.45))
        session.next_interim_at = session.last_inferred_at + cooldown
        session.inferences += 1
        session.touched = session.last_inferred_at
        return session.last_text


def append_stream(s: Settings, actor: Any, session_id: str, pcm: bytes) -> dict[str, Any]:
    _ensure_internal(actor)
    _require_local_ready(s)
    session = _get_session(int(actor.id), session_id)
    with session.lock:
        if session.cancelled:
            raise ReportServiceError(STREAM_NOT_FOUND, "本次录音已取消，音频会话已清除")
        if not isinstance(pcm, (bytes, bytearray)) or len(pcm) == 0:
            raise ReportServiceError(VALIDATION, "未收到本机录音数据，请重试；原日报框内容未受影响")
        if len(pcm) % 2 or len(pcm) > MAX_CHUNK_BYTES:
            raise ReportServiceError(VALIDATION, "实时录音数据格式异常，本次会话已停止；可重新录音或直接用文字输入")
        if len(session.audio) + len(pcm) > MAX_STREAM_SECONDS * STREAM_SAMPLE_RATE * 2:
            raise ReportServiceError(VALIDATION, f"单次连续语音请控制在 {MAX_STREAM_SECONDS} 秒以内，已生成文字仍可手工修改并保存")
        session.audio.extend(pcm)
        session.touched = time.monotonic()
    text = _interim(s, session)
    return {"transcript": text, "duration_seconds": round(len(session.audio) / (STREAM_SAMPLE_RATE * 2), 2), "final": False}


def finish_stream(s: Settings, actor: Any, session_id: str) -> dict[str, Any]:
    _ensure_internal(actor)
    _require_local_ready(s)
    session = _get_session(int(actor.id), session_id)
    try:
        with session.lock:
            if session.cancelled:
                raise ReportServiceError(STREAM_NOT_FOUND, "本次录音已取消，音频会话已清除")
            duration = len(session.audio) / (STREAM_SAMPLE_RATE * 2)
            if duration < 0.25:
                raise ReportServiceError(VALIDATION, "录音太短，没有可识别的语音；请重新录音或直接输入文字")
            try:
                text = _infer_local(s, bytes(session.audio), beam_size=5, allow_empty=False)
            except ReportServiceError as exc:
                if exc.code == VALIDATION and session.last_text:
                    text = session.last_text
                else:
                    raise
            with _REGISTRY_LOCK:
                if session.cancelled:
                    raise ReportServiceError(STREAM_NOT_FOUND, "本次录音已取消，音频会话已清除")
            session.last_text = text
            return {"text": text, "length": len(text), "duration_seconds": round(duration, 2), "final": True,
                    "notice": "已补全整段录音的转写并写入上面的日报框；音频已清除，文字尚未保存或提交，请核对或手工修改。"}
    finally:
        with _REGISTRY_LOCK:
            _SESSIONS.pop(session_id, None)


def cancel_stream(actor: Any, session_id: str) -> dict[str, Any]:
    _ensure_internal(actor)
    with _REGISTRY_LOCK:
        session = _SESSIONS.get(session_id)
        if session is not None and session.actor_id == int(actor.id):
            session.cancelled = True
            session.audio.clear()
            _SESSIONS.pop(session_id, None)
    return {"cancelled": True, "notice": "本次录音已取消，内存中的音频已清除；已填入的文字保留，不会保存或提交日报。"}
