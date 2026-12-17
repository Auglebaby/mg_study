"""Dify 仅提供意图与字段。确认、权限与状态仍由业务服务裁决。"""

import re

from fastapi import HTTPException
from pydantic import PositiveInt, TypeAdapter, ValidationError

from app.clients.dify import invoke
from app.core.auth import require
from app.core.config import settings
from app.repositories import preview
from app.repositories.business import LEAVE, SCORE, TICKET, records, students
from app.repositories.clean import clean
from app.schemas import business as schema
from app.services import business

LISTS = {"leave_list": LEAVE, "feedback_list": TICKET, "score_list": SCORE}
CREATES = {
    "leave_create": (LEAVE, schema.Leave, "申请请假"),
    "feedback_create": (TICKET, schema.Feedback, "提交反馈"),
    "score_create": (SCORE, schema.NewScore, "录入成绩"),
}
UPDATES = {
    "leave_cancel": (schema.Cancellation, "cancel", "撤销请假"),
    "leave_return": (schema.Version, "return", "销假"),
    "feedback_supplement": (schema.Supplement, "supplement", "补充工单"),
    "feedback_rate": (schema.Rating, "rate", "评价工单"),
    "feedback_update": (schema.Follow, "follow", "跟进工单"),
}
HELP = {
    "student": "可查询自己的请假、工单或成绩。新申请和补充材料请打开相应表单。",
    "team_leader": "可查询本班请假、工单和成绩。输入「同意请假 #单号」查看审批预览。",
    "manager": "可查询部门请假、工单和成绩，在综管页处理升级工单。",
    "employee": "可查询并跟进分派给你的投诉工单。",
    "admin": "可查询请假、工单和成绩。输入「同意请假 #单号」查看审批预览。",
}
STATES = {
    "pending": "待处理",
    "approved": "已通过",
    "rejected": "已驳回",
    "returned": "已销假",
    "cancelled": "已撤销",
    "processing": "跟进中",
    "resolved": "已解决",
    "closed": "已结案",
}
CHOICES = {
    "leave_type": {"sick": "病假", "personal": "事假", "emergency": "紧急请假"},
    "ticket_type": {"suggestion": "建议", "complaint": "投诉", "consult": "咨询"},
    "status": STATES,
}


def listing(db, user, table):
    rows = records(db, user, table)
    lines = (
        [f"共 {len(rows)} 条记录，以下为最近 {min(5, len(rows))} 条。"]
        if rows
        else ["暂无记录。"]
    )
    for r in rows[:5]:
        desc = (
            r.get("course_name")
            or r.get("title")
            or r.get("reason")
            or r.get("content")
            or ""
        )
        value = r["score"] if table == SCORE else STATES.get(r["status"], "待核对")
        lines.append(f"#{r['id']} {r['student_name']} · {desc[:32]} · {value}")
    return "\n".join(lines)


def confirm(db, user, token):
    saved = preview.pending(db, token)
    if not saved["chat"]:
        raise HTTPException(409, "请返回原表单确认")
    action, item_id, params = saved["action"], saved["id"], saved["params"]
    if action in ("approve", "correct"):
        table, model = (
            (LEAVE, schema.Approval)
            if action == "approve"
            else (SCORE, schema.Correction)
        )
        return business.review(
            db, user, token, table, item_id, model(**params), chat=True
        )
    preview.consume(db, token, action, item_id, params, None, chat=True)
    if action in CREATES:
        table, model, _ = CREATES[action]
        return business.create(db, user, table, model(**params))
    model, op, _ = UPDATES[action]
    data = model(**params)
    if action.startswith("leave_"):
        return business.leave_end(db, user, item_id, data, op == "cancel")
    return business.ticket_change(db, user, item_id, data, op)


def draft(db, token, action, item_id, data, title):
    params = data.model_dump(mode="json")
    preview.save(db, token, action, item_id, params, chat=True)
    details = " · ".join(
        CHOICES[k][v] if k in CHOICES else str(v)
        for k, v in clean(params).items()
        if k != "version" and v not in (None, "", [])
    )
    return f"请核对「{title}」{details}\n5 分钟内单独回复「确认」后生效。"


def execute(db, user, token, action, params, query):
    role = user["role_code"]
    if action == "help":
        return HELP[role]
    if action in LISTS:
        return listing(db, user, LISTS[action])
    if action == "confirm":
        if query != "确认":
            raise HTTPException(422, "请单独回复「确认」")
        row = confirm(db, user, token)
        return f"已确认并更新记录 #{row['id']}。"
    if action in CREATES:
        table, model, title = CREATES[action]
        data = model(**params)
        if table == SCORE:
            require(user, "team_leader", "admin")
            title += " · " + clean(students(db, user, data.student_id)["real_name"])
        else:
            require(user, "student")
        return draft(db, token, action, None, data, title)
    if action not in UPDATES and action not in ("leave_preview", "score_preview"):
        raise HTTPException(422, "无法识别操作")
    args = params.copy()
    item_id = TypeAdapter(PositiveInt).validate_python(args.pop("id", None))
    table = (
        LEAVE
        if action.startswith("leave_")
        else SCORE
        if action == "score_preview"
        else TICKET
    )
    current = business.detail(db, user, table, item_id)
    args["version"] = current["version"]
    if action in ("leave_preview", "score_preview"):
        data = schema.Approval(**args) if table == LEAVE else schema.Correction(**args)
        business.review(db, user, token, table, item_id, data, draft=True, chat=True)
        if table == LEAVE:
            text = f"{current['reason']}，拟{STATES[data.status].removeprefix('已')}。{clean(data.approval_comment)}"
        else:
            text = f"{current['course_name']} 从 {current['score']} 调整至 {data.score} 分。{clean(data.remark)}"
        return f"请核对 #{item_id} {current['student_name']} 的记录。{text}\n5 分钟内单独回复「确认」后生效。"
    if action == "feedback_update":
        require(user, "team_leader", "employee", "manager", "admin")
    else:
        require(user, "student", "admin")
    model, _, title = UPDATES[action]
    return draft(db, token, action, item_id, model(**args), f"{title} #{item_id}")


def command(*args):
    try:
        return execute(*args)
    except ValidationError:
        raise HTTPException(422, "请核对单号、时间、分数和必填信息") from None


def chat(db, user, token, body):
    params = {
        "inputs": {"session_token": token},
        "user": f"uid_{user['user_id']}",
        "query": clean(body.query),
    }
    if body.conversation_id:
        params["conversation_id"] = body.conversation_id
    result = invoke("chat-messages", settings.dify_chat_api_key, params)
    if isinstance(result.get("answer"), str) and result["answer"].strip():
        return {
            "source": "dify",
            "answer": clean(result["answer"]),
            "conversation_id": result.get("conversation_id"),
        }
    query = body.query
    role = user["role_code"]
    answer = HELP[role]
    # 远端可能已完成写入但回执丢失。仅未配置 Dify 时启用本地确认。
    local = not settings.dify_chat_api_key
    followups = []
    approval = re.fullmatch(
        r"同意(?:编号为)?\s*#?(\d+)\s*(?:的)?请假|同意请假\s*#?(\d+)", query
    )
    if local and role in ("team_leader", "admin") and approval:
        answer = command(
            db,
            user,
            token,
            "leave_preview",
            {"id": approval.group(1) or approval.group(2), "status": "approved"},
            query,
        )
    elif local and query == "确认":
        answer = command(db, user, token, "confirm", {}, query)
    else:
        topics = {"工单": TICKET, "请假": LEAVE, "成绩": SCORE}
        matches = re.findall("工单|请假|成绩", query.replace("投诉", "工单"))
        intents = [
            k for k in dict.fromkeys(matches) if role != "employee" or k == "工单"
        ]
        if intents:
            answer = listing(db, user, topics[intents[0]]) + "\n" + answer
            followups = intents[1:]
            if followups:
                answer += "\n还可继续查询，请回复「" + "」或「".join(followups) + "」。"
    return {
        "source": "local_rule",
        "answer": "Dify 暂不可用，已切换本地服务。\n" + answer,
        "conversation_id": None,
        "followups": followups,
        "visible_menus": user["visible_menus"],
    }
