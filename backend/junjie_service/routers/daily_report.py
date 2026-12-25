"""员工本人日报 REST 接口：统一会话鉴权，仅允许读写自己的记录。"""

from __future__ import annotations

import logging
from datetime import date

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse

from common import fail, ok
from config import Settings
from deps import get_settings
from routers.report import get_report_actor
from schemas.report import DailyReportSaveRequest, DailyReportWithdrawRequest
from services.daily_report_service import (
    CODE_CONFLICT,
    CODE_FORBIDDEN,
    CODE_PARAM,
    get_my_report,
    list_my_reports,
    save_my_draft,
    submit_my_report,
    withdraw_my_report,
)
from services.report_permissions import Actor
from services.report_service import ReportServiceError

logger = logging.getLogger("junjie.report.daily.router")
router = APIRouter(prefix="/daily-reports", tags=["员工本人日报"])

STATUS_BY_CODE = {
    CODE_PARAM: 422,
    CODE_FORBIDDEN: 403,
    CODE_CONFLICT: 409,
}


def _failure(exc: ReportServiceError) -> JSONResponse:
    status = STATUS_BY_CODE.get(int(exc.code), 500)
    message = exc.message if status != 500 else "日报服务暂不可用，请稍后重试"
    return JSONResponse(status_code=status, content=fail(int(exc.code), message, exc.data))


def _unexpected(exc: Exception) -> JSONResponse:
    logger.error("daily report operation failed: %s", type(exc).__name__)
    return JSONResponse(status_code=500, content=fail(5000, "日报服务暂不可用，请稍后重试"))


@router.get("/me", summary="读取本人日报历史（只取当前会话账号）")
def my_daily_reports(
    limit: int = Query(14, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10000),
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok(list_my_reports(settings, actor, limit=limit, offset=offset))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected(exc)


@router.get("/me/{report_date}", summary="读取本人在某日的日报及修订令牌")
def my_daily_report(
    report_date: date = Path(..., description="日报归属日期 YYYY-MM-DD"),
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok({"report_date": report_date.isoformat(), "report": get_my_report(settings, actor, report_date)})
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected(exc)


@router.put("/me/{report_date}", summary="保存本人日报草稿（不自动提交）")
def save_my_daily_report(
    payload: DailyReportSaveRequest,
    report_date: date = Path(..., description="日报归属日期 YYYY-MM-DD"),
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok(save_my_draft(settings, actor, report_date, payload))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected(exc)


@router.post("/me/{report_date}/submit", summary="人工预览确认后真实提交本人日报（同日只可提交一次）")
def submit_my_daily_report(
    payload: DailyReportSaveRequest,
    report_date: date = Path(..., description="日报归属日期 YYYY-MM-DD"),
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok(submit_my_report(settings, actor, report_date, payload))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected(exc)


@router.post("/me/{report_date}/withdraw", summary="撤回本人今天已提交的日报并恢复可编辑草稿，原提交追加留痕")
def withdraw_my_daily_report(
    payload: DailyReportWithdrawRequest,
    report_date: date = Path(..., description="日报归属日期 YYYY-MM-DD"),
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok(withdraw_my_report(settings, actor, report_date, payload))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected(exc)
