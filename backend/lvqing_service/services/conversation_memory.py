"""Answer explicit conversation-history questions from the current chat session."""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy.orm import Session

from ..models import ChatMessage, ChatSession
from ..utils import mask_text, now_shanghai

MEMORY_WINDOW = timedelta(hours=24)
MEMORY_TURNS = 10


def memory_request_kind(message: str) -> str | None:
    """Only intercept clear requests to recall this conversation."""
    value = re.sub(r"[\s？?。！!，,]", "", message or "")
    if re.fullmatch(r"(?:上一个|上一条|刚才|之前|前面)(?:我)?(?:问的|问过的|提的)?(?:问题|话|内容)(?:是|有)?什么", value) or value in {
        "我刚才问了什么", "我之前问了什么", "我上一个问题是什么", "我的上一个问题是什么", "我上一条问了什么",
    }:
        return "last_question"
    if re.fullmatch(r"(?:我)?(?:刚才|之前|前面)(?:都)?问了(?:什么|哪些问题)", value) or value in {
        "总结一下我刚才的问题", "回顾一下我问过的问题", "我都问了什么",
    }:
        return "questions_summary"
    if re.fullmatch(r"(?:你)?(?:刚才|上一个|上一条)(?:的)?(?:回答|回复)(?:是|了)?什么", value):
        return "last_answer"
    return None


def recall(db: Session, session_id: str, kind: str) -> str:
    """Read up to ten recent user turns; never use another session or a closed one."""
    session = db.query(ChatSession).filter(ChatSession.session_id == session_id).first()
    if session is None or session.status != "active":
        return "这段对话还没有可回顾的问题。您可以直接告诉我想咨询什么。"
    cutoff = now_shanghai().replace(tzinfo=None) - MEMORY_WINDOW
    rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session_id, ChatMessage.create_time >= cutoff)
        .order_by(ChatMessage.id.desc())
        .limit(60)
        .all()
    )
    questions = [row for row in rows if row.role == "user" and not memory_request_kind(row.content)][:MEMORY_TURNS]
    if not questions:
        return "最近 24 小时内，这段对话还没有可回顾的问题。"
    if kind == "last_question":
        return "您上一个问题是：“" + mask_text(questions[0].content) + "”"
    if kind == "questions_summary":
        lines = [f"{index}. {mask_text(row.content)}" for index, row in enumerate(reversed(questions), 1)]
        return "最近 24 小时内，您在这段对话问过：\n" + "\n".join(lines)
    # The answer immediately after the latest non-memory question is its matching reply.
    question_id = questions[0].id
    answer = next((row for row in reversed(rows) if row.id > question_id and row.role == "assistant"), None)
    if answer is None:
        return "我找到了上一个问题，但没有找到对应的回答。您可以再问我一次。"
    return "我刚才的回答是：“" + mask_text(answer.content) + "”"
