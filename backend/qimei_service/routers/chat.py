"""学生端“学生智能助手”对话路由（心理/学业/进度/生活/增值 一问直达）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from db import get_db
from deps import AuthUser, require_own_student, require_student_user
from exceptions import ok
from services import chat_service, language_service, life_service

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatRequest(BaseModel):
    content: str
    session_id: int | None = None
    language: str | None = None


class FeedbackRequest(BaseModel):
    message_id: int
    rating: int
    comment: str | None = None


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for") or ""
    if fwd:
        return fwd.split(",")[0].strip()
    real = request.headers.get("x-real-ip") or ""
    if real:
        return real.strip()
    return request.client.host if request.client else ""


@router.post("/messages")
def send_message(
    body: ChatRequest,
    request: Request,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    ip_country = life_service.resolve_ip_country(_client_ip(request), student.abroad_country)
    return ok(
        chat_service.handle_chat(
            db,
            user,
            content=body.content,
            session_id=body.session_id,
            language=body.language,
            ip_country=ip_country,
        )
    )


@router.get("/language")
def language(
    language: str | None = None,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    """当前学生助手语言配置（按留学国家自动解析，可传 language 覆盖）。"""
    student = require_own_student(db, user)
    return ok(language_service.language_payload(student, language))


@router.get("/sessions")
def sessions(user: AuthUser = Depends(require_student_user), db: Session = Depends(get_db)):
    items = chat_service.list_sessions(db, user)
    return ok({"items": items, "total": len(items)})


@router.get("/sessions/{session_id}/messages")
def messages(
    session_id: int,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    return ok(chat_service.get_messages(db, user, session_id))


@router.post("/feedback")
def feedback(
    body: FeedbackRequest,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    """学生对助手回复的体验反馈（1=有帮助，-1=没帮上）。"""
    return ok(chat_service.submit_feedback(db, user, body.message_id, body.rating, body.comment))
