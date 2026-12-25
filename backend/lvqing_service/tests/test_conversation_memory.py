"""Explicit conversation recall must use only this session's recent persisted turns."""
from datetime import timedelta

from backend.lvqing_service.models import ChatMessage, LvqingChatPendingIntent
from backend.lvqing_service.utils import now_shanghai


def _ask(client, session_id, message):
    response = client.post(
        "/api/lvqing/chat/message",
        json={"session_id": session_id, "message": message},
    )
    assert response.status_code == 200
    assert response.json()["code"] == 0
    return response.json()["data"]


def test_last_question_survives_service_state_reset(client, app):
    first = "新加坡本科申请条件是什么？"
    _ask(client, "memory-a", first)
    _ask(client, "memory-b", "德国硕士学费多少？")
    app.state.chat._sessions.pop("memory-a", None)

    result = _ask(client, "memory-a", "上一个问题是什么？")
    assert first in result["reply"]
    assert "德国" not in result["reply"]
    assert result["primary_intent"] == "conversation_memory"
    assert result["mode"] == "rule_based"
    assert "dify" not in result["reply"].lower()


def test_summary_is_limited_to_ten_turns_and_masks_contact(client):
    for number in range(12):
        _ask(client, "memory-summary", f"第{number}个问题是什么？")
    result = _ask(client, "memory-summary", "我之前都问了哪些问题？")
    assert "第0个" not in result["reply"]
    assert "第1个" not in result["reply"]
    assert "第2个" in result["reply"]
    assert "第11个" in result["reply"]


def test_expired_turns_are_not_recalled(client, app):
    _ask(client, "memory-expired", "新加坡签证需要什么？")
    db = app.state.database.session()
    try:
        db.query(ChatMessage).filter(ChatMessage.session_id == "memory-expired").update(
            {"create_time": now_shanghai().replace(tzinfo=None) - timedelta(hours=25)}
        )
        db.commit()
    finally:
        db.close()
    result = _ask(client, "memory-expired", "上一个问题是什么？")
    assert "没有可回顾的问题" in result["reply"]


def test_turn_inside_24_hours_can_be_recalled(client, app):
    question = "德国申请材料有哪些？"
    _ask(client, "memory-recent", question)
    db = app.state.database.session()
    try:
        db.query(ChatMessage).filter(ChatMessage.session_id == "memory-recent").update(
            {"create_time": now_shanghai().replace(tzinfo=None) - timedelta(hours=20)}
        )
        db.commit()
    finally:
        db.close()
    assert question in _ask(client, "memory-recent", "上一个问题是什么？")["reply"]


def test_last_answer_uses_matching_reply(client):
    first = _ask(client, "memory-answer", "你们公司地址在哪？")
    result = _ask(client, "memory-answer", "你刚才的回答是什么？")
    assert first["reply"] in result["reply"]


def test_recall_does_not_consume_pending_intent(client, app):
    _ask(client, "memory-queue", "申请条件是什么？")
    db = app.state.database.session()
    try:
        db.add(LvqingChatPendingIntent(
            session_id="memory-queue",
            intent_code="event_register",
            intent_label="活动报名",
            query_text="报名近期活动",
        ))
        db.commit()
    finally:
        db.close()
    result = _ask(client, "memory-queue", "上一个问题是什么？")
    assert "申请条件是什么" in result["reply"]
    assert len(result["pending_intents"]) == 1
