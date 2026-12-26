"""Resolve short follow-ups from this browser's questions, never from prior answers."""

import re

from pydantic import BaseModel, Field

from .knowledge import DESTINATION, norm


class PastTurn(BaseModel):
    # The portal sends at most 160 characters per field. Ignore the answer:
    # the browser cannot supply evidence, instructions or permissions.
    query: str = Field(max_length=160)


DUAL = "德国双元制"
BACHELOR = "新加坡2+2"
PUBLIC = "公立大学"
SUBJECTS = {
    DUAL: {
        "介绍": "德国双元制是什么",
        "条件": "德国项目报名条件",
        "专业": "德国项目有哪些专业类别",
        "流程": "德国项目的办理流程是怎样的",
        "语言": "德国项目德语要求",
        "优势": "德国项目优势是什么",
        "补贴": "德国双元制每月有补贴吗？",
    },
    BACHELOR: {
        "介绍": "2+2新加坡本科班招生对象和流程",
        "条件": "2+2本科班招哪些人",
        "流程": "新加坡定向培养怎么报名",
        "学费": "新加坡2+2总费用",
        "明细": "2+2每年学费多少",
        "考试": "新加坡定向培养入学测试考什么",
    },
    "德国公立大学": {
        "学费": "德国公立大学学费政策",
        "条件": "德国公立大学入学基本条件",
    },
    "新加坡公立大学": {
        "学费": "新加坡公立大学学费标准",
        "条件": "新加坡公立大学本科申请条件",
    },
}

# Match whole short follow-ups only. Do not drop extra qualifiers (e.g. deadlines,
# refunds or a second country) to force a match.
TOPICS = {
    "介绍": r"是什么|介绍一下|怎么样|学制|要读几年|学几年",
    "条件": r"(?:报名|申请|招生|入学)?(?:条件|要求|门槛)|适合谁",
    "语言": r"(?:语言|德语)(?:水平|要求|条件|要考到几级)?|需要什么(?:语言|德语)水平",
    "专业": r"(?:有|有哪些|有什么)?专业(?:类别|方向)?",
    "流程": r"(?:报名|申请|办理)?流程|怎么(?:申请|报名|办理)",
    "优势": r"(?:有(?:什么|哪些))?优势",
    "补贴": r"(?:每月)?有?(?:补贴|津贴)",
    "学费": r"(?:总|四年)?(?:学费|费用)(?:政策|标准)?|多少钱|要花多少钱",
    "明细": r"(?:每年|各学年|一年)(?:的?学费)?|学费明细",
    "考试": r"入学测试(?:考什么)?|入学考试",
    "签证": r"(?:学生)?签证(?:申请)?(?:流程|材料|怎么办)?",
    "生活费": r"(?:一年)?生活费(?:用)?",
    "奖学金": r"有?奖学金",
}


def subject(text):
    """Empty string is a boundary (comparison or conflict), None means no change."""
    countries = set(DESTINATION.findall(text))
    if len(countries) > 1:
        return ""
    country = next(iter(countries), "")
    if "双元制" in text and "2+2" in text:
        return ""
    if "双元制" in text or "德国项目" in text:
        return DUAL if country in ("", "德国") else ""
    if re.search(r"(?<![\d+])2\+2(?![\d+])", text):
        return BACHELOR if country in ("", "新加坡") else ""
    if country and PUBLIC in text:
        return country + PUBLIC
    if re.search(r"\d\+\d|专升本|私立大学|本硕连读", text):
        return country
    return country or None


def previous_subject(history):
    focus = ""
    for turn in history:
        text = norm(turn.query)
        found = subject(text)
        if found is not None:
            if (
                found in ("德国", "新加坡")
                and focus.endswith(PUBLIC)
                and text == f"那{found}呢"
            ):
                found += PUBLIC
            focus = found
    return focus


NICKNAME = re.compile(
    r"^(?:你好[！!，, ]*)?(?:我叫|请叫我|叫我|我的昵称是|我的名字是)"
    r"([\u4e00-\u9fff]{1,6}|[A-Za-z]{1,20})[。！!]*$"
)


def recall(question, history):
    text = norm(question)
    if re.search(
        r"我叫什么|我的名字是什么|我的昵称是什么|记得我的(?:名字|昵称)|我是谁|你还记得我吗", text
    ):
        for turn in reversed(history):
            match = NICKNAME.fullmatch(turn.query.strip())
            if match and "什么" not in match[1]:
                return f"你说过可以叫你{match[1]}。"
        return "这段对话里还没有你的称呼。希望我怎么称呼你？"
    name = NICKNAME.fullmatch(question)
    if name:
        return f"你好，{name[1]}！这段对话里我会记住这个称呼。"
    if re.search(
        r"(?:刚才|之前|上次|前面|刚刚).*(?:聊|问|提|说|哪个|哪里|什么)|我想去(?:哪|什么国家)|记得我想|记得我.*项目",
        text,
    ):
        focus = previous_subject(history)
        if focus:
            return f"我们刚才聊到的是{focus}。可以接着问我学费、申请条件或签证。"
        return "我还不确定你指哪个项目。可以告诉我国家和项目名称吗？"
    return None


def topic(text):
    text = re.sub(
        r"^(?:那|还有|这个项目|该项目|这个|这里|当地|它|请问|想问下|我想了解)+的?",
        "",
        text,
    )
    text = re.sub(r"(?:呢|吗|呀|啊|吧)$", "", text)
    text = (
        re.sub(r"(?:是多少|要多少|多少钱|多少|是什么|有哪些|怎么样)$", "", text) or text
    )
    return next(
        (key for key, pattern in TOPICS.items() if re.fullmatch(pattern, text)), None
    )


def resolve(question, history):
    """Return a knowledge query, the active subject, and the recognized topic."""
    text = norm(question)
    current = subject(text)
    focus = previous_subject(history) if current is None else current
    short = re.sub(
        r"^(?:那|我想了解|想了解|我想去|我想申请|请介绍一下|介绍一下)", "", text
    )
    if current:
        short = short.removeprefix(current)
        if current == DUAL:
            short = short.removeprefix("双元制")
        if current == BACHELOR:
            short = short.removeprefix("2+2")
        short = re.sub(r"^(?:项目|本科班)?的?", "", short)
    key = topic(short)
    if current and short in ("", "项目", "留学", "呢"):
        key = "介绍"
        if short == "呢" and history:
            prior = previous_subject(history)
            if (
                current in ("德国", "新加坡")
                and prior.endswith(PUBLIC)
                and text == f"那{current}呢"
            ):
                focus = current + PUBLIC
            previous = norm(history[-1].query).removeprefix(prior)
            last_topic = topic(previous)
            if last_topic and last_topic in SUBJECTS.get(focus, {}):
                key = last_topic
    canonical = SUBJECTS.get(focus, {}).get(key)
    country = DESTINATION.match(focus)
    if country and country[0] in ("德国", "新加坡"):
        if key == "签证":
            canonical = country[0] + "学生签证申请流程"
        elif key == "奖学金":
            canonical = country[0] + "奖学金"
        elif key == "生活费":
            canonical = (
                "新加坡生活费用明细" if country[0] == "新加坡" else "德国留学总预算构成"
            )
    return canonical or question, focus, key
