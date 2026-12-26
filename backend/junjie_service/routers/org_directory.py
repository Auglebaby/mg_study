"""M3-06 组织目录与统一助手的组织查询接口（真实数据库/确定性直查）。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from common import fail, ok
from config import Settings
from deps import get_settings
from routers.report import get_report_actor
from schemas.daily_management import OrgQueryRequest
from services.org_directory import answer_org_query, get_org_directory
from services.report_permissions import Actor
from services.report_service import ReportServiceError

logger = logging.getLogger("junjie.org.directory")
router = APIRouter(prefix="/org", tags=["组织架构 · 负责人目录与助手查询"])


def _failure(exc: ReportServiceError) -> JSONResponse:
    status = 403 if int(exc.code) == 4003 else (422 if int(exc.code) == 4001 else 500)
    return JSONResponse(status_code=status, content=fail(int(exc.code), exc.message))


@router.get("/directory", summary="真实组织目录、负责人卡与脱敏工作联系方式")
def org_directory(settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(get_org_directory(settings, actor))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("org directory failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "组织目录服务暂不可用，请稍后重试"))


@router.post("/assistant-query", summary="企业助手 M3-06 组织确定性查询（非模型生成）")
def org_assistant_query(
    payload: OrgQueryRequest,
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok(answer_org_query(settings, actor, payload.query))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("org assistant query failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "组织查询服务暂不可用，请稍后重试"))
