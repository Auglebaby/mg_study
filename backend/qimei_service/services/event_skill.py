"""M4-02 公开活动与项目查询。只读公开目录，不发送学生身份、原话或报名请求。"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta
from http.client import HTTPException
from urllib import request

from sqlalchemy import func, select

from config import settings
from models import StudentChatMessage
from services import assistant_policy as policy
from utils import now

INTENT = "event_query"
_TOPIC = re.compile(r"活动|讲座|说明会|宣讲会?|分享会|公开课|开放日|沙龙|研讨会|交流会|招生会")
# 连接词只在两个活动类别之间忽略，保留“和田”等地点及主题中的同字。
_CATEGORY_LIST = re.compile(
    rf"(?:{_TOPIC.pattern})(?:\s*(?:和|与|以及|及|或|或者|跟|、|/|&)\s*(?:{_TOPIC.pattern}))*"
)
_ORDINAL = re.compile(r"第([一二三四五1-9])(?:个|场|项|条)")
_CHOICE = "你想报名第几场"
_SELECTION = rf"(?:{_ORDINAL.pattern}|这场|那场|这个|那个)(?:活动|讲座|说明会)?"
_SIGNUP = re.compile(
    rf"(?:{_SELECTION})?(?:我想要|我要|我想|想|我)?(?:麻烦|请)?(?:帮我|给我|帮忙)?"
    rf"(?:报名(?:参加)?|报个名|参加|申请候补|候补)(?:一下)?(?:{_SELECTION})?[吧啊呀！!。]*"
)


def wants_signup(text: str) -> bool:
    return bool(_SIGNUP.fullmatch(re.sub(r"\s+", "", text)) and len(_ORDINAL.findall(text)) <= 1)


_FOLLOW = re.compile(
    r"(?:第[一二三四五1-9][场个项条]|这场|那场|余位|名额|满了|还有位|还有票|"
    r"哪里举办|在哪|地点|地址|几号|几点|什么时候|怎么报名|如何报名|报名方式|可以报名|想报名|怎么参加)"
)
_SKIP = re.compile(
    r"留学圈|帖子|发帖|活动量|活动范围|活动能力|活动策划|活动方案|活动总结|如何组织|怎么写|写一|"
    r"不想参加|不参加|不报名|不想报名|不要报名|提醒我|设置提醒|我的申请进度|我的成绩|我的报名|我报名的|报名记录|我报过|已报名|我参加过|"
    r"取消报名|退费|退款|转人工|投诉|请假|记住我"
)
# 只剥离问法，保留未识别的城市和主题，避免无匹配时返回无关活动。
_FILLER = re.compile(
    r"请问|麻烦|帮我|给我|查看|查阅|浏览|列出|搜索|看一下|查一下|查查|查询|看看|推荐|一下|了解|告诉我|想知道|最近|近期|"
    r"这几天|最近的|接下来|目前|现在|即将|开展|举行|举办|有什么|有哪些|有没有|什么|哪些|可以|能够|可以去|"
    r"列表|清单|全部|所有|适合我|参加|报名|预约|参与|关于|有关|相关|方面|线上|在线|线下|现场|留学|学院的|"
    r"今天|明天|后天|本周末|这周末|周末|这周|本周|下周|本月|这月|"
    r"怎么|如何|安排|还有|名额|余位|地点|时间|在哪里|什么时候|几场|几号|几点|现在|都|哪儿|吗|"
    r"我们|学校|平台|你们|镁学|齐镁|我想|我要|我能|我可以|想听|一场|一些|想看|问下|我|"
    r"[的了是有在能可去吗呢呀啊吧么嘛啦没请想要，,。？！!?、\s]"
)
log = logging.getLogger("qimei.event_skill")


def matches(text: str) -> bool:
    return bool(_TOPIC.search(text) and not _SKIP.search(text))


def previous_context(db, session, text: str, original: str) -> tuple[list[int], bool]:
    """仅用本人本会话上一条活动清单中的稳定编号，禁记、清空、超时后不接续。"""
    signup = wants_signup(text)
    if (not settings.memory_enabled or not session or session.last_intent != INTENT
            or len(text) > 50 or not (signup or _FOLLOW.search(text)) or _SKIP.search(text)
            or policy.no_memory(original) or policy.no_memory(text)):
        return [], False
    # 明确给出了新主题或地区时重新筛选，只有指代或序号才继承上次清单。
    if _TOPIC.search(text) and not (_ORDINAL.search(text) or re.search("这场|那场|这个|那个", text)):
        return [], False
    # create_time 由数据库生成，过期判断使用同一时钟。
    row = db.execute(select(StudentChatMessage, func.now()).where(
        StudentChatMessage.student_id == session.student_id,
        StudentChatMessage.session_id == session.id,
        StudentChatMessage.role == "assistant",
        StudentChatMessage.id > (session.memory_after_id or 0),
    ).order_by(StudentChatMessage.id.desc()).limit(1)).first()
    if not row:
        return [], False
    last, db_time = row
    if (last.memory_excluded or last.intent_code != INTENT
            or last.create_time < db_time - timedelta(minutes=30)):
        return [], False
    if _CHOICE in last.content and _ORDINAL.fullmatch(text.strip(" 。！!")):
        signup = True
    ids = [int(n) for n in re.findall(r"^\d+\. .+（活动编号 (\d+)）$", last.content, re.M)]
    return ids, signup


def _text(value) -> str:
    # 目录内容只作为纯文本显示，禁止嵌入 Markdown 链接和联系人。
    text = " ".join(str(value or "").split())
    text = re.sub(r"[\w.+-]+@[\w.-]+\.\w+|1[3-9]\d{9}", "（联系方式已隐藏）", text)
    return re.sub(r"[\[\]*_\x60<>]", "", text)[:120]


def _public_rows(key: str) -> list[dict]:
    path = {"events": "/api/lvqing/events?include_ended=false", "projects": "/api/lvqing/projects"}[key]
    url = settings.lvqing_base_url.rstrip("/") + path
    with request.urlopen(request.Request(url, method="GET"), timeout=min(settings.http_timeout, 4)) as reply:
        raw = reply.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("活动目录过大")
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict) or payload.get("code") != 0:
        raise ValueError("活动服务返回错误")
    rows = payload["data"][key]
    if not isinstance(rows, list):
        raise ValueError("公开目录格式错误")
    return rows


def project_answer(topic: str) -> tuple[str, dict]:
    data = {"submitted": False, "available": False, "projects": []}
    projects = []
    try:
        for project in _public_rows("projects"):
            if not isinstance(project, dict) or type(project.get("id")) is not int:
                raise ValueError("无效的项目编号")
            if project["status"] != 1:
                continue
            name = _text(project["project_name"])
            if not name:
                raise ValueError("缺少项目名称")
            category = _text(project.get("category"))
            target = " ".join((name, category, _text(project.get("description")), _text(project.get("tags"))))
            if topic and topic not in target and not (topic == "德国" and "中德" in target):
                continue
            projects.append({"id": project["id"], "project_name": name, "category": category})
    except (OSError, HTTPException, ValueError, KeyError, TypeError, OverflowError) as exc:
        log.warning("读取公开项目失败 (%s)", type(exc).__name__)
        return "暂时无法读取公开项目，请稍后重试或打开官网项目页。", data
    data.update(available=True, projects=projects[:5], total=len(projects))
    if not projects:
        return "官网暂时没有符合条件的公开项目。", data
    lines = [f"{i}. {row['project_name']}" for i, row in enumerate(projects[:5], 1)]
    title = f"找到 {len(projects)} 个公开项目" + ("，先列出前 5 个" if len(projects) > 5 else "")
    return "\n".join([title, *lines]), data


def _catalog(current: datetime) -> list[dict]:
    rows = _public_rows("events")
    results = []
    for item in rows:
        if not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] <= 0:
            raise ValueError("无效的活动编号")
        if item["status"] not in ("upcoming", "ongoing"):
            continue
        start = datetime.fromisoformat(item["start_time"])
        end = datetime.fromisoformat(item["end_time"]) if item.get("end_time") else None
        if (end and end <= current) or (not end and start.date() < current.date()):
            continue
        seats = item.get("remaining")
        if seats is not None and (type(seats) is not int or seats < 0):
            raise ValueError("无效的活动余位")
        if not isinstance(item.get("event_name"), str) or not _text(item["event_name"]):
            raise ValueError("缺少活动名称")
        results.append(dict(id=item["id"], event_name=_text(item["event_name"]),
                            event_type=_text(item.get("event_type")), location=_text(item.get("location")),
                            start_time=start.isoformat(" ", "minutes"),
                            end_time=end.isoformat(" ", "minutes") if end else None,
                            registration_open=item["status"] == "ongoing" or start >= current,
                            remaining=seats, is_full=seats == 0 or item.get("is_full") is True,
                            description=_text(item.get("description"))))
    return sorted(results, key=lambda e: (e["start_time"], e["id"]))


def _in_period(text, day, today):
    if "周末" in text and day.weekday() < 5:
        return False
    monday = today - timedelta(days=today.weekday())
    if re.search("这周|本周|下周|周末", text):
        week = monday + timedelta(days=7 if "下周" in text else 0)
        return week <= day < week + timedelta(days=7)
    if re.search("本月|这月", text):
        return (day.year, day.month) == (today.year, today.month)
    for offset, word in enumerate(("今天", "明天", "后天")):
        if word in text:
            return day == today + timedelta(days=offset)
    return True


def _matches(item, text, current):
    start = datetime.fromisoformat(item["start_time"])
    if re.search("可以报名|能报名|可报名", text) and (item["is_full"] or not item["registration_open"]):
        return False
    if not _in_period(text, start.date(), current.date()):
        return False
    if re.search("线上|在线", text) and item["event_type"] != "online":
        return False
    if re.search("线下|现场", text) and item["event_type"] != "offline":
        return False
    if "讲座" in text and "活动" not in text and not re.search(
            "讲座|说明会|宣讲|分享会|公开课|研讨会|讲堂|沙龙", item["event_name"]):
        return False
    if re.search("说明会|公开课|开放日|分享会|宣讲会|沙龙|研讨会|交流会", text):
        if not any(word in item["event_name"] for word in _TOPIC.findall(text) if word != "活动"):
            return False
    query = _FILLER.sub(" ", _CATEGORY_LIST.sub(" ", text))
    target = " ".join((item["event_name"], item["location"], item["description"])).lower()
    return all(word.lower() in target or (word == "德国" and "中德" in target) for word in query.split())


def _line(index, item):
    mode = {"online": "线上", "offline": "线下"}.get(item["event_type"], "")
    location = item["location"] or "地点待公布"
    seats = item["remaining"]
    capacity = "名额已满" if item["is_full"] else (f"余 {seats} 席" if seats is not None else "余位未公布")
    if not item["registration_open"]:
        capacity = "已开始，报名已截止"
    time = item["start_time"]
    if item["end_time"]:
        end = item["end_time"]
        time += "–" + (end[11:] if end[:10] == time[:10] else end)
    return (f"{index}. {item['event_name']}（活动编号 {item['id']}）\n"
            f"   {time} · {mode} {location} · {capacity}")


def answer(text: str, ids: list[int], signup: bool = False) -> tuple[str, dict]:
    """每次都重查目录。只展示场次，报名及候补沿用门户的确认步骤。"""
    current = now()
    data = {"events": [], "available": False, "submitted": False}
    try:
        items = _catalog(current)
    except (OSError, HTTPException, ValueError, KeyError, TypeError, OverflowError) as exc:
        log.warning("读取公开活动失败 (%s)", type(exc).__name__)
        return "暂时无法读取活动安排，请稍后重试，或打开「活动讲座」查看。", data
    data["available"] = True
    ordinal = _ORDINAL.search(text)
    if ids:
        if ordinal:
            number = ordinal[1]
            index = int(number) if number.isdigit() else "一二三四五".index(number) + 1
            if index > len(ids):
                return "上一份清单里没有这一场，请核对序号。", data
            ids = [ids[index - 1]]
        fresh = {item["id"]: item for item in items}
        items = [fresh[i] for i in ids if i in fresh]
        if not items:
            return "上次查看的场次已不在当前活动清单，请重新查询。", data
    elif ordinal or wants_signup(text):
        return "请先查询近期活动，再告诉我想看第几场。", data
    else:
        query = re.split(r"[，,。](?:这次|本次|请)?(?:别|不要|不用)", text)[0]
        items = [i for i in items if _matches(i, query, current)]
    if not items:
        return "暂无符合条件的活动或讲座，可以换个时间、地点或主题再查。", data
    data["total"] = len(items)
    data["events"] = [{k: v for k, v in e.items() if k != "description"} for e in items[:5]]
    title = f"找到 {len(items)} 场活动" + ("，先列出最近 5 场" if len(items) > 5 else "") + "（北京时间）"
    lines = [_line(i, e) for i, e in enumerate(data["events"], 1)]
    if signup and ids:
        if len(ids) > 1:
            lines.append(f"{_CHOICE}？请回复场次序号，或点击对应场次的按钮。")
        elif items[0]["registration_open"]:
            data["signup_event_id"] = items[0]["id"]
            action = "申请候补" if items[0]["is_full"] else "报名"
            lines.append(f"请在{action}表单中填写姓名和联系方式，核对场次后确认。目前尚未提交。")
        else:
            lines.append("该场已开始，报名已截止，未提交申请。")
    elif re.search("报名|参加|预约|候补", text):
        lines.append("请打开「活动讲座」，选择对应场次，核对信息后确认报名或申请候补。本次未提交报名。")
    return "\n".join([title, *lines]), data
