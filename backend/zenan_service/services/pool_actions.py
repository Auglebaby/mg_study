"""潜在客户池认领写操作（potential.claim）：走写操作网关，预览→确认→审计→写入。"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.zenan_service.errors import NotFoundError, PermissionDenied, ValidationFailed
from backend.zenan_service.models import (
    CrmLead,
    PotentialClaim,
    PotentialCustomerProfile,
    ProfileEvidence,
)
from backend.zenan_service.services.crm_actions import CrmLeadCreateAction, _clean_str
from backend.zenan_service.services.lead_dedupe import find_duplicates
from backend.zenan_service.services.profile_fields import EDUCATION_LABELS
from backend.zenan_service.services.write_actions import (
    ActionContext,
    OperatorContext,
    PreviousOperation,
    WriteAction,
    WritePlan,
    build_changes,
)

COMPENSATE_ROLES = ("admin", "manager")


def _int_param(params: dict[str, Any], key: str, label: str) -> int:
    raw = params.get(key)
    if isinstance(raw, bool) or raw in (None, ""):
        raise ValidationFailed(f"缺少必填字段 {key}（{label}）")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValidationFailed(f"{key}（{label}）必须是整数")
    if value <= 0:
        raise ValidationFailed(f"{key}（{label}）必须是正整数")
    return value


class PotentialClaimAction(WriteAction):
    """潜在客户池认领：占用 potential_claim，并生成一条归属该顾问的 crm_lead。"""

    action_id = "potential.claim"
    module_name = "zenan"
    title = "认领潜在客户"
    description = (
        "从潜在客户池认领一位潜在学员：写入 potential_claim 认领记录，并在 crm_lead 新建一条属于认领顾问的线索。"
        "认领前会校验资料是否完整、是否已被认领、是否已有线索或重复线索；员工只能认领给自己，"
        "管理员/经理可指定认领顾问 owner_employee_id。属于写操作，需要用户确认并通过独立模型审计。"
    )
    target_table = "crm_lead"
    input_schema = {
        "type": "object",
        "properties": {
            "potential_id": {"type": "integer", "description": "潜在客户画像ID（potential_customer_profile.id）"},
            "owner_employee_id": {
                "type": "integer",
                "description": "认领顾问ID（sys_user.id，必须是状态正常的员工账号；员工只能填自己，默认自己）",
            },
        },
        "required": ["potential_id"],
        "additionalProperties": False,
    }

    @staticmethod
    def _load_potential(session: Session, potential_id: int) -> PotentialCustomerProfile:
        row = session.execute(
            select(PotentialCustomerProfile).where(PotentialCustomerProfile.id == potential_id)
        ).scalars().first()
        if row is None:
            raise NotFoundError(f"潜在客户不存在：potential_id={potential_id}")
        return row

    @staticmethod
    def _existing_claim(session: Session, potential_id: int) -> PotentialClaim | None:
        return session.execute(
            select(PotentialClaim).where(PotentialClaim.potential_id == potential_id)
        ).scalars().first()

    @staticmethod
    def _existing_lead(session: Session, potential: PotentialCustomerProfile) -> CrmLead | None:
        if not potential.formal_profile_id:
            return None
        return session.execute(
            select(CrmLead)
            .where(CrmLead.is_merged == 0)
            .where(CrmLead.customer_profile_id == int(potential.formal_profile_id))
            .order_by(CrmLead.id.asc())
        ).scalars().first()

    @staticmethod
    def _evidence_fields(session: Session, potential_id: int) -> dict[str, Any]:
        rows = session.execute(
            select(ProfileEvidence)
            .where(ProfileEvidence.subject_type == "potential")
            .where(ProfileEvidence.subject_id == int(potential_id))
            .where(ProfileEvidence.status == "active")
            .order_by(ProfileEvidence.id.asc())
        ).scalars().all()
        fields: dict[str, Any] = {}
        for row in rows:
            value = row.value_json
            if isinstance(value, dict) and "value" in value:
                value = value.get("value")
            if value not in (None, ""):
                fields[row.field_key] = value
            elif row.raw_value:
                fields[row.field_key] = row.raw_value
        return fields

    def build_plan(
        self,
        session: Session,
        params: dict[str, Any],
        operator: OperatorContext,
        ctx: ActionContext,
    ) -> WritePlan:
        params = dict(params or {})
        potential_id = _int_param(params, "potential_id", "潜在客户画像ID")
        potential = self._load_potential(session, potential_id)
        name = _clean_str(potential.customer_name, 64)
        if not name:
            raise ValidationFailed(f"潜在客户资料不完整（缺姓名）：potential_id={potential_id}")
        contact = _clean_str(potential.contact_info, 128)
        if not contact:
            raise ValidationFailed(f"潜在客户资料不完整（缺联系方式）：potential_id={potential_id}")

        claim = self._existing_claim(session, potential_id)
        if claim is not None:
            raise ValidationFailed(f"该潜在客户已被认领（认领记录 #{int(claim.id)}，员工ID {int(claim.employee_id)}）")
        linked_lead = self._existing_lead(session, potential)
        if linked_lead is not None:
            raise ValidationFailed(f"该潜在客户已在线索池中（线索 #{int(linked_lead.id)}），无需重复认领")

        duplicates = find_duplicates(session, name, contact)
        if duplicates.get("is_duplicate"):
            candidates = duplicates.get("candidates") or []
            first = candidates[0] if candidates else {}
            raise ValidationFailed(
                f"发现重复客户线索 #{first.get('lead_id')}（姓名+手机号重复），请先在线索池查重/归并后再认领"
            )
        contact_duplicate = CrmLeadCreateAction._contact_duplicate(session, contact)
        if contact_duplicate is not None:
            raise ValidationFailed(
                f"联系方式已存在于线索 #{int(contact_duplicate.id)}，请先在线索池查重/归并后再认领"
            )
        warnings: list[str] = []
        suspected = [
            item
            for item in (duplicates.get("candidates") or [])
            if item.get("match_level") != "exact"
        ]
        if suspected:
            ids = "、".join(f"#{item.get('lead_id')}" for item in suspected[:5])
            warnings.append(f"疑似重复客户线索：{ids}（请认领后人工核对）")

        raw_owner = params.get("owner_employee_id")
        if raw_owner in (None, ""):
            raw_owner = operator.operator_id
        owner_id, owner_label = CrmLeadCreateAction._resolve_owner(session, operator, raw_owner)

        evidence_fields = self._evidence_fields(session, potential_id)
        education_raw = _clean_str(evidence_fields.get("education"), 64)
        education_level = (
            _clean_str(EDUCATION_LABELS.get(education_raw, education_raw), 64) if education_raw else None
        )
        gender_raw = _clean_str(evidence_fields.get("gender"), 8)
        gender_map = {"男": "M", "女": "F", "M": "M", "F": "F"}
        gender = gender_map.get(gender_raw or "", "U")
        age_value: int | None = None
        age_raw = evidence_fields.get("age")
        if age_raw not in (None, ""):
            try:
                age_candidate = int(age_raw)
                if 10 <= age_candidate <= 70:
                    age_value = age_candidate
            except (TypeError, ValueError):
                age_value = None

        summary_bits = []
        for field_key, label in (
            ("school", "院校"),
            ("major", "专业"),
            ("intended_country", "意向国家/地区"),
            ("intended_major", "意向专业/项目"),
            ("core_demand", "核心诉求"),
        ):
            value = evidence_fields.get(field_key)
            if value not in (None, ""):
                summary_bits.append(f"{label}：{value}")
        remark_parts = [
            f"潜在客户池认领（potential_id={potential_id}，等级 {potential.threshold_level}）"
        ]
        if summary_bits:
            remark_parts.append("；".join(str(bit) for bit in summary_bits))
        remark = "；".join(remark_parts)[:500]
        background = (
            json.dumps(evidence_fields, ensure_ascii=False, default=str)
            if evidence_fields
            else None
        )
        after: dict[str, Any] = {
            "potential_id": potential_id,
            "customer_name": name,
            "contact_info": contact,
            "gender": gender,
            "age": age_value,
            "education_level": education_level,
            "intended_country": _clean_str(evidence_fields.get("intended_country"), 128),
            "intended_major": _clean_str(evidence_fields.get("intended_major"), 128),
            "background_info": background,
            "status": "new",
            "source_channel": potential.source_channel or "customer_agent",
            "owner_employee_id": owner_id,
            "customer_profile_id": int(potential.formal_profile_id)
            if potential.formal_profile_id
            else None,
            "remark": remark,
        }
        labels = {
            "customer_name": "客户姓名",
            "contact_info": "联系方式",
            "education_level": "学历背景",
            "intended_country": "意向国家/地区",
            "intended_major": "意向专业/项目",
            "owner_employee_id": "认领顾问",
            "status": "线索状态",
            "remark": "备注",
        }
        changes = build_changes(
            {
                "status": None,
                "owner_employee_id": None,
                "customer_name": None,
                "contact_info": None,
            },
            {
                "status": "new",
                "owner_employee_id": owner_id,
                "customer_name": name,
                "contact_info": contact,
            },
            labels,
        )
        # 只在 changes 里展示关键字段，避免把整段证据 JSON 塞进预览
        for item in changes:
            if item["field"] == "owner_employee_id":
                item["after"] = owner_label
        return WritePlan(
            action_id=self.action_id,
            module_name=self.module_name,
            target_table="crm_lead",
            target_id=None,
            target_label=f"{name}（潜在客户 #{potential_id}）",
            before={},
            after=after,
            changes=changes,
            summary=(
                f"认领潜在客户「{name}」（潜在客户 #{potential_id}，等级 {potential.threshold_level}），"
                f"跟进人设为「{owner_label}」，并在线索池新建线索（同联系方式已存在的线索已阻断）"
                + (f"；画像附注：{'；'.join(str(bit) for bit in summary_bits)}" if summary_bits else "")
            ),
            risk_level="medium",
            action_type="db_write",
            requires_reason=False,
            reversible=False,
            warnings=warnings,
            scope=[
                {
                    "table": "potential_claim",
                    "target_id": f"new:{potential_id}",
                    "purpose": "写入潜在客户认领记录（唯一占用）",
                },
                {
                    "table": "crm_lead",
                    "target_id": f"new:{name}",
                    "purpose": "为认领的潜在客户生成顾问跟进线索",
                },
            ],
            metadata={
                "action": "potential_claim",
                "potential_id": potential_id,
                "owner_employee_id": owner_id,
                "owner_name": owner_label,
                "request_id": ctx.request_id,
                "duplicates": duplicates.get("candidates") or [],
                "evidence_field_count": len(evidence_fields),
            },
        )

    def apply(self, session: Session, plan: WritePlan, operator: OperatorContext) -> dict[str, Any]:
        after = plan.after
        potential_id = int(after.get("potential_id"))
        lead = CrmLead(
            customer_name=after.get("customer_name") or "未命名客户",
            contact_info=after.get("contact_info"),
            gender=after.get("gender") or "U",
            age=after.get("age"),
            education_level=after.get("education_level"),
            intended_country=after.get("intended_country"),
            intended_major=after.get("intended_major"),
            background_info=after.get("background_info"),
            status="new",
            source_channel=after.get("source_channel"),
            owner_employee_id=int(after.get("owner_employee_id")),
            remark=after.get("remark"),
            customer_profile_id=after.get("customer_profile_id"),
            is_merged=0,
        )
        session.add(lead)
        session.flush()
        claim = PotentialClaim(
            potential_id=potential_id,
            employee_id=int(after.get("owner_employee_id")),
            lead_id=int(lead.id),
            status="claimed",
        )
        session.add(claim)
        session.flush()
        created_at = lead.create_time
        return {
            "potential_id": potential_id,
            "claim_id": int(claim.id),
            "lead_id": int(lead.id),
            "customer_name": lead.customer_name,
            "status": lead.status,
            "owner_employee_id": int(lead.owner_employee_id),
            "receipt_no": f"RL-{int(lead.id):06d}",
            "created_at": created_at.isoformat(timespec="seconds") if created_at else None,
        }

    def resolve_target_id(self, result: dict[str, Any]) -> Any:
        return result.get("lead_id")

    def build_compensate_plan(
        self,
        session: Session,
        original: PreviousOperation,
        operator: OperatorContext,
        ctx: ActionContext,
    ) -> WritePlan:
        if operator.operator_role not in COMPENSATE_ROLES:
            raise PermissionDenied("权限不足：只有管理员或经理可以执行补偿/回滚")
        raise ValidationFailed("认领操作不支持自动补偿，请人工处理认领记录与线索归属")
