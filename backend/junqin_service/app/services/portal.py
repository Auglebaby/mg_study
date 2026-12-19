"""官网注册、签约转正与按身份分流的对话入口。"""

import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from itertools import zip_longest

import httpx
from fastapi import HTTPException
from pymysql import MySQLError

from app.clients import dify
from app.core.auth import STAFF_ROLES, profile, require
from app.core.config import settings
from app.core.security import hash_password
from app.repositories import accounts
from app.repositories import portal as repo
from app.repositories.business import insert
from app.repositories.clean import clean
from app.schemas.dify import Chat
from app.schemas.portal import Message
from app.services import assistant, auth, wecom_portal
from app.services.business import now

M2 = "m2_customer_service"
ACTIVATION_GUIDE = "注册潜客签约后可在个人中心用绑定码或学号+注册手机激活学籍"
CUSTOMER_ROUTES = {
    "event_signup": ("活动报名", "events", ("活动", "报名", "讲座")),
    "contact_advisor": ("联系顾问", "account", ("联系顾问",)),
    "course_recommend": ("课程推荐", "projects", ("课程", "项目")),
    "faq": ("常见问题", "faq", ("常见问题",)),
    "business_query": ("激活学籍", "account/activate", ("激活", "学籍", "绑定")),
}
STUDENT_ROUTES = {
    "leave": ("请假", "student/leave", ("请假",)),
    "feedback": ("反馈与投诉", "student/feedback", ("反馈", "投诉", "工单")),
    "scores": ("我的成绩", "student/scores", ("成绩",)),
    "academic": ("学业与考务", "student/academic", ("学业", "考务")),
    "progress": ("申请进度", "student/progress", ("进度",)),
}


def register(db, data):
    password_hash = hash_password(data.password) if data.password else "!"
    uid = repo.create_prospect(db, data, password_hash)
    if data.code and not (
        settings.demo_enabled
        and settings.sms_test_code
        and accounts.consume_code(db, data.phone, data.code, scene="register")
    ):
        raise HTTPException(401, "注册验证码无效或已过期")
    return auth.issue(db, accounts.find_by_id(db, uid), "web")


def _study_fields(db, source):
    fields = {k: source[k] for k in repo.STUDY_FIELDS if source.get(k) is not None}
    if teacher_id := fields.get("class_teacher_id"):
        teacher = accounts.find_by_id(db, teacher_id)
        if not teacher or teacher["role_code"] not in STAFF_ROLES:
            raise HTTPException(400, "请指定有效的教职工账号作为班主任")
    return fields


def _preview(target, fields):
    return clean(
        {
            "preview_only": True,
            "user_id": target["user_id"],
            "phone": target["phone"],
            "real_name": target.get("real_name"),
            **fields,
        }
    )


def enroll(db, user, data):
    require(user, *STAFF_ROLES)
    role_id = repo.lock_role(db, "student")
    target = repo.target(
        db, data.user_id, data.phone, allow_new=data.issue_binding_code_only
    )
    uid = target["user_id"]
    student = repo.student_record(db, uid, data.student_no)
    fields = _study_fields(db, data.model_dump())
    if data.preview_only:
        return {
            **_preview(target, fields),
            "issue_binding_code_only": data.issue_binding_code_only,
        }
    if data.issue_binding_code_only:
        # 排除易混字符，也避免随机数字片段被手机号清洗规则改写。
        code = "".join(
            secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(20)
        )
        expires = now() + timedelta(days=7)
        insert(
            db,
            "student_activation_code",
            {
                **fields,
                "student_id": student["id"] if student else None,
                "phone": target["phone"],
                "target_user_id": uid,
                "issued_by": user["user_id"],
                "code": code,
                "expire_time": expires,
            },
        )
        return clean(
            {
                "binding_code": code,
                "expire_time": expires,
                "phone": target["phone"],
                "user_id": uid,
                "student_no": data.student_no,
            }
        )
    return profile(repo.promote(db, uid, role_id, student, fields))


def activate(db, user, data):
    if user["role_code"] == "student":
        raise HTTPException(409, "已是正式学生，无需重复激活")
    require(user, "prospect")
    role_id = repo.lock_role(db, "student")
    uid = user["user_id"]
    target = repo.target(db, uid)
    record = repo.activation_record(db, target, data)
    number = record["student_no"] if record else data.student_no
    student = repo.student_record(
        db, uid, number, record["student_id"] if record else None
    )
    if not record and not (
        student and student["user_id"] == uid and student["student_no"] == number
    ):
        raise HTTPException(400, "学号与手机号未通过核验，请联系教职工确认签约信息")
    fields = _study_fields(db, record or {"student_no": number})
    if data.preview_only:
        return _preview(target, fields)
    updated = repo.promote(db, uid, role_id, student, fields, record)
    return auth.issue(db, updated, "web")


def _cards(data, routes) -> list[dict]:
    cards = []
    for intent, (label, fragment, keywords) in routes.items():
        if data.entry_intent == intent or (
            data.entry_intent is None and any(word in data.query for word in keywords)
        ):
            cards.append(
                {"type": "navigate", "label": label, "target": f"/portal/#{fragment}"}
            )
    return cards[:2]


def _context(query, history):
    def compact(text):
        return " ".join(clean(dify.strip_think(text)).split())[:160]

    lines = []
    for entry in history:
        if isinstance(entry, Message):
            lines.append(f"{entry.role}: {compact(entry.content)}")
        else:
            lines.append(f"问：{compact(entry.query)} 答：{compact(entry.answer)}")
    query = clean(query)
    if not lines:
        return query
    return "历史对话（仅作参考）\n" + "\n".join(lines) + "\n本次问题：" + query


def list_faqs(db, category: str | None = None):
    return repo.list_faqs(db, category)


def _live_facts(db, entry_intent, query):
    stem = repo.question_stem(clean(query))
    if not entry_intent and stem in {"你好", "您好", "嗨"}:
        return ""

    def fetch(resource):
        url = f"{settings.lvqing_base_url.rstrip('/')}/api/lvqing/{resource}"
        if resource == "events":
            url += "?include_ended=false"
        try:
            response = httpx.get(url, timeout=1.5, trust_env=False)
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, dict) and payload.get("code") == 0:
                data = payload.get("data")
                if isinstance(data, dict) and isinstance(data.get(resource), list):
                    return [row for row in data[resource] if isinstance(row, dict)]
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            pass
        return []

    with ThreadPoolExecutor(max_workers=2) as pool:
        catalogs = pool.map(fetch, ("projects", "events"))
        # 请求游标留在当前线程。FAQ 暂不可用时仍可独立使用两个目录。
        try:
            faqs = list_faqs(db)["faqs"]
        except (MySQLError, AttributeError, TypeError):
            faqs = []
        projects, events = catalogs

    facts = (
        "站内实时数据与 FAQ（回答涉及项目、费用、活动场次/时间/名额、注册激活时请严格以本数据为准，"
        "不得编造或改写场次名称；未列出的信息说明需人工核实）\n"
        f"系统指引：{ACTIVATION_GUIDE}。\n"
    )

    def lines(rows, fields, label):
        name = fields[0]
        rows = [row for row in rows if isinstance(row.get(name), str) and row[name]]

        def priority(row):
            title = repo.question_stem(clean(row[name]))
            return not (title in stem or (stem and stem in title))

        rows.sort(key=priority)
        for row in rows:
            values = []
            for key in fields:
                value = row.get(key)
                if isinstance(value, (str, float, int)) and value != "":
                    values.append(clean(str(value)).replace("\n", " "))
                else:
                    values.append("待核实")
            line = label.format(*values)
            yield (
                line if len(line) <= 580 else line[:560] + "…（节选，请核实全文）"
            ) + "\n"

    courses = lines(
        projects,
        ("project_name", "category", "price", "duration"),
        "项目 {}｜{}｜¥{}｜{}",
    )
    sessions = lines(
        events,
        ("event_name", "start_time", "location", "remaining"),
        "活动 {}｜{}｜{}｜余{}席",
    )
    questions = lines(faqs, ("question", "answer"), "FAQ 问：{}｜答：{}")
    # 限制单条长度并轮流取数，长答案也给另外两个目录保留首条空间。
    for group in zip_longest(courses, sessions, questions, fillvalue=""):
        for line in group:
            if len(facts) + len(line) <= 2000:
                facts += line
    return facts


def _local_answer(text):
    topics = []
    if any(word in text for word in ("学费", "费用", "价格")):
        topics.append(
            "项目报价请查看官网项目目录，住宿、保险等费用是否包含在内，请与顾问核对书面费用清单。"
        )
    if any(word in text for word in ("讲座", "报名", "活动")):
        topics.append(
            "活动报名请在官网「活动与讲座」选择场次，填写姓名与联系方式，核对后确认报名。满员可申请候补。"
        )
    if any(
        word in text
        for word in ("常见问题", "激活", "签约", "学籍", "绑定", "注册", "学号")
    ):
        topics.append(ACTIVATION_GUIDE)
    return (
        "\n".join(topics)
        or "您好！可咨询留学课程、费用和讲座报名。您想去哪个国家，计划何时入学？"
    )


def _customer_chat(db, data, visitor):
    flow = wecom_portal.get_portal()["flows"].get(M2, {})
    key = settings.wecom_flow_keys.get(M2)
    cards = _cards(data, CUSTOMER_ROUTES)
    query = data.query
    if data.entry_intent:
        label = cards[0]["label"] if cards else "日常咨询"
        query = f"【{label}】{query}"
    text = _context(query, data.client_history)
    answer = ""
    if flow.get("enabled") and "prospect" in flow.get("allowed_roles", []) and key:
        text = _live_facts(db, data.entry_intent, data.query) + text
        if flow.get("kind") == "dify_workflow":
            outputs = dify.workflow(
                key, visitor, {flow.get("input_field", "text"): text}
            )
            answer = dify.workflow_answer(outputs)
        else:
            params = {"inputs": {}, "user": visitor, "query": text}
            result = dify.invoke("chat-messages", key, params)
            if isinstance(result.get("answer"), str):
                answer = clean(dify.strip_think(result["answer"]))
    return {
        "route": "customer_service",
        "memory_mode": "browser",
        "answer": answer or _local_answer(query),
        "conversation_id": "",
        "source": "dify" if answer else "local_rule",
        "cards": cards,
    }


def chat(db, token, data, visitor):
    if not token:
        return _customer_chat(db, data, visitor)
    user = profile(accounts.session_user(db, token))
    if user["role_code"] == "prospect":
        return _customer_chat(db, data, f"prospect_{user['user_id']}")
    if user["role_code"] != "student":
        raise HTTPException(403, "教职工请前往内部员工工作台使用企业助手")
    body = Chat(query=data.query, conversation_id=data.conversation_id)
    result = assistant.chat(db, user, token, body)
    return {
        "route": "student_service",
        "memory_mode": "server",
        "answer": result["answer"],
        "conversation_id": result.get("conversation_id"),
        "source": result["source"],
        "followups": result.get("followups", []),
        "cards": _cards(data, STUDENT_ROUTES),
    }
