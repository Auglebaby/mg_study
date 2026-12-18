"""生活支持（M4-06）路由。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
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
    from services.evidence import guide_reviews
    return ok(life_service.knowledge_to_dict(k, guide_reviews(db, [k]).get(k.id)))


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


# ---------------- 学生社区（贴吧式帖子 / 回复） ----------------
class ForumPostRequest(BaseModel):
    country: str | None = None
    category: str | None = None
    title: str | None = None
    content: str | None = None
    visibility: str | None = None


class ForumReplyRequest(BaseModel):
    content: str | None = None


class PrivateMessageRequest(BaseModel):
    content: str | None = None


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for") or ""
    if fwd:
        return fwd.split(",")[0].strip()
    real = request.headers.get("x-real-ip") or ""
    if real:
        return real.strip()
    return request.client.host if request.client else ""


@router.get("/forum/countries")
def forum_countries(
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    return ok({"items": life_service.list_forum_countries(db, student)})


@router.get("/forum/posts")
def forum_posts(
    country: str | None = None,
    category: str | None = None,
    keyword: str | None = None,
    mine: bool = False,
    limit: int = 20,
    offset: int = 0,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    return ok(
        life_service.list_forum_posts(
            db,
            student,
            country=country,
            category=category,
            keyword=keyword,
            mine=mine,
            limit=limit,
            offset=offset,
        )
    )


@router.get("/forum/posts/{post_id}")
def forum_post_detail(
    post_id: int,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    return ok(life_service.get_forum_post(db, student, post_id))


@router.post("/forum/posts")
def forum_create_post(
    body: ForumPostRequest,
    request: Request,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    ip_country = None
    return ok(life_service.create_forum_post(db, student, user, body.model_dump(), ip_country))


@router.put("/forum/posts/{post_id}")
def forum_update_post(
    post_id: int,
    body: ForumPostRequest,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    return ok(
        life_service.update_forum_post(db, student, user, post_id, body.model_dump(exclude_unset=True))
    )


@router.delete("/forum/posts/{post_id}")
def forum_delete_post(
    post_id: int,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    return ok(life_service.delete_forum_post(db, student, post_id))


@router.post("/forum/posts/{post_id}/replies")
def forum_create_reply(
    post_id: int,
    body: ForumReplyRequest,
    request: Request,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    ip_country = None
    return ok(life_service.create_forum_reply(db, student, user, post_id, body.content, ip_country))


@router.delete("/forum/replies/{reply_id}")
def forum_delete_reply(
    reply_id: int,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    return ok(life_service.delete_forum_reply(db, student, reply_id))


# ---------------- 同学公开资料与一对一私信 ----------------
@router.get("/forum/students/{student_id}/profile")
def forum_student_profile(
    student_id: int,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    """仅返回用户名、IP 所在国家与公开帖/回复数量，不返回真实姓名、学校、联系方式等其它信息。"""
    student = require_own_student(db, user)
    return ok(life_service.forum_public_profile(db, student, student_id))


@router.get("/forum/private/conversations")
def private_conversations(
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    items = life_service.list_private_conversations(db, student)
    return ok({"items": items, "total": len(items)})


@router.get("/forum/private/{student_id}/messages")
def private_messages(
    student_id: int,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    return ok(life_service.get_private_messages(db, student, student_id))


@router.post("/forum/private/{student_id}/messages")
def private_send(
    student_id: int,
    body: PrivateMessageRequest,
    user: AuthUser = Depends(require_student_user),
    db: Session = Depends(get_db),
):
    student = require_own_student(db, user)
    return ok(life_service.send_private_message(db, student, user, student_id, body.content))

@router.post("/community-actions")
def community_actions(body: dict, user: AuthUser = Depends(require_student_user), db: Session = Depends(get_db)):
    return ok(life_service.community_action(db,require_own_student(db,user),body))
