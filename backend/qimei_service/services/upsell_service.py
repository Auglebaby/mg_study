"""增值转化（M4-07）与老带新优惠。

- 推荐：基于学生画像（国家/专业/意向）+ 只读 course_project 推荐机构项目；
- 线索：需要学生同意，可退订；授权后由员工预览、确认，核实泽南 CRM 回执；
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

from clients import audit_write_or_raise, llm_invoke, notify_send
from services import zenan_crm as crm
from config import settings
from deps import AuthUser, require_own_student, require_student_access, accessible_student_ids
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
    "pending_push": "待员工确认",
    "pushed": "已推送CRM",
    "waiting_api": "待重新预览",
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
def _lock_consent(db: Session, student_id: int):
    # 同一学生的授权、退订、创建和重试使用统一锁顺序。无授权记录时也能串行化。
    db.scalar(select(StudentInfo.id).where(StudentInfo.id == student_id).with_for_update())
    return db.scalar(select(StudentUpsellConsent).filter_by(student_id=student_id)
                     .with_for_update().execution_options(populate_existing=True))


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
    row = _lock_consent(db, student.id)
    if row is None:
        row = StudentUpsellConsent(student_id=student.id, consent=0)
    row.consent = 1 if consent else 0
    if not consent:
        row.last_prompt_time = now()
    if contact_preference is not None:
        row.contact_preference = contact_preference
    db.add(row)
    db.flush()
    pending = db.scalars(
        select(StudentUpsellLead).where(
            StudentUpsellLead.student_id == student.id,
            StudentUpsellLead.status.in_(("pending_consent", "pending_push", "waiting_api", "push_failed")),
        ).order_by(StudentUpsellLead.id).with_for_update().execution_options(populate_existing=True)
    ).all()
    for lead in pending:
        lead.status = "pending_push" if consent else "opted_out"
        lead.push_response = None
    db.commit()
    out = consent_to_dict(db, student)
    out["pushed_leads"] = []  # 保留原字段，授权本身不会写 CRM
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


def recommend_projects(db,student,*,limit=3,current_degree=None,target_degree=None,stage=None,country=None,
                       ielts=None, intake=None, major=None):
    if ielts is not None and (type(ielts) not in (int,float) or not 0 <= ielts <= 9 or ielts*2 != int(ielts*2)):
        raise ApiError("请核对雅思分数", http_status=400)
    fields={"current_degree":current_degree,"target_degree":target_degree,"stage":stage,"country":country}
    missing=[k for k,v in fields.items() if not v or not v.strip()]
    items=[]
    if not missing:
        for c in db.scalars(select(CourseProject).where(CourseProject.status==1).order_by(CourseProject.id)):
            audience=c.target_audience or ""
            title=c.project_name or ""
            tags=set(str(tag) for tag in c.tags or [])
            if not (country in title or country in tags):
                continue
            if target_degree not in title and f"目标:{target_degree}" not in tags:
                continue
            if (current_degree not in audience or stage not in audience
                    or any(f"不招{v}" in audience for v in (current_degree,stage))):
                continue
            item=_course_to_dict(c,f"项目面向{current_degree}{stage}学生，目的地为{country}，目标为{target_degree}")
            # 只执行目录明示的条件，缺字段或矛盾时保留待核实状态。
            criteria = {}
            for tag in tags:
                key, sep, value = tag.replace("：",":").partition(":")
                if sep and value.strip() and key in ("最低雅思","入学季","本科专业"):
                    criteria.setdefault(key, set()).add(value.strip())
            pending = ["成绩要求","院校最终资格"]
            checked = []
            if "最低雅思" not in criteria:
                pending.append("语言要求")
            else:
                options = criteria["最低雅思"]
                try:
                    floor = float(next(iter(options)))
                except ValueError:
                    floor = -1
                if len(options)!=1 or not 0 <= floor <= 9 or floor*2 != int(floor*2):
                    pending.append("语言门槛待目录复核")
                elif ielts is None:
                    pending.append("雅思")
                elif ielts < floor:
                    continue
                else:
                    checked.append("雅思")
            mismatch = False
            for key,value in (("入学季",intake), ("本科专业",major)):
                if not value or key not in criteria:
                    pending.append(key)
                elif value not in criteria[key]:
                    mismatch = True
                else:
                    checked.append(key)
            if mismatch:
                continue
            item.update(pending_checks=pending, checked=checked,
                        criteria={k:sorted(v) for k,v in criteria.items()}, eligibility="pending_verification")
            items.append(item)
            if len(items)>=min(max(1,limit),10):
                break
    copy=("请补充当前学历、目标学历、完成阶段和目标国家。" if missing else
          "以下是待核实的升学规划选项，具体条件以院校要求为准。" if items else "当前目录没有符合这些条件的项目。")
    return {"student_id":student.id,"title":"升学规划","items":items,"missing":missing,
            "copy":copy,"consent":consent_to_dict(db,student)}


def lead_to_dict(db: Session, lead: StudentUpsellLead, *, viewer_is_staff: bool) -> dict[str, Any]:
    student = db.get(StudentInfo, lead.student_id)
    return {
        "id": lead.id,
        "student_id": lead.student_id,
        "student_name": _student_name(db, student) if student else "",
        "contact": mask_contact(_student_contact(db, student)) if student and viewer_is_staff else None,
        "interest_type": lead.interest_type,
        "intended_country": lead.intended_country,
        "note": lead.note,
        "source": lead.source,
        "status": lead.status,
        "status_label": LEAD_STATUS_LABELS.get(lead.status, lead.status),
        "zenan_lead_id": lead.zenan_lead_id,
        "push_response": LEAD_STATUS_LABELS.get(lead.status, ""),
        "create_time": lead.create_time.isoformat(sep=" ") if lead.create_time else None,
        "update_time": lead.update_time.isoformat(sep=" ") if lead.update_time else None,
    }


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
    if not user.is_student or student.user_id != user.id:
        raise ApiError("学生仅可登记本人意向。", http_status=403)
    consent = _lock_consent(db, student.id)
    intended_country = intended_country or student.abroad_country
    initial_status = "pending_push" if consent and consent.consent else "pending_consent"
    # 同一请求用一次性代号表示同一行，档案主键、授权记录和国家均不外发。
    subject = "profile-" + secrets.token_hex(6)
    owner_matches = student.user_id == user.id
    consent_matches = consent is not None and consent.student_id == student.id
    if not owner_matches or (consent and not consent_matches):
        raise ApiError("登记与授权归属不一致", http_status=403)
    audit_write_or_raise(
        user.id, "student_upsell_lead", "StudentUpsellLead",
        {"operation": "INSERT", "row_count": 1,
         "scope": "新增本人升学咨询登记，不更新任何旧记录，不写客户表，不发送通知",
         "key_generation": "主键由数据库自增，插入前无 target_id。profile 值是本次审计内的临时代号。",
         "ownership_check": {"operator_role": user.user_type, "matched": owner_matches,
                             "server_query": "student_info.user_id = authenticated_user.id",
                             "profile": subject, "client_can_specify_profile": False},
         "preconditions": {"method": "在同一事务内按该档案查询并锁定学生与联系授权行",
                           "profile": subject, "same_subject": consent_matches,
                           "contact_permission_valid": bool(consent_matches and consent.consent)},
         "status_rule": "联系许可有效则 pending_push 等待员工确认，否则 pending_consent 等待授权",
         "before": None, "after": {"profile": subject, "interest_type": interest_type,
                                  "has_country": bool(intended_country), "status": initial_status,
                                  "source": source, "private_note": "仅本地保存" if note else None}},
    )
    lead = StudentUpsellLead(
        student_id=student.id,
        interest_type=interest_type,
        intended_country=intended_country,
        note=note,
        source=source,
        status=initial_status,
    )
    db.add(lead)
    db.flush()
    push_result: dict[str, Any] | None = None
    if initial_status == "pending_push" and attempt_push:
        push_result = {"success": False, "status": "pending_push",
                       "message": "已登记，等待工作人员核对并确认提交 CRM。"}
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
    elif user.is_staff:
        # 仅在学生仍同意联系时提供营销工作列表。原退订记录不因重新授权而恢复。
        stmt = stmt.join(StudentUpsellConsent, StudentUpsellConsent.student_id == StudentUpsellLead.student_id).where(
            StudentUpsellConsent.consent == 1, StudentUpsellLead.status != "opted_out")
        if not user.is_manager:
            stmt = stmt.where(StudentUpsellLead.student_id.in_(accessible_student_ids(db, user)))
        if student_id is not None:
            stmt = stmt.where(StudentUpsellLead.student_id == student_id)
    else:
        raise ApiError("无权查看线索", http_status=403)
    if status:
        stmt = stmt.where(StudentUpsellLead.status == status)
    return [
        lead_to_dict(db, lead, viewer_is_staff=user.is_staff)
        for lead in db.scalars(stmt).all()
    ]


def _locked_lead(db, user, lead_id):
    if not user.is_staff or user.user_type != "employee" or user.role_code not in ("employee", "manager"):
        raise ApiError("需要由有权跟进的员工或经理登录操作。", http_status=403)
    sid = db.scalar(select(StudentUpsellLead.student_id).where(StudentUpsellLead.id == lead_id))
    if sid is None:
        raise ApiError("线索不存在", http_status=404)
    consent = _lock_consent(db, sid)
    student = db.get(StudentInfo, sid, populate_existing=True)
    if not student:
        raise ApiError("线索不可用", http_status=403)
    require_student_access(db, user, student)
    lead = db.scalar(select(StudentUpsellLead).filter_by(id=lead_id, student_id=sid)
                     .with_for_update().execution_options(populate_existing=True))
    if not lead or not consent or not consent.consent or lead.status == "opted_out":
        raise ApiError("学生未授权本次联系", http_status=403)
    return student, lead


def _crm_params(db, student, lead, user):
    account = db.get(SysUser, student.user_id, populate_existing=True)
    if not account or not (account.real_name or "").strip() or not (account.contact_info or "").strip():
        raise ApiError("学生缺少姓名或联系方式，请先补全档案。", http_status=409)
    return {"customer_name": account.real_name.strip(), "contact_info": account.contact_info.strip(),
            "owner_employee_id": user.id, "source_channel": "qimei_upsell",
            "intended_country": lead.intended_country, "intended_major": lead.interest_type,
            "remark": f"学生授权的升学咨询，登记编号 QIMEI-{lead.id}"}


def _finish_crm(db, lead, user, rid, data):
    status, message = "push_unknown", "结果待核实，只能查询原申请，请勿再次新建。"
    remote_id = None
    follow_id = None
    if data.get("status") in ("failed", "cancelled", "rejected"):
        status, message = "push_failed", "CRM 未执行，核对审计或申请状态后可重新预览。"
    elif data.get("status") == "pending_audit":
        message = "CRM 审计待复核，尚未确认入库。"
    elif data.get("status") == "executed":
        try:
            candidate = crm.executed_id(data, rid, lead.id, user.id)
        except ValueError:
            pass
        else:
            other = db.scalar(select(StudentUpsellLead.id).where(
                StudentUpsellLead.zenan_lead_id == candidate, StudentUpsellLead.id != lead.id))
            if data["target_table"] == "crm_follow_up":
                follow_id = data["result"]["follow_up_id"]
                status, remote_id = "pushed", candidate
                message = f"已在 CRM 档案 #{candidate} 追加跟进 #{follow_id}，原负责人和状态不变。"
            elif other is None:
                status, message, remote_id = "pushed", f"已核实 CRM 线索 #{candidate}", candidate
    lead.status, lead.zenan_lead_id = status, remote_id
    lead.push_response = json.dumps({"request_id": rid, "operator_id": user.id, "follow_up_id": follow_id})
    db.commit()
    return message


def manual_push_lead(db: Session, user: AuthUser, lead_id: int, *, session="", request_id=None, retain_demo_follow_up_for=None):
    student, lead = _locked_lead(db, user, lead_id)
    preview = None
    if lead.status == "pushed" and lead.zenan_lead_id:
        message = f"已推送 CRM #{lead.zenan_lead_id}，无需重复提交。"
    elif lead.status == "push_unknown":
        try:
            saved = json.loads(lead.push_response or "{}")
        except ValueError:
            saved = {}
        if not isinstance(saved, dict) or saved.get("operator_id") != user.id or not saved.get("request_id"):
            raise ApiError("请原操作人核实历史回执，已阻止重复推送。", http_status=409)
        rid = saved["request_id"]
        message = _finish_crm(db, lead, user, rid, crm.resolve(user, session, lead_id, rid))
    elif lead.status not in ("pending_push", "waiting_api", "push_failed"):
        raise ApiError("当前状态不允许推送。", http_status=409)
    elif not request_id:
        params = _crm_params(db, student, lead, user)
        preview = crm.preview(user, session, lead_id, params)
        message = "仅生成预览，请在工作台同一标签页打开 /api/qimei/upsell/crm 核实并确认。"
    else:
        params = _crm_params(db, student, lead, user)
        token, follow = crm.take_preview(user, session, lead_id, params, request_id, retain_demo_follow_up_for)
        # 发出前持久化核对凭据，进程中断也不会将不确定结果当成未发送。
        lead.status = "push_unknown"
        lead.push_response = json.dumps({"request_id": request_id, "operator_id": user.id})
        db.commit()
        student, lead = _locked_lead(db, user, lead_id)
        if (lead.status != "push_unknown" or json.loads(lead.push_response)["request_id"] != request_id
                or _crm_params(db, student, lead, user) != params):
            raise ApiError("线索已变化，请核实申请状态。", http_status=409)
        data = crm.resolve(user, session, lead_id, request_id, token, follow,
                           retain_demo=retain_demo_follow_up_for is not None)
        message = _finish_crm(db, lead, user, request_id, data)
    return {"lead": lead_to_dict(db, lead, viewer_is_staff=True), "preview": preview,
            "push_result": {"success": lead.status == "pushed", "status": lead.status,
                            "zenan_lead_id": lead.zenan_lead_id}, "message": message}


# ============================================================
# 老带新推荐与优惠
# ============================================================
def referral_program() -> dict[str, Any]:
    return {"rules":["受邀人自行同意关联账号，每个账号只能关联一次。","撤回或取消报名后保留历史，不发放奖励。"],
            "reward_type":"unconfirmed","reward_status":"none"}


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
    return {"id":r.id, "referral_code":r.referral_code, "status":r.status,
            "status_label":REFERRAL_STATUS_LABELS.get(r.status,r.status),
            "reward_status":"none" if r.reward_status=="none" else "review_required",
            "create_time":r.create_time.isoformat(), "program":referral_program()}


def create_referral(db,user,data):
    referrer=require_own_student(db,user)
    if any(v is not None for v in data.values()):
        raise ApiError("仅可生成邀请码，请勿代填他人个人信息",http_status=400)
    audit_write_or_raise(user.id,"student_referral","StudentReferral",{"action":"invite","student_id":referrer.id})
    row=StudentReferral(referrer_student_id=referrer.id,referral_code=_unique_code(db,"QM",12),
                        referee_name="待本人同意",reward_type="unconfirmed",
                        referrer_discount_percent=0,referee_discount_percent=0)
    db.add(row)
    db.commit()
    return referral_to_dict(db,row,viewer=user)


def respond_referral(db,user,code,consent):
    student=require_own_student(db,user)
    db.scalar(select(StudentInfo.id).where(StudentInfo.id==student.id).with_for_update())
    row=db.scalar(select(StudentReferral).filter_by(referral_code=code).with_for_update().execution_options(populate_existing=True))
    if not row or row.referrer_student_id==student.id or row.referee_student_id not in (None,student.id):
        raise ApiError("邀请码不可用",http_status=404)
    if consent is True:
        if row.referee_student_id==student.id and row.status in ("registered","enrolled"):
            return referral_to_dict(db,row,viewer=user)
        if row.status!="invited" or db.scalar(select(StudentReferral.id).filter_by(referee_student_id=student.id).with_for_update()):
            raise ApiError("邀请已失效或已关联",http_status=409)
    elif consent is not False or row.referee_student_id!=student.id:
        raise ApiError("需由受邀人明确选择同意或撤回",http_status=400)
    audit_write_or_raise(user.id,"student_referral","StudentReferral",{"id":row.id,"consent":consent})
    row.referee_student_id=student.id
    row.status="registered" if consent else "cancelled"
    db.commit()
    return referral_to_dict(db,row,viewer=user)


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
        stmt = stmt.where((StudentReferral.referrer_student_id == own.id)|(StudentReferral.referee_student_id==own.id))
    elif not (user.is_admin or user.is_manager):
        stmt=stmt.where(StudentReferral.referrer_student_id.in_(accessible_student_ids(db,user) or [-1]))
        if student_id is not None:
            stmt=stmt.where(StudentReferral.referrer_student_id==student_id)
    elif student_id is not None:
        stmt = stmt.where(StudentReferral.referrer_student_id == student_id)
    if status:
        stmt = stmt.where(StudentReferral.status == status)
    return [referral_to_dict(db, r, viewer=user) for r in db.scalars(stmt).all()]


def update_referral_status(
    db: Session, user: AuthUser, referral_id: int, data: dict[str, Any]
) -> dict[str, Any]:
    r = db.get(StudentReferral, referral_id, with_for_update=True,populate_existing=True)
    if r is None:
        raise ApiError("推荐记录不存在", code=4001, http_status=404)
    require_student_access(db,user,db.get(StudentInfo,r.referrer_student_id))
    target = data.get("status")
    if target not in ("registered", "enrolled", "cancelled"):
        raise ApiError("status 只能为 registered/enrolled/cancelled", code=4001, http_status=400)
    if r.status == target:
        out = referral_to_dict(db, r, viewer=user)
        out["program"] = referral_program()
        return out
    if (target=="registered" or r.status=="cancelled" or target=="enrolled" and
            (r.status!="registered" or not r.referee_student_id)):
        raise ApiError("需要受邀人本人同意，已撤回不可重新归因",http_status=409)
    audit_write_or_raise(
        user.id,
        "student_referral",
        "StudentReferral",
        {"referral_id": r.id, "from_status": r.status, "to_status": target},
    )
    r.status = target
    if target=="enrolled":
        r.enrolled_at=now()
    if r.reward_status != "none":
        r.reward_status="pending"
    db.add(r)
    db.commit()
    db.refresh(r)
    out = referral_to_dict(db, r, viewer=user)
    out["program"] = referral_program()
    return out
