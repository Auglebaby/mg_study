"""线索维度的适配产品推荐：把 crm_lead 解析到画像主体后复用 M1-04 推荐服务。

解析优先级（先看线索已关联的正式画像，再看联系方式对应的画像，最后用线索字段兜底）：
1. ``crm_lead.customer_profile_id`` → 正式画像（formal）；
2. 联系方式匹配潜在画像 ``potential_customer_profile``（已联立正式画像则用 formal）；
3. 联系方式匹配正式画像 ``customer_profile``；
4. 线索自身字段（``fields``）直接参与规则引擎推演。

可见性由 ``LeadService.get_lead`` 强制校验，推荐结果默认 external 视角，
不返回内部维度权重 / 缺失字段等原始画像信息。
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select

from backend.zenan_service.errors import NotFoundError
from backend.zenan_service.models import CrmLead, CustomerProfile
from backend.zenan_service.services.profile_evidence_service import (
    find_formal_by_contact,
    find_potential_by_contact,
)
from backend.zenan_service.services.profile_fields import EDUCATION_LABELS

_BACKGROUND_TO_FIELD = (
    "school",
    "major",
    "gpa",
    "gpa_scale",
    "ielts",
    "toefl",
    "german_level",
    "language_scores",
    "intended_degree",
    "budget",
    "timeline",
    "location",
    "core_demand",
    "profile_summary",
)


def _lead_fields(lead: CrmLead) -> dict[str, Any]:
    """把线索表字段整理成 M1-03 规则引擎可识别的标准字段。"""
    fields: dict[str, Any] = {}
    if lead.customer_name:
        fields["name"] = lead.customer_name
    contact = (lead.contact_info or "").strip()
    if contact:
        if "@" in contact:
            fields["email"] = contact
        else:
            fields["phone"] = contact
    if lead.gender and lead.gender != "U":
        fields["gender"] = lead.gender
    if lead.age is not None:
        fields["age"] = int(lead.age)
    if lead.education_level:
        fields["education"] = EDUCATION_LABELS.get(
            str(lead.education_level), str(lead.education_level)
        )
    if lead.intended_country:
        fields["intended_country"] = lead.intended_country
    if lead.intended_major:
        fields["intended_major"] = lead.intended_major
    if lead.source_channel:
        fields["source_channel"] = lead.source_channel

    raw_background = lead.background_info
    background: dict[str, Any] = {}
    if isinstance(raw_background, dict):
        background = raw_background
    elif isinstance(raw_background, str) and raw_background.strip():
        try:
            parsed = json.loads(raw_background)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            background = parsed
    for key in _BACKGROUND_TO_FIELD:
        value = background.get(key)
        if value in (None, "", [], {}):
            continue
        fields[key] = value
    return fields


def _resolve_subject(session, lead: CrmLead) -> tuple[str | None, int | None, str, dict[str, Any]]:
    """返回 (subject_type, subject_id, profile_source, fields)。"""
    if lead.customer_profile_id:
        formal = session.get(CustomerProfile, int(lead.customer_profile_id))
        if formal is not None:
            return "formal", int(formal.id), "lead_formal_profile", {}
    contact = (lead.contact_info or "").strip()
    if contact:
        potential = find_potential_by_contact(session, contact)
        if potential is not None:
            if potential.formal_profile_id:
                formal = session.get(CustomerProfile, int(potential.formal_profile_id))
                if formal is not None:
                    return (
                        "formal",
                        int(formal.id),
                        "potential_linked_formal",
                        {},
                    )
            return "potential", int(potential.id), "potential_profile", {}
        formal = find_formal_by_contact(session, contact)
        if formal is not None:
            return "formal", int(formal.id), "formal_profile", {}
    return None, None, "lead_fields", _lead_fields(lead)


def recommend_for_lead(
    lead_service: Any,
    evidence_service: Any,
    recommendation_service: Any,
    lead_id: int,
    *,
    operator_id: int,
    operator_role: str,
    top_n: int = 3,
    view: str = "external",
    product_lines: list[str] | None = None,
    include_not_matched: bool = False,
    record_snapshot: bool = False,
) -> dict[str, Any]:
    """按线索 ID 返回适配产品推荐（复用 M1-04 动态推荐）。"""
    # 可见性校验（不存在 / 越权直接抛错）
    lead_service.get_lead(lead_id, operator_id=operator_id, operator_role=operator_role)

    session = lead_service.db.session()
    try:
        lead = session.execute(select(CrmLead).where(CrmLead.id == int(lead_id))).scalars().first()
        if lead is None:
            raise NotFoundError(f"意向客户线索不存在：lead_id={int(lead_id)}")
        subject_type, subject_id, profile_source, fields = _resolve_subject(session, lead)
        lead_summary = {
            "lead_id": int(lead.id),
            "customer_name": lead.customer_name,
            "contact_info": lead.contact_info,
            "status": lead.status,
            "intended_country": lead.intended_country,
            "intended_major": lead.intended_major,
        }
    finally:
        session.close()

    recommendation = recommendation_service.recommend(
        subject_type=subject_type,
        subject_id=subject_id,
        fields=fields or None,
        source_type="agent_chat",
        top_n=top_n,
        view=view,
        product_lines=product_lines,
        include_not_matched=include_not_matched,
        record_snapshot=record_snapshot,
    )
    return {
        "lead_id": int(lead_id),
        "lead": lead_summary,
        "profile_source": profile_source,
        "subject": (
            {"subject_type": subject_type, "subject_id": subject_id}
            if subject_type is not None
            else None
        ),
        "recommendation": recommendation,
    }
