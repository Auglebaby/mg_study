"""学生中心（顾问工作台）聚合服务：学生详情、快速录入抽取（草稿）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import select

from backend.zenan_service.errors import NotFoundError, ValidationFailed
from backend.zenan_service.models import (
    CrmLead,
    CustomerProfile,
    CustomerSource,
    PotentialClaim,
    PotentialCustomerProfile,
    SysUser,
)
from backend.zenan_service.services.parsers import AUDIO_EXTENSIONS, SPREADSHEET_EXTENSIONS
from backend.zenan_service.services.profile_fields import (
    EDUCATION_LABELS,
    FIELD_LABELS,
    FIELD_ORDER,
)

# 快速录入支持的文件格式（批量表格走 batch，语音先转写）
QUICK_INTAKE_EXTENSIONS = {".txt", ".md", ".docx", ".pdf"}

FIELD_GROUPS: list[dict[str, Any]] = [
    {
        "title": "基础背景",
        "fields": ["name", "phone", "email", "gender", "age", "education", "school", "major", "gpa"],
    },
    {
        "title": "语言与准备",
        "fields": ["ielts", "toefl", "german_level", "language_scores"],
    },
    {
        "title": "意向与约束",
        "fields": [
            "intended_country",
            "intended_major",
            "intended_degree",
            "budget",
            "timeline",
            "location",
        ],
    },
    {
        "title": "需求与摘要",
        "fields": ["source_channel", "core_demand", "profile_summary"],
    },
]

_CHAT_SUGGESTIONS = [
    "这个学生适合哪些国家/产品？",
    "还缺哪些信息？",
    "下一步怎么跟进？",
]

VALUE_LABELS: dict[str, dict[str, str]] = {
    "gender": {"M": "男", "F": "女", "U": "未知"},
    "intended_degree": {"bachelor": "本科", "master": "硕士", "other": "其他"},
}
VALUE_OPTIONS: dict[str, list[str]] = {
    "intended_country": ["新加坡", "德国", "其他"],
    "german_level": ["A1", "A2", "B1", "B2", "C1", "C2"],
}


def _label(field_key: str) -> str:
    labels = FIELD_LABELS.get(field_key)
    return labels[0] if labels else field_key


def _iso(value: Any) -> Any:
    return value.isoformat(sep=" ", timespec="seconds") if hasattr(value, "isoformat") else value


def _extraction_value(fields: dict[str, Any], field_key: str) -> Any:
    raw = (fields or {}).get(field_key)
    if isinstance(raw, dict):
        return raw.get("value")
    return raw


def _is_empty(value: Any) -> bool:
    return value in (None, "", [], {})


class StudentService:
    def __init__(
        self,
        settings: Any,
        db: Any,
        source_service: Any,
        extraction_service: Any,
        evidence_service: Any,
        recommendation_service: Any,
        pool_service: Any,
    ) -> None:
        self.settings = settings
        self.db = db
        self.source_service = source_service
        self.extraction_service = extraction_service
        self.evidence_service = evidence_service
        self.recommendation_service = recommendation_service
        self.pool_service = pool_service

    # ------------------------------------------------------------------ meta
    def meta(self) -> dict[str, Any]:
        return {
            "fields": [
                {"field_key": key, "label": _label(key)} for key in FIELD_ORDER
            ],
            "field_order": list(FIELD_ORDER),
            "groups": FIELD_GROUPS,
            "education_levels": [
                {"value": value, "label": label}
                for value, label in EDUCATION_LABELS.items()
            ],
            "value_labels": VALUE_LABELS,
            "value_options": VALUE_OPTIONS,
            "quick_intake_extensions": sorted(QUICK_INTAKE_EXTENSIONS),
            "batch_extensions": sorted(SPREADSHEET_EXTENSIONS),
        }

    def _ensure_staff(self, operator_role: str) -> None:
        self.pool_service.ensure_staff_role(operator_role)

    def _operator_int(self, operator_id: Any) -> int:
        if isinstance(operator_id, bool) or operator_id is None:
            raise ValidationFailed("缺少参数 operator_id")
        try:
            value = int(operator_id)
        except (TypeError, ValueError):
            raise ValidationFailed("operator_id 必须是整数")
        if value <= 0:
            raise ValidationFailed("operator_id 必须是正整数")
        return value

    # ------------------------------------------------------------- roster
    def roster(
        self,
        *,
        operator_id: Any,
        operator_role: str,
        keyword: str = "",
        level: str = "",
        claim: str = "",
        limit: int = 200,
    ) -> dict[str, Any]:
        """左栏学生列表：潜在画像（星图/列表）+ 可见的正式学员。"""
        self._ensure_staff(operator_role)
        op_id = self._operator_int(operator_id)
        pool = self.pool_service.list_pool(
            operator_id=op_id,
            operator_role=operator_role,
            limit=max(1, min(int(limit or 200), 200)),
            offset=0,
        )
        items: list[dict[str, Any]] = []
        for it in pool.get("items") or []:
            items.append(
                {
                    "subject_type": "potential",
                    "subject_id": int(it["potential_id"]),
                    "name": it.get("customer_name"),
                    "contact_info": it.get("contact_info"),
                    "level": it.get("threshold_level"),
                    "level_label": it.get("level_label"),
                    "level_color": it.get("level_color"),
                    "level_description": it.get("level_description"),
                    "composite_score": it.get("composite_score"),
                    "claim_status": it.get("claim_status"),
                    "can_claim": bool(it.get("can_claim")),
                    "claim_block_reason": it.get("claim_block_reason"),
                    "claimed_by_employee_id": it.get("claimed_by_employee_id"),
                    "claimed_by_name": it.get("claimed_by_name"),
                    "lead_id": it.get("lead_id"),
                    "lead_status": it.get("lead_status"),
                    "formal_profile_id": it.get("formal_profile_id"),
                    "source_channel": it.get("source_channel"),
                }
            )

        with self.db.session() as session:
            if operator_role == "employee":
                formal_ids = session.execute(
                    select(CrmLead.customer_profile_id).where(
                        CrmLead.owner_employee_id == op_id,
                        CrmLead.is_merged == 0,
                        CrmLead.customer_profile_id.is_not(None),
                    )
                ).scalars().all()
                ids = sorted({int(x) for x in formal_ids if x})
                formal_rows = (
                    session.execute(
                        select(CustomerProfile).where(CustomerProfile.id.in_(ids))
                    ).scalars().all()
                    if ids
                    else []
                )
            elif operator_role == "team_leader":
                dept = session.execute(
                    select(SysUser.department).where(SysUser.id == op_id)
                ).scalar()
                staff = (
                    session.execute(
                        select(SysUser.id).where(SysUser.department == dept)
                    ).scalars().all()
                    if dept
                    else [op_id]
                )
                formal_ids = session.execute(
                    select(CrmLead.customer_profile_id).where(
                        CrmLead.owner_employee_id.in_(sorted({int(s) for s in staff})),
                        CrmLead.is_merged == 0,
                        CrmLead.customer_profile_id.is_not(None),
                    )
                ).scalars().all()
                ids = sorted({int(x) for x in formal_ids if x})
                formal_rows = (
                    session.execute(
                        select(CustomerProfile).where(CustomerProfile.id.in_(ids))
                    ).scalars().all()
                    if ids
                    else []
                )
            else:
                formal_rows = session.execute(
                    select(CustomerProfile).order_by(CustomerProfile.id.asc())
                ).scalars().all()
            formal_ids_set = [int(r.id) for r in formal_rows]
            formal_leads: dict[int, CrmLead] = {}
            if formal_ids_set:
                leads = session.execute(
                    select(CrmLead)
                    .where(
                        CrmLead.customer_profile_id.in_(formal_ids_set),
                        CrmLead.is_merged == 0,
                    )
                    .order_by(CrmLead.id.asc())
                ).scalars().all()
                for lead in leads:
                    formal_leads.setdefault(int(lead.customer_profile_id), lead)
            owner_ids = {
                int(lead.owner_employee_id)
                for lead in formal_leads.values()
                if lead.owner_employee_id
            }
            users = (
                session.execute(
                    select(SysUser).where(SysUser.id.in_(sorted(owner_ids)))
                ).scalars().all()
                if owner_ids
                else []
            )
            user_names = {
                int(u.id): ((u.real_name or "").strip() or (u.username or "").strip())
                for u in users
            }
            for row in formal_rows:
                lead = formal_leads.get(int(row.id))
                owner_id = int(lead.owner_employee_id) if lead and lead.owner_employee_id else None
                items.append(
                    {
                        "subject_type": "formal",
                        "subject_id": int(row.id),
                        "name": row.customer_name,
                        "contact_info": row.contact_info,
                        "level": "formal",
                        "level_label": "正式学员",
                        "level_color": "#2F6F8F",
                        "level_description": "已签约/正式学员档案",
                        "composite_score": None,
                        "claim_status": "formal",
                        "can_claim": False,
                        "claim_block_reason": None,
                        "claimed_by_employee_id": owner_id,
                        "claimed_by_name": user_names.get(owner_id) if owner_id else None,
                        "lead_id": int(lead.id) if lead else None,
                        "lead_status": lead.status if lead else None,
                        "formal_profile_id": int(row.id),
                        "source_channel": None,
                    }
                )

        kw = (keyword or "").strip().lower()
        filtered = items
        if kw:
            filtered = [
                it
                for it in filtered
                if kw in str(it.get("name") or "").lower()
                or kw in str(it.get("contact_info") or "").lower()
            ]
        if level:
            filtered = [it for it in filtered if it.get("level") == level]
        if claim == "available":
            filtered = [it for it in filtered if it.get("claim_status") == "available"]
        elif claim == "claimed":
            filtered = [it for it in filtered if it.get("claim_status") == "claimed"]
        elif claim == "mine":
            filtered = [
                it
                for it in filtered
                if it.get("claimed_by_employee_id") is not None
                and int(it.get("claimed_by_employee_id")) == op_id
            ]
        counts = {
            "total": len(items),
            "potential": sum(1 for it in items if it["subject_type"] == "potential"),
            "formal": sum(1 for it in items if it["subject_type"] == "formal"),
            "by_level": {
                lvl: sum(1 for it in items if it.get("level") == lvl)
                for lvl in ("high_intent", "intervene", "watch", "unreached")
            },
        }
        return {"total": len(filtered), "counts": counts, "items": filtered}

    # --------------------------------------------------------------- chat
    @staticmethod
    def _pct(value: Any) -> str:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return "—"
        if 0 < number <= 1:
            number *= 100
        return f"{number:.0f}%"

    def _chat_reply(self, student: dict[str, Any], message: str) -> str:
        name = student.get("name") or "该学生"
        level = student.get("level_label") or "—"
        rec = student.get("recommendation") or {}
        recs = rec.get("recommendations") or []
        fields = student.get("fields") or []
        missing = [f for f in fields if f.get("missing")]
        missing_labels = "、".join(str(f.get("label") or f.get("field_key")) for f in missing)
        question = (message or "").strip()
        text = question.lower()

        def best() -> list[dict[str, Any]]:
            return [r for r in recs if r.get("eligibility") in ("matched", "needs_info", "review")]

        if any(k in text for k in ("推荐", "国家", "产品", "专业", "适合", "匹配", "方案", "方向", "选什么")):
            items = best() or recs
            if not items:
                return (
                    f"{name} 目前还没有可推荐的产品线，原因是关键信息不足。"
                    f"还缺：{missing_labels or '暂无字段信息'}。建议先补齐这些信息，再重新研判。"
                )
            lines = [f"{name}（{level}）的产品适配结果："]
            for r in items[:4]:
                country = r.get("country") or "—"
                label = r.get("eligibility_label") or r.get("eligibility") or "—"
                lines.append(
                    f"· {r.get('product_line') or '—'}（{country}）— {label}，置信度 {self._pct(r.get('confidence'))}"
                )
                tracks = r.get("recommended_tracks") or []
                if tracks:
                    names = "、".join(str(t.get("track_name") or t.get("track_id")) for t in tracks[:3])
                    lines.append(f"  可选路径：{names}")
            if missing:
                lines.append(f"还缺：{missing_labels}，补齐后匹配会更准。")
            return "\n".join(lines)

        if any(k in text for k in ("缺", "补", "还差", "材料", "信息", "不完整")):
            if not missing:
                return f"{name} 的画像字段已经比较完整，暂无缺失字段。可以继续核对预算和语言成绩的真实性。"
            lines = [f"{name} 还缺 {len(missing)} 项信息：{missing_labels}。"]
            nq = rec.get("next_questions") or []
            if nq:
                lines.append("建议先问：")
                lines += [f"· {q}" for q in nq[:4]]
            lines.append("可以在学生卡上下方点击缺失字段补录（会走二次确认与审计）。")
            return "\n".join(lines)

        if any(k in text for k in ("跟进", "下一步", "沟通", "话术", "联系", "怎么问", "约")):
            lines = [f"关于 {name} 的下一步建议："]
            nq = rec.get("next_questions") or []
            for q in nq[:4]:
                lines.append(f"· 追问：{q}")
            if missing:
                lines.append(f"· 补录缺失信息：{missing_labels}")
            for r in (rec.get("recommendations") or [])[:2]:
                tracks = r.get("recommended_tracks") or []
                if tracks:
                    lines.append(
                        f"· 重点介绍：{r.get('product_line')} - "
                        + "、".join(str(t.get("track_name") or t.get("track_id")) for t in tracks[:2])
                    )
            if len(lines) == 1:
                lines.append("· 先向学生确认意向国家、预算和入学时间，再做一次完整研判。")
            return "\n".join(lines)

        if any(k in text for k in ("分数", "级别", "意向", "综合", "画像", "维度", "评估")):
            lines = [f"{name} 当前级别：{level}，综合评分 {student.get('composite_score') if student.get('composite_score') is not None else '—'}。"]
            if rec.get("portrait_confidence") is not None:
                lines.append(f"画像置信度：{self._pct(rec.get('portrait_confidence'))}。")
            dims = student.get("dimensions") or []
            scored = [d for d in dims if d.get("score") is not None]
            if scored:
                lines.append("主要维度：")
                for d in scored[:5]:
                    lines.append(
                        f"· {d.get('name') or d.get('key')}：{self._pct(d.get('score'))}（置信度 {self._pct(d.get('confidence'))}）"
                    )
            if missing:
                lines.append(f"待补字段：{missing_labels}。")
            return "\n".join(lines)

        if any(k in text for k in ("认领", "线索", "归属", "状态")):
            lines = [f"{name} 的认领/线索状态："]
            lines.append(f"· 认领状态：{student.get('claim_status') or '—'}")
            if student.get("claimed_by_name"):
                lines.append(f"· 认领人：{student.get('claimed_by_name')}")
            if student.get("lead_id"):
                lines.append(f"· 线索编号：#{student.get('lead_id')}（{student.get('lead_status') or '—'}）")
            else:
                lines.append("· 尚未转线索，可在学生卡顶部点「认领并转线索」。")
            return "\n".join(lines)

        # 默认：给出简要底稿
        lines = [f"我是紫南辅导员，正在基于 {name} 的学生档案回答。"]
        lines.append(f"当前级别：{level}；综合评分：{student.get('composite_score') if student.get('composite_score') is not None else '—'}。")
        items = best() or recs
        if items:
            top = items[0]
            lines.append(
                f"主推：{top.get('product_line')}（{top.get('country') or '—'}），"
                f"置信度 {self._pct(top.get('confidence'))}。"
            )
        if missing:
            lines.append(f"还缺：{missing_labels}。")
        lines.append("你可以问我：适合哪些国家/产品、还缺哪些信息、下一步怎么跟进。")
        return "\n".join(lines)

    def chat(
        self,
        subject_type: str,
        subject_id: Any,
        *,
        message: str,
        history: list[dict[str, Any]] | None = None,
        operator_id: Any,
        operator_role: str,
    ) -> dict[str, Any]:
        """顾问与紫南辅导员的对话：回答基于当前学生档案与推荐结果。"""
        self._ensure_staff(operator_role)
        op_id = self._operator_int(operator_id)
        text = (message or "").strip()
        if not text:
            raise ValidationFailed("请输入对话内容")
        data = self.get_student(
            subject_type,
            subject_id,
            operator_id=op_id,
            operator_role=operator_role,
        )
        student = data["student"]
        return {
            "student": {
                "subject_type": student.get("subject_type"),
                "subject_id": student.get("subject_id"),
                "name": student.get("name"),
            },
            "reply": self._chat_reply(student, text),
            "suggestions": list(_CHAT_SUGGESTIONS),
            "history_count": len(history or []),
        }

    # ------------------------------------------------------- quick intake
    def _extract_draft(
        self, source_id: int, *, operator_id: int, operator_role: str
    ) -> dict[str, Any]:
        self._ensure_staff(operator_role)
        data, text, segments, record = self.source_service.get_source_row_data(str(source_id))
        extraction = self.extraction_service.extract(
            text, segments, record, operator_id=str(operator_id)
        )
        # 只保存抽取草稿，确认通过写操作 `student.intake.confirm` 后才写证据与画像
        with self.db.session() as session:
            row = session.get(CustomerSource, int(source_id))
            if row is None:
                raise NotFoundError(f"来源记录不存在：source_id={source_id}")
            result = dict(row.parse_result or {})
            result["extraction"] = extraction
            row.parse_result = result
            session.commit()
        return self._draft_payload(data, extraction)

    def _draft_payload(self, data: dict[str, Any], extraction: dict[str, Any]) -> dict[str, Any]:
        fields = extraction.get("fields") or {}
        items = []
        for key in FIELD_ORDER:
            raw = fields.get(key)
            if isinstance(raw, dict):
                value = raw.get("value")
                status = raw.get("status")
                confidence = raw.get("confidence")
                if status == "missing":
                    value = None
            else:
                value = raw
                status = None if value is not None else "missing"
                confidence = None
            items.append(
                {
                    "field_key": key,
                    "label": _label(key),
                    "value": value,
                    "status": status,
                    "confidence": confidence,
                    "missing": _is_empty(value),
                }
            )
        raw_text = str(data.get("raw_content") or "")
        return {
            "source_id": int(data.get("id") or data.get("source_id")),
            "source_type": data.get("source_type"),
            "file_name": data.get("file_name"),
            "text_excerpt": raw_text[:1500],
            "fields": items,
            "missing_fields": extraction.get("missing_fields") or [],
            "ambiguous_fields": extraction.get("ambiguous_fields") or [],
            "warnings": extraction.get("warnings") or [],
            "needs_review": extraction.get("needs_review") or [],
            "meta": extraction.get("meta") or {},
        }

    def quick_intake_text(
        self,
        content: str,
        *,
        operator_id: Any,
        operator_role: str,
        source_channel: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_staff(operator_role)
        op_id = self._operator_int(operator_id)
        text = (content or "").strip()
        if not text:
            raise ValidationFailed("文本内容不能为空")
        extra_meta: dict[str, Any] = {"input_mode": "text"}
        if source_channel:
            extra_meta["source_channel"] = source_channel
        source = self.source_service.ingest_text(
            text, operator_id=str(op_id), extra_meta=extra_meta
        )
        return self._extract_draft(
            int(source["id"]), operator_id=op_id, operator_role=operator_role
        )

    def quick_intake_file(
        self,
        content: bytes,
        filename: str | None,
        *,
        operator_id: Any,
        operator_role: str,
        source_channel: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_staff(operator_role)
        op_id = self._operator_int(operator_id)
        if not content:
            raise ValidationFailed("文件内容为空")
        name = filename or ""
        ext = Path(name).suffix.lower()
        if ext in SPREADSHEET_EXTENSIONS:
            raise ValidationFailed(
                "表格文件请使用批量导入（管理台 → 更多工具 → 批量任务），一次可导入多名学生"
            )
        if ext in AUDIO_EXTENSIONS:
            raise ValidationFailed(
                "语音请先用浏览器语音输入转写为文字，或手工粘贴咨询内容后再录入"
            )
        if ext not in QUICK_INTAKE_EXTENSIONS:
            raise ValidationFailed(
                "快速录入支持：" + " / ".join(sorted(QUICK_INTAKE_EXTENSIONS))
            )
        extra_meta: dict[str, Any] = {"input_mode": "file"}
        if source_channel:
            extra_meta["source_channel"] = source_channel
        source = self.source_service.ingest_document(
            content,
            name,
            operator_id=str(op_id),
            extra_meta=extra_meta,
        )
        return self._extract_draft(
            int(source["id"]), operator_id=op_id, operator_role=operator_role
        )

    # ---------------------------------------------------------- student view
    def _can_edit(
        self, session: Any, subject_type: str, subject_id: int, operator_id: int, operator_role: str
    ) -> bool:
        if operator_role in ("admin", "manager"):
            return True
        if operator_role == "team_leader":
            if subject_type == "potential":
                return True
            lead = session.execute(
                select(CrmLead).where(CrmLead.customer_profile_id == int(subject_id))
            ).scalars().first()
            return lead is not None
        if operator_role == "employee":
            if subject_type == "potential":
                claim = session.execute(
                    select(PotentialClaim).where(
                        PotentialClaim.potential_id == int(subject_id),
                        PotentialClaim.employee_id == int(operator_id),
                        PotentialClaim.status == "claimed",
                    )
                ).scalars().first()
                return claim is not None
            leads = session.execute(
                select(CrmLead).where(
                    CrmLead.customer_profile_id == int(subject_id),
                    CrmLead.owner_employee_id == int(operator_id),
                )
            ).scalars().all()
            return bool(leads)
        return False

    def _base_potential(self, potential_id: int, operator_id: int, operator_role: str) -> dict[str, Any]:
        item = self.pool_service.get_pool_item(
            potential_id, operator_id=int(operator_id), operator_role=operator_role
        )
        claim = {
            "claim_status": item.get("claim_status"),
            "can_claim": bool(item.get("can_claim")),
            "claim_block_reason": item.get("claim_block_reason"),
            "claimed_by_employee_id": item.get("claimed_by_employee_id"),
            "claimed_by_name": item.get("claimed_by_name"),
            "claimed_via": item.get("claimed_via"),
            "claimed_at": _iso(item.get("claimed_at")),
            "lead_id": item.get("lead_id"),
            "lead_status": item.get("lead_status"),
        }
        return {
            "subject_type": "potential",
            "subject_id": int(item.get("potential_id") or potential_id),
            "name": item.get("customer_name"),
            "contact_info": item.get("contact_info"),
            "source_channel": item.get("source_channel"),
            "level": item.get("threshold_level"),
            "level_label": item.get("level_label"),
            "level_color": item.get("level_color"),
            "level_description": item.get("level_description"),
            "composite_score": item.get("composite_score"),
            "formal_profile_id": item.get("formal_profile_id"),
            "claim": claim,
            "can_claim": bool(item.get("can_claim")),
            "claimed_by_employee_id": item.get("claimed_by_employee_id"),
            "claimed_by_name": item.get("claimed_by_name"),
            "claimed_at": _iso(item.get("claimed_at")),
            "lead_id": item.get("lead_id"),
            "lead_status": item.get("lead_status"),
            "lead": item.get("lead"),
        }

    def _base_formal(self, session: Any, subject_id: int) -> dict[str, Any]:
        row = session.get(CustomerProfile, int(subject_id))
        if row is None:
            raise NotFoundError(f"正式画像不存在：id={subject_id}")
        lead = session.execute(
            select(CrmLead).where(CrmLead.customer_profile_id == int(subject_id))
        ).scalars().first()
        owner_name = None
        owner_id = None
        if lead is not None:
            owner_id = lead.owner_employee_id
            if owner_id:
                user = session.get(SysUser, int(owner_id))
                if user is not None:
                    owner_name = user.real_name or user.username
        lead_info = None
        if lead is not None:
            lead_info = {
                "lead_id": lead.id,
                "customer_name": lead.customer_name,
                "contact_info": lead.contact_info,
                "status": lead.status,
                "owner_employee_id": lead.owner_employee_id,
                "owner_name": owner_name,
                "source_channel": lead.source_channel,
            }
        return {
            "subject_type": "formal",
            "subject_id": int(row.id),
            "name": row.customer_name,
            "contact_info": row.contact_info,
            "source_channel": None,
            "level": "formal",
            "level_label": "正式学员",
            "level_color": "#2F6F8F",
            "level_description": "已签约/正式学员档案",
            "composite_score": None,
            "formal_profile_id": int(row.id),
            "claim": {
                "claim_status": "formal",
                "can_claim": False,
                "claim_block_reason": None,
                "claimed_by_employee_id": owner_id,
                "claimed_by_name": owner_name,
                "claimed_via": "formal_profile",
                "claimed_at": None,
                "lead_id": lead.id if lead is not None else None,
                "lead_status": lead.status if lead is not None else None,
            },
            "can_claim": False,
            "claimed_by_employee_id": owner_id,
            "claimed_by_name": owner_name,
            "claimed_at": None,
            "lead_id": lead.id if lead is not None else None,
            "lead_status": lead.status if lead is not None else None,
            "lead": lead_info,
        }

    def _evaluation_fields(self, evaluation: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
        raw_fields = evaluation.get("fields") or {}
        ordered_keys = list(FIELD_ORDER)
        for key in raw_fields:
            if key not in ordered_keys:
                ordered_keys.append(key)
        items = []
        missing: list[str] = []
        for key in ordered_keys:
            state = raw_fields.get(key) or {}
            value = state.get("value")
            labels = FIELD_LABELS.get(key)
            item = {
                "field_key": key,
                "label": labels[0] if labels else key,
                "value": value,
                "confidence": state.get("confidence"),
                "locked": bool(state.get("locked")),
                "needs_review": bool(state.get("needs_review")),
                "missing": _is_empty(value),
            }
            items.append(item)
            if _is_empty(value):
                missing.append(key)
        return items, missing

    def _merge_profile_fallback(
        self,
        subject_type: str,
        subject_id: int,
        base: dict[str, Any],
        fields: list[dict[str, Any]],
        missing: list[str],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """画像主体表本身已有的姓名/联系方式/来源，回填到字段视图。

        历史种子数据与导入数据往往只有画像表字段、没有 profile_evidence 明细，
        仅看证据会导致画像字段里姓名/手机号永远显示“待补”。这里只做展示层回填，
        不改动画像研判结果；正式学员的 background_info 中可直接映射的标准字段也一并回填。
        """
        fallback: dict[str, Any] = {}
        name = str(base.get("name") or "").strip()
        if name:
            fallback["name"] = name
        contact = str(base.get("contact_info") or "").strip()
        if contact:
            if "@" in contact:
                fallback["email"] = contact
            elif any(ch.isdigit() for ch in contact):
                fallback["phone"] = contact
        if base.get("source_channel"):
            fallback["source_channel"] = base.get("source_channel")
        if subject_type == "formal":
            with self.db.session() as session:
                row = session.get(CustomerProfile, int(subject_id))
                background = getattr(row, "background_info", None) if row is not None else None
            if isinstance(background, dict):
                for key, value in background.items():
                    if key in FIELD_ORDER and key not in fallback and not _is_empty(value):
                        fallback[key] = value
        if not fallback:
            return fields, missing
        missing_set = set(missing)
        for item in fields:
            key = item.get("field_key")
            if item.get("missing") and key in fallback and not _is_empty(fallback[key]):
                item["value"] = fallback[key]
                item["missing"] = False
                item["source"] = "profile"
                missing_set.discard(key)
        order = {key: index for index, key in enumerate(FIELD_ORDER)}
        ordered_missing = sorted(
            (key for key in missing_set),
            key=lambda key: (order.get(key, len(order)), key),
        )
        return fields, ordered_missing

    def get_student(
        self,
        subject_type: str,
        subject_id: Any,
        *,
        operator_id: Any,
        operator_role: str,
    ) -> dict[str, Any]:
        self._ensure_staff(operator_role)
        op_id = self._operator_int(operator_id)
        if subject_type not in ("potential", "formal"):
            raise ValidationFailed("subject_type 必须是 potential 或 formal")
        if isinstance(subject_id, bool) or subject_id is None:
            raise ValidationFailed("缺少参数 subject_id")
        try:
            sid = int(subject_id)
        except (TypeError, ValueError):
            raise ValidationFailed("subject_id 必须是整数")
        if sid <= 0:
            raise ValidationFailed("subject_id 必须是正整数")

        with self.db.session() as session:
            if subject_type == "potential":
                base = self._base_potential(sid, op_id, operator_role)
            else:
                base = self._base_formal(session, sid)
            can_edit = self._can_edit(session, subject_type, sid, op_id, operator_role)

        evaluation = self.evidence_service.evaluate_subject(
            subject_type, sid, record_snapshot=False
        )
        recommendation = self.recommendation_service.recommend(
            subject_type=subject_type,
            subject_id=sid,
            top_n=4,
            view="internal",
            include_not_matched=True,
            include_details=True,
            record_snapshot=False,
        )
        fields, missing = self._evaluation_fields(evaluation)
        fields, missing = self._merge_profile_fallback(subject_type, sid, base, fields, missing)
        dimensions = []
        for dim in evaluation.get("dimensions") or []:
            dimensions.append(
                {
                    "key": dim.get("key"),
                    "name": dim.get("name"),
                    "question": dim.get("question"),
                    "score": dim.get("score"),
                    "confidence": dim.get("confidence"),
                    "volatile": bool(dim.get("volatile")),
                    "conflict": bool(dim.get("conflict")),
                    "sources": dim.get("sources") or [],
                }
            )
        return {
            "student": {
                **base,
                "can_edit": can_edit,
                "fields": fields,
                "missing_fields": missing,
                "dimensions": dimensions,
                "portrait_confidence": evaluation.get("portrait_confidence"),
                "recommendation": {
                    "catalog_version": recommendation.get("catalog_version"),
                    "stage": recommendation.get("stage"),
                    "generated_at": recommendation.get("generated_at"),
                    "portrait_confidence": recommendation.get("portrait_confidence"),
                    "products_total": recommendation.get("products_total"),
                    "recommendations": recommendation.get("recommendations") or [],
                    "other_products": recommendation.get("other_products") or [],
                    "next_questions": recommendation.get("next_questions") or [],
                    "disclaimer": recommendation.get("disclaimer"),
                    "subject": recommendation.get("subject"),
                },
                "warnings": evaluation.get("warnings") or [],
            }
        }
