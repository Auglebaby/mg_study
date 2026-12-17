"""M0-04 audit endpoints (mounted under /api/junjie)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse

from common import CODE_INTERNAL, fail, ok
from config import Settings
from deps import get_settings
from schemas.audit import AuditCheckRequest, AuditOverrideRequest
from services.audit_service import (
    AuditServiceError,
    get_audit_log_item,
    list_audit_logs,
    override_audit_log,
    perform_audit_check,
)

logger = logging.getLogger("junjie.audit.router")

router = APIRouter(prefix="/audit", tags=["M0-04 审计"])


def _business_error(exc: AuditServiceError) -> JSONResponse:
    return JSONResponse(status_code=200, content=fail(exc.code, exc.message, exc.data))


def _unexpected_error(exc: Exception, context: str) -> JSONResponse:
    logger.exception("%s failed", context)
    return JSONResponse(status_code=500, content=fail(CODE_INTERNAL, "服务内部错误，请稍后重试"))


@router.post("/check", summary="写入前审计 check")
def audit_check(payload: AuditCheckRequest, settings: Settings = Depends(get_settings)):
    try:
        return perform_audit_check(payload, settings)
    except AuditServiceError as exc:
        return _business_error(exc)
    except Exception as exc:  # noqa: BLE001 - convert unexpected errors to the unified envelope
        return _unexpected_error(exc, "audit check")


@router.get("/logs", summary="分页查询操作 / AI 审计日志")
def audit_logs(
    module: str | None = Query(default=None, description="module_name 精确匹配"),
    action: str | None = Query(default=None, description="db_write/db_read/llm_audit/manual_override/high_risk"),
    status: str | None = Query(default=None, description="approved/rejected/pending/bypassed"),
    operator_id: int | None = Query(default=None, description="操作人 sys_user.id"),
    start_time: str | None = Query(default=None, description="ISO 8601，可用 YYYY-MM-DD；按北京时间"),
    end_time: str | None = Query(default=None, description="ISO 8601；仅日期时包含当日 23:59:59"),
    session_id: str | None = Query(default=None, description="AI 会话 id"),
    customer_id: int | None = Query(default=None, description="客户 id"),
    manual_override: bool | None = Query(default=None, description="是否发生过人工改判"),
    page: int = Query(default=1),
    page_size: int = Query(default=20),
    settings: Settings = Depends(get_settings),
):
    try:
        data = list_audit_logs(
            settings,
            module=module,
            action=action,
            status=status,
            operator_id=operator_id,
            start_time=start_time,
            end_time=end_time,
            session_id=session_id,
            customer_id=customer_id,
            manual_override=manual_override,
            page=page,
            page_size=page_size,
        )
        return ok(data)
    except AuditServiceError as exc:
        return _business_error(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected_error(exc, "audit logs")


@router.post("/{audit_id}/override", summary="人工改判")
def audit_override(
    audit_id: int,
    payload: AuditOverrideRequest,
    x_operator_id: str | None = Header(default=None, alias="X-Operator-Id"),
    settings: Settings = Depends(get_settings),
):
    actor = payload.operator_id
    if x_operator_id not in (None, ""):
        try:
            actor = int(x_operator_id)
        except (TypeError, ValueError):
            return JSONResponse(
                status_code=200,
                content=fail(4001, "X-Operator-Id 必须为整数"),
            )
        if actor < 1:
            return JSONResponse(
                status_code=200,
                content=fail(4001, "X-Operator-Id 必须大于 0"),
            )

    try:
        item = override_audit_log(audit_id, payload, settings, operator_id=actor)
        return ok(item)
    except AuditServiceError as exc:
        return _business_error(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected_error(exc, "audit override")


@router.get("/{audit_id}", summary="单条审计日志详情")
def audit_detail(audit_id: int, settings: Settings = Depends(get_settings)):
    try:
        return ok(get_audit_log_item(audit_id, settings))
    except AuditServiceError as exc:
        return _business_error(exc)
    except Exception as exc:  # noqa: BLE001
        return _unexpected_error(exc, "audit detail")
