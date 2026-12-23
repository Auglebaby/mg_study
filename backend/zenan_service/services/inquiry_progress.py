"""只发布与一笔已核验登记对应的公开进度。普通客户跟进、销售阶段和内部备注一律不可见。"""
import json
import re

from sqlalchemy import select, text

from backend.zenan_service.errors import PermissionDenied, ValidationFailed
from backend.zenan_service.models import CrmFollowUp, CrmLead, SysUser, WriteOperationLog
from backend.zenan_service.services.write_actions import WriteAction, WritePlan, build_changes

ACTION = "crm.lead.inquiry_progress"
STAGES = {"reviewing": "正在核对咨询需求", "planning": "正在准备升学方案", "ready": "升学方案已备好",
          "closed": "本次咨询已结束"}
DEMO = "（联调样例，未实际联系）"


def _registrations(session, *, user_id=None, registration=None):
    if (user_id is None) == (registration is None):
        raise ValueError("需要唯一查询范围")
    scope = "s.user_id=:key" if user_id is not None else "l.id=:key AND c.consent=1"
    return session.execute(text("""
        SELECT l.id, l.zenan_lead_id, l.push_response FROM student_upsell_lead l
        JOIN student_info s ON s.id=l.student_id
        LEFT JOIN student_upsell_consent c ON c.student_id=l.student_id
        WHERE l.status='pushed' AND l.zenan_lead_id IS NOT NULL AND """ + scope),
        {"key": user_id if user_id is not None else registration}).all()


def _verified(session, row, *, lock=False):
    try:
        receipt = json.loads(row.push_response or "{}")
    except (TypeError, ValueError):
        return None
    if not isinstance(receipt, dict) or not isinstance(receipt.get("request_id"), str):
        return None
    stmt = select(CrmLead).where(CrmLead.id == row.zenan_lead_id, CrmLead.is_merged == 0,
                                 CrmLead.merged_into_id.is_(None))
    lead = session.scalar(stmt.with_for_update() if lock else stmt)
    if not lead:
        return None
    log = session.scalar(select(WriteOperationLog).where(
        WriteOperationLog.request_id == receipt["request_id"],
        WriteOperationLog.conversation_id == f"qimei-upsell-{row.id}",
        WriteOperationLog.status == "executed", WriteOperationLog.audit_status == "approved",
        WriteOperationLog.audit_log_id > 0))
    if not log or log.operator_id != receipt.get("operator_id") or log.compensated_by_request_id:
        return None
    if log.action_id == "crm.lead.create" and log.target_table == "crm_lead" and log.target_id == str(lead.id):
        return lead
    fid = receipt.get("follow_up_id")
    if (log.action_id == "crm.lead.append_inquiry" and log.target_table == "crm_follow_up"
            and type(fid) is int and log.target_id == str(fid) and session.scalar(select(CrmFollowUp.id).where(
                CrmFollowUp.id == fid, CrmFollowUp.lead_id == lead.id,
                CrmFollowUp.content.startswith(f"[QIMEI-{row.id}] ")))):
        return lead
    return None


def _history(session, registration, lead_id):
    logs = session.execute(select(WriteOperationLog.target_id, WriteOperationLog.params_json).where(
        WriteOperationLog.action_id == ACTION, WriteOperationLog.target_table == "crm_follow_up",
        WriteOperationLog.conversation_id == f"qimei-upsell-{registration}",
        WriteOperationLog.status == "executed", WriteOperationLog.audit_status == "approved",
        WriteOperationLog.audit_log_id > 0, WriteOperationLog.compensated_by_request_id.is_(None)
    ).order_by(WriteOperationLog.id.desc())).all()
    events = []
    for fid, params in logs:
        if not str(fid).isdigit() or not isinstance(params, dict) or params.get("stage") not in STAGES:
            continue
        stamp = session.scalar(select(CrmFollowUp.create_time).where(
            CrmFollowUp.id == int(fid), CrmFollowUp.lead_id == lead_id,
            CrmFollowUp.content.startswith(f"[QIMEI-{registration}] 公开进度")))
        if stamp:
            events.append({"stage": params["stage"], "sample": params.get("sample") is True,
                           "time": stamp.isoformat(sep=" ", timespec="seconds")})
    return events


def student_progress(session, user_id):
    result = []
    for row in _registrations(session, user_id=user_id):
        lead = _verified(session, row)
        if lead:
            result.append({"registration": row.id, "events": _history(session, row.id, lead.id)})
    return result


class InquiryProgressAction(WriteAction):
    action_id = ACTION
    module_name = "zenan"
    title = "更新学生可见的升学咨询进度"
    description = "仅追加一条公开阶段，不改变客户状态和负责人，不发送消息。"
    target_table = "crm_follow_up"
    input_schema = {"type": "object", "properties": {"stage": {"type": "string", "enum": list(STAGES)},
                    "sample": {"type": "boolean"}}, "required": ["stage"], "additionalProperties": False}

    def build_plan(self, session, params, operator, ctx):
        ref = re.fullmatch(r"qimei-upsell-([1-9][0-9]{0,17})", ctx.conversation_id)
        stage, sample = params.get("stage"), params.get("sample", False)
        if (not ref or not isinstance(stage, str) or stage not in STAGES or type(sample) is not bool
                or set(params) - {"stage", "sample"}):
            raise ValidationFailed("请选择有效的咨询登记与公开阶段。")
        actor = session.get(SysUser, operator.operator_id)
        if (operator.operator_role not in ("manager", "employee") or not actor
                or actor.user_type != "employee" or actor.status != "normal"):
            raise PermissionDenied("仅经理或客户负责人可更新。")
        registration = int(ref.group(1))
        rows = _registrations(session, registration=registration)
        lead = _verified(session, rows[0], lock=True) if len(rows) == 1 else None
        if not lead or (operator.operator_role != "manager" and actor.id != lead.owner_employee_id):
            raise PermissionDenied("请核对登记授权、客户关联和跟进权限。")
        events = _history(session, registration, lead.id)
        if events and (events[0]["stage"], events[0]["sample"]) == (stage, sample):
            raise ValidationFailed("该阶段已发布，无需重复提交。")
        label = STAGES[stage] + (DEMO if sample else "")
        after = {"lead_id": lead.id, "employee_id": actor.id, "follow_type": "other",
                 "content": f"[QIMEI-{registration}] 公开进度 · {label}"}
        return WritePlan(
            action_id=ACTION, module_name=self.module_name, target_table=self.target_table,
            target_id=None, target_label=f"客户 #{lead.id} 升学咨询 #{registration}",
            before={}, after=after, changes=build_changes({}, after, {"lead_id": "客户编号",
                "employee_id": "记录员工", "follow_type": "记录类型", "content": "公开进度"}),
            summary=f"仅追加一条学生本人可见的进度「{label}」，负责人 #{lead.owner_employee_id} 和状态 {lead.status} 不变，不发通知。",
            risk_level="medium", action_type="db_write",
            scope=[{"table": self.target_table, "target_id": f"new:QIMEI-{registration}-{stage}",
                    "purpose": f"仅为客户 #{lead.id} 登记 #{registration} 追加公开进度"}],
            metadata={"locked_lead_id": lead.id, "prior_status": lead.status,
                      "creator_is_owner": actor.id == lead.owner_employee_id,
                      "permission_check": f"已核验{operator.operator_role}员工 #{actor.id}、学生授权、登记 #{registration} "
                      f"与原审计回执，客户 #{lead.id} 负责人 #{lead.owner_employee_id}，状态 {lead.status}。",
                      "resolved_params": after, "prior_count": len(events)})

    def apply(self, session, plan, operator):
        follow = CrmFollowUp(**plan.after)
        session.add(follow)
        session.flush()
        return {"created": True, "lead_id": follow.lead_id, "follow_up_id": follow.id,
                "employee_id": follow.employee_id}

    def resolve_target_id(self, result):
        return result["follow_up_id"]
