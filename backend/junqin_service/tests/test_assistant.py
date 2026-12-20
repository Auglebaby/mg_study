from datetime import datetime, timedelta, timezone

import pytest

from app.clients.dify import strip_think
from app.core.auth import CAPABILITIES
from app.services import assistant

CHAT = "/api/junqin/dify/chat"
EXECUTE = "/api/junqin/internal/dify/execute"


def chat(client, session, query):
    response = client.post(CHAT, headers=session, json={"query": query})
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_strip_think():
    assert (
        strip_think("\n<ThInK>甲\n乙</think>\n\n正文<think>丙</THINK>。\n") == "正文。"
    )
    assert strip_think(" \n<THINK>\n中文答复") == "中文答复"
    assert strip_think("说明 <think> 标记的用途") == "说明 <think> 标记的用途"
    assert strip_think("<think>只有推理</think>") == ""


def test_dify_answer(client, headers, monkeypatch):
    response = {
        "answer": "<think>草稿</think>\n联系 13812340001",
        "conversation_id": "c1",
    }
    monkeypatch.setattr(assistant, "invoke", lambda *args: response)
    student = headers("student")
    reply = chat(client, student, "你好")
    assert reply["source"] == "dify" and reply["conversation_id"] == "c1"
    assert reply["answer"] == "联系 138****0001"
    response["answer"] = "<think>草稿</think>"
    assert chat(client, student, "你好")["source"] == "local_rule"


def test_resume_by_session(client, headers):
    student = headers("student")
    start = chat(client, student, "我的请假、工单和成绩")
    assert start["followups"] == ["工单", "成绩"]
    assert "回复「继续」即可办理下一项：工单" in start["answer"]
    assert "暂无待继续" in chat(client, headers("student"), "继续")["answer"]
    second = chat(client, student, "继续")
    assert second["followups"] == ["成绩"]
    assert second["answer"].startswith(
        chat(client, headers("student"), "我的工单")["answer"]
    )
    assert chat(client, student, "继续") == chat(client, student, "我的成绩")
    assert "暂无待继续" in chat(client, student, "继续")["answer"]


def test_capabilities_rechecked(client, headers, monkeypatch):
    employee = headers("employee")
    reply = chat(client, employee, "请假、成绩和投诉")
    assert reply["followups"] == []
    assert reply == chat(client, employee, "我的工单")
    assert "成绩" not in chat(client, employee, "我的成绩")["answer"]
    student = headers("student")
    chat(client, student, "请假、成绩、工单")
    monkeypatch.setitem(CAPABILITIES, "student", ["feedback.view", "assistant.chat"])
    assert chat(client, student, "继续") == chat(client, student, "我的工单")
    for action in ("score_list", "feedback_create"):
        response = client.post(
            EXECUTE, headers=student, json={"action": action, "query": "查询"}
        )
        assert response.status_code == 403
    monkeypatch.setitem(CAPABILITIES, "student", ["feedback.view"])
    assert client.post(CHAT, headers=student, json={"query": "工单"}).status_code == 403


def test_cancel_and_confirm_permissions(client, headers, monkeypatch):
    student = headers("student")
    draft = {
        "action": "feedback_create",
        "params": {"content": "接机时间"},
        "query": "咨询接机",
    }
    assert client.post(EXECUTE, headers=student, json=draft).status_code == 200
    with monkeypatch.context() as patch:
        patch.setitem(CAPABILITIES, "student", ["assistant.chat"])
        assert (
            client.post(CHAT, headers=student, json={"query": "确认"}).status_code
            == 403
        )
    reply = chat(client, student, "取消")
    assert reply["source"] == "local_rule"
    assert reply["answer"] == "已取消本次操作。"
    assert client.post(CHAT, headers=student, json={"query": "确认"}).status_code == 409
    chat(client, student, "我的工单和成绩")
    chat(client, student, "取消")
    assert "暂无待继续" in chat(client, student, "继续")["answer"]


def test_cancel_leaves_form_preview_intact(client, headers):
    teacher = headers("team_leader")
    path = "/api/junqin/leave/requests"
    leave = client.post(
        path,
        headers=headers("student"),
        json={
            "leave_type": "sick",
            "start_time": "2027-03-01T10:00",
            "end_time": "2027-03-01T15:00",
            "reason": "复查",
        },
    ).json()["data"]
    path += f"/{leave['id']}"
    approval = {"status": "approved", "version": 1}
    approval["preview_token"] = client.post(
        path + "/preview", headers=teacher, json=approval
    ).json()["data"]["preview_token"]
    chat(client, teacher, "取消")
    assert (
        client.post(path + "/approve", headers=teacher, json=approval).status_code
        == 200
    )
    assert "复查" not in chat(client, teacher, "待审请假")["answer"]
    assert "复查" in chat(client, teacher, "请假")["answer"]


def test_dify_collecting_uses_current_missing_field(client, headers, monkeypatch):
    generic = "请再说明要办理的事项和具体要求。"
    remote = {"answer": generic, "conversation_id": "example"}
    monkeypatch.setattr(assistant, "invoke", lambda *args: remote)
    student = headers("student")
    pending = None
    for query, expected in [
        ("我要请假", "病假、事假还是紧急请假"),
        ("病假", "开始时间"),
        ("2027-08-10 09:00", "结束时间"),
        ("2027-08-10 15:00", "事由"),
    ]:
        body = {"query": query, "pending_action": pending}
        reply = client.post(
            "/api/junqin/portal/chat", headers=student, json=body
        ).json()["data"]
        pending = reply["pending_action"]
        assert reply["source"] == "dify" and reply["conversation_id"] == "example"
        assert pending["stage"] == "collecting" and expected in pending["summary"]
        assert (
            reply["answer"].startswith(pending["summary"])
            and generic not in reply["answer"]
        )
    assert "补齐" in chat(client, student, "确认")["answer"]
    assert (
        chat(client, student, "复查")["pending_action"]["stage"] == "awaiting_confirm"
    )
    assert "取消" in chat(client, student, "取消")["answer"]
    assert "描述" in chat(client, student, "我要反馈")["answer"]
    teacher = headers("team_leader")
    assert "单号" in chat(client, teacher, "驳回请假")["answer"]
    assert "驳回意见" in chat(client, teacher, "#6")["answer"]


def test_dify_callback_card_and_confirm(client, headers, monkeypatch):
    teacher = headers("team_leader")
    student = headers("student")
    leave = chat(client, student, "请病假 2027-08-10 09:00 到 2027-08-10 15:00 复查")
    assert leave["pending_action"]["stage"] == "awaiting_confirm"
    item_id = int(
        chat(client, student, "确认提交")["answer"].split("#")[1].split("。")[0]
    )

    def invoke(*args):
        body = {
            "action": "leave_preview",
            "query": "同意请假",
            "params": {"id": item_id, "status": "approved"},
        }
        result = client.post(EXECUTE, headers=teacher, json=body).json()["data"]
        return {**result, "conversation_id": "example"}

    monkeypatch.setattr(assistant, "invoke", invoke)
    reply = chat(client, teacher, f"同意请假 #{item_id}")
    pending = reply["pending_action"]
    assert pending["fields"]["编号"] == item_id and reply["source"] == "dify"
    assert pending["stage"] == "awaiting_confirm"
    confirm = {"query": "确认执行", "pending_action": pending}
    assert (
        "已确认"
        in client.post(CHAT, headers=teacher, json=confirm).json()["data"]["answer"]
    )
    assert client.post(CHAT, headers=teacher, json=confirm).status_code == 409


def test_respect_dify_questions_and_chat(client, headers, monkeypatch):
    student = headers("student")
    assert "你好" in chat(client, student, "你好")["answer"]
    assert "不客气" in chat(client, student, "谢谢你")["answer"]
    assert "我在听" in chat(client, student, "想聊聊")["answer"]
    assert "请假" in chat(client, student, "你能做什么？")["answer"]
    for query, answer in [
        ("我要请假", "好的，想从哪天开始休息呢？"),
        ("谢谢", "不客气，祝你早日康复！"),
        ("我要投诉", "请补充具体情况。\n/wechat_app/h5/?view=feedback"),
    ]:
        monkeypatch.setattr(
            assistant, "invoke", lambda *args, reply=answer: {"answer": reply}
        )
        result = chat(client, student, query)
        assert result["answer"] == answer and result["source"] == "dify"
        assert "pending_action" not in result


def test_colloquial_leave_request(client, headers):
    student = headers("student")
    pending = chat(client, student, "我的头很痛，明天请假一天")["pending_action"]
    assert pending["action_type"] == "leave_create"
    assert pending["stage"] == "collecting"
    assert "病假" in pending["summary"]
    assert pending["fields"]["事由"] == "我的头很痛"


@pytest.mark.parametrize("query", ["我的请假", "我的请假进度", "请假一天待审状态"])
def test_leave_query_does_not_start_request(query):
    assert assistant.slots.intent(query, student=True) is None


def test_incremental_leave_changes_replace_preview(client, headers):
    student = headers("student")
    first = chat(client, student, "我腿受伤了，明天请一天病假去医院看骨科")[
        "pending_action"
    ]
    morning = chat(client, student, "改成上午")["pending_action"]
    assert morning["fields"]["事由"] == first["fields"]["事由"]
    assert morning["fields"]["结束时间"].endswith("T12:00:00")
    chat(client, student, "改成后天")
    final = chat(client, student, "事由改成复查")["pending_action"]
    day = datetime.now(timezone(timedelta(hours=8))).date() + timedelta(days=2)
    assert final["fields"] == {
        "请假类型": "病假",
        "开始时间": f"{day}T09:00:00",
        "结束时间": f"{day}T12:00:00",
        "事由": "复查",
    }
    assert final["revision"] != first["revision"]
    assert (
        client.post(
            CHAT, headers=student, json={"query": "确认", "pending_action": first}
        ).status_code
        == 409
    )
    assert "取消" in chat(client, student, "取消操作")["answer"]


@pytest.mark.parametrize(
    "day,period,start,end",
    [
        ("今天", "下午", 14, 18),
        ("大后天", "上午", 9, 12),
        ("周日", "全天", 9, 18),
        ("下周一", "一天", 9, 18),
    ],
)
def test_beijing_dates(day, period, start, end):
    today = datetime.now(timezone(timedelta(hours=8))).date()
    offset = {
        "今天": 0,
        "大后天": 3,
        "周日": 6 - today.weekday(),
        "下周一": 7 - today.weekday(),
    }
    expected = today + timedelta(days=offset[day])
    values = {}
    assert not assistant.slots.collect(
        "leave_create", values, f"{day}请{period}事假去办证"
    )
    assert values["start_time"] == f"{expected}T{start:02}:00:00"
    assert values["end_time"] == f"{expected}T{end:02}:00:00"


@pytest.mark.parametrize(
    "query,kind,content",
    [
        ("我要投诉宿舍漏水，已报修两次", "投诉", "宿舍漏水，已报修两次"),
        ("我建议延长自习室开放时间", "建议", "延长自习室开放时间"),
        ("我想咨询接机时间怎么安排", "咨询", "接机时间怎么安排"),
    ],
)
def test_ticket_classification(client, headers, query, kind, content):
    fields = chat(client, headers("student"), query)["preview"]
    assert fields["反馈类型"] == kind and fields["内容"] == content


def test_select_own_eligible_leave_before_confirmation(client, headers):
    student = headers("other")
    assert "暂无" in chat(client, student, "撤销请假")["answer"]
    path = "/api/junqin/leave/requests"

    def create(reason):
        return client.post(
            path,
            headers=student,
            json={
                "leave_type": "sick",
                "start_time": "2027-05-05T09:00",
                "end_time": "2027-05-05T12:00",
                "reason": reason,
            },
        ).json()["data"]["id"]

    first = create("复查")
    assert chat(client, student, "撤销请假")["preview"]["编号"] == first
    second = create("检查")
    choices = chat(client, student, "撤销请假，取消事由是行程变更")
    assert choices["pending_action"]["stage"] == "collecting"
    assert all(f"#{n}" in choices["answer"] for n in (first, second))
    assert "补齐" in chat(client, student, "确认")["answer"]
    selected = chat(client, student, f"#{first}")["preview"]
    assert selected["编号"] == first and selected["撤销原因"] == "行程变更"
    assert chat(client, student, "撤销刚请的假")["preview"]["编号"] == second
    assert (
        client.get(f"{path}/{second}", headers=student).json()["data"]["status"]
        == "pending"
    )
    chat(client, student, "确认执行")
    assert chat(client, student, "撤销请假")["preview"]["编号"] == first
    assert "暂无" in chat(client, student, "我要销假")["answer"]
    assert client.post(CHAT, headers=student, json={"query": "确认"}).status_code == 409
    teacher = headers("teacher2")
    chat(client, teacher, f"同意请假 #{first}")
    chat(client, teacher, "确认")
    assert chat(client, student, "我要销假")["preview"]["编号"] == first
    assert (
        client.get(f"{path}/{first}", headers=student).json()["data"]["status"]
        == "approved"
    )
    chat(client, student, "确认")
    assert (
        client.get(f"{path}/{first}", headers=student).json()["data"]["status"]
        == "returned"
    )


def test_dify_selection_preserves_ticket_fields(client, headers, monkeypatch):
    student = headers("other")
    path = "/api/junqin/feedback/tickets"
    ids = [
        client.post(path, headers=student, json={"content": content}).json()["data"][
            "id"
        ]
        for content in ("宿舍漏水", "接机未到")
    ]

    def invoke(endpoint, key, body):
        result = client.post(
            EXECUTE,
            headers=student,
            json={
                "action": "feedback_supplement",
                "params": {"content": "已等了30分钟"},
                "query": body["query"],
            },
        )
        return result.json()["data"]

    with monkeypatch.context() as patch:
        patch.setattr(assistant, "invoke", invoke)
        choices = chat(client, student, "补充工单，已等了30分钟")
        assert "请回复编号" in choices["answer"] and not choices.get(
            "pending_confirmation"
        )
    fields = chat(client, student, str(ids[1]))["preview"]
    assert fields["内容"] == "已等了30分钟" and fields["编号"] == ids[1]
    chat(client, student, "取消")
    url = f"{path}/{ids[0]}"
    teacher = headers("teacher2")
    for version, state in enumerate(("processing", "resolved"), 1):
        assert client.patch(
            url,
            headers=teacher,
            json={"version": version, "status": state, "solution": "已维修"},
        ).is_success
    rating = chat(client, student, "评价最近那条工单，五星")["preview"]
    assert rating["编号"] == ids[0] and rating["满意度"] == "5.0"
    chat(client, student, "确认")
    assert "暂无" in chat(client, student, "评价工单 4星")["answer"]


def test_generic_score_queries_return_all_scores(client, headers):
    student = headers("student")
    summary = chat(client, student, "我的成绩")["answer"]
    assert "平均分" in summary and "学术英语" in summary and "商业统计" in summary
    for query in ("查最近成绩", "我最近的成绩", "这学期成绩"):
        assert chat(client, student, query)["answer"] == summary
    assert assistant.slots.score_filters("上学期上海史成绩") == {
        "course_name": "上海史"
    }


def test_student_scores_filters_and_summary(client, headers):
    student = headers("student")
    sid = client.get("/api/junqin/auth/me", headers=student).json()["data"][
        "student_id"
    ]
    teacher = headers("team_leader")
    for term, score, note in [("2026-1", 89, "口语优秀"), ("2026-2", 95, "写作优秀")]:
        assert client.post(
            "/api/junqin/scores",
            headers=teacher,
            json={
                "student_id": sid,
                "course_name": "法语",
                "semester": term,
                "score": score,
                "remark": note,
            },
        ).is_success
    answer = chat(client, student, "查我的法语成绩")["answer"]
    assert "平均分 92.0" in answer and "写作优秀" in answer
    for params in [
        {"course_name": "法语", "semester": "2026-1"},
        {"keyword": "口语优秀"},
    ]:
        result = client.post(
            EXECUTE,
            headers=student,
            json={"action": "score_list", "params": params, "query": "查成绩"},
        ).json()["data"]["answer"]
        assert "法语 · 2026-1 · 89 分" in result and "写作优秀" not in result
    assert "没有找到" in chat(client, headers("other"), "查我的法语成绩")["answer"]
