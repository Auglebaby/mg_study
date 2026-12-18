"""生活支持（M4-06）：按国家/地区区分的海外生活知识库与紧急求助信息。"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from clients import audit_write_or_raise, notify_send
from deps import AuthUser
from exceptions import ApiError
from models import (
    OverseasLifeKnowledge,
    OverseasPromoVideo,
    OverseasStudyPolicy,
    StudentInfo,
    StudentLifeInterest,
    SysUser,
)

logger = logging.getLogger("qimei.life")

CATEGORIES = ("medical", "transport", "emergency", "daily_life", "other")
CATEGORY_LABELS = {
    "medical": "医疗就医",
    "transport": "交通出行",
    "emergency": "紧急求助",
    "daily_life": "日常生活",
    "other": "其他",
}

DISCLAIMER = (
    "以上信息由齐镁生活知识库整理，仅供一般参考，不替代当地法律、医疗或官方机构的专业意见；"
    "如遇紧急情况，请直接拨打当地紧急电话或联系中国驻当地使领馆。"
)

EMERGENCY_NUMBERS: dict[str, list[dict[str, str]]] = {
    "新加坡": [
        {"name": "警察", "number": "999"},
        {"name": "急救/消防", "number": "995"},
        {"name": "非紧急救护车", "number": "1777"},
    ],
    "德国": [
        {"name": "警察", "number": "110"},
        {"name": "急救/火警", "number": "112"},
    ],
    "英国": [{"name": "紧急求助", "number": "999 / 112"}],
    "澳大利亚": [{"name": "紧急求助", "number": "000 / 112"}],
    "美国": [{"name": "紧急求助", "number": "911"}],
    "加拿大": [{"name": "紧急求助", "number": "911"}],
    "日本": [
        {"name": "警察", "number": "110"},
        {"name": "急救/火警", "number": "119"},
    ],
    "韩国": [
        {"name": "警察", "number": "112"},
        {"name": "急救/火警", "number": "119"},
    ],
    "法国": [{"name": "紧急求助（欧盟通用）", "number": "112"}],
    "泰国": [{"name": "旅游警察", "number": "1155"}, {"name": "紧急求助", "number": "191"}],
}


def knowledge_to_dict(k: OverseasLifeKnowledge) -> dict[str, Any]:
    return {
        "id": k.id,
        "country": k.country,
        "category": k.category,
        "category_label": CATEGORY_LABELS.get(k.category, k.category),
        "title": k.title,
        "content": k.content,
        "status": bool(k.status),
        "update_time": (k.update_time or k.create_time).isoformat(sep=" ")
        if (k.update_time or k.create_time)
        else None,
    }


def list_knowledge(
    db: Session, *, country: str | None = None, category: str | None = None, keyword: str | None = None
) -> list[dict[str, Any]]:
    if category and category not in CATEGORIES:
        raise ApiError("category 不合法", code=4001, http_status=400)
    stmt = select(OverseasLifeKnowledge).where(OverseasLifeKnowledge.status == 1)
    if country:
        stmt = stmt.where(OverseasLifeKnowledge.country == country)
    if category:
        stmt = stmt.where(OverseasLifeKnowledge.category == category)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(
            or_(OverseasLifeKnowledge.title.like(like), OverseasLifeKnowledge.content.like(like))
        )
    rows = db.scalars(
        stmt.order_by(OverseasLifeKnowledge.country, OverseasLifeKnowledge.category, OverseasLifeKnowledge.id)
    ).all()
    return [knowledge_to_dict(k) for k in rows]


def list_countries(db: Session) -> list[str]:
    rows = db.scalars(
        select(OverseasLifeKnowledge.country)
        .where(OverseasLifeKnowledge.status == 1)
        .distinct()
        .order_by(OverseasLifeKnowledge.country)
    ).all()
    return list(rows)


def emergency_info(db: Session, country: str | None) -> dict[str, Any]:
    items = list_knowledge(db, country=country, category="emergency")
    numbers = EMERGENCY_NUMBERS.get(country or "", [])
    if not numbers and country:
        numbers = EMERGENCY_NUMBERS.get("新加坡", []) if country == "新加坡" else []
    typical = [
        {"name": "通用紧急号码", "number": "112（多国通用）"},
        {"name": "中国外交部全球领事保护与服务应急热线", "number": "+86-10-12308"},
    ]
    return {
        "country": country,
        "emergency_numbers": numbers or typical,
        "items": items,
        "disclaimer": DISCLAIMER,
    }


def _validate_payload(data: dict[str, Any], *, partial: bool = False) -> None:
    if not partial or data.get("country") is not None:
        if not str(data.get("country") or "").strip():
            raise ApiError("country 不能为空", code=4001, http_status=400)
    if not partial or data.get("category") is not None:
        if data.get("category") not in CATEGORIES:
            raise ApiError("category 不合法，应为 " + "/".join(CATEGORIES), code=4001, http_status=400)
    if not partial or data.get("title") is not None:
        if not str(data.get("title") or "").strip():
            raise ApiError("title 不能为空", code=4001, http_status=400)
    if not partial or data.get("content") is not None:
        if not str(data.get("content") or "").strip():
            raise ApiError("content 不能为空", code=4001, http_status=400)


def create_knowledge(db: Session, user: AuthUser, data: dict[str, Any]) -> dict[str, Any]:
    _validate_payload(data)
    audit_write_or_raise(
        user.id,
        "overseas_life_knowledge",
        "OverseasLifeKnowledge",
        {"country": data["country"], "category": data["category"], "title": data["title"]},
    )
    k = OverseasLifeKnowledge(
        country=str(data["country"]).strip(),
        category=data["category"],
        title=str(data["title"]).strip(),
        content=str(data["content"]),
        status=1 if data.get("status", 1) else 0,
    )
    db.add(k)
    db.commit()
    db.refresh(k)
    return knowledge_to_dict(k)


def update_knowledge(
    db: Session, user: AuthUser, knowledge_id: int, data: dict[str, Any]
) -> dict[str, Any]:
    k = db.get(OverseasLifeKnowledge, knowledge_id)
    if k is None:
        raise ApiError("知识条目不存在", code=4001, http_status=404)
    _validate_payload(data, partial=True)
    audit_write_or_raise(
        user.id,
        "overseas_life_knowledge",
        "OverseasLifeKnowledge",
        {"knowledge_id": k.id, "changes": list(data.keys())},
    )
    if data.get("country") is not None:
        k.country = str(data["country"]).strip()
    if data.get("category") is not None:
        k.category = data["category"]
    if data.get("title") is not None:
        k.title = str(data["title"]).strip()
    if data.get("content") is not None:
        k.content = str(data["content"])
    if data.get("status") is not None:
        k.status = 1 if data["status"] else 0
    db.add(k)
    db.commit()
    db.refresh(k)
    return knowledge_to_dict(k)


def delete_knowledge(db: Session, user: AuthUser, knowledge_id: int) -> dict[str, Any]:
    k = db.get(OverseasLifeKnowledge, knowledge_id)
    if k is None:
        raise ApiError("知识条目不存在", code=4001, http_status=404)
    audit_write_or_raise(
        user.id,
        "overseas_life_knowledge",
        "OverseasLifeKnowledge",
        {"knowledge_id": k.id, "action": "disable"},
    )
    k.status = 0
    db.add(k)
    db.commit()
    return {"id": k.id, "status": False}


# ============================================================
# 新需求：海外升学政策 / 国家宣传视频 / 升学意向触发 / 顾问推送 / 机构优惠
# ============================================================
POLICY_TRIGGER_KEYWORDS = [
    "留学政策", "升学政策", "签证政策", "移民政策", "国家政策", "留学申请政策",
    "工签", "永居", "绿卡", "升学意向", "升学规划", "留学规划", "想留学", "想出国",
    "目标国家", "留学国家", "升硕", "申研", "加申",
]
DEFAULT_DISCOUNT_POLICY = (
    "机构二次报名优惠政策：老学员续报/加报课程可享原价 9 折；"
    "同时报名两门及以上可享 85 折；可与“老带新”推荐优惠叠加使用（具体以顾问确认为准）。"
)
INTEREST_STATUS_LABELS = {
    "asked": "已询问是否感兴趣",
    "interested": "感兴趣",
    "not_interested": "不感兴趣",
    "recommended": "已推荐政策",
    "handover": "已转顾问",
}


def policy_to_dict(p: OverseasStudyPolicy) -> dict[str, Any]:
    return {
        "id": p.id,
        "country": p.country,
        "title": p.title,
        "summary": p.summary,
        "content": p.content,
        "target_audience": p.target_audience,
        "discount_policy": p.discount_policy,
        "video_url": p.video_url,
        "status": bool(p.status),
        "update_time": (p.update_time or p.create_time).isoformat(sep=" ")
        if (p.update_time or p.create_time)
        else None,
    }


def video_to_dict(v: OverseasPromoVideo) -> dict[str, Any]:
    return {
        "id": v.id,
        "country": v.country,
        "title": v.title,
        "video_url": v.video_url,
        "cover_url": v.cover_url,
        "description": v.description,
        "status": bool(v.status),
        "update_time": (v.update_time or v.create_time).isoformat(sep=" ")
        if (v.update_time or v.create_time)
        else None,
    }


def interest_to_dict(db: Session, row: StudentLifeInterest) -> dict[str, Any]:
    student = db.get(StudentInfo, row.student_id)
    user = db.get(SysUser, student.user_id) if student else None
    consultant = db.get(SysUser, row.consultant_id) if row.consultant_id else None
    policy = db.get(OverseasStudyPolicy, row.matched_policy_id) if row.matched_policy_id else None
    return {
        "id": row.id,
        "student_id": row.student_id,
        "student_name": user.real_name if user else "",
        "country": row.country,
        "keyword": row.keyword,
        "matched_policy_id": row.matched_policy_id,
        "matched_policy_title": policy.title if policy else None,
        "interested": (None if row.interested is None else bool(row.interested)),
        "preferred_country": row.preferred_country,
        "status": row.status,
        "status_label": INTEREST_STATUS_LABELS.get(row.status, row.status),
        "consultant_id": row.consultant_id,
        "consultant_name": consultant.real_name if consultant else None,
        "note": row.note,
        "create_time": row.create_time.isoformat(sep=" ") if row.create_time else None,
    }


def list_policies(db: Session, *, country: str | None = None) -> list[dict[str, Any]]:
    stmt = select(OverseasStudyPolicy).where(OverseasStudyPolicy.status == 1)
    if country:
        stmt = stmt.where(OverseasStudyPolicy.country == country)
    rows = db.scalars(stmt.order_by(OverseasStudyPolicy.country, OverseasStudyPolicy.id)).all()
    return [policy_to_dict(p) for p in rows]


def list_videos(db: Session, *, country: str | None = None) -> list[dict[str, Any]]:
    stmt = select(OverseasPromoVideo).where(OverseasPromoVideo.status == 1)
    if country:
        stmt = stmt.where(OverseasPromoVideo.country == country)
    rows = db.scalars(stmt.order_by(OverseasPromoVideo.country, OverseasPromoVideo.id)).all()
    return [video_to_dict(v) for v in rows]


def create_policy(db: Session, user: AuthUser, data: dict[str, Any]) -> dict[str, Any]:
    country = str(data.get("country") or "").strip()
    title = str(data.get("title") or "").strip()
    content = str(data.get("content") or "").strip()
    if not country or not title or not content:
        raise ApiError("country/title/content 不能为空", code=4001, http_status=400)
    audit_write_or_raise(user.id, "overseas_study_policy", "OverseasStudyPolicy", {"country": country, "title": title})
    row = OverseasStudyPolicy(
        country=country,
        title=title,
        summary=data.get("summary"),
        content=content,
        target_audience=data.get("target_audience"),
        discount_policy=data.get("discount_policy"),
        video_url=data.get("video_url"),
        status=1 if data.get("status", 1) else 0,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return policy_to_dict(row)


def update_policy(db: Session, user: AuthUser, policy_id: int, data: dict[str, Any]) -> dict[str, Any]:
    row = db.get(OverseasStudyPolicy, policy_id)
    if row is None:
        raise ApiError("政策不存在", code=4001, http_status=404)
    audit_write_or_raise(user.id, "overseas_study_policy", "OverseasStudyPolicy", {"policy_id": policy_id, "changes": list(data.keys())})
    for field in ("country", "title", "summary", "content", "target_audience", "discount_policy", "video_url"):
        if data.get(field) is not None:
            setattr(row, field, str(data[field]).strip() if field in ("country", "title") else data[field])
    if data.get("status") is not None:
        row.status = 1 if data["status"] else 0
    db.add(row)
    db.commit()
    db.refresh(row)
    return policy_to_dict(row)


def delete_policy(db: Session, user: AuthUser, policy_id: int) -> dict[str, Any]:
    row = db.get(OverseasStudyPolicy, policy_id)
    if row is None:
        raise ApiError("政策不存在", code=4001, http_status=404)
    audit_write_or_raise(user.id, "overseas_study_policy", "OverseasStudyPolicy", {"policy_id": policy_id, "action": "disable"})
    row.status = 0
    db.add(row)
    db.commit()
    return {"id": row.id, "status": False}


def create_video(db: Session, user: AuthUser, data: dict[str, Any]) -> dict[str, Any]:
    country = str(data.get("country") or "").strip()
    title = str(data.get("title") or "").strip()
    video_url = str(data.get("video_url") or "").strip()
    if not country or not title or not video_url:
        raise ApiError("country/title/video_url 不能为空", code=4001, http_status=400)
    audit_write_or_raise(user.id, "overseas_promo_video", "OverseasPromoVideo", {"country": country, "title": title})
    row = OverseasPromoVideo(
        country=country,
        title=title,
        video_url=video_url,
        cover_url=data.get("cover_url"),
        description=data.get("description"),
        status=1 if data.get("status", 1) else 0,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return video_to_dict(row)


def update_video(db: Session, user: AuthUser, video_id: int, data: dict[str, Any]) -> dict[str, Any]:
    row = db.get(OverseasPromoVideo, video_id)
    if row is None:
        raise ApiError("视频不存在", code=4001, http_status=404)
    audit_write_or_raise(user.id, "overseas_promo_video", "OverseasPromoVideo", {"video_id": video_id, "changes": list(data.keys())})
    for field in ("country", "title", "video_url", "cover_url", "description"):
        if data.get(field) is not None:
            setattr(row, field, str(data[field]).strip() if field in ("country", "title", "video_url") else data[field])
    if data.get("status") is not None:
        row.status = 1 if data["status"] else 0
    db.add(row)
    db.commit()
    db.refresh(row)
    return video_to_dict(row)


def delete_video(db: Session, user: AuthUser, video_id: int) -> dict[str, Any]:
    row = db.get(OverseasPromoVideo, video_id)
    if row is None:
        raise ApiError("视频不存在", code=4001, http_status=404)
    audit_write_or_raise(user.id, "overseas_promo_video", "OverseasPromoVideo", {"video_id": video_id, "action": "disable"})
    row.status = 0
    db.add(row)
    db.commit()
    return {"id": row.id, "status": False}


def detect_country(text: str, known: list[str]) -> str | None:
    for c in known:
        if c and c in (text or ""):
            return c
    return None


def detect_policy_trigger(content: str) -> bool:
    text = content or ""
    return any(k in text for k in POLICY_TRIGGER_KEYWORDS)


def _pick_policy(db: Session, country: str | None, content: str) -> OverseasStudyPolicy | None:
    rows = db.scalars(
        select(OverseasStudyPolicy).where(OverseasStudyPolicy.status == 1).order_by(OverseasStudyPolicy.id.desc())
    ).all()
    if not rows:
        return None
    scored: list[tuple[int, OverseasStudyPolicy]] = []
    for p in rows:
        score = 0
        if country and country in (p.country or ""):
            score += 3
        if p.country and p.country in (content or ""):
            score += 2
        for kw in POLICY_TRIGGER_KEYWORDS:
            if kw in content and kw in ((p.title or "") + (p.summary or "") + (p.content or "") + (p.target_audience or "")):
                score += 1
        if p.target_audience and any(x in (p.target_audience or "") for x in (content or "")):
            score += 1
        scored.append((score, p))
    scored.sort(key=lambda x: (-x[0], -x[1].id))
    top_score, top = scored[0]
    if country and top.country != country:
        same_country = [p for p in rows if p.country == country]
        if same_country:
            return same_country[0]
    return top if top_score > 0 or country else rows[0]


def _pick_video(db: Session, country: str | None) -> OverseasPromoVideo | None:
    rows = db.scalars(
        select(OverseasPromoVideo).where(OverseasPromoVideo.status == 1).order_by(OverseasPromoVideo.id.desc())
    ).all()
    if not rows:
        return None
    if country:
        for v in rows:
            if v.country == country:
                return v
    return rows[0]


def trigger_policy_push(db: Session, student: StudentInfo, content: str) -> dict[str, Any]:
    """生活支持/升学意向关键词触发：政策 + 视频 + 兴趣记录 + 通知顾问 + 优惠政策。"""
    from models import OverseasStudyPolicy  # noqa: F401 — 已由顶部导入

    known = list(EMERGENCY_NUMBERS.keys())
    in_text = detect_country(content, known)
    country = in_text or student.abroad_country
    policy = _pick_policy(db, country, content)
    video = _pick_video(db, country)
    discount = (policy.discount_policy if policy and policy.discount_policy else DEFAULT_DISCOUNT_POLICY)
    matched_country = policy.country if policy else country

    audit_write_or_raise(
        student.user_id,
        "student_life_interest",
        "StudentLifeInterest",
        {"student_id": student.id, "country": matched_country, "content": content[:200]},
    )
    interest = StudentLifeInterest(
        student_id=student.id,
        country=matched_country,
        keyword=next((k for k in POLICY_TRIGGER_KEYWORDS if k in content), (content or "")[:64]),
        matched_policy_id=policy.id if policy else None,
        interested=None,
        status="asked",
        note=(content or "")[:500],
    )
    db.add(interest)
    db.flush()

    consultant_notified = False
    consultant = None
    try:
        from services import psych_service

        consultant = psych_service.find_consultant(db, student)
        if consultant is not None:
            interest.consultant_id = consultant.id
            db.add(interest)
            res = notify_send(
                db,
                user_id=consultant.id,
                notification_type="life_interest",
                title="【学生兴趣线索】有学生对升学/生活政策感兴趣",
                content=(
                    f"学生表达了兴趣（关键词：{interest.keyword}，国家：{matched_country or '未明确'}）。\n"
                    f"原始消息：{content[:200]}\n请及时联系学生，提供个性化方案。"
                ),
                target_url="/qimei/?view=life",
                channels=["system"],
                related_type="student_life_interest",
                related_id=interest.id,
            )
            consultant_notified = res.get("send_status") == "sent"
    except Exception:  # noqa: BLE001
        logger.exception("notify consultant failed")
    db.commit()
    db.refresh(interest)

    return {
        "country": matched_country,
        "policy": policy_to_dict(policy) if policy else None,
        "video": video_to_dict(video) if video else None,
        "discount_policy": discount,
        "interest": interest_to_dict(db, interest),
        "consultant": {"id": consultant.id, "name": consultant.real_name, "contact_info": consultant.contact_info}
        if consultant
        else None,
        "consultant_notified": consultant_notified,
    }


def list_interests(
    db: Session, user: AuthUser, *, student_id: int | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    from deps import accessible_student_ids, can_access_student

    if user.is_student:
        student = db.scalar(select(StudentInfo).where(StudentInfo.user_id == user.id))
        if student is None:
            raise ApiError("当前账号未关联学生档案", code=4001, http_status=403)
        stmt = select(StudentLifeInterest).where(StudentLifeInterest.student_id == student.id)
    else:
        accessible = accessible_student_ids(db, user)
        stmt = select(StudentLifeInterest)
        if student_id is not None:
            s = db.get(StudentInfo, student_id)
            if s is None or not can_access_student(db, user, s):
                raise ApiError("无权访问该学生数据", code=4001, http_status=403)
            stmt = stmt.where(StudentLifeInterest.student_id == s.id)
        elif accessible:
            stmt = stmt.where(StudentLifeInterest.student_id.in_(accessible))
        else:
            stmt = stmt.where(StudentLifeInterest.student_id.in_([-1]))
    if status:
        stmt = stmt.where(StudentLifeInterest.status == status)
    rows = db.scalars(stmt.order_by(StudentLifeInterest.id.desc())).all()
    return [interest_to_dict(db, r) for r in rows]


def _get_own_interest(db: Session, student: StudentInfo, interest_id: int | None) -> StudentLifeInterest:
    row = None
    if interest_id is not None:
        row = db.get(StudentLifeInterest, interest_id)
        if row is not None and row.student_id != student.id:
            raise ApiError("无权访问该兴趣记录", code=4001, http_status=403)
    if row is None:
        row = db.scalar(
            select(StudentLifeInterest)
            .where(StudentLifeInterest.student_id == student.id)
            .order_by(StudentLifeInterest.id.desc())
            .limit(1)
        )
    if row is None:
        raise ApiError("未找到待跟进的兴趣记录", code=4001, http_status=404)
    return row


def mark_interest(db: Session, student: StudentInfo, interest_id: int | None, interested: bool) -> dict[str, Any]:
    row = _get_own_interest(db, student, interest_id)
    row.interested = 1 if interested else 0
    row.status = "interested" if interested else "not_interested"
    audit_write_or_raise(
        student.user_id,
        "student_life_interest",
        "StudentLifeInterest",
        {"interest_id": row.id, "interested": interested},
    )
    if not row.consultant_id:
        from services import psych_service

        consultant = psych_service.find_consultant(db, student)
        if consultant is not None:
            row.consultant_id = consultant.id
    db.add(row)
    db.commit()
    db.refresh(row)
    policy = db.get(OverseasStudyPolicy, row.matched_policy_id) if row.matched_policy_id else None
    return {
        "interest": interest_to_dict(db, row),
        "discount_policy": (policy.discount_policy if policy and policy.discount_policy else DEFAULT_DISCOUNT_POLICY),
        "policy": policy_to_dict(policy) if policy else None,
        "video": video_to_dict(_pick_video(db, row.country)) if _pick_video(db, row.country) else None,
    }


def recommend_for_country(db: Session, student: StudentInfo, interest_id: int | None, country: str) -> dict[str, Any]:
    row = _get_own_interest(db, student, interest_id)
    policy = _pick_policy(db, country, country)
    video = _pick_video(db, country)
    row.preferred_country = country
    row.country = country
    if policy is not None:
        row.matched_policy_id = policy.id
        row.country = policy.country
    row.status = "recommended"
    db.add(row)
    handover = None
    try:
        from services import psych_service

        handover = psych_service.open_handover(
            db,
            student,
            source_type="life_interest",
            reason=f"学生对{country}的升学/留学政策感兴趣，需要顾问做个性化方案",
            detail=f"关键词：{row.keyword}；偏好国家：{country}",
            operator_id=student.user_id,
        )
        row.status = "handover"
    except Exception:  # noqa: BLE001
        logger.exception("life interest handover failed")
    db.commit()
    db.refresh(row)
    return {
        "interest": interest_to_dict(db, row),
        "policy": policy_to_dict(policy) if policy else None,
        "video": video_to_dict(video) if video else None,
        "discount_policy": (policy.discount_policy if policy and policy.discount_policy else DEFAULT_DISCOUNT_POLICY),
        "handover": handover,
    }
