"""M0-04 administrator audit console endpoints."""
from __future__ import annotations
from datetime import datetime
import logging
from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse
from common import fail, ok
from config import Settings
from deps import get_settings
from routers.report import get_report_actor
from schemas.closure import AuditManualReviewRequest
from services.audit_console import get_audit_log, list_audit_logs, manual_review
from services.report_permissions import Actor
from services.report_service import ReportServiceError

logger = logging.getLogger("junjie.audit.console")
router = APIRouter(prefix="/audit", tags=["M0-04 操作审计 · 查询与人工复核"])
_STATUS = {403: 403, 4044: 404, 4090: 409, 422: 422}


def _fail(exc: ReportServiceError, default: str) -> JSONResponse:
    status = _STATUS.get(int(exc.code), 403 if int(exc.code) == 4003 else 500)
    return JSONResponse(status_code=status, content=fail(int(exc.code), exc.message if status != 500 else default, exc.data))


@router.get("/logs", summary="管理员分页筛选审计日志（不返回载荷正文）")
def audit_logs(status: str | None = None, module_name: str | None = None, action_type: str | None = None, target_table: str | None = None, operator_id: int | None = Query(default=None, ge=1), start_time: datetime | None = None, end_time: datetime | None = None, page: int = Query(default=1, ge=1), page_size: int = Query(default=20, ge=1, le=100), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(list_audit_logs(settings, actor, status=status, module_name=module_name, action_type=action_type, target_table=target_table, operator_id=operator_id, start_time=start_time, end_time=end_time, page=page, page_size=page_size))
    except ReportServiceError as exc:
        return _fail(exc, "审计查询暂不可用")
    except Exception as exc:  # noqa: BLE001
        logger.error("audit query failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "审计查询暂不可用，请稍后重试"))


@router.get("/logs/{log_id}", summary="管理员查看脱敏证据、原始结论和完整人工复核历史")
def audit_log_detail(log_id: int = Path(..., ge=1), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(get_audit_log(settings, actor, log_id))
    except ReportServiceError as exc:
        return _fail(exc, "审计详情暂不可用")
    except Exception as exc:  # noqa: BLE001
        logger.error("audit detail failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "审计详情暂不可用，请稍后重试"))


@router.post("/logs/{log_id}/review", summary="管理员对终态原始结论追加人工复核（不修改原判、不执行或自动放行业务写入）")
def audit_log_review(payload: AuditManualReviewRequest, log_id: int = Path(..., ge=1), settings: Settings = Depends(get_settings), actor: Actor = Depends(get_report_actor)):
    try:
        return ok(manual_review(settings, actor, log_id, payload.decision, payload.reason, payload.idempotency_key))
    except ReportServiceError as exc:
        return _fail(exc, "人工复核暂不可用")
    except Exception as exc:  # noqa: BLE001
        logger.error("audit review failed: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content=fail(5000, "人工复核暂不可用，请稍后重试"))
