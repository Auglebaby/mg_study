"""日报个人台账、负责人/管理员只读管理和 M3-05 摘要接口。"""

from __future__ import annotations

import logging
from datetime import date

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse

from common import fail, ok
from config import Settings
from deps import get_settings
from routers.report import get_report_actor
from schemas.daily_management import ManagementSummaryRequest
from schemas.closure import ObservationInvalidateRequest
from services.daily_management import (
    CODE_FORBIDDEN,
    CODE_PARAM,
    business_today,
    get_manage_ledger,
    get_manage_scope,
    get_managed_report,
    get_my_ledger,
)
from services.management_ai import (
    CODE_UNAVAILABLE,
    CODE_UPSTREAM,
    CODE_VALIDATION,
    generate_management_summary,
)
from services.management_observation import (
    generate_management_observation,
    get_management_observation,
    invalidate_management_observation,
    list_management_observations,
)
from services.report_permissions import Actor
from services.report_service import ReportServiceError

logger = logging.getLogger("junjie.report.daily.management")
router = APIRouter(prefix="/daily-reports", tags=["员工日报 · 个人台账与分层只读管理"])
STATUS_BY_CODE = {
    CODE_PARAM: 422,
    CODE_FORBIDDEN: 403,
    CODE_UNAVAILABLE: 503,
    CODE_VALIDATION: 502,
    CODE_UPSTREAM: 502,
}


def _failure(exc: ReportServiceError) -> JSONResponse:
    status = STATUS_BY_CODE.get(int(exc.code), 500)
    message = exc.message if status != 500 else "日报服务暂不可用，请稍后重试"
    return JSONResponse(status_code=status, content=fail(int(exc.code), message, exc.data))


def _unexpected(exc: Exception) -> JSONResponse:
    logger.error("daily management failed: %s", type(exc).__name__)
    return JSONResponse(status_code=500, content=fail(5000, "日报服务暂不可用，请稍后重试"))


@router.get("/me/ledger", summary="本人日期范围个人台账（不调用 AI、不显示他人）")
def my_daily_ledger(
    start_date: date | None = Query(default=None, description="开始日期 YYYY-MM-DD"),
    end_date: date | None = Query(default=None, description="结束日期 YYYY-MM-DD，不得超过今天"),
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        today = business_today(settings)
        end = end_date or today
        start = start_date or end.replace(day=1)
        return ok(get_my_ledger(settings, actor, start, end))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected(exc)


@router.get("/manage/scope", summary="读取当前账号明确负责的启用部门与只读下属范围")
def managed_scope(
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok(get_manage_scope(settings, actor))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected(exc)


@router.get("/manage/ledger", summary="负责人/管理员只读查看单日下属台账与确定性统计")
def managed_ledger(
    report_date: date = Query(..., description="单个自然日 YYYY-MM-DD"),
    department_id: int | None = Query(default=None, ge=1),
    status: str | None = Query(default=None, max_length=16),
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok(
            get_manage_ledger(
                settings, actor, report_date, department_id=department_id, status_filter=status
            )
        )
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected(exc)


@router.get("/manage/reports/{employee_id}/{report_date}", summary="授权负责人/管理员只读查看下属某日已提交日报")
def managed_daily_report(
    employee_id: int = Path(..., ge=1),
    report_date: date = Path(..., description="日报日期 YYYY-MM-DD"),
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok(get_managed_report(settings, actor, employee_id, report_date))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected(exc)


@router.post("/manage/ai-summary", summary="按需调用真实 M3-05 生成只读管理观察（不落库）")
def managed_ai_summary(
    payload: ManagementSummaryRequest,
    settings: Settings = Depends(get_settings),
    actor: Actor = Depends(get_report_actor),
):
    try:
        return ok(generate_management_summary(settings, actor, payload))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("management summary failed: %s", type(exc).__name__)
        return _unexpected(exc)


@router.post("/manage/ai-observations", summary="重新生成并送独立异源审计，仅批准后保存不可变观察草稿")
def save_managed_ai_summary(payload: ManagementSummaryRequest, settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(generate_management_observation(settings, actor, payload))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("management summary save failed: %s", type(exc).__name__)
        return _unexpected(exc)


@router.get("/manage/ai-observations", summary="分页列出本人可读的已批准观察草稿，不含审计原始载荷")
def my_saved_management_observations(report_date: date | None = Query(default=None), limit: int = Query(default=20, ge=1, le=50), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(list_management_observations(settings, actor, report_date=report_date, limit=limit))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("management observations failed: %s", type(exc).__name__)
        return _unexpected(exc)


@router.get("/manage/ai-observations/{observation_id}", summary="查看不可变观察草稿详情并实时核验既有范围")
def saved_management_observation_detail(observation_id: int = Path(..., ge=1), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(get_management_observation(settings, actor, observation_id))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("management observation detail failed: %s", type(exc).__name__)
        return _unexpected(exc)


@router.post("/manage/ai-observations/{observation_id}/invalidate", summary="逻辑失效观察草稿，保留快照与审计，不物理删除")
def invalidate_saved_management_observation(payload: ObservationInvalidateRequest, observation_id: int = Path(..., ge=1), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(invalidate_management_observation(settings, actor, observation_id, payload.reason))
    except ReportServiceError as exc:
        return _failure(exc)
    except Exception as exc:  # noqa: BLE001
        logger.error("management observation invalidate failed: %s", type(exc).__name__)
        return _unexpected(exc)
