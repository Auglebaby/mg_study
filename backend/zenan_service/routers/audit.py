"""独立模型审计接口。"""
from __future__ import annotations

from fastapi import APIRouter, Request

from backend.zenan_service.schemas.audit import AuditRequest

router = APIRouter(prefix="/api/zenan/audit", tags=["audit"])


@router.post("/evaluate")
def evaluate_audit(req: AuditRequest, request: Request):
    """提交一次独立模型审计，返回 approved / rejected / pending。"""
    service = request.app.state.audit_service
    outcome = service.evaluate(req)
    return {"code": outcome.code, "message": outcome.message, "data": outcome.data.model_dump()}
