"""M4 student skill runner. Load only the two packaged, reviewed skill definitions."""
import json
import re
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import select

from config import settings
from models import StudentChatFlow, StudentChatSession
from services import assistant_policy as policy, dialogue_support, memory_service, memory_skill, schedule
from utils import now


def _load(name):
    path = Path(__file__).with_name("skills") / name / "SKILL.md"
    source = path.read_text(encoding="utf-8")
    if f"\nname: {name}\n" not in source:
        raise ValueError(f"Invalid student skill name: {name}")
    return json.loads(source.split("```json\n", 1)[1].split("\n```", 1)[0])


MEMORY = _load("project-memory")
HANDOFF = _load("session-handoff")


def match(original):
    """Never derive a write or a handoff from model output or a translation."""
    text = original.rstrip("。！？?! ").strip()
    if policy.no_memory(original):
        return None
    if re.fullmatch(MEMORY["snapshot"], text):
        return "snapshot", ""
    if original.endswith(("?", "？")):
        return None
    if re.fullmatch(MEMORY["save"], text) and memory_service.extract_explicit_memories(original):
        return "save", text
    if re.fullmatch(MEMORY["propose"], text):
        return "propose", text
    resume = re.fullmatch(HANDOFF["resume"], text)
    if resume:
        return "resume", resume["task"]
    return None


def _project_memory(db, message, operation, text):
    data = {"skill": "project-memory"}
    sid = message.student_id
    if operation == "propose":
        field = memory_service._single_goal(text)
        if (not field or not memory_service._is_safe_memory(text)
                or re.search("不确定|也许|是否|还是|暂时|可以吗|好吗|试试|不要|取消|删除", text)):
            return "请明确一个要变更的目标，原记录未改变。", data
        if not memory_service._find_conflict(db, sid, "goal", text):
            return "没有匹配到唯一的原目标。请到“我的记忆”核对要修改的记录。", data
        row = memory_service.propose_memory(
            db, student_id=sid, kind="goal", content=text, source_message_id=message.id,
            reason="学生提出变更目标，确认后替代原目标。",
        )
        if row is None:
            return "本次没有新增候选，原目标未改变。请在“我的记忆”查看。", data
        data["candidate_id"] = row.id
        return "已将新目标列为待确认。请在“我的记忆”确认或拒绝，确认前仍沿用原目标。", data

    kinds = MEMORY["kinds"]
    active = memory_service.list_memories(db, sid, status="active")
    pending = memory_service.list_memories(db, sid, status="proposed")
    data["pending_count"] = sum(item["kind"] in kinds for item in pending)
    lines = []
    for kind, label in kinds.items():
        values = [item["content"] for item in active if item["kind"] == kind
                  and memory_service._is_safe_memory(item["content"])]
        if values:
            lines.append(label + "：" + "；".join(values[:MEMORY["per_kind"]]))
    if not lines:
        lines.append("目前没有已确认的目标或偏好。")
    if data["pending_count"]:
        lines.append(f"另有 {data['pending_count']} 条待确认，请到“我的记忆”查看。")
    return "\n".join(lines), data


def _exam_preview(slots, stage):
    day = slots.get("exam_date")
    if day and day != "TBD" and date.fromisoformat(day) < now().date():
        return None
    fields = (("country", "国家"), ("exam_name", "考试"), ("exam_date", "考试日期"))
    values = [f"{label}：{slots[key]}" for key, label in fields if slots.get(key)]
    missing = next((label for key, label in fields if not slots.get(key)), None)
    summary = "，".join(values).replace("TBD", "待定")
    summary = f"{summary}。" if summary else ""
    if missing:
        if stage != "collect":
            return None
        return f"继续上次的考试申请。{summary}请补充{missing}。", {}
    if stage != "confirm":
        return None
    return (f"{summary}考点：{slots.get('exam_location') or '待定'}。"
            "尚未登记，请回复“确认提交”或“放弃”。正式报名以考点回执为准。", {})


def _reminder_preview(db, sid, slots, stage):
    if slots.get("deadline_id"):
        item = dialogue_support.deadline_entry(db, sid, slots["deadline_id"])
        if not item or item.deadline.isoformat() != slots["deadline_time"] or item.title != slots["deadline_title"]:
            return None
    if slots.get("remind_at"):
        when = datetime.fromisoformat(slots["remind_at"])
        local = schedule.local(when, slots["timezone"])
        if when <= now() or local != datetime.fromisoformat(slots["local_time"]):
            return None
    if stage == "collect":
        missing = "提醒内容" if slots.get("remind_at") else "日期、时间和地区"
        return f"继续上次的提醒，尚未设置。请补充{missing}。", {}
    if stage != "confirm" or not slots.get("title") or not slots.get("remind_at"):
        return None
    preview = {k: slots[k] for k in ("title", "remind_at", "local_time", "timezone", "repeat_rule")}
    frequency = schedule.FREQUENCY[slots["repeat_rule"]]
    return (f"提醒「{slots['title']}」，{frequency}，下次为 {slots['local_time']} {slots['timezone']}。"
            "尚未设置，请回复“确认设置”或“放弃”。", {"preview": preview})


def _session_handoff(db, message, task, busy):
    data = {"skill": "session-handoff", "restored": False, "submitted": False}
    if busy:
        return "请先完成或放弃当前会话的事项，再续办其他会话的任务。", data
    sid = message.student_id
    kinds = [kind for kind, names in HANDOFF["flows"].items()
             if kind in ("exam_apply", "custom_reminder") and (task.startswith("任务") or task in names)]
    query = select(StudentChatFlow).join(
        StudentChatSession, StudentChatFlow.session_id == StudentChatSession.id
    ).where(
        StudentChatFlow.student_id == sid, StudentChatSession.student_id == sid,
        StudentChatSession.status == "active", StudentChatFlow.status == "active",
        StudentChatFlow.session_id != message.session_id, StudentChatFlow.expires_at > now(),
        StudentChatFlow.flow_type.in_(kinds), StudentChatFlow.stage.in_(HANDOFF["stages"]),
    )
    if "#" in task:
        query = query.where(StudentChatFlow.id == int(task.split("#")[1]))
    query = query.order_by(StudentChatFlow.id.desc()).with_for_update().execution_options(populate_existing=True)
    options = []
    for row in db.scalars(query):
        slots = row.slots
        if not isinstance(slots, dict) or row.expires_at <= now():
            continue
        if task.startswith("雅思") and slots.get("exam_name") not in ("雅思", "IELTS"):
            continue
        try:
            preview = (_exam_preview(slots, row.stage) if row.flow_type == "exam_apply"
                       else _reminder_preview(db, sid, slots, row.stage))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue  # Incomplete or obsolete stored slots are not executable.
        if preview:
            options.append((row, preview))
    if not options:
        return "未找到可续办的有效任务。请检查是否已完成、已过期或需要重新发起。", data
    if len(options) > 1:
        labels = [f"#{r.id} {HANDOFF['flows'][r.flow_type][0]}" for r, _ in options[:5]]
        return "请选择一项：" + "、".join(labels) + "。请回复“继续上次的任务 #编号”。", data
    row, (reply, extra) = options[0]
    # Transfer ownership of this one flow. Never copy slots, refresh TTL or replay confirmation.
    row.session_id = message.session_id
    db.flush()
    data.update(extra, restored=True, stage=row.stage, flow_type=row.flow_type)
    return reply, data


def run(db, message, request, *, busy):
    operation, text = request
    if not settings.memory_enabled or message.memory_excluded or message.role != "user":
        return "memory_disabled", "记忆功能未开启，本次未读取记忆或接续其他会话。", {}
    if operation == "resume":
        reply, data = _session_handoff(db, message, text, busy)
        return data.get("flow_type", "choose_request"), reply, data
    if operation == "save":
        saved = memory_skill.handle_command(
            db, message, query=message.content, intent="memory_save", care=False,
        )
        if saved:
            return saved.intent, saved.text, {**saved.data, "skill": "project-memory"}
        return "memory_save", "本次未保存。", {"skill": "project-memory", "memory_saved": False}
    reply, data = _project_memory(db, message, operation, text)
    return "memory_recall", reply, data

