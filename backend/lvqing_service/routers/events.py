"""活动与讲座报名路由（M2-09）。"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..deps import get_db, ok
from ..errors import AppError
from ..schemas import EventRegisterRequest, RegistrationCancelRequest

router = APIRouter(prefix="/api/lvqing", tags=["活动报名"])


@router.get("/events")
def list_events(
    request: Request,
    include_ended: bool = Query(default=False),
    event_type: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    events = request.app.state.event.list_events(
        db, include_ended=include_ended, event_type=event_type
    )
    return ok({"events": events, "total": len(events)})


@router.get("/events/{event_id}")
def get_event(event_id: int, request: Request, db: Session = Depends(get_db)):
    return ok(request.app.state.event.get_event(db, event_id))


@router.post("/events/{event_id}/register")
def register_event(
    event_id: int,
    req: EventRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    result = request.app.state.event.register(
        db,
        event_id=event_id,
        customer_name=req.customer_name,
        contact_info=req.contact_info,
        user_id=req.user_id,
        remark=req.remark,
    )
    return ok(result)


@router.post("/events/registrations/{registration_id}/cancel")
def cancel_registration(
    registration_id: int,
    req: RegistrationCancelRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    if req.user_id is None and not req.contact_info:
        raise AppError("请提供 user_id 或报名联系方式", code=4001)
    result = request.app.state.event.cancel(
        db,
        registration_id,
        user_id=req.user_id,
        contact_info=req.contact_info,
    )
    return ok(result)


@router.get("/registrations")
def my_registrations(
    request: Request,
    user_id: Optional[int] = Query(default=None),
    contact_info: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    rows = request.app.state.event.my_registrations(
        db, user_id=user_id, contact_info=contact_info
    )
    return ok({"registrations": rows, "total": len(rows)})
