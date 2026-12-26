"""客服对话路由（M2-04/05/06/09/10/11/14）。"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy.orm import Session

from ..deps import get_db, ok
from ..models import ChatMessage, ChatSession, LvqingChatPendingIntent
from ..schemas import ChatRequest
from ..utils import mask_text, now_shanghai

router = APIRouter(prefix="/api/lvqing/chat", tags=["客服对话"])


def _verified_operator(session_token: str):
    from backend.shared.auth_client import verify_context

    verified = verify_context(
        session_token, required_permission="assistant.chat", include_profile=False
    )
    identity = verified.get("identity") or {}
    role = identity.get("role_code")
    if role not in {"employee", "manager", "admin"}:
        raise HTTPException(status_code=403, detail="仅员工身份可发起 CRM 线索预览")
    operator_id = identity.get("user_id")
    if not isinstance(operator_id, int) or operator_id < 1:
        raise HTTPException(status_code=403, detail="员工身份信息无效")
    return {"operator_id": operator_id, "operator_role": role}


@router.get("/staff-context")
def staff_context(request: Request, x_session_token: str = Header(default="")):
    operator = _verified_operator(x_session_token)
    return ok({
        "role": operator["operator_role"],
        "can_submit_lead": not request.app.state.settings.mock_base_services,
    })


@router.post("/message")
def chat_message(req: ChatRequest, request: Request, db: Session = Depends(get_db)):
    chat = request.app.state.chat
    session_id = (req.session_id or uuid.uuid4().hex[:32]).strip()
    session_token = (request.headers.get("X-Session-Token") or "").strip()
    operator_context = None
    if session_token:
        # Never infer staff identity from ChatRequest.user_id, and never persist the token.
        operator_context = _verified_operator(session_token)
    result = chat.handle_message(
        db,
        session_id,
        req.message,
        user_id=req.user_id,
        channel=req.channel,
        operator_context=operator_context,
    )
    return ok(result)


@router.get("/history/{session_id}")
def chat_history(
    session_id: str,
    request: Request,
    limit: int = Query(default=30, ge=1, le=200),
):
    db = request.app.state.database.session()
    try:
        rows = (
            db.query(ChatMessage)
            .filter(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.id.desc())
            .limit(limit)
            .all()
        )
        rows.reverse()
        messages = [
            {
                "role": row.role,
                "content": mask_text(row.content),
                "intent_code": row.intent_code,
                "create_time": row.create_time.isoformat(sep=" ", timespec="seconds")
                if row.create_time
                else None,
            }
            for row in rows
        ]
    finally:
        db.close()
    return ok({"session_id": session_id, "messages": messages, "source": "database"})


@router.delete("/session/{session_id}")
def chat_reset(session_id: str, request: Request):
    chat = request.app.state.chat
    chat.reset_session(session_id)
    db = request.app.state.database.session()
    try:
        db.query(LvqingChatPendingIntent).filter(
            LvqingChatPendingIntent.session_id == session_id
        ).delete(synchronize_session=False)
        sess = (
            db.query(ChatSession)
            .filter(ChatSession.session_id == session_id)
            .first()
        )
        closed = False
        if sess is not None and sess.status == "active":
            sess.status = "closed"
            sess.close_time = now_shanghai()
            db.commit()
            closed = True
        return ok({"session_id": session_id, "closed": closed})
    finally:
        db.close()
