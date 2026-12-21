"""企业助手真实能力接口；身份仅取统一会话。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from common import fail, ok
from config import Settings
from deps import get_settings
from routers.report import get_report_actor
from schemas.report import OnboardingChatRequest
from services.onboarding_assistant import answer_onboarding_question
from services.report_permissions import Actor
from services.report_service import ReportServiceError

logger = logging.getLogger("junjie.assistant.router")
router = APIRouter(prefix="/assistant", tags=["企业助手 · 入职指引"])
STATUS_BY_CODE = {4003: 403, 4004: 503, 4220: 502, 5020: 502}


def _failure(exc: ReportServiceError) -> JSONResponse:
    status = STATUS_BY_CODE.get(int(exc.code), 500)
    message = exc.message if status != 500 else "助手服务暂不可用，请稍后重试"
    return JSONResponse(status_code=status, content=fail(int(exc.code), message, exc.data))


@router.post("/onboarding/chat", summary="调用已发布 M3-07 新人入职指引入职问答并严格校验答案")
def onboarding_chat(
    payload: OnboardingChatRequest,
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok(answer_onboarding_question(settings, actor, payload.query))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("onboarding chat failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "助手服务暂不可用，请稍后重试"))
