"""Read-only adapter for the owl in the isolated portal demo."""

import re

from pydantic import BaseModel, Field

from ..main import ok
from ..quality_codex.service import clean
from . import knowledge, portal_memory
from .reception import requests_agent


class OwlQuestion(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    entry_intent: str | None = None
    client_history: list[portal_memory.PastTurn] = Field(
        default_factory=list, max_length=10
    )


GREETING = re.compile(
    r"^(?:你好|您好|嗨|哈[喽啰罗]|在吗|早上好|下午好|晚上好|hello\b|hi\b)"
    r"[呀啊嘛吗哇]?[\s~～！!。，,、？?]*",
    re.IGNORECASE,
)

# Normalize common short questions without relaxing the knowledge base's matching
# threshold for other countries, programmes, or prices.
ALIASES = (
    (r"(?:你们)?公司(?:是)?做什么的", "公司做什么的"),
    (
        r"德国双元制(?:的)?(?:报名|申请)(?:条件|要求)(?:是什么|有哪些)?",
        "德国项目报名条件",
    ),
    (
        r"德国双元制(?:需要|要)?(?:什么)?(?:德语|语言)(?:水平|要求)(?:是什么)?",
        "德国双元制需要什么语言水平？",
    ),
    (
        r"新加坡2\+2(?:国际本科班|本科)?(?:四年)?(?:总)?学费(?:要|是)?(?:多少|多少钱)?",
        "新加坡2+2国际本科班四年学费一共多少？",
    ),
    (r"(?:怎么|如何)退费|退费政策|退款政策", "退费政策是什么？"),
)


def navigate(label, section):
    return {"type": "navigate", "label": label, "target": "/portal/#" + section}


def reply(answer, source="local_rule", cards=None):
    return ok(
        {
            "answer": clean(answer),
            "source": source,
            "memory_mode": "browser",
            "cards": cards or [],
        }
    )


def clarify(focus, cards):
    choices = {
        "德国": ["德国双元制", "德国公立大学"],
        "新加坡": ["新加坡2+2", "新加坡公立大学"],
    }
    options = choices.get(focus, ["德国双元制", "新加坡2+2", "德国公立大学"])
    return reply(
        (f"你提到了{focus}。" if focus else "")
        + "你想了解哪个项目？选一个，或直接告诉我国家和项目名称。",
        cards=[{"type": "prompt", "label": item} for item in options] + cards,
    )


def dual_cost(key):
    # Quote just the relevant line; the following lines discuss unrelated outcomes.
    for name, (meta, text) in knowledge.catalog().items():
        if not name.startswith("03_"):
            continue
        for title, body in knowledge.snippets(text):
            if title != "项目优势":
                continue
            for line in body.splitlines():
                if line.startswith("免学费：" if key == "学费" else "享补贴："):
                    return line, f"{meta['title']} · {meta['version']} · {title}"
    return None


def answer(store, req):
    query = GREETING.sub("", req.query.strip(), count=1)
    query = re.sub(r"^(?:请问(?:一下)?|我想问一下|我想了解一下)[，, ]*", "", query)
    if not query:
        return reply(
            "你好！我是镁学助手。你想了解哪个留学项目？可以问我申请条件、学费或签证材料。",
            cards=[
                {"type": "prompt", "label": "德国双元制是什么？"},
                {"type": "prompt", "label": "新加坡 2+2 学费多少？"},
                navigate("查看常见问题", "faq"),
            ],
        )

    parts = [
        part.strip()
        for part in re.split(r"[？?；;\n]|另外|同时|还想问", query)
        if part.strip()
    ]
    # Complete approved questions (including paired titles) override old context.
    if len(parts) > 1 or portal_memory.subject(knowledge.norm(query)):
        with store.session() as session:
            exact = knowledge.match(session, query)
        if exact and exact["score"] == 1:
            return reply(exact["answer"], exact["citation"])
    question = parts[0] if parts else query
    cards = []
    for extra in parts[1:]:
        if re.search(r"报名活动|活动报名|参加讲座", extra):
            cards.append(navigate("查看活动", "events"))
        else:
            cards.append(
                {
                    "type": "prompt",
                    "label": "继续问：" + clean(extra),
                    "query": clean(extra),
                }
            )

    if req.entry_intent == "event_signup" or re.search(
        r"报名活动|活动报名|讲座报名|哪些讲座", question
    ):
        return reply(
            "可以先查看正在开放的活动。正式报名请前往官网，本机不会提交报名。",
            cards=[navigate("查看活动", "events"), *cards],
        )
    if req.entry_intent == "course_recommend":
        return reply(
            "可以先浏览项目与课程，也可以告诉我感兴趣的国家和项目。",
            cards=[navigate("浏览项目", "projects"), *cards],
        )
    if req.entry_intent == "contact_advisor" or requests_agent(question):
        return reply(
            "请在功能清单中打开“咨询服务台与评价”，开始咨询后点“转人工”并确认。",
            cards=cards,
        )
    if question == "留学申请有哪些常见问题":
        return reply(
            "常见问题包括申请材料、费用和语言要求。你可以直接提问，或打开官网问答。",
            cards=[navigate("常见问题", "faq"), *cards],
        )

    history = req.client_history
    recall = portal_memory.recall(question, history)
    if recall:
        return reply(recall, cards=cards)

    original = question
    question, focus, topic = portal_memory.resolve(question, history)
    if focus == portal_memory.DUAL and topic in ("学费", "补贴"):
        snippet = dual_cost(topic)
        if snippet:
            return reply(f"{focus}，{snippet[0]}", snippet[1], cards)
        if topic == "学费":
            return reply(
                "当前公开资料不足以核实双元制学费，请向顾问确认。", cards=cards
            )
    if topic == "介绍" and focus in ("德国公立大学", "新加坡公立大学"):
        return reply(
            f"想了解{focus}的哪一方面？",
            cards=[
                {"type": "prompt", "label": item}
                for item in ("学费", "申请条件", "学生签证")
            ]
            + cards,
        )
    if topic and question == original and focus in ("", "德国", "新加坡"):
        return clarify(focus, cards)

    key = knowledge.norm(question)
    for pattern, canonical in ALIASES:
        if re.fullmatch(pattern, key):
            question = canonical
            key = knowledge.norm(question)
            break
    # A literal published answer is safer than a loosely related document passage.
    hit = knowledge.lookup(store, question)
    if hit["source"] != "faq":
        for faq_id, row in getattr(store, "portal_faqs", {}).items():
            if knowledge.norm(row["question"]) in (key, knowledge.norm(original)):
                text = knowledge.portal_answer(store, None, faq_id, row["question"])
                if text:
                    return reply(text, f"官网常见问题 #{faq_id}", cards)
    if hit["source"] == "fallback":
        cards.append(navigate("查看常见问题", "faq"))
    elif topic and focus and question != original:
        return reply(f"关于{focus}，{hit['answer']}", hit["citation"], cards)
    return reply(hit["answer"], hit["citation"] or "local_rule", cards)
