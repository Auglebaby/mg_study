"""Dify 仅提供意图与字段。确认、权限与状态仍由业务服务裁决。"""

import re
from collections import OrderedDict
from threading import Lock

from fastapi import HTTPException
from pydantic import PositiveInt, TypeAdapter, ValidationError

from app.clients.dify import invoke, strip_think
from app.core.auth import allowed_actions, require
from app.core.config import settings
from app.core.security import digest
from app.repositories import preview
from app.repositories.business import LEAVE, SCORE, TICKET, records, students
from app.repositories.clean import clean
from app.schemas import business as schema
from app.services import business, slots
from app.services.signup import decision

GENERIC = "请再说明要办理的事项和具体要求。"
H5_LINK = re.compile(
    r"(?:https?://[\w.:-]+)?/wechat_app/h5/\?view=[a-zA-Z0-9_&=%+.:/?~-]+"
)
ELIGIBLE = {
    "leave_cancel": {"pending"},
    "leave_return": {"approved"},
    "feedback_supplement": {"pending", "processing"},
    "feedback_rate": {"resolved", "closed"},
}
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
TOPICS = {"工单": "feedback_list", "请假": "leave_list", "成绩": "score_list"}
# 单进程本地兜底只暂存查询主题，不保留原始令牌、输入文本或待写参数。
_queues = OrderedDict()
_queue_lock = Lock()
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


def help_text(actions):
    topics = [name for name, action in TOPICS.items() if action in actions]
    text = "可查询" + "、".join(topics) + "。" if topics else "请说明要办理的事项。"
    if "leave_preview" in actions:
        text += "输入「同意请假 #单号」查看审批预览。"
    if "feedback_update" in actions:
        text += "可输入「接单 工单 #单号」或「解决工单 #单号 方案」。"
    return text


def student_scores(rows, params):
    def matches(row, key, *fields):
        value = str(params.get(key) or "").strip().casefold()
        return not value or any(
            value in str(row.get(f) or "").casefold() for f in fields
        )

    rows = [
        r
        for r in rows
        if matches(r, "course_name", "course_name")
        and matches(r, "semester", "semester")
        and matches(r, "keyword", "course_name", "semester", "remark")
    ]
    if not rows:
        return "暂时没有找到符合条件的成绩，请核对课程或学期。"
    scores = [r["score"] for r in rows if r["score"] is not None]
    summary = f"共查到 {len(rows)} 条成绩"
    if scores:
        summary += f"，平均分 {sum(scores) / len(scores):.1f}"
    lines = [summary + "。"]
    for row in rows:
        score = f"{row['score']:g} 分" if row["score"] is not None else "分数待核对"
        parts = [row["course_name"], row.get("semester") or "学期未登记", score]
        if row.get("credit") is not None:
            parts.append(f"{row['credit']} 学分")
        if row.get("remark"):
            parts.append(row["remark"])
        lines.append(" · ".join(parts))
    return "\n".join(lines)


def listing(db, user, table, params):
    rows = records(db, user, table)
    if table == SCORE and user["role_code"] == "student":
        return student_scores(rows, params)
    if params.get("status") == "pending" and table != SCORE:
        rows = [row for row in rows if row["status"] == "pending"]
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
    if not saved["chat"] or saved["action"].startswith("collect:"):
        raise HTTPException(409, "请返回原表单确认")
    action, item_id, params = saved["action"], saved["id"], saved["params"]
    intent = {"approve": "leave_preview", "correct": "score_preview"}.get(
        action, action
    )
    if intent not in allowed_actions(user["capabilities"]):
        raise HTTPException(403, "当前身份没有此操作权限")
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
        return business.create(db, user, table, model(**params), confirmed=True)
    model, op, _ = UPDATES[action]
    data = model(**params)
    if action.startswith("leave_"):
        return business.leave_end(
            db, user, item_id, data, op == "cancel", confirmed=True
        )
    return business.ticket_change(db, user, item_id, data, op, confirmed=True)


def draft(db, token, action, item_id, data, title):
    params = data.model_dump(mode="json")
    preview.save(db, token, action, item_id, params, chat=True)
    details = " · ".join(
        CHOICES[k][v] if k in CHOICES else str(v)
        for k, v in clean(params).items()
        if k != "version" and v not in (None, "", [])
    )
    return f"请核对「{title}」{details}\n5 分钟内单独回复「确认」后生效。"


def eligible(row, action):
    return row["status"] in ELIGIBLE[action] and (
        action != "feedback_rate" or row["satisfaction"] is None
    )


def select_record(db, user, token, action, table, args):
    # records 已按本人范围过滤、编号倒序。选单也只写会话，不提交业务。
    latest = args.pop("latest", False) is True
    if args.get("id") not in (None, ""):
        return
    rows = [row for row in records(db, user, table) if eligible(row, action)]
    title = UPDATES[action][2]
    if not rows:
        preview.cancel_chat(db, token)
        return f"暂无可办理「{title}」的记录。"
    if latest or len(rows) == 1:
        args["id"] = rows[0]["id"]
        return
    preview.save(db, token, "collect:" + action, None, args, chat=True)
    lines = [f"有多条记录可办理「{title}」，请回复编号，例如 #{rows[0]['id']}。"]
    for row in rows:
        label = row.get("reason") or row.get("title") or row.get("content") or ""
        lines.append(f"#{row['id']} · {STATES[row['status']]} · {label[:40]}")
    return "\n".join(lines)


def execute(db, user, token, action, params, query):
    actions = allowed_actions(user["capabilities"])
    if action not in actions:
        raise HTTPException(403, "当前身份没有此操作权限")
    if action == "help":
        return help_text(actions)
    if action in LISTS:
        return listing(db, user, LISTS[action], params)
    if action == "cancel":
        preview.cancel_chat(db, token)
        return "已取消本次操作。"
    if action == "confirm":
        if decision(query) != "confirm":
            raise HTTPException(422, "请单独回复「确认」")
        row = confirm(db, user, token)
        return f"已确认并更新记录 #{row['id']}。"
    if action in CREATES:
        table, model, title = CREATES[action]
        if action == "leave_create" and slots.is_leave_edit(query):
            saved = preview.chat_state(db, token)
            if saved and saved["action"] == action:
                params = saved["params"].copy()
                if question := slots.collect(action, params, query):
                    raise HTTPException(422, question)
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
    table = (
        LEAVE
        if action.startswith("leave_")
        else SCORE
        if action == "score_preview"
        else TICKET
    )
    if action == "leave_cancel" and not args.get("cancel_reason"):
        # 工作流可能只给单号，选单前保留原句中的显式撤销事由。
        reason = re.search(r"(?:撤销|取消)(?:事由|原因)\s*[是为：:]\s*(.+)", query)
        if reason:
            args["cancel_reason"] = reason[1].strip()
    student_update = user["role_code"] == "student" and action in ELIGIBLE
    if student_update:
        saved = preview.chat_state(db, token)
        if saved and saved["action"] == "collect:" + action:
            args = {**saved["params"], **args}
        if question := select_record(db, user, token, action, table, args):
            return question
    item_id = TypeAdapter(PositiveInt).validate_python(args.pop("id", None))
    current = business.detail(db, user, table, item_id)
    if student_update and not eligible(current, action):
        raise HTTPException(409, "当前状态不支持此操作")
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
        if (
            "feedback.follow" not in user["capabilities"]
            and current["escalated_level"] < 2
        ):
            raise HTTPException(403, "只可处理已升级工单")
    else:
        require(user, "student", "admin")
    model, _, title = UPDATES[action]
    return draft(db, token, action, item_id, model(**args), f"{title} #{item_id}")


def command(*args):
    try:
        return execute(*args)
    except ValidationError:
        raise HTTPException(422, "请核对单号、时间、分数和必填信息") from None


def local_topics(token, query, actions):
    key = digest(token)
    with _queue_lock:
        queued = _queues.pop(key, [])
        if query == "继续":
            topics = queued
        else:
            topics = dict.fromkeys(
                re.findall(
                    "工单|请假|成绩",
                    query.replace("投诉", "工单").replace("反馈", "工单"),
                )
            )
        permitted = [name for name in topics if TOPICS[name] in actions]
        if len(permitted) > 1:
            _queues[key] = permitted[1:]
            if len(_queues) > 1024:
                _queues.popitem(last=False)
        return permitted


def card(db, user, saved, summary, question=None):
    action = {"approve": "leave_preview", "correct": "score_preview"}.get(
        saved["action"], saved["action"]
    ).removeprefix("collect:")
    values = clean(saved["params"])
    fields = {}
    if saved["id"]:
        fields["编号"] = saved["id"]
        table = (
            LEAVE
            if action.startswith("leave")
            else SCORE
            if action == "score_preview"
            else TICKET
        )
        row = business.detail(db, user, table, saved["id"])
        for key in (
            "student_name",
            "reason",
            "start_time",
            "end_time",
            "title",
            "course_name",
        ):
            if row.get(key):
                fields["学生" if key == "student_name" else slots.LABELS[key]] = clean(
                    str(row[key])
                )
    for k, v in values.items():
        if k in slots.LABELS and v not in (None, "", []):
            fields[slots.LABELS[k]] = CHOICES[k][v] if k in CHOICES else str(v)
    if action == "feedback_create" and not question:
        info = business.summarize(values["content"], user["user_id"])
        fields.update({"摘要": info["summary"], "类别": info["category"]})
    hint = (
        "回复「取消」可放弃本次办理。"
        if question
        else "请在 5 分钟内回复「确认」或「取消」。"
    )
    return {
        "action_type": action,
        "stage": "collecting" if question else "awaiting_confirm",
        "summary": clean(summary.split("\n")[0]),
        "fields": fields,
        "confirm_hint": hint,
        "revision": saved["digest"],
    }


def small_talk(query, actions):
    if re.fullmatch(r"(?:谢谢|多谢|辛苦了)[你您啦啊呀！!。~～]*", query):
        return "不客气，祝你今天一切顺利！"
    if re.fullmatch(
        r"(?:你好呀?|您好|嗨|在吗|早上好|晚上好|hello|hi)[呀啊吗！!。？?～~]*",
        query,
        re.IGNORECASE,
    ):
        return "你好，我在！今天有什么想聊的，或需要我帮忙的吗？"
    if re.search("能(?:帮我)?做什么|能帮我什么|会什么|你是谁|有什么功能", query):
        return (
            "我是你的学生助手。"
            + help_text(actions)
            + (
                "想请假时，直接告诉我时间、假别和事由就好。"
                if "leave_create" in actions
                else ""
            )
        )
    if re.search("聊聊天|聊聊|好累|不开心|好烦|压力好大", query):
        return "我在听呢。今天发生了什么，愿意和我说说吗？"


def chat(db, user, token, body):
    actions = allowed_actions(user["capabilities"])
    if not actions:
        raise HTTPException(403, "当前身份没有此操作权限")
    query = body.query.strip()
    current = preview.chat_state(db, token)
    revision = (body.pending_action or {}).get("revision")
    if revision and (not current or revision != current["digest"]):
        raise HTTPException(409, "预览已更换或失效，请重新办理")
    response = {
        "source": "local_rule",
        "conversation_id": None,
        "followups": [],
        "visible_menus": user["visible_menus"],
    }
    cmd = decision(query)
    collecting = current and current["action"].startswith("collect:")
    if cmd:
        local_topics(token, "", actions)
        if cmd == "confirm" and collecting:
            return {
                **response,
                "answer": "请先补齐信息，再确认。",
                "pending_action": card(db, user, current, "请继续补齐信息。", True),
            }
        # 只消费本会话中已校验的预览。确认不再转发模型，避免超时重放。
        if revision:
            locked = preview.pending(db, token)
            if locked["digest"] != revision:
                raise HTTPException(409, "预览已更换，请重新核对")
        return {**response, "answer": command(db, user, token, cmd, {}, query)}

    student = user["role_code"] == "student"
    editing = (
        student
        and current
        and current["action"] == "leave_create"
        and slots.is_leave_edit(query)
    )
    intent = slots.intent(query, student=student)
    if student and collecting and intent and current["action"] != "collect:" + intent:
        collecting = False
    action = (
        current["action"].removeprefix("collect:") if collecting or editing else intent
    )
    if query in ("请假", "反馈", "投诉") and not student and not collecting:
        action = None
    if action and action not in actions:
        raise HTTPException(403, "当前身份没有此操作权限")
    params = {
        "inputs": {"session_token": token},
        "user": f"uid_{user['user_id']}",
        "query": clean(query),
    }
    if body.conversation_id:
        params["conversation_id"] = body.conversation_id
    # 修改预览、选单均以当前会话为准，模型无需重建原稿。
    selecting = (
        student
        and collecting
        and action in ELIGIBLE
        and re.fullmatch(r"(?:#?\s*\d+|最近那条|最新一条|刚请的)", query)
    )
    result = (
        {}
        if editing or selecting
        else invoke("chat-messages", settings.dify_chat_api_key, params)
    )
    answer = result.get("answer")
    remote = clean(strip_think(answer)) if isinstance(answer, str) else ""
    saved = preview.chat_state(db, token)
    if remote:
        response.update(source="dify", conversation_id=result.get("conversation_id"))
    if saved and saved != current:
        title = remote or "请核对本次办理信息"
    elif remote and (remote != GENERIC if student else not action):
        local_topics(token, "", actions)
        # 企微会把裸链接移到卡片按钮，给没有说明的旧表单入口补上用途。
        if (
            action == "leave_create"
            and H5_LINK.search(remote)
            and H5_LINK.sub("", remote).strip(" 。") in ("", "去办理")
        ):
            remote = (
                "请在表单中选择病假、事假还是紧急请假，并填写起止时间和事由。\n"
                + remote
            )
        return {**response, "answer": remote}
    elif student and not intent and (greeting := small_talk(query, actions)):
        return {**response, "answer": greeting, "source": "local_rule"}
    elif action:
        values = current["params"].copy() if collecting else {}
        question = (
            None if editing else slots.collect(action, values, query, student=student)
        )
        if question:
            local_topics(token, "", actions)
            preview.save(db, token, "collect:" + action, None, values, chat=True)
            pending = card(db, user, preview.chat_state(db, token), question, True)
            # 缺项以服务端草稿为准，保留企微生成办理卡片所需的站内路径。
            answer = question + "\n" + pending["confirm_hint"]
            if link := H5_LINK.search(remote):
                answer += "\n" + link[0]
            return {
                **response,
                "answer": answer,
                "pending_action": pending,
            }
        title = command(db, user, token, action, values, query)
        response["source"] = "local_rule"
        saved = preview.chat_state(db, token)
        if not saved:
            return {**response, "answer": title}
    else:
        answer = help_text(actions)
        intents = local_topics(token, query, actions)
        if intents:
            preview.cancel_chat(db, token)
            status = "pending" if query in ("待审请假", "待处理工单") else None
            filters = {"status": status}
            if student and intents[0] == "成绩":
                filters.update(slots.score_filters(query))
            answer = command(db, user, token, TOPICS[intents[0]], filters, query)
            response["followups"] = intents[1:]
            if len(intents) > 1:
                answer += "\n回复「继续」即可办理下一项：" + intents[1] + "。"
        elif query == "继续":
            answer = "暂无待继续的事项。"
        return {**response, "answer": answer}
    local_topics(token, "", actions)
    if saved["action"].startswith("collect:"):
        return {
            **response,
            "answer": title,
            "pending_action": card(db, user, saved, title, True),
        }
    pending = card(db, user, saved, title)
    details = "\n".join(f"{k}：{v}" for k, v in pending["fields"].items())
    return {
        **response,
        "answer": f"{pending['summary']}\n{details}\n{pending['confirm_hint']}",
        "pending_action": pending,
        "preview": pending["fields"],
        "pending_confirmation": True,
    }
