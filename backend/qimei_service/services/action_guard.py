"""学生助手的写入意愿和确认范围。会话、主体、时效及一次性消费由服务端核实。"""
from __future__ import annotations

import re
from sqlalchemy import select, update

from clients import audit_write_or_raise
from models import StudentChatFlow, StudentComplaint, StudentProfileDetail, StudentInfo
from services import assistant_policy, complaint_service, workspace_service, workflow_service
from utils import now

KINDS = {"feedback_submit": "投诉", "profile_info": "档案"}
COMMAND = re.compile(r"确认(?:提交|更新)?(投诉|档案)\s*#?([1-9]\d{0,17})[。！! ]*")
OTHER = re.compile(r"室友|舍友|朋友|同事|同学|孩子|女儿|儿子|别人|他人|他[的说]|她[的说]|转述|转告|代办|my friend|roommate|their (?:gpa|ielts)", re.I)
DENY = re.compile(r"别|不要|勿|先不|暂不|暂时不|不想|不需要|不用|不是要|不打算|不准|禁止|不更新|不投诉|不提交|不保存|撤销|取消|只想|只问|举例|例如|假如|如果|假设|示例|打个比方|do not|don['’]t|example", re.I)
QUESTION = re.compile(r"流程|怎么|如何|请问|能否|能不能|是否|查询|进度如何|[吗么呢?？]|需要哪些|哪里|多久|怎样|有什么|how to", re.I)
COMPLAINT = re.compile(r"(?:我(?:要|想|想要|希望|决定|就是要)?|帮我|请|正式|提交|发起|^)(?:正式)?(?:投诉|提交投诉|反馈|登记投诉)|^我要反馈")
PROFILE = re.compile(r"(?:我|本人|帮我|请|^)(?:更新|补全|填写|完善|修改|录入)(?:我的|本人)?档案|保存到档案|记录到档案|update my profile", re.I)


def action(text, intent):
    """返回可预览业务。没有肯定、本人、单一目的时不请求抽取。"""
    if intent not in KINDS or DENY.search(text) or OTHER.search(text) or QUESTION.search(text):
        return None
    if (assistant_policy.urgent(text) or assistant_policy.peer_emergency(text)
            or assistant_policy.no_memory(text)
            or re.search(r"密码|身份证|银行卡|护照|验证码|自伤|轻生|自杀|不想活|病史|诊断|用药|password|passport", text, re.I)):
        return None
    if re.search(r"同时|顺便|另外|再帮我|并帮我|还有一件|再给我", text):
        return None
    if intent == "feedback_submit":
        if not COMPLAINT.search(text) or PROFILE.search(text):
            return None
        if not re.sub(r"我要|我要反馈|我想|请|帮我|正式|提交|发起|投诉|登记|反馈|[\W_]", "", text):
            return None
        return "m403"
    if PROFILE.search(text) and not COMPLAINT.search(text):
        return "ex02"
    return None


def info(intent):
    if intent == "feedback_submit":
        return "本轮没有提交投诉。可通过机构正式渠道反馈，也可以说“我要投诉”并补充本人遇到的问题。核对摘要后再确认提交。"
    return "没有修改档案。若要录入本人资料，请明确说“帮我更新档案”并附具体信息。请勿提供他人的资料。"


def response(reply, **data):
    return {"reply": reply, "data": {"submitted": False, **data}, "actions": []}


def profile_snapshot(db, student_id, lock=False):
    stmt = select(StudentProfileDetail).where(StudentProfileDetail.student_id == student_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return workspace_service.profile_to_dict(db.scalar(stmt))


def preview(db, student, session, message, content, intent, make_flow, supplied=None):
    route = action(content, intent)
    if not route:
        return response(info(intent))
    uid = f"qimei-student-{student.id}"
    safe = workflow_service._mask_contacts(content)
    if route == "m403":
        recent = db.scalar(select(StudentComplaint).where(
            StudentComplaint.student_id == student.id, StudentComplaint.content == content,
            StudentComplaint.status == "pending").order_by(StudentComplaint.id.desc()).limit(1))
        if recent:
            return response(f"这条投诉已登记，编号 {recent.id}，仍待处理。本次未重复提交。")
        summary = (supplied.get("summary") if supplied is not None
                   else workflow_service.summarize_complaint(safe, user=uid))
        source = "m4_03" if summary else "rule"
        summary = summary or workflow_service.fallback_complaint_summary(safe)
        details = f"分类为{summary['category']}，摘要为“{summary['summary']}”。"
        slots = dict(content=content, summary=summary, source=source)
    else:
        fields = (supplied.get("fields") if supplied is not None
                  else workflow_service.extract_profile_fields(safe, user=uid))
        if not fields:
            return response("本轮没有取得可核实的档案字段，未修改档案。请到申请中心手动核对。")
        current = profile_snapshot(db, student.id)
        changes, labels, _ = workflow_service.profile_updates_from_fields(fields, safe, current)
        changes = {k: v for k, v in changes.items() if current.get(k) != v}
        shown = [k for k in changes if k != "source_notes"]
        if not shown or not labels:
            return response("没有可核实的新信息，未修改档案。")
        names = {"gpa": "GPA", "language_scores": "语言成绩", "target_country": "目标国家",
                 "target_major": "目标专业", "career_goal": "职业目标", "academic_background": "学术背景"}
        before = {key: current.get(key) for key in changes}
        before["confirmed_by_student"] = current.get("confirmed_by_student")
        details = "\n".join(f"{names.get(k,k)}由“{before[k] or '未填'}”改为“{changes[k]}”" for k in shown)
        slots = dict(changes=changes, before=before, labels=labels)
    item = make_flow(db, student.id, session.id, intent, {**slots, "origin": message.id}, "preview")
    db.flush()
    command = f"确认{KINDS[intent]} {item.id}"
    return response(f"仅预览，尚未提交。\n{details}\n核对无误请回复“{command}”，放弃请回复“取消”。",
                    preview=True, confirm_command=command)


def confirm(db, user, student, session, flow, command):
    hit = COMMAND.fullmatch(command)
    if (not hit or not flow or flow.stage != "preview" or flow.flow_type not in KINDS
            or hit[1] != KINDS[flow.flow_type] or int(hit[2]) != flow.id):
        return response("未找到匹配的待确认预览，没有重复提交。请核对当前对话的预览编号。")
    slots = flow.slots
    claimed = db.execute(update(StudentChatFlow).where(
        StudentChatFlow.id == flow.id, StudentChatFlow.student_id == student.id,
        StudentChatFlow.session_id == session.id, StudentChatFlow.status == "active",
        StudentChatFlow.stage == "preview", StudentChatFlow.expires_at > now()
    ).values(status="done", stage="closed", slots={}).execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        return response("预览已处理或已失效，没有新增操作。")
    db.expire(flow)
    db.scalar(select(StudentInfo.id).where(StudentInfo.id == student.id).with_for_update())
    if flow.flow_type == "feedback_submit":
        audit_write_or_raise(
            operator_id=user.id, target_table="student_complaint", primary_model=slots["source"],
            payload={"student_id": student.id, "confirmed_preview": flow.id, "summary": slots["summary"]},
            action_type="student_complaint_submit",
        )
        return complaint_service.submit_from_chat(
            db, student, content=slots["content"], session_id=session.id, message_id=slots["origin"],
            prepared=slots["summary"], prepared_source=slots["source"])
    current = profile_snapshot(db, student.id, lock=True)
    if any(current.get(k) != v for k, v in slots["before"].items()):
        return response("档案已变化，本次没有覆盖。请重新发起更新并核对新预览。")
    audit_write_or_raise(
        operator_id=user.id, target_table="student_profile_detail", primary_model="EX-02",
        payload={"student_id": student.id, "confirmed_preview": flow.id,
                 "changes": {k: v for k, v in slots["changes"].items() if k != "source_notes"}},
        action_type="student_profile_update",
    )
    saved = workspace_service.upsert_profile(db, user, student.id, slots["changes"])
    return response("已更新数字档案，当前为待确认状态，请到申请中心核对并确认。", submitted=True,
                    profile_update={"available": True, "updated": slots["labels"], "pending_confirmation": True,
                                    "profile_id": saved["detail"].get("id"), "fields": slots["changes"],
                                    "before": slots["before"], "message_id": slots["origin"]})
