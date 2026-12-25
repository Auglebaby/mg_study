"""自然对话第一步：纯内存、短上下文、严格输出与明确降级。离线单测。"""

import json

import pytest

from app.core.config import settings
from app.services import assistant_chat
from app.services.assistant_chat import ConversationStore


def result(reply="你好，今天辛苦了。", mode="chat"):
    return json.dumps({"mode": mode, "reply": reply}, ensure_ascii=False)


@pytest.mark.parametrize(
    "reply",
    [
        "你好，今天辛苦了。",
        "可以这样表达：先说明事实，再提出请求。",
        "我没办法替你提交，但可以帮你整理表达思路。",
    ],
)
def test_valid_plain_replies(reply):
    parsed = assistant_chat.parse_assistant_result(result(reply, "enterprise"))
    assert parsed == {"mode": "enterprise", "reply": reply}


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "not-json",
        "```json\n" + result() + "\n```",
        json.dumps({"mode": "chat", "reply": "你好", "extra": 1}),
        json.dumps({"mode": "admin", "reply": "你好"}),
        json.dumps({"mode": "chat", "reply": ""}),
        json.dumps({"mode": "chat", "reply": "x" * 801}),
        result("已经帮你提交了请假"),
        result("我帮你把工单转人工了"),
        result("</think>hidden"),
        result("https://example.test"),
        result("第一行\n\x00第二行"),
    ],
)
def test_invalid_or_unsafe_output_is_rejected_as_a_whole(raw):
    assert assistant_chat.parse_assistant_result(raw) is None


def test_output_and_outbound_input_are_redacted():
    parsed = assistant_chat.parse_assistant_result(
        result("别担心，可以联系 13812340001 或 test@example.com。")
    )
    assert parsed["reply"] == "别担心，可以联系 138****0001 或 ***@***。"
    masked = assistant_chat.redact_text(
        "邮箱 me@example.com 手机 13812340001 卡号 6222021234567890123 "
        "令牌 sk-1234567890abcdef"
    )
    for hidden in ("me@example.com", "13812340001", "6222021234567890123", "sk-1234567890abcdef"):
        assert hidden not in masked
    assert "已隐藏" in masked


def test_store_is_bounded_expiring_and_owner_bound():
    now = [100.0]
    store = ConversationStore(ttl=10, max_sessions=2, max_turns=3, clock=lambda: now[0])
    a = store.open("owner-a")
    for i in range(4):
        store.append(a, f"问{i}", f"答{i}")
    assert [pair["content"] for pair in store.history(a)] == ["问1", "答1", "问2", "答2", "问3", "答3"]
    assert store.open("owner-a", a.conversation_id) is a
    b = store.open("owner-b", a.conversation_id)
    assert b is not a and store.history(b) == []
    store.append(b, "b", "b")
    # owner-b 的会话存在时，不能由 owner-a 清除。
    store.reset("owner-a", b.conversation_id)
    assert store.history(store.open("owner-b", b.conversation_id)) != []
    store.append(b, "b2", "b2")
    now[0] = 111
    fresh = store.open("owner-c")
    assert fresh.conversation_id != b.conversation_id
    assert store.count() == 1
    now[0] = 122
    assert store.count() == 0
    # 数量上限与 LRU：只保留最近访问的两个会话。
    c = store.open("owner-c")
    d = store.open("owner-d")
    store.open("owner-c", c.conversation_id)
    e = store.open("owner-e")
    assert store.count() == 2
    assert store.open("owner-d", d.conversation_id) is not d
    assert store.open("owner-c", c.conversation_id) is not c
    assert store.open("owner-e", e.conversation_id) is not e


def test_general_reply_multiturn_redaction_fallback_reset(monkeypatch):
    now = [1000.0]
    store = ConversationStore(ttl=1800, max_turns=3, max_sessions=16, clock=lambda: now[0])
    monkeypatch.setattr(assistant_chat, "conversations", store)
    monkeypatch.setattr(settings, "dify_assistant_api_key", "dedicated-test")
    monkeypatch.setattr(settings, "assistant_timeout_seconds", 20)
    calls = []
    replies = iter(
        [
            result("听你说今天有点累，先休息一下。"),
            '{"mode":"chat","reply":"已经帮你提交了"}',
            '{"mode":"chat","reply":"已经帮你转人工了"}',
            result("上次你说的是有点累，保重。"),
            result("新会话里你好。"),
            result("这是另一个会话。"),
            result("过期后重新开始。"),
            result("重新建立上下文。"),
            result("记得，我们正在续聊。"),
            result("清零后的新会话。"),
        ]
    )

    def workflow(key, uid, query, history, scope):
        calls.append((key, uid, query, json.loads(history), scope))
        return next(replies)

    monkeypatch.setattr(assistant_chat, "assistant_workflow", workflow)
    user = {"user_id": 7, "role_code": "student"}
    first = assistant_chat.general_reply(
        user, "token-a", None, "你好，手机 13812340001，sk-1234567890abcdef"
    )
    assert first["source"] == "dify_assistant" and first["answer"].startswith("听你说")
    assert calls[0][0] == "dedicated-test" and len(calls[0][1]) == 24
    assert "13812340001" not in calls[0][2] and "sk-1234567890abcdef" not in calls[0][2]
    assert "当前经鉴权的角色：学生" in calls[0][4]
    cid = first["conversation_id"]
    # 非法输出回退且不写入历史，也不破坏现有会话。
    failed = assistant_chat.general_reply(user, "token-a", cid, "再来")
    assert failed["source"] == "local_fallback" and failed["conversation_id"] == cid
    assert [call[2] for call in calls[-2:]] == ["再来", "再来"]
    second = assistant_chat.general_reply(user, "token-a", cid, "还记得刚才吗")
    assert second["source"] == "dify_assistant" and len(calls[-1][3]) == 2
    assert calls[-1][3][0]["content"].startswith("你好，手机 138****0001")
    assert calls[-1][3][1]["role"] == "assistant"
    # 另一个登录令牌即使拿到 id 也拿不到旧历史，而是得到新会话。
    other = assistant_chat.general_reply(user, "token-b", cid, "你好")
    assert other["conversation_id"] != cid and calls[-1][3] == []
    # 过期即清空；超时后不把旧上下文带入。
    now[0] += 1801
    expired = assistant_chat.general_reply(user, "token-a", cid, "再来")
    assert expired["conversation_id"] != cid and calls[-1][3] == []
    # reset 只影响自己的令牌。
    kept = assistant_chat.general_reply(user, "token-b", other["conversation_id"], "续聊")
    assert kept["conversation_id"] != other["conversation_id"] and calls[-1][3] == []
    again = assistant_chat.general_reply(user, "token-b", kept["conversation_id"], "续聊")
    assert again["conversation_id"] == kept["conversation_id"] and calls[-1][3]
    assert assistant_chat.reset(user, "token-a", again["conversation_id"]) == {"cleared": True}
    still = assistant_chat.general_reply(user, "token-b", again["conversation_id"], "续聊")
    assert still["conversation_id"] == again["conversation_id"] and calls[-1][3]
    assert assistant_chat.reset(user, "token-b", still["conversation_id"]) == {"cleared": True}
    fresh = assistant_chat.general_reply(user, "token-b", still["conversation_id"], "续聊")
    assert fresh["conversation_id"] != still["conversation_id"] and calls[-1][3] == []


def test_enterprise_reply_does_not_create_business_pending(monkeypatch):
    store = ConversationStore()
    monkeypatch.setattr(assistant_chat, "conversations", store)
    monkeypatch.setattr(settings, "dify_assistant_api_key", "dedicated-test")
    monkeypatch.setattr(
        assistant_chat,
        "assistant_workflow",
        lambda *a: result("一般可以先写清事实，再提出具体请求。", "enterprise"),
    )
    reply = assistant_chat.general_reply(
        {"user_id": 7, "role_code": "employee"}, "token", None, "怎么表达不同意见"
    )
    assert reply["source"] == "dify_assistant"
    assert set(reply) == {"answer", "source", "conversation_id", "followups"}
    assert reply["followups"] == []
