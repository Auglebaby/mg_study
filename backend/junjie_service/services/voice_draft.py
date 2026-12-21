"""M3-04 real ASR text intake and strict, non-persisting workflow drafts."""
from __future__ import annotations
import json
import re
from typing import Any, Callable
import httpx
from config import Settings
from services.daily_report_service import _checked_day, _ensure_internal, get_my_report
from services.report_permissions import Actor
from services.report_service import ReportServiceError

FORBIDDEN, UNAVAILABLE, VALIDATION, UPSTREAM, CONFLICT = 4003, 4004, 422, 502, 4090
MAX_AUDIO_BYTES = 10 * 1024 * 1024
_BAD_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_KEYS = ("completed_today", "key_progress", "issues_and_risks", "coordination_needed", "tomorrow_plan")
# MIME -> (allowed extensions, magic check)
_FORMATS = {
    "audio/webm": ({"webm"}, lambda b: b[:4] == b"\x1a\x45\xdf\xa3"),
    "audio/ogg": ({"ogg", "oga"}, lambda b: b[:4] == b"OggS"),
    "audio/wav": ({"wav"}, lambda b: b[:4] == b"RIFF" and b[8:12] == b"WAVE"),
    "audio/x-wav": ({"wav"}, lambda b: b[:4] == b"RIFF" and b[8:12] == b"WAVE"),
    "audio/mpeg": ({"mp3"}, lambda b: b[:3] == b"ID3" or (len(b) >= 2 and b[0] == 0xff and b[1] & 0xe0 == 0xe0)),
    "audio/mp3": ({"mp3"}, lambda b: b[:3] == b"ID3" or (len(b) >= 2 and b[0] == 0xff and b[1] & 0xe0 == 0xe0)),
    "audio/mp4": ({"m4a", "mp4"}, lambda b: b[4:8] == b"ftyp"),
    "audio/x-m4a": ({"m4a"}, lambda b: b[4:8] == b"ftyp"),
    "audio/m4a": ({"m4a"}, lambda b: b[4:8] == b"ftyp"),
}


def _dify_ready(s: Settings) -> bool:
    return bool(s.dify_m3_04_base_url.strip().lower().startswith("https://") and s.dify_m3_04_api_key.strip() and s.dify_m3_04_timeout_seconds > 0)


def asr_ready(s: Settings) -> bool:
    return bool(s.dify_asr_base_url.strip().lower().startswith(("https://", "http://")) and s.dify_asr_api_key.strip() and s.dify_asr_timeout_seconds > 0)


def validate_audio(filename: str, content_type: str, content: bytes) -> tuple[str, str]:
    mime = (content_type or "").split(";")[0].strip().lower()
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if mime not in _FORMATS or ext not in _FORMATS[mime][0]:
        raise ReportServiceError(VALIDATION, "仅支持 webm、ogg、wav、mp3、m4a 或 mp4 音频，且扩展名需与类型一致")
    if not content or len(content) > MAX_AUDIO_BYTES:
        raise ReportServiceError(VALIDATION, "音频为空或超过 10 MiB 上限")
    if not _FORMATS[mime][1](content):
        raise ReportServiceError(VALIDATION, "音频文件内容与声明格式不符")
    return mime, ext


def transcribe_audio(s: Settings, actor: Actor, filename: str, content_type: str, content: bytes) -> str:
    _ensure_internal(actor)
    if not asr_ready(s):
        raise ReportServiceError(UNAVAILABLE, "语音转写服务尚未配置；可先手动输入文字再整理，原日报功能不受影响", {"available": False, "required_env": ["DIFY_ASR_BASE_URL", "DIFY_ASR_API_KEY"]})
    mime, ext = validate_audio(filename, content_type, content)
    url = s.dify_asr_base_url.strip().rstrip("/") + "/audio-to-text"
    try:
        with httpx.Client(timeout=max(1.0, float(s.dify_asr_timeout_seconds)), verify=not s.dify_asr_insecure_tls, follow_redirects=False) as client:
            r = client.post(url, headers={"Authorization": f"Bearer {s.dify_asr_api_key.strip()}"}, files={"file": (f"daily-{actor.id}.{ext}", content, mime)}, data={"user": f"junjie-m3-04-{actor.id}"})
        if r.status_code != 200:
            raise ValueError("upstream status")
        body = r.json()
    except (httpx.HTTPError, ValueError, OSError, TimeoutError):
        raise ReportServiceError(UPSTREAM, "语音转写暂时失败，未生成转写文本；请稍后手动重试或改用文字输入", {"available": True}) from None
    text = body.get("text") if isinstance(body, dict) else None
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > 5000 or _BAD_CONTROL.search(text):
        raise ReportServiceError(UPSTREAM, "语音转写结果为空或格式不合格，未写入口述原文", {"available": True})
    return text.strip()


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def normalize_draft(raw: Any) -> dict[str, list[str]]:
    if not isinstance(raw, str) or len(raw) > 30000:
        raise ValueError("invalid report_draft")
    value = json.loads(raw, object_pairs_hook=_unique_object)
    if not isinstance(value, dict) or set(value) != set(_KEYS):
        raise ValueError("invalid keys")
    out: dict[str, list[str]] = {}
    for key in _KEYS:
        rows = value[key]
        if not isinstance(rows, list) or len(rows) > 12:
            raise ValueError("invalid list")
        cleaned = []
        for item in rows:
            if not isinstance(item, str) or len(item) > 800 or _BAD_CONTROL.search(item):
                raise ValueError("invalid item")
            if item.strip():
                cleaned.append(item.strip())
        out[key] = cleaned
    return out


def build_voice_draft(s: Settings, actor: Actor, text: str, report_date: str, *, workflow_caller: Callable[[Settings, dict[str, str], Actor], dict[str, Any]] | None = None) -> dict[str, Any]:
    _ensure_internal(actor)
    if not _dify_ready(s):
        raise ReportServiceError(UNAVAILABLE, "M3-04 口述整理服务尚未配置，可继续手工填写", {"available": False, "required_env": ["DIFY_M3_04_BASE_URL", "DIFY_M3_04_API_KEY"]})
    day = _checked_day(s, report_date)
    existing = get_my_report(s, actor, day)
    if existing and existing.get("status") == "submitted":
        raise ReportServiceError(CONFLICT, "该日期日报已提交，不能再把 AI 草稿写入该日表单")
    text = str(text or "").strip() if isinstance(text, str) else ""
    if not text or len(text) > 8000 or _BAD_CONTROL.search(text):
        raise ReportServiceError(VALIDATION, "口述文字为空、过长或含非法控制字符")
    inputs = {"raw_text": text, "work_date": day.isoformat(), "employee_name": actor.real_name, "candidate_entities": ""}
    caller = workflow_caller or _call_workflow
    try:
        outer = caller(s, inputs, actor)
        data = outer.get("data") if isinstance(outer, dict) else None
        if not isinstance(data, dict) or data.get("status") != "succeeded":
            raise ValueError("not succeeded")
        outputs = data.get("outputs")
        if not isinstance(outputs, dict) or set(outputs) != {"report_draft"}:
            raise ValueError("outputs mismatch")
        draft = normalize_draft(outputs["report_draft"])
    except (httpx.HTTPError, OSError, TimeoutError):
        raise ReportServiceError(UPSTREAM, "口述整理服务暂时不可用，本次未生成草稿", {"available": True}) from None
    except (TypeError, ValueError, KeyError):
        raise ReportServiceError(UPSTREAM, "口述整理结果未通过结构校验，本次未生成草稿", {"available": True}) from None
    run_id = outer.get("workflow_run_id") or data.get("id")
    return {"draft": draft, "source": "m3_04_ai_draft", "requires_human_confirmation": True, "persisted": False, "workflow_run_id": str(run_id) if isinstance(run_id, str) else "", "elapsed_time": data.get("elapsed_time") if isinstance(data.get("elapsed_time"), (int, float)) else None, "total_tokens": data.get("total_tokens") if isinstance(data.get("total_tokens"), int) else None, "notice": "AI 草稿可能有错漏，仅预填可编辑输入区；尚未保存或提交，请本人核对并确认。"}


def _call_workflow(s: Settings, inputs: dict[str, str], actor: Actor) -> dict[str, Any]:
    url = s.dify_m3_04_base_url.strip().rstrip("/") + "/workflows/run"
    with httpx.Client(timeout=max(1.0, float(s.dify_m3_04_timeout_seconds)), verify=not s.dify_m3_04_insecure_tls, follow_redirects=False) as client:
        r = client.post(url, headers={"Authorization": f"Bearer {s.dify_m3_04_api_key.strip()}"}, json={"inputs": inputs, "response_mode": "blocking", "user": f"junjie-m3-04-{actor.id}"})
        if r.status_code != 200:
            raise ValueError("upstream status")
        outer = r.json()
    if not isinstance(outer, dict):
        raise ValueError("not object")
    return outer
