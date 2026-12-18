"""透明收费与服务标准化：服务目录 / 合同 / 费用明细 / 满意度 / 质量指标看板。"""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from deps import AuthUser, accessible_student_ids, require_own_student, require_student_access, resolve_student
from exceptions import ApiError
from models import (
    ServiceCatalog,
    StudentAccessLog,
    StudentApplicationTask,
    StudentAuthenticityCheck,
    StudentChargeItem,
    StudentDocument,
    StudentInfo,
    StudentMaterial,
    StudentOffer,
    StudentSatisfaction,
    StudentServiceContract,
    StudentStageDeliverable,
)
from services.workspace_service import (
    _access,
    _notify,
    _notify_staff_team,
    _operation,
    _parse_date,
    _parse_dt,
    _require_staff_user,
    _student_user_id,
)
from utils import now, to_iso

CONTRACT_STATUS = {"draft": "草稿", "pending_student": "待学生确认", "active": "生效中", "completed": "已完成", "cancelled": "已取消"}
PAYMENT_STATUS = {"unpaid": "未支付", "partial": "部分支付", "paid": "已支付", "refunded": "已退款"}
CHARGE_TYPES = {"service": "服务费", "third_party": "第三方费用", "extra": "额外收费"}
CHARGE_STATUS = {
    "pending": "待处理", "notified": "已告知待确认", "confirmed": "学生已确认",
    "paid": "已支付", "cancelled": "已取消",
}
SURVEY_TYPES = {"service": "服务满意度", "consultant": "顾问服务", "document": "文书服务", "other": "其他"}


# ---------------- 服务目录 ----------------
def service_to_dict(row: ServiceCatalog) -> dict:
    return {
        "id": row.id,
        "service_code": row.service_code,
        "name": row.name,
        "category": row.category,
        "description": row.description,
        "deliverables": row.deliverables,
        "quantity_limit": row.quantity_limit,
        "revision_limit": row.revision_limit,
        "third_party_fee_note": row.third_party_fee_note,
        "refund_policy": row.refund_policy,
        "acceptance_criteria": row.acceptance_criteria,
        "service_period": row.service_period,
        "unit_price": float(row.unit_price) if row.unit_price is not None else 0,
        "active": bool(row.active),
        "create_time": to_iso(row.create_time),
        "update_time": to_iso(row.update_time),
    }


def list_services(db: Session, include_inactive: bool = False) -> dict:
    q = select(ServiceCatalog)
    if not include_inactive:
        q = q.where(ServiceCatalog.active == 1)
    rows = db.scalars(q.order_by(ServiceCatalog.category, ServiceCatalog.id)).all()
    return {"items": [service_to_dict(r) for r in rows]}


def create_service(db: Session, user: AuthUser, data: dict) -> dict:
    _require_staff_user(user)
    code = str(data.get("service_code") or "").strip()
    name = str(data.get("name") or "").strip()
    if not code or not name:
        raise ApiError("缺少服务编码或名称", code=4001, http_status=400)
    if db.scalar(select(ServiceCatalog).where(ServiceCatalog.service_code == code)):
        raise ApiError("服务编码已存在", code=4001, http_status=400)
    row = ServiceCatalog(
        service_code=code, name=name, category=str(data.get("category") or "planning"),
        description=data.get("description"), deliverables=data.get("deliverables"),
        quantity_limit=data.get("quantity_limit"), revision_limit=data.get("revision_limit"),
        third_party_fee_note=data.get("third_party_fee_note"), refund_policy=data.get("refund_policy"),
        acceptance_criteria=data.get("acceptance_criteria"), service_period=data.get("service_period"),
        unit_price=float(data.get("unit_price") or 0), active=1, created_by=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"service": service_to_dict(row)}


def update_service(db: Session, user: AuthUser, service_id: int, data: dict) -> dict:
    _require_staff_user(user)
    row = db.get(ServiceCatalog, service_id)
    if row is None:
        raise ApiError("服务目录不存在", code=4001, http_status=404)
    for field in ["name", "category", "description", "deliverables", "quantity_limit", "revision_limit",
                  "third_party_fee_note", "refund_policy", "acceptance_criteria", "service_period"]:
        if field in data:
            setattr(row, field, data[field])
    if "unit_price" in data:
        row.unit_price = float(data["unit_price"] or 0)
    if "active" in data:
        row.active = int(bool(data["active"]))
    db.commit()
    db.refresh(row)
    return {"service": service_to_dict(row)}


# ---------------- 合同 ----------------
def contract_to_dict(row: StudentServiceContract) -> dict:
    return {
        "id": row.id,
        "student_id": row.student_id,
        "service_id": row.service_id,
        "service_name": row.service_name,
        "contract_no": row.contract_no,
        "signed_at": to_iso(row.signed_at),
        "start_date": to_iso(row.start_date),
        "end_date": to_iso(row.end_date),
        "total_amount": float(row.total_amount) if row.total_amount is not None else 0,
        "discount_amount": float(row.discount_amount) if row.discount_amount is not None else 0,
        "final_amount": float(row.final_amount) if row.final_amount is not None else 0,
        "payment_status": row.payment_status,
        "payment_status_label": PAYMENT_STATUS.get(row.payment_status, row.payment_status),
        "status": row.status,
        "status_label": CONTRACT_STATUS.get(row.status, row.status),
        "contains": row.contains or [],
        "excludes": row.excludes or [],
        "extra_charge_rules": row.extra_charge_rules,
        "third_party_fee_note": row.third_party_fee_note,
        "refund_terms": row.refund_terms,
        "acceptance_criteria": row.acceptance_criteria,
        "student_confirmed": bool(row.student_confirmed),
        "confirmed_at": to_iso(row.confirmed_at),
        "notes": row.notes,
        "create_time": to_iso(row.create_time),
        "update_time": to_iso(row.update_time),
    }


def list_contracts(db: Session, user: AuthUser, student_id: int | None = None) -> dict:
    student = resolve_student(db, user, student_id)
    rows = db.scalars(select(StudentServiceContract).where(StudentServiceContract.student_id == student.id).order_by(StudentServiceContract.id.desc()).limit(100)).all()
    _access(db, user, student.id, "contracts.view", "student_service_contract")
    db.commit()
    return {"student_id": student.id, "items": [contract_to_dict(r) for r in rows]}


def create_contract(db: Session, user: AuthUser, data: dict) -> dict:
    _require_staff_user(user)
    student = resolve_student(db, user, data.get("student_id"))
    name = str(data.get("service_name") or "").strip()
    if not name:
        raise ApiError("缺服务名称", code=4001, http_status=400)
    total = float(data.get("total_amount") or 0)
    discount = float(data.get("discount_amount") or 0)
    final = data.get("final_amount")
    final = float(final) if final not in (None, "") else max(total - discount, 0)
    row = StudentServiceContract(
        student_id=student.id, service_id=data.get("service_id"), service_name=name,
        contract_no=data.get("contract_no") or f"QM{now().strftime('%Y%m%d%H%M%S')}{student.id}",
        signed_at=_parse_dt(data.get("signed_at")), start_date=_parse_date(data.get("start_date")),
        end_date=_parse_date(data.get("end_date")), total_amount=total, discount_amount=discount,
        final_amount=final, payment_status=str(data.get("payment_status") or "unpaid"),
        status=str(data.get("status") or "draft"), contains=data.get("contains"),
        excludes=data.get("excludes"), extra_charge_rules=data.get("extra_charge_rules"),
        third_party_fee_note=data.get("third_party_fee_note"), refund_terms=data.get("refund_terms"),
        acceptance_criteria=data.get("acceptance_criteria"), notes=data.get("notes"), created_by=user.id,
    )
    db.add(row)
    db.flush()
    _operation(db, user, student.id, "student_service_contract", row.id, "create", name)
    db.commit()
    db.refresh(row)
    return {"contract": contract_to_dict(row)}


def update_contract(db: Session, user: AuthUser, contract_id: int, data: dict) -> dict:
    _require_staff_user(user)
    row = db.get(StudentServiceContract, contract_id)
    if row is None:
        raise ApiError("合同不存在", code=4001, http_status=404)
    student = db.get(StudentInfo, row.student_id)
    require_student_access(db, user, student)
    for field in ["service_name", "service_id", "contract_no", "payment_status", "status", "contains", "excludes",
                  "extra_charge_rules", "third_party_fee_note", "refund_terms", "acceptance_criteria", "notes"]:
        if field in data:
            setattr(row, field, data[field])
    if "signed_at" in data:
        row.signed_at = _parse_dt(data.get("signed_at"))
    if "start_date" in data:
        row.start_date = _parse_date(data.get("start_date"))
    if "end_date" in data:
        row.end_date = _parse_date(data.get("end_date"))
    for field in ["total_amount", "discount_amount", "final_amount"]:
        if field in data:
            setattr(row, field, float(data[field] or 0))
    if any(k in data for k in ("total_amount", "discount_amount", "final_amount")) and "final_amount" not in data:
        row.final_amount = max(float(row.total_amount or 0) - float(row.discount_amount or 0), 0)
    _operation(db, user, row.student_id, "student_service_contract", row.id, "update")
    db.commit()
    db.refresh(row)
    return {"contract": contract_to_dict(row)}


def confirm_contract(db: Session, user: AuthUser, contract_id: int) -> dict:
    row = db.get(StudentServiceContract, contract_id)
    if row is None:
        raise ApiError("合同不存在", code=4001, http_status=404)
    student = require_own_student(db, user) if user.is_student else None
    if student is None or student.id != row.student_id:
        raise ApiError("仅学生本人可确认合同", code=4001, http_status=403)
    row.student_confirmed = 1
    row.confirmed_at = now()
    row.signed_by_student = user.id
    row.status = "active"
    row.signed_at = row.signed_at or now()
    _operation(db, user, row.student_id, "student_service_contract", row.id, "confirm")
    student_info = db.get(StudentInfo, row.student_id)
    _notify_staff_team(db, student_info, "学生已确认服务合同", f"{row.service_name} 合同已确认", exclude_user_id=user.id)
    db.commit()
    db.refresh(row)
    return {"contract": contract_to_dict(row)}


# ---------------- 费用明细 ----------------
def charge_to_dict(row: StudentChargeItem) -> dict:
    return {
        "id": row.id,
        "student_id": row.student_id,
        "contract_id": row.contract_id,
        "item_name": row.item_name,
        "charge_type": row.charge_type,
        "charge_type_label": CHARGE_TYPES.get(row.charge_type, row.charge_type),
        "amount": float(row.amount) if row.amount is not None else 0,
        "trigger_condition": row.trigger_condition,
        "notified_before_charge": bool(row.notified_before_charge),
        "notified_at": to_iso(row.notified_at),
        "student_ack": bool(row.student_ack),
        "acked_at": to_iso(row.acked_at),
        "status": row.status,
        "status_label": CHARGE_STATUS.get(row.status, row.status),
        "evidence_url": row.evidence_url,
        "note": row.note,
        "create_time": to_iso(row.create_time),
        "update_time": to_iso(row.update_time),
    }


def list_charges(db: Session, user: AuthUser, student_id: int | None = None) -> dict:
    student = resolve_student(db, user, student_id)
    rows = db.scalars(select(StudentChargeItem).where(StudentChargeItem.student_id == student.id).order_by(StudentChargeItem.id.desc()).limit(200)).all()
    _access(db, user, student.id, "charges.view", "student_charge_item")
    db.commit()
    return {"student_id": student.id, "items": [charge_to_dict(r) for r in rows]}


def create_charge(db: Session, user: AuthUser, data: dict) -> dict:
    _require_staff_user(user)
    student = resolve_student(db, user, data.get("student_id"))
    name = str(data.get("item_name") or "").strip()
    if not name:
        raise ApiError("缺费用项名称", code=4001, http_status=400)
    ctype = str(data.get("charge_type") or "service")
    if ctype not in CHARGE_TYPES:
        raise ApiError("费用类型不合法", code=4001, http_status=400)
    amount = float(data.get("amount") or 0)
    row = StudentChargeItem(
        student_id=student.id, contract_id=data.get("contract_id"), item_name=name,
        charge_type=ctype, amount=amount, trigger_condition=data.get("trigger_condition"),
        status="pending", evidence_url=data.get("evidence_url"), note=data.get("note"), created_by=user.id,
    )
    if ctype == "extra":
        # 额外收费必须事前告知并经学生确认
        row.notified_before_charge = 1
        row.notified_at = now()
        row.status = "notified"
    db.add(row)
    db.flush()
    _operation(db, user, student.id, "student_charge_item", row.id, "create", f"{name} {amount}")
    sid = _student_user_id(db, student.id)
    if ctype == "extra":
        _notify(db, sid, "extra_charge", "有一项额外费用需要确认", f"{name}：{amount} 元。{row.trigger_condition or ''} 请确认是否同意后再支付。", related_id=row.id)
    else:
        _notify(db, sid, "charge_item", "新增费用明细", f"{name}：{amount} 元", related_id=row.id)
    db.commit()
    db.refresh(row)
    return {"charge": charge_to_dict(row)}


def update_charge(db: Session, user: AuthUser, charge_id: int, data: dict) -> dict:
    _require_staff_user(user)
    row = db.get(StudentChargeItem, charge_id)
    if row is None:
        raise ApiError("费用明细不存在", code=4001, http_status=404)
    student = db.get(StudentInfo, row.student_id)
    require_student_access(db, user, student)
    if "status" in data:
        status = str(data["status"])
        if status not in CHARGE_STATUS:
            raise ApiError("费用状态不合法", code=4001, http_status=400)
        if status == "paid" and row.charge_type == "extra" and not row.student_ack:
            raise ApiError("额外收费未经学生确认，不能标记已支付", code=4001, http_status=400)
        row.status = status
        if status == "notified":
            row.notified_before_charge = 1
            row.notified_at = row.notified_at or now()
    for field in ["item_name", "trigger_condition", "evidence_url", "note"]:
        if field in data:
            setattr(row, field, data[field])
    if "amount" in data:
        row.amount = float(data["amount"] or 0)
    _operation(db, user, row.student_id, "student_charge_item", row.id, "update", row.status)
    db.commit()
    db.refresh(row)
    return {"charge": charge_to_dict(row)}


def ack_charge(db: Session, user: AuthUser, charge_id: int) -> dict:
    row = db.get(StudentChargeItem, charge_id)
    if row is None:
        raise ApiError("费用明细不存在", code=4001, http_status=404)
    student = require_own_student(db, user) if user.is_student else None
    if student is None or student.id != row.student_id:
        raise ApiError("仅学生本人可确认费用", code=4001, http_status=403)
    if not row.notified_before_charge:
        raise ApiError("该费用尚未事前告知，无法确认", code=4001, http_status=400)
    row.student_ack = 1
    row.acked_at = now()
    row.status = "confirmed"
    _operation(db, user, row.student_id, "student_charge_item", row.id, "ack")
    db.commit()
    db.refresh(row)
    return {"charge": charge_to_dict(row)}


# ---------------- 满意度 ----------------
def satisfaction_to_dict(row: StudentSatisfaction) -> dict:
    return {
        "id": row.id, "student_id": row.student_id, "contract_id": row.contract_id,
        "score": row.score, "comment": row.comment,
        "survey_type": row.survey_type,
        "survey_type_label": SURVEY_TYPES.get(row.survey_type, row.survey_type),
        "create_time": to_iso(row.create_time),
    }


def create_satisfaction(db: Session, user: AuthUser, data: dict) -> dict:
    student = resolve_student(db, user, data.get("student_id"))
    if not (user.is_student and user.id == (db.get(StudentInfo, student.id).user_id if db.get(StudentInfo, student.id) else None) or user.is_manager):
        raise ApiError("仅学生本人或管理员可提交评价", code=4001, http_status=403)
    try:
        score = int(data.get("score") or 5)
    except (TypeError, ValueError):
        score = 5
    score = max(1, min(5, score))
    row = StudentSatisfaction(
        student_id=student.id, contract_id=data.get("contract_id"), score=score,
        comment=data.get("comment"), survey_type=str(data.get("survey_type") or "service"),
        created_by=user.id,
    )
    db.add(row)
    _operation(db, user, student.id, "student_satisfaction", None, "create", f"score={score}")
    sid = _student_user_id(db, student.id)
    if row.score <= 3 and sid:
        _notify(db, sid, "satisfaction_received", "感谢你的反馈", "我们会尽快跟进你反馈的问题。")
    db.commit()
    db.refresh(row)
    return {"satisfaction": satisfaction_to_dict(row)}


def list_satisfaction(db: Session, user: AuthUser, student_id: int | None = None) -> dict:
    student = resolve_student(db, user, student_id)
    rows = db.scalars(select(StudentSatisfaction).where(StudentSatisfaction.student_id == student.id).order_by(StudentSatisfaction.id.desc()).limit(100)).all()
    _access(db, user, student.id, "satisfaction.view", "student_satisfaction")
    db.commit()
    return {"student_id": student.id, "items": [satisfaction_to_dict(r) for r in rows]}


# ---------------- 费用总览 / 质量指标 ----------------
def fees_overview(db: Session, student_id: int) -> dict:
    """供档案聚合使用（内部调用，不做权限判断，调用方已做访问控制）。"""
    contracts = db.scalars(select(StudentServiceContract).where(StudentServiceContract.student_id == student_id).order_by(StudentServiceContract.id.desc())).all()
    charges = db.scalars(select(StudentChargeItem).where(StudentChargeItem.student_id == student_id).order_by(StudentChargeItem.id.desc())).all()
    sat_rows = db.scalars(select(StudentSatisfaction).where(StudentSatisfaction.student_id == student_id)).all()
    extra_pending = [c for c in charges if c.charge_type == "extra" and not c.student_ack and c.status != "cancelled"]
    return {
        "contracts": [contract_to_dict(c) for c in contracts],
        "charges": [charge_to_dict(c) for c in charges],
        "summary": {
            "contract_count": len(contracts),
            "contract_final_total": sum(float(c.final_amount or 0) for c in contracts),
            "charge_total": sum(float(c.amount or 0) for c in charges if c.status not in ("cancelled",)),
            "third_party_total": sum(float(c.amount or 0) for c in charges if c.charge_type == "third_party" and c.status not in ("cancelled",)),
            "extra_pending_ack": len(extra_pending),
            "unpaid_contracts": len([c for c in contracts if c.payment_status in ("unpaid", "partial")]),
            "avg_satisfaction": round(sum(s.score for s in sat_rows) / len(sat_rows), 2) if sat_rows else None,
        },
    }


def quality_metrics(db: Session, user: AuthUser, student_id: int | None = None) -> dict:
    """服务质量看板：任务准时率/材料问题率/进度更新及时率/满意度/交付完整度/合规问题率。"""
    _require_staff_user(user)
    if student_id is not None:
        ids = [resolve_student(db, user, student_id).id]
    elif user.is_manager or user.is_admin:
        ids = None
    else:
        ids = accessible_student_ids(db, user)

    def scoped(model: Any, *conds: Any):
        q = select(model)
        if ids is not None:
            q = q.where(model.student_id.in_(ids))
        for cond in conds:
            q = q.where(cond)
        return db.scalars(q).all()

    tasks = scoped(StudentApplicationTask)
    done_due = [t for t in tasks if t.status == "done" and t.due_at and t.completed_at]
    ontime = [t for t in done_due if t.completed_at <= t.due_at]
    materials = scoped(StudentMaterial, StudentMaterial.is_current == 1)
    documents = scoped(StudentDocument, StudentDocument.is_current == 1)
    deliverables = scoped(StudentStageDeliverable)
    sat = scoped(StudentSatisfaction)
    checks = scoped(StudentAuthenticityCheck)
    offers = scoped(StudentOffer)
    apps = [a for a in db.scalars(select(__import__("models").ApplicationProgress).where(
        (__import__("models").ApplicationProgress.student_id.in_(ids)) if ids is not None else True)).all()]
    overdue_apps = [a for a in apps if a.update_time and (__import__("utils").now() - a.update_time).days > (a.sla_days or 7) and a.stage not in ("offer_received", "visa_processing", "enrolled")]
    open_tasks = [t for t in tasks if t.status in ("todo", "in_progress")]
    overdue_tasks = [t for t in open_tasks if t.due_at and t.due_at < __import__("utils").now()]

    def rate(num: int, den: int) -> float | None:
        return round(num / den, 4) if den else None

    return {
        "scope": "all" if ids is None else ("student" if student_id is not None else "accessible"),
        "counts": {
            "tasks_total": len(tasks), "tasks_open": len(open_tasks), "tasks_overdue": len(overdue_tasks),
            "documents_current": len(documents), "offers_total": len(offers),
            "materials_current": len(materials), "deliverables_total": len(deliverables),
            "authenticity_checks": len(checks),
        },
        "kpis": {
            "task_on_time_rate": rate(len(ontime), len(done_due)),
            "material_issue_rate": rate(len([m for m in materials if m.verify_status == "issue"]), len(materials)),
            "progress_update_timeliness": rate(len(apps) - len(overdue_apps), len(apps)),
            "avg_satisfaction": round(sum(s.score for s in sat) / len(sat), 2) if sat else None,
            "delivery_completeness": rate(len([d for d in deliverables if d.accepted_by_student]), len(deliverables)),
            "compliance_issue_rate": rate(len([c for c in checks if c.status == "issue"]), len(checks)),
            "complaint_response_minutes": None,
        },
        "notes": {
            "task_on_time_rate": "已完成且有截止时间的任务中，完成时间不晚于截止时间的占比",
            "material_issue_rate": "当前版本材料中被标记疑点/待补充的占比",
            "progress_update_timeliness": "未超过 SLA 未更新天数的申请项目占比",
            "delivery_completeness": "阶段交付物中已获学生验收的占比",
            "compliance_issue_rate": "真实性审核中标记为存在疑点的占比",
        },
    }


def seed_fee_defaults(db: Session) -> dict:
    """默认服务目录种子（幂等：按 service_code 去重）。"""
    seeds = [
        ("qm_planning", "留学规划定位", "planning", "背景评估报告 + 选校方案（冲刺/匹配/保底）", "1 份选校方案", "3 轮修改", "官方申请费由学生直接向院校缴纳", "签约后 7 日内无理由可退；已交付规划报告后按比例退", "学生确认选校方案"),
        ("qm_document", "文书定制与修改", "document", "个人陈述/简历/推荐信每所院校 1 套", "按项目数量", "每篇 3 轮修改", "无", "按未交付文书比例退", "学生确认最终版本"),
        ("qm_application", "网申提交与跟进", "application", "网申代填/材料上传/进度同步/截止提醒", "本轮申请全部项目", "不适用", "各校申请费/语言成绩寄送费由学生承担", "按未提交项目比例退", "收到提交回执"),
        ("qm_visa", "签证指导", "visa", "签证材料清单/表格填写指导/模拟面签", "1 次", "2 轮补充", "签证费、体检费、公证费等第三方费用自理", "签证指导开始前可退 50%，开始后不退", "签证材料通过内部审核"),
        ("qm_predeparture", "行前与入学准备", "pre_departure", "行前清单/住宿与保险建议/报到指导", "1 份清单", "1 轮", "机票、住宿订金、保险费由学生/第三方收取", "行前指导开始后不退", "学生确认入学准备清单"),
    ]
    created = 0
    for code, name, cat, desc, qty, rev, tp, refund, acc in seeds:
        existing = db.scalar(select(ServiceCatalog).where(ServiceCatalog.service_code == code))
        if existing:
            continue
        db.add(ServiceCatalog(
            service_code=code, name=name, category=cat, description=desc, deliverables=desc,
            quantity_limit=qty, revision_limit=rev, third_party_fee_note=tp, refund_policy=refund,
            acceptance_criteria=acc, service_period="按合同约定", unit_price=0, active=1,
            provider=None if False else None,
        ) if False else ServiceCatalog(
            service_code=code, name=name, category=cat, description=desc, deliverables=desc,
            quantity_limit=qty, revision_limit=rev, third_party_fee_note=tp, refund_policy=refund,
            acceptance_criteria=acc, service_period="按合同约定", unit_price=0, active=1,
        ))
        created += 1
    if created:
        db.commit()
    return {"service_catalog_created": created}
