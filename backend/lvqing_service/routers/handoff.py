"""转人工与线索沉淀路由（M2-11）。"""
from __future__ import annotations

from fastapi import APIRouter, Request

from ..deps import ok
from ..errors import AppError
from ..schemas import HandoffContactRequest, HandoffCreateRequest
from ..services.handoff_service import HandoffService

router = APIRouter(prefix="/api/lvqing/handoff", tags=["转人工"])


@router.get("/status")
def handoff_status(request: Request):
    handoff: HandoffService = request.app.state.handoff
    status = handoff.online_status()
    status["next_online_time"] = handoff.next_online_time()
    status["hours"] = request.app.state.settings.human_online_hours
    return ok(status)


@router.get("/tickets")
def list_tickets(request: Request):
    tickets = request.app.state.handoff.list_tickets()
    return ok({"tickets": tickets, "total": len(tickets)})


@router.post("/tickets")
def create_ticket(req: HandoffCreateRequest, request: Request):
    handoff: HandoffService = request.app.state.handoff
    slots = req.slots or {}
    summary = req.summary or handoff.build_summary(
        [],
        [req.intent] if req.intent else [],
        slots,
        extra=req.extra,
    )
    result = handoff.create_ticket(
        session_id=req.session_id,
        user_id=req.user_id,
        summary=summary,
        intent=req.intent or "",
        slots=slots,
        contact=req.contact,
        name=req.name,
        priority=req.priority or "normal",
        source=req.source or "customer_agent",
        extra=req.extra or "",
        create_lead=req.create_lead,
    )
    return ok(result)


@router.post("/tickets/{ticket_id}/contact")
def attach_contact(ticket_id: str, req: HandoffContactRequest, request: Request):
    result = request.app.state.handoff.attach_contact(
        ticket_id, req.contact, name=req.name
    )
    if result is None:
        raise AppError("工单不存在", code=4040, http_status=404)
    return ok(result)


@router.post("/tickets/{ticket_id}/ack")
def ack_ticket(ticket_id: str, request: Request):
    result = request.app.state.handoff.ack_ticket(ticket_id)
    if result is None:
        raise AppError("工单不存在", code=4040, http_status=404)
    return ok(result)
