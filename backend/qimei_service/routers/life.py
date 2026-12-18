"""生活支持（M4-06）路由。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from db import get_db
from deps import AuthUser, require_non_guardian, require_own_student, require_student_user, require_teacher
from exceptions import ok
from services import life_service

router = APIRouter(prefix="/life", tags=["life"])


class KnowledgeRequest(BaseModel):
    country: str | None = None
    category: str | None = None
    title: str | None = None
    content: str | None = None
    status: int | bool | None = None


@router.get("/countries")
def countries(user: AuthUser = Depends(require_non_guardian), db: Session = Depends(get_db)):
    return ok({"items": life_service.list_countries(db)})


@router.get("/knowledge")
def knowledge_list(
    country: str | None = None,
    category: str | None = None,
    keyword: str | None = None,
    user: AuthUser = Depends(require_non_guardian),
    db: Session = Depends(get_db),
):
    return ok(
        life_service.list_knowledge(db, country=country, category=category, keyword=keyword)
    )


@router.get("/knowledge/{knowledge_id}")
def knowledge_detail(
    knowledge_id: int,
    user: AuthUser = Depends(require_non_guardian),
    db: Session = Depends(get_db),
):
    from exceptions import ApiError
    from models import OverseasLifeKnowledge

    k = db.get(OverseasLifeKnowledge, knowledge_id)
    if k is None or (k.status or 0) != 1:
        raise ApiError("知识条目不存在", code=4001, http_status=404)
    return ok(life_service.knowledge_to_dict(k))


@router.get("/emergency")
def emergency(
    country: str | None = None,
    user: AuthUser = Depends(require_non_guardian),
    db: Session = Depends(get_db),
):
    return ok(life_service.emergency_info(db, country))


@router.post("/knowledge")
def create_knowledge(
    body: KnowledgeRequest,
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    return ok(life_service.create_knowledge(db, user, body.model_dump()))


@router.put("/knowledge/{knowledge_id}")
def update_knowledge(
    knowledge_id: int,
    body: KnowledgeRequest,
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    return ok(
        life_service.update_knowledge(
            db, user, knowledge_id, body.model_dump(exclude_unset=True)
        )
    )


@router.delete("/knowledge/{knowledge_id}")
def delete_knowledge(
    knowledge_id: int,
    user: AuthUser = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    return ok(life_service.delete_knowledge(db, user, knowledge_id))


# ---------------- 升学政策 / 宣传视频（学生可读） ----------------
@router.get("/policies")
def policies(
    country: str | None = None,
    user: AuthUser = Depends(require_non_guardian),
    db: Session = Depends(get_db),
):
    items = life_service.list_policies(db, country=country)
    return ok({"items": items, "total": len(items)})


@router.get("/videos")
def videos(
    country: str | None = None,
    user: AuthUser = Depends(require_non_guardian),
    db: Session = Depends(get_db),
):
    items = life_service.list_videos(db, country=country)
    return ok({"items": items, "total": len(items)})


# ---------------- 学生升学兴趣 / 政策选择 ----------------
class InterestDecision(BaseModel):
    interested: bool


class InterestCountry(BaseModel):
    country: str


@router.get("/interests")
def my_interests(
    student_id: int | None = None,
    status: str | None = None,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    items = life_service.list_interests(db, user, student_id=student.id, status=status)
    return ok({"items": items, "total": len(items)})


@router.post("/interests/{interest_id}/decision")
def decide_interest(
    interest_id: int,
    body: InterestDecision,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    return ok(life_service.mark_interest(db, student, interest_id, body.interested))


@router.post("/interests/{interest_id}/country")
def choose_country(
    interest_id: int,
    body: InterestCountry,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    return ok(life_service.recommend_for_country(db, student, interest_id, body.country))
