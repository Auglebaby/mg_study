"""Enterprise assistant: onboarding Q&A and explicitly confirmed human handoffs."""
from __future__ import annotations
import logging
from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse
from common import fail, ok
from config import Settings
from deps import get_settings
from routers.report import get_report_actor
from schemas.report import OnboardingChatRequest
from schemas.closure import HandoffCreateRequest, HandoffUpdateRequest
from services.onboarding_handoff import create_handoff, get_handoff, list_handoffs, retry_handoff_notification, update_handoff
from services.onboarding_assistant import answer_onboarding_question
from services.report_permissions import Actor
from services.report_service import ReportServiceError

logger = logging.getLogger("junjie.assistant.router")
router = APIRouter(prefix="/assistant", tags=["企业助手 · 入职指引"])
_STATUS = {4003: 403, 4004: 503, 4005: 404, 4044: 404, 4090: 409, 4220: 502, 5020: 502, 422: 422}


def _failure(exc: ReportServiceError) -> JSONResponse:
    status = _STATUS.get(int(exc.code), 500)
    return JSONResponse(status_code=status, content=fail(int(exc.code), exc.message if status != 500 else "助手服务暂不可用，请稍后重试", exc.data))


def _guard(fn, default: str):
    try:
        return ok(fn())
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("assistant operation failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, default))


@router.post("/onboarding/chat", summary="调用已发布 M3-07 入职问答并严格校验答案")
def onboarding_chat(payload: OnboardingChatRequest, settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    return _guard(lambda: answer_onboarding_question(settings, actor, payload.query), "助手服务暂不可用，请稍后重试")


@router.post("/onboarding/handoffs", summary="本人显式确认后建入职交接单，提交后尝试真实站内通知")
def onboarding_handoff(payload: HandoffCreateRequest, settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    return _guard(lambda: create_handoff(settings, actor, payload.summary, payload.idempotency_key), "交接单暂不可用，请稍后重试")


@router.get("/onboarding/handoffs", summary="查看本人发出或分配给本人的交接单，管理员可看全部")
def onboarding_handoff_list(status: str | None = None, box: str | None = None, limit: int = Query(default=50, ge=1, le=100), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    return _guard(lambda: list_handoffs(settings, actor, status=status, box=box, limit=limit), "交接单查询暂不可用，请稍后重试")


@router.get("/onboarding/handoffs/{handoff_id}", summary="查看单张交接单，服务端校验请求人/处理人/管理员范围")
def onboarding_handoff_detail(handoff_id: int = Path(..., ge=1), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    return _guard(lambda: get_handoff(settings, actor, handoff_id), "交接单查询暂不可用，请稍后重试")


@router.patch("/onboarding/handoffs/{handoff_id}", summary="仅当前处理人或管理员按版本升级处理中/已解决")
def onboarding_handoff_update(payload: HandoffUpdateRequest, handoff_id: int = Path(..., ge=1), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    return _guard(lambda: update_handoff(settings, actor, handoff_id, payload.status, payload.version), "交接单更新暂不可用，请稍后重试")


@router.post("/onboarding/handoffs/{handoff_id}/notification/retry", summary="用固定幂等键重试尚未确认送达的站内通知")
def onboarding_handoff_retry(handoff_id: int = Path(..., ge=1), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    return _guard(lambda: retry_handoff_notification(settings, actor, handoff_id), "通知重试暂不可用，请稍后重试")
