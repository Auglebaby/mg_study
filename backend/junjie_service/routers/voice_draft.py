"""M3-04 ASR transcription and editable AI draft endpoints; no report writes."""
from __future__ import annotations
import logging
from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from common import fail, ok
from config import Settings
from deps import get_settings
from routers.report import get_report_actor
from schemas.closure import DailyAnalysisRequest, StreamStartRequest, VoiceDraftRequest
from services.report_permissions import Actor
from services.report_service import ReportServiceError
from services.voice_draft import MAX_AUDIO_BYTES, asr_unavailable, build_voice_draft, transcribe_audio
from services.daily_analysis import build_daily_analysis
from services.stream_asr import append_stream, cancel_stream, finish_stream, start_stream, MAX_CHUNK_BYTES

logger = logging.getLogger("junjie.voice_draft")
router = APIRouter(prefix="/daily-reports", tags=["M3-04 口述日报草稿"])
_STATUS = {4003: 403, 4004: 503, 4040: 404, 4090: 409, 422: 422, 502: 502}


def _fail(exc: ReportServiceError, default: str) -> JSONResponse:
    status = _STATUS.get(int(exc.code), 500)
    return JSONResponse(status_code=status, content=fail(int(exc.code), exc.message if status != 500 else default, exc.data))


@router.post("/me/ai-draft", summary="把已确认的口述文字整理成未保存的 M3-04 草稿")
def text_to_draft(payload: VoiceDraftRequest, settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(build_voice_draft(settings, actor, payload.text, payload.report_date))
    except ReportServiceError as exc:
        return _fail(exc, "口述整理暂不可用")
    except Exception as exc:  # noqa: BLE001
        logger.error("voice draft failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "口述整理暂不可用，请稍后重试"))


@router.post("/me/ai-analyze", summary="对当前输入的日报作真实模型分析；只读、不保存、不提交")
def analyze_daily(payload: DailyAnalysisRequest, settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(build_daily_analysis(settings, actor, payload.text, payload.report_date))
    except ReportServiceError as exc:
        return _fail(exc, "日报 AI 分析暂不可用")
    except Exception as exc:  # noqa: BLE001
        logger.error("daily analysis failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "日报 AI 分析暂不可用，请稍后重试"))


@router.post("/me/ai/transcribe", summary="上传单个短音频，由俊杰自有客户端调用真实语音转写；不改写日报")
async def transcribe(audio: UploadFile = File(...), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        from services.daily_report_service import _ensure_internal
        _ensure_internal(actor)
        # Do not buffer unbounded uploads; an unconfigured ASR fails before reading.
        from services.voice_draft import asr_ready
        if not asr_ready(settings):
            message, info = asr_unavailable(settings)
            raise ReportServiceError(4004, message, info)
        content = await audio.read(MAX_AUDIO_BYTES + 1)
        # Local Whisper/ffmpeg is CPU-bound; keep FastAPI's event loop responsive.
        text = await run_in_threadpool(transcribe_audio, settings, actor, audio.filename or "", audio.content_type or "", content)
        return ok({"text": text, "length": len(text), "notice": "仅转写为口述原文，尚未生成草稿或保存；请核对后点击整理。"})
    except ReportServiceError as exc:
        return _fail(exc, "语音转写暂不可用")
    except Exception as exc:  # noqa: BLE001
        logger.error("voice transcribe failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "语音转写暂不可用，请稍后重试"))


@router.post("/me/ai/stream/start", summary="开始仅本机内存的流式语音转写会话；不写日报")
def stream_start(payload: StreamStartRequest, settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(start_stream(settings, actor, payload.report_date))
    except ReportServiceError as exc:
        return _fail(exc, "实时语音转写暂不可用")
    except Exception as exc:  # noqa: BLE001
        logger.error("stream start failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "实时语音转写暂不可用，请稍后重试"))


@router.post("/me/ai/stream/{session_id}/chunk", summary="接收本机 PCM 片段并返回当前转写；不落盘、不保存日报")
async def stream_chunk(session_id: str, request: Request, settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        declared = int(request.headers.get("content-length") or 0)
        if declared > MAX_CHUNK_BYTES:
            raise ReportServiceError(422, "实时录音片段过大，本次未接收；可重新录音或直接用文字输入")
        chunks = bytearray()
        async for part in request.stream():
            chunks.extend(part)
            if len(chunks) > MAX_CHUNK_BYTES:
                raise ReportServiceError(422, "实时录音片段过大，本次未接收；可重新录音或直接用文字输入")
        return ok(await run_in_threadpool(append_stream, settings, actor, session_id, bytes(chunks)))
    except ReportServiceError as exc:
        return _fail(exc, "实时语音转写暂不可用")
    except Exception as exc:  # noqa: BLE001
        logger.error("stream chunk failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "实时语音转写暂不可用，请稍后重试"))


@router.post("/me/ai/stream/{session_id}/finish", summary="停止录音，以完整音频做最后一次本机转写；不保存日报")
def stream_finish(session_id: str, settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(finish_stream(settings, actor, session_id))
    except ReportServiceError as exc:
        return _fail(exc, "实时语音转写收尾暂不可用")
    except Exception as exc:  # noqa: BLE001
        logger.error("stream finish failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "实时语音转写收尾暂不可用，请稍后重试"))


@router.post("/me/ai/stream/{session_id}/cancel", summary="取消录音并立即清除本机内存中的音频")
def stream_cancel(session_id: str, actor: Actor = Depends(get_report_actor)):
    try:
        return ok(cancel_stream(actor, session_id))
    except ReportServiceError as exc:
        return _fail(exc, "取消录音未完成")
    except Exception as exc:  # noqa: BLE001
        logger.error("stream cancel failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "取消录音未完成"))
