"""M3-12 示范 Action：crm_lead 线索状态流转（Owner: zenan，只写自己的表）。"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.zenan_service.errors import ConflictError, NotFoundError, PermissionDenied, ValidationFailed
from backend.zenan_service.models import CrmLead
from backend.zenan_service.services.write_actions import (
    ActionRegistry,
    ActionContext,
    OperatorContext,
    PreviousOperation,
    WriteAction,
    WritePlan,
    build_changes,
)

LEAD_STATUSES = ("new", "contacting", "qualified", "signed", "lost")
STATUS_LABELS = {
    "new": "新线索",
    "contacting": "跟进中",
    "qualified": "有意向",
    "signed": "已签约",
    "lost": "已流失",
}
STATE_FIELD_LABELS = {"status": "状态", "lost_reason": "流失原因"}
# 严格状态机：只能逐级推进，或从任何非终态进入 lost；signed/lost 为终态
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "new": {"contacting", "lost"},
    "contacting": {"qualified", "lost"},
    "qualified": {"signed", "lost"},
    "signed": set(),
    "lost": set(),
}
# 角色：admin / manager 可操作任意线索；employee 只能操作自己负责的线索；
# team_leader / student 不允许写 crm_lead。
CRM_WRITE_ROLES = ("admin", "manager", "employee")
COMPENSATE_ROLES = ("admin", "manager")


def _status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def _lead_label(lead: CrmLead) -> str:
    return f"客户「{lead.customer_name}」#{lead.id}"


class CrmLeadUpdateStatusAction(WriteAction):
    action_id = "crm.lead.update_status"
    module_name = "zenan"
    title = "更新意向客户状态"
    description = (
        "修改 crm_lead.status（new→contacting→qualified→signed，任一非终态可→lost）。"
        "属于写操作，只生成预览；必须用户确认且通过独立模型审计后才会写入。"
        "状态为 signed 或 lost 时为高风险，必须填写 reason；lost 还必须填写 lost_reason。"
    )
    target_table = "crm_lead"
    input_schema = {
        "type": "object",
        "properties": {
            "lead_id": {"type": "integer", "description": "crm_lead.id"},
            "target_status": {
                "type": "string",
                "enum": list(LEAD_STATUSES),
                "description": "目标状态：new/contacting/qualified/signed/lost",
            },
            "reason": {"type": "string", "description": "变更原因；目标为 signed/lost 时必填"},
            "lost_reason": {"type": "string", "description": "流失原因；目标为 lost 时必填"},
        },
        "required": ["lead_id", "target_status"],
        "additionalProperties": False,
    }

    def _load_lead(self, session: Session, lead_id: Any) -> CrmLead:
        if isinstance(lead_id, bool) or lead_id is None:
            raise ValidationFailed("缺少参数 lead_id（crm_lead.id）")
        try:
            lead_id_int = int(lead_id)
        except (TypeError, ValueError):
            raise ValidationFailed("lead_id 必须是整数")
        if lead_id_int <= 0:
            raise ValidationFailed("lead_id 必须是正整数")
        stmt = select(CrmLead).where(CrmLead.id == lead_id_int).with_for_update()
        lead = session.execute(stmt).scalars().first()
        if lead is None:
            raise NotFoundError(f"意向客户线索不存在：lead_id={lead_id_int}")
        return lead

    @staticmethod
    def _check_write_permission(lead: CrmLead, operator: OperatorContext) -> None:
        if operator.operator_role in ("admin", "manager"):
            return
        if operator.operator_role == "employee":
            if int(lead.owner_employee_id) == operator.operator_id:
                return
            raise PermissionDenied("权限不足：只能操作自己负责的客户线索")
        raise PermissionDenied(f"权限不足：角色 {operator.operator_role} 不能修改客户线索")

    @staticmethod
    def _check_compensate_permission(operator: OperatorContext) -> None:
        if operator.operator_role not in COMPENSATE_ROLES:
            raise PermissionDenied("权限不足：只有管理员或经理可以执行补偿/回滚")

    def build_plan(
        self,
        session: Session,
        params: dict[str, Any],
        operator: OperatorContext,
        ctx: ActionContext,
    ) -> WritePlan:
        params = dict(params or {})
        lead = self._load_lead(session, params.get("lead_id"))
        self._check_write_permission(lead, operator)

        target = params.get("target_status")
        if not isinstance(target, str) or target not in LEAD_STATUSES:
            raise ValidationFailed(
                "参数 target_status 非法，可选值：" + "/".join(LEAD_STATUSES)
            )
        current = (lead.status or "").strip()
        if current not in LEAD_STATUSES:
            raise ValidationFailed(f"线索当前状态异常（{current}），无法流转，请人工核查")
        if current == target:
            raise ValidationFailed(f"线索状态已经是「{_status_label(target)}」，无需重复修改")
        allowed = ALLOWED_TRANSITIONS.get(current, set())
        if target not in allowed:
            raise ValidationFailed(
                f"非法状态流转：「{_status_label(current)}」不能直接变为「{_status_label(target)}」"
            )

        lost_reason_raw = params.get("lost_reason")
        lost_reason: str | None = None
        if target == "lost":
            if not isinstance(lost_reason_raw, str) or not lost_reason_raw.strip():
                raise ValidationFailed("目标状态为 lost 时必须填写流失原因 lost_reason")
            lost_reason = lost_reason_raw.strip()
            if len(lost_reason) > 255:
                raise ValidationFailed("lost_reason 超过 255 字符")

        before = {"status": current, "lost_reason": lead.lost_reason}
        after = {
            "status": target,
            "lost_reason": lost_reason if target == "lost" else lead.lost_reason,
        }
        changes = build_changes(before, after, STATE_FIELD_LABELS)
        high_risk = target in ("signed", "lost")
        warnings: list[str] = []
        if target == "lost":
            warnings.append("标记流失会写入 lost_reason，原状态将被终态覆盖，请确认信息无误")
        if high_risk:
            warnings.append("该操作属于高风险状态变更，将要求独立模型审计通过后才会写入")
        return WritePlan(
            action_id=self.action_id,
            module_name=self.module_name,
            target_table=self.target_table,
            target_id=str(lead.id),
            target_label=_lead_label(lead),
            before=before,
            after=after,
            changes=changes,
            summary=(
                f"将{_lead_label(lead)}的状态由「{_status_label(current)}」改为「{_status_label(target)}」"
                + (f"，流失原因：{lost_reason}" if lost_reason else "")
            ),
            risk_level="high" if high_risk else "medium",
            action_type="high_risk" if high_risk else "db_write",
            requires_reason=high_risk,
            reversible=True,
            warnings=warnings,
            metadata={"customer_name": lead.customer_name, "owner_employee_id": int(lead.owner_employee_id)},
        )

    def apply(self, session: Session, plan: WritePlan, operator: OperatorContext) -> dict[str, Any]:
        lead_id = int(plan.target_id) if plan.target_id is not None else 0
        lead = session.execute(select(CrmLead).where(CrmLead.id == lead_id)).scalars().first()
        if lead is None:
            raise NotFoundError(f"意向客户线索不存在：lead_id={lead_id}")
        lead.status = plan.after.get("status")
        lead.lost_reason = plan.after.get("lost_reason")
        return {"lead_id": int(lead.id), "status": lead.status, "lost_reason": lead.lost_reason}

    def build_compensate_plan(
        self,
        session: Session,
        original: PreviousOperation,
        operator: OperatorContext,
        ctx: ActionContext,
    ) -> WritePlan:
        self._check_compensate_permission(operator)
        if original.target_id is None:
            raise ValidationFailed("原操作缺少目标线索 ID，无法自动补偿")
        lead = self._load_lead(session, original.target_id)
        original_before_status = original.before.get("status")
        original_after_status = original.after.get("status")
        if not isinstance(original_before_status, str) or original_before_status not in LEAD_STATUSES:
            raise ValidationFailed("原操作缺少合法的 before 状态快照，无法自动补偿")
        if not isinstance(original_after_status, str) or original_after_status not in LEAD_STATUSES:
            raise ValidationFailed("原操作缺少合法的 after 状态快照，无法自动补偿")
        current = (lead.status or "").strip()
        if current != original_after_status:
            raise ConflictError(
                f"目标线索状态已变为「{_status_label(current)}」，与原操作结果"
                f"「{_status_label(original_after_status)}」不一致，无法自动补偿，请人工处理"
            )
        before = {"status": current, "lost_reason": lead.lost_reason}
        after = {
            "status": original_before_status,
            "lost_reason": original.before.get("lost_reason"),
        }
        changes = build_changes(before, after, STATE_FIELD_LABELS)
        return WritePlan(
            action_id=self.action_id,
            module_name=self.module_name,
            target_table=self.target_table,
            target_id=str(lead.id),
            target_label=_lead_label(lead),
            before=before,
            after=after,
            changes=changes,
            summary=(
                f"补偿操作：将{_lead_label(lead)}的状态由「{_status_label(current)}」"
                f"恢复为「{_status_label(original_before_status)}」"
            ),
            risk_level="high",
            action_type="high_risk",
            requires_reason=True,
            reversible=False,
            warnings=["补偿操作会恢复原操作前的数据，并保留原操作记录，不会删除任何日志"],
            metadata={
                "customer_name": lead.customer_name,
                "owner_employee_id": int(lead.owner_employee_id),
                "compensate_of_request_id": original.request_id,
                "original_before_status": original_before_status,
                "original_after_status": original_after_status,
            },
        )


def build_default_registry() -> ActionRegistry:
    """构造 zenan_service 的写操作 Action 注册表（后续模块在此/各模块处注册）。"""
    from backend.zenan_service.services.profile_actions import (
        ProfileFieldUpdateAction,
        ProfileMergeAction,
        ProfileReviewDecideAction,
        ProfileRuleUpdateAction,
    )

    registry = ActionRegistry()
    registry.register(CrmLeadUpdateStatusAction())
    registry.register(ProfileFieldUpdateAction())
    registry.register(ProfileMergeAction())
    registry.register(ProfileRuleUpdateAction())
    registry.register(ProfileReviewDecideAction())
    return registry
