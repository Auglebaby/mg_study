"""增值转化（M4-07）与老带新优惠。

- 推荐：基于学生画像（国家/专业/意向）+ 只读 course_project 推荐机构项目；
- 线索：需要学生同意，可退订；同意后尝试推送 zenan CRM 线索 API（接口未提供时本地留存，不伪造成功）；
- 老带新：生成推荐码与双方优惠码，被推荐人成功报名后发放优惠。
"""
from __future__ import annotations

import json
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from clients import audit_write_or_raise, llm_invoke, notify_send, push_lead_to_zenan
from config import settings
from deps import AuthUser
from exceptions import ApiError
from models import (
    CourseProject,
    StudentInfo,
    StudentReferral,
    StudentUpsellConsent,
    StudentUpsellLead,
    SysUser,
)
from utils import mask_contact, now

logger = logging.getLogger("qimei.upsell")

LEAD_STATUS_LABELS = {
    "pending_consent": "待学生同意",
    "pending_push": "待推送CRM",
    "pushed": "已推送CRM",
    "waiting_api": "等待CRM接口接入",
    "push_failed": "推送失败",
    "push_unknown": "推送结果待核实",
    "opted_out": "学生已退订",
}
REFERRAL_STATUS_LABELS = {
    "invited": "已邀请",
    "registered": "已注册",
    "enrolled": "已报名",
    "cancelled": "已取消",
}
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _student_name(db: Session, student: StudentInfo) -> str:
    user = db.get(SysUser, student.user_id)
    return user.real_name if user else f"学生{student.id}"


def _student_contact(db: Session, student: StudentInfo) -> str | None:
    user = db.get(SysUser, student.user_id)
    return getattr(user, "contact_info", None) if user else None


# ============================================================
# 同意与退订
# ============================================================
def _get_consent_row(db: Session, student_id: int) -> StudentUpsellConsent | None:
    return db.scalar(
        select(StudentUpsellConsent).where(StudentUpsellConsent.student_id == student_id)
    )


def consent_to_dict(db: Session, student: StudentInfo) -> dict[str, Any]:
    row = _get_consent_row(db, student.id)
    cooldown = timedelta(days=settings.upsell_prompt_cooldown_days)
    last_prompt = row.last_prompt_time if row else None
    can_prompt = True
    if row and not row.consent and last_prompt and now() - last_prompt < cooldown:
        can_prompt = False
    return {
        "student_id": student.id,
        "consent": bool(row.consent) if row else False,
        "contact_preference": row.contact_preference if row else None,
        "last_prompt_time": last_prompt.isoformat(sep=" ") if last_prompt else None,
        "can_prompt_now": can_prompt,
        "cooldown_days": settings.upsell_prompt_cooldown_days,
        "policy": "只有在学生明确同意后才会将线索推送给顾问；学生可随时退订，退订后不再推送。",
    }


def set_consent(
    db: Session, user: AuthUser, student: StudentInfo, *, consent: bool, contact_preference: str | None = None
) -> dict[str, Any]:
    audit_write_or_raise(
        user.id,
        "student_upsell_consent",
        "StudentUpsellConsent",
        {"student_id": student.id, "consent": consent, "contact_preference": contact_preference},
    )
    row = _get_consent_row(db, student.id)
    if row is None:
        row = StudentUpsellConsent(student_id=student.id, consent=0)
    row.consent = 1 if consent else 0
    if contact_preference is not None:
        row.contact_preference = contact_preference
    db.add(row)
    db.flush()
    pushed: list[dict[str, Any]] = []
    if consent:
        pending = db.scalars(
            select(StudentUpsellLead).where(
                StudentUpsellLead.student_id == student.id,
                StudentUpsellLead.status.in_(("pending_consent", "pending_push", "waiting_api", "push_failed")),
            ).order_by(StudentUpsellLead.id).with_for_update().execution_options(populate_existing=True)
        ).all()
        # 整批先审计，避免后续拒绝时此前的线索已经发出。
        for lead in pending:
            _audit_push(user, lead)
        for lead in pending:
            result = _push_lead(db, lead)
            pushed.append({"lead_id": lead.id, "status": lead.status, "message": result.get("message")})
    else:
        pending = db.scalars(
            select(StudentUpsellLead).where(
                StudentUpsellLead.student_id == student.id,
                StudentUpsellLead.status.in_(("pending_consent", "pending_push", "waiting_api", "push_failed")),
            )
        ).all()
        for lead in pending:
            lead.status = "opted_out"
            db.add(lead)
    db.commit()
    out = consent_to_dict(db, student)
    out["pushed_leads"] = pushed
    return out


# ============================================================
# 推荐（只读 course_project）
# ============================================================
def _course_to_dict(c: CourseProject, reason: str) -> dict[str, Any]:
    return {
        "id": c.id,
        "project_name": c.project_name,
        "category": c.category,
        "description": c.description,
        "target_audience": c.target_audience,
        "price": float(c.price) if c.price is not None else None,
        "duration": c.duration,
        "tags": c.tags if isinstance(c.tags, list) else [],
        "match_reason": reason,
    }


def recommend_projects(db: Session, student: StudentInfo, *, limit: int = 3) -> dict[str, Any]:
    courses = list(db.scalars(select(CourseProject).where(CourseProject.status == 1)).all())
    student_user = db.get(SysUser, student.user_id)
    interest_terms = [student.abroad_country or "", student.major or "", student.grade or ""]
    latest_lead = db.scalar(
        select(StudentUpsellLead)
        .where(StudentUpsellLead.student_id == student.id)
        .order_by(StudentUpsellLead.id.desc())
    )
    if latest_lead:
        interest_terms.extend([latest_lead.interest_type or "", latest_lead.intended_country or ""])
    interest_terms = [t for t in interest_terms if t]

    scored: list[tuple[int, CourseProject, list[str]]] = []
    for c in courses:
        haystack = " ".join(
            str(x or "")
            for x in (c.project_name, c.category, c.description, c.target_audience, c.duration)
        ) + " " + " ".join(str(t) for t in (c.tags or []))
        hits = [t for t in interest_terms if t and t in haystack]
        score = len(hits) * 2
        if student.abroad_country and student.abroad_country in (c.project_name + str(c.target_audience or "")):
            score += 3
        scored.append((score, c, hits))
    scored.sort(key=lambda x: (-x[0], x[1].id))
    picked = scored[:limit]
    items: list[dict[str, Any]] = []
    for score, c, hits in picked:
        if hits:
            reason = "与你的情况匹配：" + "、".join(dict.fromkeys(hits))
        else:
            reason = "机构当前可报名的项目"
        items.append(_course_to_dict(c, reason))

    fallback = (
        "结合你的院校/专业与意向，为你匹配以下项目："
        + "；".join(
            f"《{i['project_name']}》({i['duration'] or '时长待定'}，{i['price']}元)" for i in items
        )
        + "。以上为机构公开项目，报价与开班时间以顾问确认为准；是否了解由你决定，可随时退订。"
        if items
        else "暂未匹配到合适的项目，稍后会有顾问补充项目信息。"
    )
    llm = llm_invoke(
        "upsell_recommendation",
        prompt=(
            f"学生画像：国家={student.abroad_country}，专业={student.major}，年级={student.grade}。"
            f"可选项目：{json.dumps(items, ensure_ascii=False)}。请生成一段简短、不夸大、尊重学生选择的推荐文案。"
        ),
        fallback_text=fallback,
        allow_fallback=True,
    )
    return {
        "student_id": student.id,
        "items": items,
        "copy": llm.get("reply") or fallback,
        "consent": consent_to_dict(db, student),
    }


# ============================================================
# 线索
# ============================================================
def lead_to_dict(db: Session, lead: StudentUpsellLead, *, viewer_is_staff: bool) -> dict[str, Any]:
    student = db.get(StudentInfo, lead.student_id)
    return {
        "id": lead.id,
        "student_id": lead.student_id,
        "student_name": _student_name(db, student) if student else "",
        "contact": _student_contact(db, student) if student and viewer_is_staff else None,
        "interest_type": lead.interest_type,
        "intended_country": lead.intended_country,
        "note": lead.note,
        "source": lead.source,
        "status": lead.status,
        "status_label": LEAD_STATUS_LABELS.get(lead.status, lead.status),
        "zenan_lead_id": lead.zenan_lead_id,
        "push_response": lead.push_response,
        "create_time": lead.create_time.isoformat(sep=" ") if lead.create_time else None,
        "update_time": lead.update_time.isoformat(sep=" ") if lead.update_time else None,
    }


def _audit_push(user: AuthUser, lead: StudentUpsellLead) -> None:
    audit_write_or_raise(user.id, "student_upsell_lead", "StudentUpsellLead",
                         {"lead_id": lead.id, "student_id": lead.student_id, "action": "push"})


def _push_lead(db: Session, lead: StudentUpsellLead) -> dict[str, Any]:
    if lead.status == "pushed" and lead.zenan_lead_id:
        return {"success": True, "status": "pushed", "zenan_lead_id": lead.zenan_lead_id,
                "message": "已推送，无需重复提交。"}
    if lead.status in ("push_unknown", "pushed"):
        return {"success": False, "status": "push_unknown", "zenan_lead_id": None,
                "message": "上次推送结果待核实，已阻止重复提交。"}
    student = db.get(StudentInfo, lead.student_id)
    if student is None:
        raise ApiError("线索关联的学生不存在", code=4001, http_status=404)
    consent = _get_consent_row(db, student.id)
    if not consent or not consent.consent:
        lead.status = "pending_consent"
        lead.push_response = "学生尚未同意接收增值服务推荐，未推送"
        db.add(lead)
        return {"success": False, "status": "pending_consent", "message": lead.push_response}
    payload = {
        "source": "qimei_upsell",
        "local_lead_id": lead.id,
        "student_id": student.id,
        "student_name": _student_name(db, student),
        "contact": _student_contact(db, student),
        "interest_type": lead.interest_type,
        "intended_country": lead.intended_country,
        "note": lead.note,
        "contact_preference": consent.contact_preference,
    }
    result = push_lead_to_zenan(payload)
    if result["success"]:
        other = db.scalar(select(StudentUpsellLead.id).where(
            StudentUpsellLead.zenan_lead_id == result["zenan_lead_id"],
            StudentUpsellLead.id != lead.id,
        ))
        if other is not None:
            result = {"success": False, "status": "push_unknown", "zenan_lead_id": None,
                      "message": "CRM 回执与其他线索冲突，请先核对。"}
    lead.zenan_lead_id = result.get("zenan_lead_id")
    lead.status = result.get("status", "push_failed")
    lead.push_response = json.dumps(result, ensure_ascii=False)
    db.add(lead)
    db.flush()  # autoflush=False，同批后续线索也要能查到已使用的回执。
    return result


def create_lead(
    db: Session,
    user: AuthUser,
    student: StudentInfo,
    *,
    interest_type: str | None = None,
    intended_country: str | None = None,
    note: str | None = None,
    source: str = "page",
    attempt_push: bool = True,
) -> dict[str, Any]:
    interest_type = (interest_type or "升学规划").strip()
    audit_write_or_raise(
        user.id,
        "student_upsell_lead",
        "StudentUpsellLead",
        {"student_id": student.id, "interest_type": interest_type, "intended_country": intended_country},
    )
    lead = StudentUpsellLead(
        student_id=student.id,
        interest_type=interest_type,
        intended_country=intended_country or student.abroad_country,
        note=note,
        source=source,
        status="pending_consent",
    )
    db.add(lead)
    db.flush()
    consent = _get_consent_row(db, student.id)
    push_result: dict[str, Any] | None = None
    if consent and consent.consent:
        lead.status = "pending_push"
        if attempt_push:
            _audit_push(user, lead)
            push_result = _push_lead(db, lead)
    else:
        lead.status = "pending_consent"
    db.commit()
    db.refresh(lead)
    return {
        "lead": lead_to_dict(db, lead, viewer_is_staff=user.is_staff),
        "push_result": push_result,
        "consent_required": lead.status == "pending_consent",
        "message": (
            "学生尚未同意接收增值服务推荐，线索暂存待同意，不会推送给顾问。"
            if lead.status == "pending_consent"
            else (push_result or {}).get("message", "")
        ),
    }


def list_leads(
    db: Session, user: AuthUser, *, student_id: int | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    stmt = select(StudentUpsellLead).order_by(StudentUpsellLead.id.desc())
    if user.is_student:
        own = db.scalar(select(StudentInfo).where(StudentInfo.user_id == user.id))
        if own is None:
            raise ApiError("当前账号未关联学生档案", code=4001, http_status=403)
        if student_id is not None and student_id != own.id:
            raise ApiError("学生仅可访问本人数据", code=4001, http_status=403)
        stmt = stmt.where(StudentUpsellLead.student_id == own.id)
    elif student_id is not None:
        stmt = stmt.where(StudentUpsellLead.student_id == student_id)
    if status:
        stmt = stmt.where(StudentUpsellLead.status == status)
    return [
        lead_to_dict(db, lead, viewer_is_staff=user.is_staff)
        for lead in db.scalars(stmt).all()
    ]


def manual_push_lead(db: Session, user: AuthUser, lead_id: int) -> dict[str, Any]:
    lead = db.scalar(select(StudentUpsellLead).where(StudentUpsellLead.id == lead_id)
                     .with_for_update().execution_options(populate_existing=True))
    if lead is None:
        raise ApiError("线索不存在", code=4001, http_status=404)
    if lead.status not in ("pushed", "push_unknown"):
        _audit_push(user, lead)
    result = _push_lead(db, lead)
    db.commit()
    db.refresh(lead)
    return {
        "lead": lead_to_dict(db, lead, viewer_is_staff=True),
        "push_result": result,
        "message": result.get("message", ""),
    }


# ============================================================
# 老带新推荐与优惠
# ============================================================
def referral_program() -> dict[str, Any]:
    rp = settings.referral_referrer_percent
    np = settings.referral_referee_percent
    return {
        "referrer_discount_percent": rp,
        "referee_discount_percent": np,
        "rules": [
            f"推荐 1 名新同学成功报名，推荐人可享 {rp:g}% 课程优惠",
            f"被推荐的新同学可享 {np:g}% 课程优惠",
            "新同学完成报名后系统自动发放双方优惠码，报名时向顾问出示即可抵扣",
            "同一推荐不可重复计奖；已报名的推荐不可撤销",
        ],
        "reward_type": "discount",
    }


def _unique_code(db: Session, prefix: str, length: int = 8) -> str:
    for _ in range(20):
        candidate = prefix + "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))
        exists = db.scalar(
            select(StudentReferral.id).where(
                (StudentReferral.referral_code == candidate)
                | (StudentReferral.referrer_discount_code == candidate)
                | (StudentReferral.referee_discount_code == candidate)
            )
        )
        if not exists:
            return candidate
    raise ApiError("生成优惠码失败，请重试", code=5000, http_status=500)


def referral_to_dict(db: Session, r: StudentReferral, *, viewer: AuthUser) -> dict[str, Any]:
    ref_student = db.get(StudentInfo, r.referrer_student_id)
    ref_name = _student_name(db, ref_student) if ref_student else ""
    staff = viewer.is_staff
    return {
        "id": r.id,
        "referrer_student_id": r.referrer_student_id,
        "referrer_name": ref_name,
        "referral_code": r.referral_code,
        "referee_name": r.referee_name,
        "referee_contact": r.referee_contact if staff else mask_contact(r.referee_contact),
        "referee_student_id": r.referee_student_id,
        "status": r.status,
        "status_label": REFERRAL_STATUS_LABELS.get(r.status, r.status),
        "reward_type": r.reward_type,
        "referrer_discount_percent": float(r.referrer_discount_percent),
        "referee_discount_percent": float(r.referee_discount_percent),
        "referrer_discount_code": r.referrer_discount_code,
        "referee_discount_code": r.referee_discount_code,
        "reward_status": r.reward_status,
        "note": r.note,
        "enrolled_at": r.enrolled_at.isoformat(sep=" ") if r.enrolled_at else None,
        "rewarded_at": r.rewarded_at.isoformat(sep=" ") if r.rewarded_at else None,
        "create_time": r.create_time.isoformat(sep=" ") if r.create_time else None,
    }


def create_referral(db: Session, user: AuthUser, data: dict[str, Any]) -> dict[str, Any]:
    if user.is_student:
        mine = db.scalar(select(StudentInfo).where(StudentInfo.user_id == user.id))
        if mine is None:
            raise ApiError("当前账号未关联学生档案", code=4001, http_status=403)
        referrer = mine
        if data.get("referrer_discount_percent") is not None or data.get("referee_discount_percent") is not None:
            raise ApiError("学生不可自行设置优惠比例", code=4001, http_status=403)
    else:
        referrer_id = data.get("referrer_student_id")
        if referrer_id is None:
            raise ApiError("缺少 referrer_student_id", code=4001, http_status=400)
        referrer = db.get(StudentInfo, int(referrer_id))
        if referrer is None:
            raise ApiError("推荐人不存在", code=4001, http_status=404)
    referee_name = str(data.get("referee_name") or "").strip()
    if not referee_name:
        raise ApiError("referee_name 不能为空", code=4001, http_status=400)
    referee_contact = (data.get("referee_contact") or "").strip() or None
    rp = settings.referral_referrer_percent
    np = settings.referral_referee_percent
    if user.is_staff:
        if data.get("referrer_discount_percent") is not None:
            rp = float(data["referrer_discount_percent"])
        if data.get("referee_discount_percent") is not None:
            np = float(data["referee_discount_percent"])
    for pct in (rp, np):
        if not 0 <= pct <= 100:
            raise ApiError("优惠比例应在 0~100 之间", code=4001, http_status=400)
    audit_write_or_raise(
        user.id,
        "student_referral",
        "StudentReferral",
        {"referrer_student_id": referrer.id, "referee_name": referee_name, "referrer_percent": rp, "referee_percent": np},
    )
    r = StudentReferral(
        referrer_student_id=referrer.id,
        referral_code=_unique_code(db, "QM", 6),
        referee_name=referee_name,
        referee_contact=referee_contact,
        status="invited",
        reward_type="discount",
        referrer_discount_percent=rp,
        referee_discount_percent=np,
        referrer_discount_code=_unique_code(db, "R", 8),
        referee_discount_code=_unique_code(db, "N", 8),
        reward_status="none",
        note=data.get("note"),
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    out = referral_to_dict(db, r, viewer=user)
    out["program"] = referral_program()
    return out


def list_referrals(
    db: Session, user: AuthUser, *, status: str | None = None, student_id: int | None = None
) -> list[dict[str, Any]]:
    stmt = select(StudentReferral).order_by(StudentReferral.id.desc())
    if user.is_student:
        own = db.scalar(select(StudentInfo).where(StudentInfo.user_id == user.id))
        if own is None:
            raise ApiError("当前账号未关联学生档案", code=4001, http_status=403)
        if student_id is not None and student_id != own.id:
            raise ApiError("学生仅可访问本人数据", code=4001, http_status=403)
        stmt = stmt.where(StudentReferral.referrer_student_id == own.id)
    elif student_id is not None:
        stmt = stmt.where(StudentReferral.referrer_student_id == student_id)
    if status:
        stmt = stmt.where(StudentReferral.status == status)
    return [referral_to_dict(db, r, viewer=user) for r in db.scalars(stmt).all()]


def update_referral_status(
    db: Session, user: AuthUser, referral_id: int, data: dict[str, Any]
) -> dict[str, Any]:
    r = db.get(StudentReferral, referral_id)
    if r is None:
        raise ApiError("推荐记录不存在", code=4001, http_status=404)
    target = data.get("status")
    if target not in ("registered", "enrolled", "cancelled"):
        raise ApiError("status 只能为 registered/enrolled/cancelled", code=4001, http_status=400)
    if r.status == target:
        out = referral_to_dict(db, r, viewer=user)
        out["program"] = referral_program()
        return out
    if r.status == "enrolled":
        raise ApiError("该推荐已完成报名，不可再变更状态", code=4001, http_status=409)
    if target == "enrolled" and r.status == "cancelled":
        raise ApiError("已取消的推荐不可恢复为报名", code=4001, http_status=409)
    if target == "enrolled":
        referee_student_id = data.get("referee_student_id")
        if referee_student_id is not None:
            if db.get(StudentInfo, int(referee_student_id)) is None:
                raise ApiError("被推荐学生不存在", code=4001, http_status=404)
            r.referee_student_id = int(referee_student_id)
    audit_write_or_raise(
        user.id,
        "student_referral",
        "StudentReferral",
        {"referral_id": r.id, "from_status": r.status, "to_status": target},
    )
    r.status = target
    if target == "cancelled":
        r.reward_status = "none"
    if target == "enrolled":
        r.enrolled_at = now()
        r.reward_status = "issued"
        r.rewarded_at = now()
        # 通知推荐人（及其学生档案关联账号）
        ref_student = db.get(StudentInfo, r.referrer_student_id)
        notes: list[dict[str, Any]] = []
        if ref_student is not None:
            res = notify_send(
                db,
                user_id=ref_student.user_id,
                notification_type="referral_reward",
                title="老带新奖励已发放",
                content=(
                    f"你推荐的新同学“{r.referee_name}”已成功报名！你与新同学各享优惠："
                    f"推荐人 {float(r.referrer_discount_percent):g}%（优惠码 {r.referrer_discount_code}），"
                    f"新同学 {float(r.referee_discount_percent):g}%（优惠码 {r.referee_discount_code}）。"
                    "报名时向顾问出示优惠码即可使用。"
                ),
                target_url="/qimei/?view=upsell",
                channels=["system"],
                related_type="student_referral",
                related_id=r.id,
            )
            notes.append(res)
        if r.referee_student_id is not None:
            ref_new = db.get(StudentInfo, r.referee_student_id)
            if ref_new is not None:
                notes.append(
                    notify_send(
                        db,
                        user_id=ref_new.user_id,
                        notification_type="referral_referee_reward",
                        title="你收到一份老带新报名优惠",
                        content=(
                            f"欢迎加入！通过“{r.referral_code}”推荐报名成功，你可享 {float(r.referee_discount_percent):g}% "
                            f"课程优惠，优惠码：{r.referee_discount_code}，报名时向顾问出示即可。"
                        ),
                        target_url="/qimei/?view=upsell",
                        channels=["system"],
                        related_type="student_referral",
                        related_id=r.id,
                    )
                )
    if data.get("note") is not None:
        r.note = data["note"]
    db.add(r)
    db.commit()
    db.refresh(r)
    out = referral_to_dict(db, r, viewer=user)
    out["program"] = referral_program()
    return out
