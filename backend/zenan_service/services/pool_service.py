"""潜在客户池（M3-03 延伸）：列表、详情与认领状态（只读视图，认领写操作走写操作网关）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.zenan_service.errors import NotFoundError, ValidationFailed
from backend.zenan_service.models import (
    CrmLead,
    PotentialClaim,
    PotentialCustomerProfile,
    SysUser,
)
from backend.zenan_service.services.lead_dedupe import extract_phone

# 级别 → 展示元数据（颜色与前端图例一致）
LEVEL_META: dict[str, dict[str, str]] = {
    "high_intent": {"label": "高意向", "color": "#A23D2C", "description": "综合评分与行为信号最强，优先跟进"},
    "intervene": {"label": "可介入", "color": "#B8791B", "description": "有明确意向，适合顾问主动介入"},
    "watch": {"label": "待观察", "color": "#2F6F8F", "description": "信息尚不完整，保持观察"},
    "unreached": {"label": "未触达", "color": "#6B7A72", "description": "低分或待补充信息"},
}
LEVEL_ALIASES = {"high": "high_intent", "medium": "intervene", "low": "watch"}

# 维度键 → 中文名（与 profile_dimensions 对齐，便于前端直接展示）
DIMENSION_LABELS: dict[str, str] = {
    "budget": "预算充足度",
    "urgency": "时间紧迫度",
    "language": "语言能力",
    "willingness": "意向/意愿",
    "competitor_contact": "竞品接触/犹豫",
}

POOL_STAFF_ROLES = ("admin", "manager", "team_leader", "employee")


def level_key(value: Any) -> str:
    raw = str(value or "").strip()
    raw = LEVEL_ALIASES.get(raw, raw)
    return raw if raw in LEVEL_META else "unreached"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


class PoolService:
    """潜在客户池读取服务。"""

    def __init__(self, settings: Any, database: Any, evidence_service: Any = None) -> None:
        self.settings = settings
        self.db = database
        self.evidence_service = evidence_service

    # ------------------------------------------------------------------ 内部工具
    @staticmethod
    def _contact_key(value: Any) -> str:
        text = str(value or "").strip().lower()
        if not text:
            return ""
        phone = extract_phone(text)
        if phone:
            return f"phone:{phone}"
        if "@" in text:
            return f"email:{text}"
        return f"text:{text}"

    def _context(self, session: Session, potentials: list[PotentialCustomerProfile]) -> dict[str, Any]:
        claims = session.execute(select(PotentialClaim)).scalars().all()
        claim_by_pid = {int(item.potential_id): item for item in claims}

        formal_ids = sorted({int(p.formal_profile_id) for p in potentials if p.formal_profile_id})
        lead_by_formal: dict[int, CrmLead] = {}
        if formal_ids:
            leads = session.execute(
                select(CrmLead)
                .where(CrmLead.is_merged == 0)
                .where(CrmLead.customer_profile_id.in_(formal_ids))
                .order_by(CrmLead.id.asc())
            ).scalars().all()
            for lead in leads:
                lead_by_formal.setdefault(int(lead.customer_profile_id), lead)

        all_leads = session.execute(
            select(CrmLead).where(CrmLead.is_merged == 0).order_by(CrmLead.id.asc())
        ).scalars().all()
        lead_by_contact: dict[str, CrmLead] = {}
        for lead in all_leads:
            key = self._contact_key(lead.contact_info)
            if key:
                lead_by_contact.setdefault(key, lead)

        user_ids = {int(item.employee_id) for item in claims}
        for lead in all_leads:
            if lead.owner_employee_id:
                user_ids.add(int(lead.owner_employee_id))
        users = (
            session.execute(select(SysUser).where(SysUser.id.in_(sorted(user_ids)))).scalars().all()
            if user_ids
            else []
        )
        users_by_id = {int(user.id): user for user in users}
        return {
            "claim_by_pid": claim_by_pid,
            "lead_by_formal": lead_by_formal,
            "lead_by_contact": lead_by_contact,
            "users_by_id": users_by_id,
        }

    @staticmethod
    def _user_name(users_by_id: dict[int, SysUser], user_id: int | None) -> str | None:
        if not user_id:
            return None
        user = users_by_id.get(int(user_id))
        if user is None:
            return f"员工#{user_id}"
        return (user.real_name or "").strip() or (user.username or "").strip() or f"员工#{user.id}"

    def _decorate(
        self,
        potential: PotentialCustomerProfile,
        ctx: dict[str, Any],
        operator_id: int,
        operator_role: str,
    ) -> dict[str, Any]:
        pid = int(potential.id)
        threshold = level_key(potential.threshold_level)
        meta = LEVEL_META[threshold]
        claim = ctx["claim_by_pid"].get(pid)
        formal_lead = (
            ctx["lead_by_formal"].get(int(potential.formal_profile_id))
            if potential.formal_profile_id
            else None
        )
        contact_key = self._contact_key(potential.contact_info)
        duplicate_lead = ctx["lead_by_contact"].get(contact_key) if contact_key else None

        claimed_by_id: int | None = None
        claimed_by_name: str | None = None
        claimed_via: str | None = None
        claimed_at: str | None = None
        lead_id: int | None = None
        lead_status: str | None = None

        if claim is not None:
            claimed_by_id = int(claim.employee_id)
            claimed_by_name = self._user_name(ctx["users_by_id"], claimed_by_id)
            claimed_via = "claim"
            claimed_at = _iso(claim.create_time)
            lead_id = int(claim.lead_id) if claim.lead_id else None
        elif formal_lead is not None:
            claimed_by_id = int(formal_lead.owner_employee_id) if formal_lead.owner_employee_id else None
            claimed_by_name = self._user_name(ctx["users_by_id"], claimed_by_id)
            claimed_via = "lead"
            claimed_at = _iso(formal_lead.create_time)
            lead_id = int(formal_lead.id)
            lead_status = formal_lead.status

        # 认领后线索的状态/归属补充（claim 记录的 lead_id 可能不在 formal 映射里）
        if claim is not None and lead_id is not None:
            lead = ctx.get("lead_by_id", {}).get(lead_id)
            if lead is not None and lead_status is None:
                lead_status = lead.status
                if claimed_by_id is None and lead.owner_employee_id:
                    claimed_by_id = int(lead.owner_employee_id)
                    claimed_by_name = self._user_name(ctx["users_by_id"], claimed_by_id)

        name = (potential.customer_name or "").strip()
        contact = (potential.contact_info or "").strip()
        status = "available"
        reason: str | None = None
        if claimed_via is not None:
            status = "claimed"
            if claimed_by_id is not None and int(claimed_by_id) == int(operator_id):
                reason = "我已认领"
            else:
                reason = f"已被他人认领（{claimed_by_name or '未知顾问'}）"
        elif not name or not contact:
            status = "blocked"
            reason = "资料不完整：缺少姓名或联系方式"
        elif duplicate_lead is not None:
            status = "blocked"
            reason = f"线索池已有重复线索 #{int(duplicate_lead.id)}（同联系方式），请先查重/归并"
        if status == "blocked" and duplicate_lead is not None and claimed_via is None:
            lead_id = lead_id or int(duplicate_lead.id)
            lead_status = lead_status or duplicate_lead.status

        dimension_scores = potential.dimension_scores if isinstance(potential.dimension_scores, dict) else {}
        dimensions = [
            {
                "key": key,
                "label": DIMENSION_LABELS.get(key, key),
                "score": dimension_scores.get(key),
            }
            for key in ("budget", "urgency", "language", "willingness", "competitor_contact")
            if key in dimension_scores
        ]
        composite = potential.composite_score
        return {
            "potential_id": pid,
            "customer_name": potential.customer_name,
            "contact_info": potential.contact_info,
            "source_channel": potential.source_channel,
            "threshold_level": threshold,
            "level_label": meta["label"],
            "level_color": meta["color"],
            "level_description": meta["description"],
            "composite_score": float(composite) if composite is not None else None,
            "dimension_scores": dimension_scores,
            "dimensions": dimensions,
            "has_competitor_flag": bool(potential.has_competitor_flag),
            "formal_profile_id": int(potential.formal_profile_id) if potential.formal_profile_id else None,
            "create_time": _iso(potential.create_time),
            "claim_status": status,
            "can_claim": status == "available" and operator_role in POOL_STAFF_ROLES,
            "claim_block_reason": reason,
            "claimed_by_employee_id": claimed_by_id,
            "claimed_by_name": claimed_by_name,
            "claimed_via": claimed_via,
            "claimed_at": claimed_at,
            "lead_id": int(lead_id) if lead_id else None,
            "lead_status": lead_status,
        }

    @staticmethod
    def _users_for(ctx: dict[str, Any], session: Session, extra_ids: set[int]) -> None:
        missing = sorted(uid for uid in extra_ids if uid and uid not in ctx["users_by_id"])
        if not missing:
            return
        rows = session.execute(select(SysUser).where(SysUser.id.in_(missing))).scalars().all()
        for row in rows:
            ctx["users_by_id"][int(row.id)] = row

    def _context_full(self, session: Session, potentials: list[PotentialCustomerProfile]) -> dict[str, Any]:
        ctx = self._context(session, potentials)
        all_leads = session.execute(
            select(CrmLead).where(CrmLead.is_merged == 0).order_by(CrmLead.id.asc())
        ).scalars().all()
        ctx["lead_by_id"] = {int(lead.id): lead for lead in all_leads}
        # 补充 claim 记录指向的线索（可能在其它线索里）
        claim_lead_ids = {int(c.lead_id) for c in ctx["claim_by_pid"].values() if c.lead_id}
        extra_leads = [lid for lid in claim_lead_ids if lid not in ctx["lead_by_id"]]
        if extra_leads:
            rows = session.execute(
                select(CrmLead).where(CrmLead.id.in_(extra_leads))
            ).scalars().all()
            for row in rows:
                ctx["lead_by_id"][int(row.id)] = row
        extra_users: set[int] = set()
        for lead in ctx["lead_by_id"].values():
            if lead.owner_employee_id:
                extra_users.add(int(lead.owner_employee_id))
        for claim in ctx["claim_by_pid"].values():
            extra_users.add(int(claim.employee_id))
        self._users_for(ctx, session, extra_users)
        return ctx

    # ------------------------------------------------------------------ 对外方法
    def list_pool(
        self,
        *,
        operator_id: int,
        operator_role: str,
        level: str | None = None,
        keyword: str | None = None,
        claim_status: str | None = None,
        mine: bool = False,
        limit: int = 60,
        offset: int = 0,
    ) -> dict[str, Any]:
        limit = max(1, min(int(limit or 60), 200))
        offset = max(0, int(offset or 0))
        session = self.db.session()
        try:
            stmt = select(PotentialCustomerProfile)
            if level:
                stmt = stmt.where(PotentialCustomerProfile.threshold_level == level_key(level))
            kw = (keyword or "").strip()
            if kw:
                like = f"%{kw}%"
                stmt = stmt.where(
                    or_(
                        PotentialCustomerProfile.customer_name.like(like),
                        PotentialCustomerProfile.contact_info.like(like),
                    )
                )
            potentials = session.execute(
                stmt.order_by(PotentialCustomerProfile.id.asc())
            ).scalars().all()
            ctx = self._context_full(session, potentials)
            items = [
                self._decorate(item, ctx, operator_id, operator_role) for item in potentials
            ]

            counts = {key: 0 for key in LEVEL_META}
            for item in items:
                counts[item["threshold_level"]] = counts.get(item["threshold_level"], 0) + 1
            available_count = sum(1 for item in items if item["claim_status"] == "available")
            claimed_count = sum(1 for item in items if item["claim_status"] == "claimed")
            mine_count = sum(
                1
                for item in items
                if item["claimed_by_employee_id"] is not None
                and int(item["claimed_by_employee_id"]) == int(operator_id)
            )

            filtered = items
            if claim_status == "available":
                filtered = [item for item in filtered if item["claim_status"] == "available"]
            elif claim_status == "claimed":
                filtered = [item for item in filtered if item["claim_status"] == "claimed"]
            elif claim_status == "mine":
                filtered = [
                    item
                    for item in filtered
                    if item["claimed_by_employee_id"] is not None
                    and int(item["claimed_by_employee_id"]) == int(operator_id)
                ]
            elif claim_status == "blocked":
                filtered = [item for item in filtered if item["claim_status"] == "blocked"]
            if mine:
                filtered = [
                    item
                    for item in filtered
                    if item["claimed_by_employee_id"] is not None
                    and int(item["claimed_by_employee_id"]) == int(operator_id)
                ]

            total = len(filtered)
            page = filtered[offset : offset + limit]
            return {
                "total": total,
                "limit": limit,
                "offset": offset,
                "counts": {
                    "total": len(items),
                    "by_level": counts,
                    "available": available_count,
                    "claimed": claimed_count,
                    "mine": mine_count,
                },
                "levels": [
                    {
                        "level": key,
                        "label": meta["label"],
                        "color": meta["color"],
                        "description": meta["description"],
                        "count": counts.get(key, 0),
                    }
                    for key, meta in LEVEL_META.items()
                ],
                "items": page,
            }
        finally:
            session.close()

    def get_pool_item(
        self, potential_id: int, *, operator_id: int, operator_role: str
    ) -> dict[str, Any]:
        session = self.db.session()
        try:
            potential = session.execute(
                select(PotentialCustomerProfile).where(
                    PotentialCustomerProfile.id == int(potential_id)
                )
            ).scalars().first()
            if potential is None:
                raise NotFoundError(f"潜在客户不存在：potential_id={potential_id}")
            ctx = self._context_full(session, [potential])
            item = self._decorate(potential, ctx, operator_id, operator_role)
            fields: list[dict[str, Any]] = []
            if self.evidence_service is not None:
                evidence = self.evidence_service.list_evidence("potential", int(potential_id))
                seen: dict[str, dict[str, Any]] = {}
                for row in evidence.get("items", []):
                    seen[row["field_key"]] = {
                        "field_key": row["field_key"],
                        "value": row.get("value"),
                        "raw_value": row.get("raw_value"),
                        "source_type": row.get("source_type"),
                        "is_manual_lock": row.get("is_manual_lock"),
                    }
                fields = list(seen.values())
            lead = ctx["lead_by_id"].get(item["lead_id"]) if item.get("lead_id") else None
            item["fields"] = fields
            item["lead"] = (
                {
                    "lead_id": int(lead.id),
                    "customer_name": lead.customer_name,
                    "contact_info": lead.contact_info,
                    "status": lead.status,
                    "owner_employee_id": int(lead.owner_employee_id) if lead.owner_employee_id else None,
                    "owner_name": self._user_name(
                        ctx["users_by_id"],
                        int(lead.owner_employee_id) if lead.owner_employee_id else None,
                    ),
                    "source_channel": lead.source_channel,
                    "create_time": _iso(lead.create_time),
                }
                if lead is not None
                else None
            )
            return item
        finally:
            session.close()

    @staticmethod
    def ensure_staff_role(operator_role: str) -> None:
        if operator_role not in POOL_STAFF_ROLES:
            raise ValidationFailed(
                f"角色 {operator_role} 无权访问潜在客户池（仅顾问/主管/经理/管理员）"
            )
