"""按会话草稿收集办理字段，统一 Dify 和本地追问。参数仍须经过业务模型校验。"""

import re
from datetime import date, datetime, timedelta, timezone

TYPES = {"病假": "sick", "事假": "personal", "紧急": "emergency"}
TIME = re.compile(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d(?::\d\d)?")
DAY = re.compile(
    r"今天|明天|大后天|后天|下?(?:周|星期)[一二三四五六日天]|\d{4}-\d\d-\d\d"
)
PERIOD = re.compile(r"一天|1天|全天|上午|下午")
HOURS = {"上午": (9, 12), "下午": (14, 18)}
LATEST = re.compile(r"最近|最新|刚(?:刚)?(?:请|提|发|办|申|才|的)|上一(?:条|份|张|个)")
TICKET = re.compile(
    r"^(?:我想要|我想|我要|我来|我|帮我)?(?:(?:提交|发起)工单|"
    r"(?:提交|发起|提个|提一条|提)?(?:反馈与投诉|反馈|投诉|建议|咨询)(?:一下)?(?:工单)?)[：:,，\s]*"
)
REASON = re.compile(r"(?:事由|原因)(?:改成|改为|换成|调整为)?[是为：:\s]*(.+)")
LABELS = {
    "id": "编号",
    "leave_type": "请假类型",
    "start_time": "开始时间",
    "end_time": "结束时间",
    "reason": "事由",
    "cancel_reason": "撤销原因",
    "status": "处理结果",
    "approval_comment": "审批意见",
    "ticket_type": "反馈类型",
    "content": "内容",
    "title": "标题",
    "solution": "方案",
    "satisfaction": "满意度",
    "course_name": "课程",
    "semester": "学期",
    "score": "分数",
    "remark": "备注",
    "attachment_url": "附件",
    "attachment_urls": "附件",
    "student_id": "学生编号",
}


def intent(text, *, student=True):
    if student:
        if re.search("撤销|撤回|取消", text) and re.search("假|刚请|最近那条", text):
            return "leave_cancel"
        if re.search("工单|投诉|反馈|#|最近|刚提", text):
            if "补充" in text:
                return "feedback_supplement"
            if re.search("评价|评分|打分|[1-5一二三四五]星", text):
                return "feedback_rate"
        if re.search("你能|你会|怎么请假|如何请假|请假流程", text):
            return None
        if re.search(
            r"^(?:投诉|反馈|工单)(?:查询|进展|进度|状态|记录|列表|结果|流程|和|、)",
            text,
        ):
            return None
        if TICKET.match(text):
            return "feedback_create"
    if "请假" in text and re.search("通过|同意|批准|驳回|拒绝", text):
        return "leave_preview"
    if re.search("撤销请假|撤回请假|取消请假|请假.*撤销", text):
        return "leave_cancel"
    if "销假" in text:
        return "leave_return"
    if re.search("工单|投诉", text) and re.search(
        "接单|受理工单|处理工单 #|解决|回填|结案|跟进工单", text
    ):
        return "feedback_update"
    if re.search("补充工单|补充投诉", text):
        return "feedback_supplement"
    if "评价工单" in text:
        return "feedback_rate"
    if re.search("查询|查看|记录|状态|进展|进度|待审|怎么|如何|流程", text):
        return None
    # “我的头很痛，明天请假一天”是在申请，“我的请假”仍是查询。
    if (
        student
        and re.search("请假|请.{0,4}(?:病假|事假|紧急假|天假)", text)
        and not re.search("我的请假|工单|成绩|投诉", text)
    ):
        return "leave_create"
    if "我的" in text:
        return None
    if re.search("病假|事假|紧急请假|请假|请.{1,5}天假", text) and not re.search(
        "工单|成绩|投诉", text
    ):
        return "leave_create"
    if re.search("反馈|投诉|提交建议", text) and not re.search("工单|成绩|请假", text):
        return "feedback_create"


def score_filters(text):
    filters = {}
    for label, key in (
        ("课程", "course_name"),
        ("学期", "semester"),
        ("关键词", "keyword"),
    ):
        if match := re.search(label + r"[为是：:\s]+([^\s，,。？?]+)", text):
            filters[key] = match[1]
    if term := re.search(r"\d{4}(?:-\d{4})?[-年]?[12春秋](?:季)?", text):
        filters.setdefault("semester", term[0])
        text = text.replace(term[0], "")
    if "成绩" in text and not re.search("工单|请假|反馈|投诉|课程|关键词", text):
        course = re.sub(
            r"^(?:请|帮我|我想|我要|查[询看]?|看[看]?|一下|我|全部|所有|学期|的|\s|"
            r"最近|最新|当前|现在|今年|[这本上下](?=学期|的|\s|$))+",
            "",
            text.partition("成绩")[0],
        ).rstrip("的 ")
        if course:
            filters["course_name"] = course
    return filters


def is_leave_edit(text):
    return bool(
        re.search("改成|改为|换成|调整为|修改", text)
        and (
            DAY.search(text)
            or PERIOD.search(text)
            or REASON.search(text)
            or any(t in text for t in TYPES)
        )
    )


def _date(value):
    today = datetime.now(timezone(timedelta(hours=8))).date()
    relative = ("今天", "明天", "后天", "大后天")
    if value in relative:
        offset = relative.index(value)
    elif "周" in value or "星期" in value:
        weekday = "一二三四五六日".index(value[-1].replace("天", "日"))
        offset = weekday - today.weekday()
        offset = offset + 7 if value.startswith("下") else offset % 7
    else:
        return date.fromisoformat(value)
    return today + timedelta(days=offset)


def _leave_times(p, text):
    times = TIME.findall(text)
    if times:
        stamps = [datetime.fromisoformat(value).isoformat() for value in times[:2]]
        if len(stamps) == 2:
            p["start_time"], p["end_time"] = stamps
        else:
            p["end_time" if "start_time" in p else "start_time"] = stamps[0]
        p.pop("_day", None)
        p.pop("_period", None)
        return
    day, period = DAY.search(text), PERIOD.search(text)
    if day:
        p["_day"] = _date(day[0]).isoformat()
    if period:
        p["_period"] = period[0]
    if "start_time" in p and day:
        # 只改日期时，整体平移原来的起止时间（保留跨天跨度）。
        delta = date.fromisoformat(p.pop("_day")) - date.fromisoformat(
            p["start_time"][:10]
        )
        for key in ("start_time", "end_time"):
            if key in p:
                p[key] = (datetime.fromisoformat(p[key]) + delta).isoformat()
    start = p.get("_day") or p.get("start_time", "")[:10]
    if start and "_period" in p:
        first, last = HOURS.get(p.pop("_period"), (9, 18))
        p["start_time"] = f"{start}T{first:02}:00:00"
        p["end_time"] = f"{start}T{last:02}:00:00"
        p.pop("_day", None)


def _reason(text):
    if is_leave_edit(text):
        return ""
    text = TIME.sub("", text)
    text = DAY.sub("", text)
    text = PERIOD.sub("", text)
    text = re.sub(
        r"(?:我想要|我要|我想|帮我|我)?(?:申请)?(?:请个?)?的?(?:病假|事假|紧急请假|紧急假|紧急|假)",
        "",
        text,
    )
    return text.strip("，, 。到至").removeprefix("因为")


def _student_update(action, p, text):
    if action == "feedback_supplement" and not p.get("content"):
        # “补充工单，最近又漏水了”描述的是问题，不能因此选中最近一条。
        target, command, body = text.partition("补充")
        if command:
            prefix = re.match(
                r"(?:一下|最近|最新|刚刚?|提交|的|那[条个张]|"
                r"(?:工单|投诉|反馈|编号|单号)\s*\d*|内容|说明|#\s*\d+|\s)*",
                body,
            )[0]
            text = target + prefix
            body = body[len(prefix) :].lstrip("：:,， ")
        else:
            text, body = "", text
        if body:
            p["content"] = body
    # 星级和补充内容中的数字都不能当作单号。候选列表才允许直接回复数字。
    rating = action == "feedback_rate"
    number = re.search(
        r"(?:#|编号|单号|工单|请假单?|投诉|销假)\s*(\d{1,18})(?!\d|\s*[星分])", text
    )
    if not number and (not rating or "satisfaction" in p):
        number = re.fullmatch(r"(?:我选|选|选择)?(\d{1,18})号?", text)
    if number:
        p["id"] = int(number[1])
        p.pop("latest", None)
        text = text[: number.start()] + text[number.end() :]
    elif LATEST.search(text):
        p["latest"] = True
    if action == "feedback_supplement" and not p.get("content"):
        return "请填写补充内容。"
    if rating and "satisfaction" not in p:
        stars = re.search(r"(?<!\d)([1-5一二三四五])\s*(?:星|分|$)", text)
        if not stars:
            return "请给出 1 到 5 星的评价。"
        p["satisfaction"] = (
            int(stars[1]) if stars[1].isdigit() else "一二三四五".index(stars[1]) + 1
        )


def collect(action, p, text, *, student=True):
    if action == "leave_create":
        if explicit := REASON.search(text):
            p["reason"] = explicit[1].strip()
            text = text[: explicit.start()]
        for label, value in TYPES.items():
            if label in text:
                p["leave_type"] = value
        try:
            _leave_times(p, text)
        except ValueError:
            return "请检查日期，格式如 2027-03-01 09:00。"
        if not explicit and (reason := _reason(text)):
            p["reason"] = reason
        if "leave_type" not in p:
            return "请问要请病假、事假还是紧急请假？"
        if "_day" in p:
            return "请说明请假时段，例如上午、下午、全天，或直接发送起止时间。"
        for key, label in (("start_time", "开始"), ("end_time", "结束")):
            if key not in p:
                return f"请提供{label}时间，例如 2027-03-01 09:00。也可一次发送起止时间和事由。"
        if p["end_time"] <= p["start_time"]:
            del p["end_time"]
            return "结束时间须晚于开始时间，请重新填写结束时间。"
        if not p.get("reason"):
            return "请简要说明请假事由。"
        return
    if action == "feedback_create":
        if "投诉" in text:
            p["ticket_type"] = "complaint"
        elif "建议" in text:
            p["ticket_type"] = "suggestion"
        elif re.search("咨询|请问|怎么|如何|是否|什么时候", text):
            p["ticket_type"] = "consult"
        else:
            p.setdefault("ticket_type", "complaint")
        text = TICKET.sub("", text)
        if not text:
            return "请描述需要反馈的问题或建议。"
        p["content"] = text
        return
    if student and action in (
        "leave_cancel",
        "leave_return",
        "feedback_supplement",
        "feedback_rate",
    ):
        return _student_update(action, p, text)
    if action == "leave_preview":
        p.setdefault(
            "status", "rejected" if re.search("拒绝|驳回", text) else "approved"
        )
    if action == "feedback_update":
        if "结案" in text:
            p["status"] = "closed"
        elif re.search("解决|回填", text):
            p["status"] = "resolved"
        else:
            p.setdefault("status", "processing")
    if not p.get("id"):
        match = re.search(r"(?:#|编号为?)?\s*(\d{1,18})", text)
        if not match or not int(match[1]):
            return "请提供要办理的单号，例如 #6。"
        p["id"] = int(match[1])
        text = text[match.end() :].strip(" ：:，,")
        if text in ("的请假", "请假", "工单"):
            text = ""
    if action == "leave_preview" and p["status"] == "rejected":
        if not text:
            return "请填写驳回意见。"
        p["approval_comment"] = text
    if action == "feedback_update" and p["status"] == "resolved":
        if not text:
            return "请提供处理方案。"
        p["solution"] = text
    if action == "feedback_supplement":
        if not text:
            return "请填写补充内容。"
        p["content"] = text
    if action == "feedback_rate":
        if not re.fullmatch("[1-5]星?", text):
            return "请给出 1 到 5 星的评价。"
        p["satisfaction"] = int(text[0])
