"""M4-07 学生的网页与助手共用同一份只读进度。"""
from datetime import datetime
import re

import httpx

from exceptions import ApiError
from services import zenan_crm, upsell_service

INTENT = "inquiry_progress"
STAGES = {"reviewing": "正在核对咨询需求", "planning": "正在准备升学方案", "ready": "升学方案已备好",
          "closed": "本次咨询已结束"}
UNAVAILABLE = "暂时无法核实最新进度，请稍后刷新"
WAITING = "咨询已登记，暂无后续公开进度"


def matches(content, previous=False):
    text = re.sub(r"\s+", "", content.lower())
    if re.search(r"不用再查|别查|不要查|不查|换顾问|顾问交接|申请进度|签证进度|文书进度|预约.{0,6}咨询", text):
        return False
    subject = re.search(r"crm|升学咨询|咨询(?:意向|登记|进度|跟进|记录)|(?:硕士|博士|硕博|读研|留学)咨询|升学意向|我的意向|登记的咨询", text)
    question = re.search(r"进度|跟进|进展|状态|处理|回复|联系|更新|查|情况|到哪|怎么样|看下|看看|有人管|有消息|记录|受理", text)
    if subject and question:
        return True
    return bool(previous and len(text) <= 36 and not re.search(r"考试|成绩|提醒|申请|文书|签证|请假|投诉|推荐|报名|学校", text)
                and re.search(r"上次|最近|最新|跟进|什么时候|有更新|有消息|联系我|详细|进展|再查|下一步|需要我做什么|有回复", text))


def _public(events):
    if not isinstance(events, list):
        raise ValueError
    timeline = []
    for event in events:
        if not isinstance(event, dict) or type(event.get("sample")) is not bool:
            raise ValueError
        time = datetime.strptime(event["time"], "%Y-%m-%d %H:%M:%S").isoformat(sep=" ")
        label = STAGES[event["stage"]] + ("（联调样例，未实际联系）" if event["sample"] else "")
        timeline.append({"progress_label": label, "progress_time": time})
    return timeline


def enrich(rows, token):
    pushed = [row for row in rows if row["status"] == "pushed"]
    if not pushed:
        return
    try:
        items = zenan_crm._request("student-progress", token)["items"]
        if not isinstance(items, list):
            raise ValueError
        by_id = {item["registration"]: _public(item["events"]) for item in items
                 if type(item["registration"]) is int}
        if len(by_id) != len(items):
            raise ValueError
    except (httpx.HTTPError, ApiError, KeyError, ValueError, TypeError):
        by_id = {}
    for row in pushed:
        history = by_id.get(row["id"])
        row["progress_label"] = (UNAVAILABLE if history is None else
                                 history[0]["progress_label"] if history else WAITING)
        if history:
            row["progress_time"] = history[0]["progress_time"]
            row["progress_history"] = history[1:]


def answer(db, user, token, content):
    rows = upsell_service.list_leads(db, user)
    if not rows:
        return "你还没有登记升学咨询。可以在「生活与成长 → 升学与成长 → 我的意向」登记。", {}
    if "退订" not in content:
        rows = [row for row in rows if row["status"] != "opted_out"]
    if not rows:
        return "你的历史意向已退订，暂无进行中的升学咨询。", {}
    enrich(rows, token)
    lines = []
    for row in rows[:5]:
        title = " · ".join(filter(None, [row["intended_country"], row["interest_type"]]))
        stage = row.get("progress_label", row["status_label"])
        time = row.get("progress_time")
        lines.append(f"{title}：{stage}" + (f"。更新于 {time}" if time else "") + "。")
    if len(rows) > 5 or re.search("详细|历史|全部", content):
        lines.append("在「生活与成长 → 升学与成长 → 我的意向」点开记录，可查看各次公开进度。")
    if re.search("联系|回复|电话", content):
        lines.append("公开进度不能证明老师已联系你，请以实际收到的消息或来电为准。")
    if re.search("下一步|需要我做什么", content):
        lines.append("如需补充材料，请以老师的具体通知为准。")
    return "\n".join(lines), {}
