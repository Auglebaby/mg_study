"""后台管理中心路由：情绪记录、情绪知识库、推送内容、政策/视频、人工转接、监护人授权。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from db import get_db
from deps import AuthUser, get_current_user, has_guardian_authorization, require_manager, require_teacher
from exceptions import ApiError, ok
from models import (
    StudentGuardianAuthorization,
    StudentInfo,
    StudentPsychAlert,
    StudentPsychProfile,
    StudentPsychRecord,
    SysUser,
)
from services import (
    academic_service,
    chat_service,
    document_ai_service,
    fee_service,
    life_service,
    lifecycle_service,
    ops_service,
    progress_service,
    psych_service,
    workspace_service,
)

router = APIRouter(prefix="/admin", tags=["admin"])


# ---------------- 总览 ----------------
@router.get("/overview")
def overview(user: AuthUser = Depends(require_teacher), db: Session = Depends(get_db)):
    return ok({"overview": ops_service.ops_overview(db)})


@router.post("/seed-defaults")
def seed_defaults(user: AuthUser = Depends(require_manager), db: Session = Depends(get_db)):
    return ok(ops_service.seed_defaults(db))


# ---------------- 情绪记录（后台管理中心） ----------------
@router.get("/psych-records")
def psych_records(
    student_id: int | None = None,
    emotion_tag: str | None = None,
    emotion_degree: str | None = None,
    keyword: str | None = None,
    limit: int = 100,
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    return ok(
        psych_service.list_emotion_records(
            db,
            user,
            student_id=student_id,
            emotion_tag=emotion_tag,
            emotion_degree=emotion_degree,
            keyword=keyword,
            limit=limit,
        )
    )


@router.get("/psych-records/statistics")
def psych_records_statistics(user: AuthUser = Depends(require_teacher), db: Session = Depends(get_db)):
    return ok(psych_service.emotion_statistics(db, user))


# ---------------- 情绪知识库 ----------------
@router.get("/emotion-kb")
def list_kb(user: AuthUser = Depends(require_teacher), db: Session = Depends(get_db)):
    items = ops_service.list_kb(db)
    return ok({"items": items, "total": len(items)})


@router.post("/emotion-kb")
def create_kb(
    body: dict[str, Any] = Body(...),
    user: AuthUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return ok(ops_service.create_kb(db, user, body))


@router.put("/emotion-kb/{kb_id}")
def update_kb(
    kb_id: int,
    body: dict[str, Any] = Body(...),
    user: AuthUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return ok(ops_service.update_kb(db, user, kb_id, body))


@router.delete("/emotion-kb/{kb_id}")
def delete_kb(kb_id: int, user: AuthUser = Depends(require_manager), db: Session = Depends(get_db)):
    return ok(ops_service.delete_kb(db, user, kb_id))


# ---------------- 推送内容库 ----------------
@router.get("/wellbeing-content")
def list_content(
    content_type: str | None = None,
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    items = ops_service.list_content(db, content_type=content_type)
    return ok({"items": items, "total": len(items)})


@router.post("/wellbeing-content")
def create_content(
    body: dict[str, Any] = Body(...),
    user: AuthUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return ok(ops_service.create_content(db, user, body))


@router.put("/wellbeing-content/{content_id}")
def update_content(
    content_id: int,
    body: dict[str, Any] = Body(...),
    user: AuthUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return ok(ops_service.update_content(db, user, content_id, body))


@router.delete("/wellbeing-content/{content_id}")
def delete_content(
    content_id: int, user: AuthUser = Depends(require_manager), db: Session = Depends(get_db)
):
    return ok(ops_service.delete_content(db, user, content_id))


# ---------------- 升学政策库 ----------------
@router.get("/policies")
def list_policies(country: str | None = None, user: AuthUser = Depends(require_teacher), db: Session = Depends(get_db)):
    items = life_service.list_policies(db, country=country)
    return ok({"items": items, "total": len(items)})


@router.post("/policies")
def create_policy(
    body: dict[str, Any] = Body(...),
    user: AuthUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return ok(life_service.create_policy(db, user, body))


@router.put("/policies/{policy_id}")
def update_policy(
    policy_id: int,
    body: dict[str, Any] = Body(...),
    user: AuthUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return ok(life_service.update_policy(db, user, policy_id, body))


@router.delete("/policies/{policy_id}")
def delete_policy(policy_id: int, user: AuthUser = Depends(require_manager), db: Session = Depends(get_db)):
    return ok(life_service.delete_policy(db, user, policy_id))


# ---------------- 国家宣传视频 ----------------
@router.get("/videos")
def list_videos(country: str | None = None, user: AuthUser = Depends(require_teacher), db: Session = Depends(get_db)):
    items = life_service.list_videos(db, country=country)
    return ok({"items": items, "total": len(items)})


@router.post("/videos")
def create_video(
    body: dict[str, Any] = Body(...),
    user: AuthUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return ok(life_service.create_video(db, user, body))


@router.put("/videos/{video_id}")
def update_video(
    video_id: int,
    body: dict[str, Any] = Body(...),
    user: AuthUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return ok(life_service.update_video(db, user, video_id, body))


@router.delete("/videos/{video_id}")
def delete_video(video_id: int, user: AuthUser = Depends(require_manager), db: Session = Depends(get_db)):
    return ok(life_service.delete_video(db, user, video_id))


# ---------------- 人工转接 ----------------
@router.get("/handovers")
def list_handovers(
    status: str | None = None,
    source_type: str | None = None,
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    items = psych_service.list_handovers(db, status=status, source_type=source_type)
    return ok({"items": items, "total": len(items)})


@router.post("/handovers/{handover_id}/close")
def close_handover(
    handover_id: int,
    body: dict[str, Any] = Body(default_factory=dict),
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    return ok(psych_service.close_handover(db, handover_id, status=(body or {}).get("status", "closed")))


# ---------------- 学生提问知识缺口 / 回复反馈 ----------------
@router.get("/knowledge-gaps")
def list_knowledge_gaps(
    status: str | None = None,
    student_id: int | None = None,
    limit: int = 100,
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    items = chat_service.list_knowledge_gaps(db, status=status, student_id=student_id, limit=limit)
    return ok({"items": items, "total": len(items)})


@router.post("/knowledge-gaps/{gap_id}/answer")
def answer_knowledge_gap(
    gap_id: int,
    body: dict[str, Any] = Body(default_factory=dict),
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    return ok(
        chat_service.answer_knowledge_gap(db, gap_id, str((body or {}).get("answer") or ""), user)
    )


@router.get("/chat-feedback")
def chat_feedback(
    rating: int | None = None,
    limit: int = 100,
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    items = chat_service.list_chat_feedback(db, rating=rating, limit=limit)
    return ok({"items": items, "total": len(items)})


# ---------------- 兴趣线索 ----------------
@router.get("/interests")
def list_interests(
    student_id: int | None = None,
    status: str | None = None,
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    items = life_service.list_interests(db, user, student_id=student_id, status=status)
    return ok({"items": items, "total": len(items)})


# ---------------- 监护人授权 ----------------
@router.get("/guardians")
def list_guardians(
    student_id: int | None = None,
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    items = ops_service.list_guardians(db, student_id=student_id)
    return ok({"items": items, "total": len(items)})


@router.post("/guardians")
def create_guardian(
    body: dict[str, Any] = Body(...),
    user: AuthUser = Depends(require_manager),
    db: Session = Depends(get_db),
):
    return ok(ops_service.create_guardian(db, user, body))


@router.post("/guardians/{auth_id}/revoke")
def revoke_guardian(auth_id: int, user: AuthUser = Depends(require_manager), db: Session = Depends(get_db)):
    return ok(ops_service.revoke_guardian(db, user, auth_id))


# ============================================================
# 监护人只读访问（原 routers/guardian.py 合并进来）
# ============================================================
guardian_router = APIRouter(prefix="/guardian", tags=["guardian"])


def _authorized_student(db: Session, user: AuthUser, student_id: int) -> StudentInfo:
    if not user.is_guardian and not user.is_staff:
        raise ApiError("仅经授权的监护人或工作人员可访问", code=4001, http_status=403)
    if user.is_staff:
        student = db.get(StudentInfo, student_id)
        if student is None:
            raise ApiError("学生不存在", code=4001, http_status=404)
        from deps import can_access_student

        if not can_access_student(db, user, student):
            raise ApiError("无权访问该学生数据", code=4001, http_status=403)
        return student
    if not has_guardian_authorization(db, user.id, student_id):
        raise ApiError("未获得该学生的单独授权", code=4001, http_status=403)
    student = db.get(StudentInfo, student_id)
    if student is None:
        raise ApiError("学生不存在", code=4001, http_status=404)
    return student


@guardian_router.get("/children")
def my_children(user: AuthUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """监护人查看自己已获授权的学生列表（只读）。"""
    if not user.is_guardian:
        raise ApiError("仅监护人账号可访问", code=4001, http_status=403)
    rows = db.scalars(
        select(StudentGuardianAuthorization).where(
            StudentGuardianAuthorization.guardian_user_id == user.id,
            StudentGuardianAuthorization.status == "active",
        )
    ).all()
    items = []
    for row in rows:
        if row.expires_at is not None and row.expires_at <= __import__("utils").now():
            continue
        student = db.get(StudentInfo, row.student_id)
        if student is None:
            continue
        st_user = db.get(SysUser, student.user_id)
        items.append(
            {
                "student_id": student.id,
                "student_name": st_user.real_name if st_user else "",
                "relation": row.relation,
                "abroad_country": student.abroad_country,
                "school": student.school,
                "major": student.major,
                "authorized_at": row.create_time.isoformat(sep=" ") if row.create_time else None,
                "expires_at": row.expires_at.isoformat(sep=" ") if row.expires_at else None,
            }
        )
    return ok({"items": items, "total": len(items)})


ALL_GUARDIAN_SCOPES = [
    "progress",
    "documents",
    "tasks",
    "materials",
    "applications",
    "communications",
    "offers",
    "predeparture",
    "fees",
]


def _guardian_auth_row(db: Session, user: AuthUser, student_id: int) -> StudentGuardianAuthorization | None:
    if not user.is_guardian:
        return None
    rows = db.scalars(
        select(StudentGuardianAuthorization).where(
            StudentGuardianAuthorization.guardian_user_id == user.id,
            StudentGuardianAuthorization.student_id == student_id,
            StudentGuardianAuthorization.status == "active",
        )
    ).all()
    from utils import now as _now

    current = _now()
    for row in rows:
        if row.expires_at is None or row.expires_at > current:
            return row
    return None


@guardian_router.get("/children/{student_id}/overview")
def child_overview(
    student_id: int,
    user: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """被授权监护人只读查看：按授权 visible_scopes 返回（默认 进度+文书，不开放心理/学业/生活/增值数据）。"""
    student = _authorized_student(db, user, student_id)
    st_user = db.get(SysUser, student.user_id)
    if user.is_staff:
        scopes = list(ALL_GUARDIAN_SCOPES)
    else:
        row = _guardian_auth_row(db, user, student_id)
        scopes = list(row.visible_scopes) if row and row.visible_scopes else ["progress", "documents"]
        scopes = [s for s in scopes if s in ALL_GUARDIAN_SCOPES]
    data: dict[str, Any] = {
        "read_only": True,
        "visible_scopes": scopes,
        "student": {
            "id": student.id,
            "name": st_user.real_name if st_user else "",
            "school": student.school,
            "major": student.major,
            "abroad_country": student.abroad_country,
        },
    }
    if "progress" in scopes:
        data["progress"] = [
            progress_service.progress_to_dict(db, p)
            for p in progress_service.list_student_progress(db, student)
        ]
    if "documents" in scopes:
        data["documents"] = progress_service.list_documents(
            db, user, student_id=student.id
        )["items"]
    if "tasks" in scopes:
        data["tasks"] = workspace_service.list_tasks(db, user, {"student_id": student.id}).get("items", [])
    if "materials" in scopes:
        data["materials"] = workspace_service.list_materials(db, user, student_id=student.id).get("items", [])
    if "applications" in scopes:
        data["applications"] = workspace_service.list_applications(db, user, student_id=student.id).get("items", [])
    if "communications" in scopes:
        data["communications"] = workspace_service.list_communications(db, user, student_id=student.id).get("items", [])
    if "offers" in scopes:
        data["offers"] = lifecycle_service.list_offers(db, user, student_id=student.id).get("items", [])
    if "predeparture" in scopes:
        data["predeparture"] = lifecycle_service.list_predeparture(db, user, student_id=student.id).get("items", [])
    if "fees" in scopes:
        data["fees"] = fee_service.fees_overview(db, student.id)
    return ok(data)
