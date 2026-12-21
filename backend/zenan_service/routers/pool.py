"""潜在客户池读取路由（认领写入走 M3-12 写操作网关 ``potential.claim``）。"""
from __future__ import annotations

from fastapi import APIRouter, Query, Request

from backend.zenan_service.auth import bind_identity
from backend.zenan_service.services.pool_service import PoolService

router = APIRouter(prefix="/api/zenan/pool", tags=["pool"])


def _ok(data):
    return {"code": 0, "message": "ok", "data": data}


def _service(request: Request) -> PoolService:
    return request.app.state.pool_service


@router.get("")
def list_pool(
    request: Request,
    level: str | None = Query(None, description="high_intent | intervene | watch | unreached"),
    keyword: str | None = Query(None, max_length=64),
    claim_status: str | None = Query(None, description="available | claimed | mine | blocked"),
    mine: bool = Query(False),
    operator_id: int | None = Query(None),
    operator_role: str | None = Query(None),
    limit: int = Query(default=60, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    """潜在客户池列表：全量亮点数据 + 级别计数 + 认领状态（咨询顾问可查看全池）。"""
    operator_id, operator_role = bind_identity(
        getattr(request.state, "actor", None),
        operator_id,
        operator_role,
        default_role="employee",
    )
    PoolService.ensure_staff_role(operator_role)
    data = _service(request).list_pool(
        operator_id=operator_id,
        operator_role=operator_role,
        level=level,
        keyword=keyword,
        claim_status=claim_status,
        mine=mine,
        limit=limit,
        offset=offset,
    )
    return _ok(data)


@router.get("/{potential_id}")
def get_pool_item(
    potential_id: int,
    request: Request,
    operator_id: int | None = Query(None),
    operator_role: str | None = Query(None),
):
    """潜在客户详情：基本资料、级别/维度、证据字段、认领与线索状态。"""
    operator_id, operator_role = bind_identity(
        getattr(request.state, "actor", None),
        operator_id,
        operator_role,
        default_role="employee",
    )
    PoolService.ensure_staff_role(operator_role)
    data = _service(request).get_pool_item(
        potential_id, operator_id=operator_id, operator_role=operator_role
    )
    return _ok(data)
