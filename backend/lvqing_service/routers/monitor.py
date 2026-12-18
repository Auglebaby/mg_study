"""监控告警路由（M0-10）。"""
from __future__ import annotations

from fastapi import APIRouter, Query, Request

from ..deps import ok
from ..errors import AppError

router = APIRouter(prefix="/api/lvqing/monitor", tags=["监控告警"])


@router.get("/metrics")
def metrics(request: Request):
    return ok(request.app.state.monitor.metrics())


@router.get("/alerts")
def alerts(
    request: Request,
    include_acked: bool = Query(default=False),
):
    rows = request.app.state.monitor.alerts(include_acked=include_acked)
    return ok({"alerts": rows, "total": len(rows)})


@router.post("/alerts/{alert_id}/ack")
def ack_alert(alert_id: int, request: Request):
    if not request.app.state.monitor.ack_alert(alert_id):
        raise AppError("告警不存在", code=4040, http_status=404)
    return ok({"alert_id": alert_id, "acked": True})
