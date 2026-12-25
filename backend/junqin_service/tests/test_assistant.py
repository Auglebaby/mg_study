import json
from datetime import datetime, timedelta, timezone

import pytest

from app.clients.dify import strip_think
from app.core.auth import CAPABILITIES
from app.core.db import transaction
from app.core.config import settings
from app.services import assistant, assistant_chat
from app.services.assistant_chat import ConversationStore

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
    calls = []

    def workflow(key, uid, query, history, scope):
        calls.append((key, uid, query, json.loads(history), scope))
        if "违规" in query:
            return '{"mode":"chat","reply":"已经帮你提交了"}'
        return json.dumps(
            {"mode": "chat", "reply": "听你说今天很累，先歇一会儿。联系 13812340001"},
            ensure_ascii=False,
        )

    monkeypatch.setattr(settings, "dify_assistant_api_key", "dedicated-test-key")
    monkeypatch.setattr(assistant_chat, "assistant_workflow", workflow)
    monkeypatch.setattr(assistant_chat, "conversations", ConversationStore())
    student = headers("student")
    reply = chat(client, student, "你好")
    assert reply["source"] == "dify_assistant"
    assert reply["conversation_id"].startswith("chat_")
    assert reply["answer"] == "听你说今天很累，先歇一会儿。联系 138****0001"
    assert calls[0][0] == "dedicated-test-key" and calls[0][3] == []
    followup = client.post(
        CHAT,
        headers=student,
        json={"query": "谢谢", "conversation_id": reply["conversation_id"]},
    ).json()["data"]
    assert followup["source"] == "dify_assistant"
    assert followup["conversation_id"] == reply["conversation_id"]
    assert calls[1][3][0] == {"role": "user", "content": "你好"}
    failed = client.post(
        CHAT,
        headers=student,
        json={"query": "违规", "conversation_id": reply["conversation_id"]},
    ).json()["data"]
    assert failed["source"] == "local_fallback"
    assert failed["answer"] == assistant_chat.FALLBACK_ANSWER
    # 非法输出不进入上下文；清空后相同 id 不复用旧历史。
    assert client.post(
        "/api/junqin/dify/chat/reset",
        headers=student,
        json={"conversation_id": reply["conversation_id"]},
    ).json()["data"] == {"cleared": True}
    chat(client, student, "你好")
    assert calls[-1][3] == []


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
    monkeypatch.setattr(settings, "dify_assistant_api_key", "")
    monkeypatch.setattr(assistant, "invoke", lambda *args: pytest.fail("闲聊误调办理流程"))
    assert "你好" in chat(client, student, "你好")["answer"]
    for query in ("谢谢", "谢谢你"):
        reply = chat(client, student, query)
        assert reply["source"] == "local_fallback" and "不客气" in reply["answer"]
        assert "pending_action" not in reply
    assert "我在听" in chat(client, student, "想聊聊")["answer"]
    assert "请假" in chat(client, student, "你能做什么？")["answer"]
    for query, answer in [
        ("我要请假", "好的，想从哪天开始休息呢？"),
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


def test_leave_return_preview_rejects_unavailable_status(client, headers, monkeypatch):
    student = headers("other")
    teacher = headers("teacher2")
    path = "/api/junqin/leave/requests"
    leave = client.post(
        path,
        headers=student,
        json={
            "leave_type": "sick",
            "start_time": "2027-06-01T09:00",
            "end_time": "2027-06-01T12:00",
            "reason": "销假枚举回归",
        },
    ).json()["data"]
    approval_path = f"{path}/{leave['id']}"
    approval = {"status": "approved", "version": 1}
    approval["preview_token"] = client.post(
        approval_path + "/preview", headers=teacher, json=approval
    ).json()["data"]["preview_token"]
    assert (
        client.post(
            approval_path + "/approve", headers=teacher, json=approval
        ).status_code
        == 200
    )

    monkeypatch.setattr(
        assistant.business, "leave_status_has_returned", lambda db: False
    )
    monkeypatch.setattr(
        assistant.business.repo, "has_leave_return_table", lambda db: False
    )
    response = client.post(CHAT, headers=student, json={"query": "我要销假"})
    assert response.status_code == 409, response.text
    assert (
        response.json()["message"] == "当前数据库尚未开通销假，请联系管理员核对状态枚举"
    )
    with transaction() as db:
        assert assistant.business.leave_return_supported(db) is False
        assert assistant.preview.chat_state(db, student["X-Session-Token"]) is None


def test_leave_return_auxiliary_table_lifecycle(client, headers, request):
    student, teacher = headers("other"), headers("teacher2")
    path = "/api/junqin/leave/requests"
    with transaction() as db:
        db.execute("SHOW COLUMNS FROM student_admin_service LIKE 'status'")
        original_type = db.fetchone()["Type"]
        db.execute("SELECT id FROM student_admin_service WHERE status='returned'")
        existing_returned = [row["id"] for row in db.fetchall()]
        db.execute(
            "UPDATE student_admin_service SET status='approved' WHERE status='returned'"
        )
        db.execute(
            "ALTER TABLE student_admin_service MODIFY COLUMN status "
            "ENUM('pending','approved','rejected','cancelled') NOT NULL DEFAULT 'pending'"
        )

    def restore_status_enum():
        with transaction() as db:
            db.execute(
                f"ALTER TABLE student_admin_service MODIFY COLUMN status {original_type} NOT NULL DEFAULT 'pending'"
            )
            for leave_id in existing_returned:
                db.execute(
                    "UPDATE student_admin_service SET status='returned' WHERE id=%s",
                    (leave_id,),
                )

    request.addfinalizer(restore_status_enum)
    created = client.post(
        path,
        headers=student,
        json={
            "leave_type": "sick",
            "start_time": "2027-07-01T09:00",
            "end_time": "2027-07-01T12:00",
            "reason": "return-table lifecycle",
        },
    ).json()["data"]
    chat(client, teacher, f"同意请假 #{created['id']}")
    chat(client, teacher, "确认")
    assert (
        chat(client, student, f"我要销假 #{created['id']}")["preview"]["编号"]
        == created["id"]
    )
    chat(client, student, "确认")
    detail = client.get(f"{path}/{created['id']}", headers=student).json()["data"]
    assert detail["status"] == "returned" and detail["return_time"]
    listed = client.get(path, headers=student, params={"status": "returned"}).json()[
        "data"
    ]
    assert any(
        row["id"] == created["id"] and row["status"] == "returned" for row in listed
    )
    assert all(
        row["id"] != created["id"]
        for row in client.get(
            path, headers=student, params={"status": "approved"}
        ).json()["data"]
    )
    duplicate = client.post(
        f"{path}/{created['id']}/return", headers=student, json={"version": 3}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["message"] == "该请假单已完成销假"
    with transaction() as db:
        db.execute(
            "SELECT COUNT(*) AS n FROM student_leave_return WHERE leave_id=%s",
            (created["id"],),
        )
        assert db.fetchone()["n"] == 1
        db.execute(
            "SELECT COUNT(*) AS n FROM notification_log WHERE related_type=%s AND related_id=%s",
            ("student_admin_service", created["id"]),
        )
        assert db.fetchone()["n"] >= 1
        db.execute(
            """SELECT COUNT(*) AS n FROM ai_audit_log
            WHERE target_table=%s AND target_id=%s AND audit_status='approved'""",
            ("student_admin_service", created["id"]),
        )
        assert db.fetchone()["n"] >= 2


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


def execute(client, session, action, query, **params):
    body = {"action": action, "query": query, "params": params}
    response = client.post(EXECUTE, headers=session, json=body)
    assert response.status_code == 200, response.text
    return response.json()["data"]["answer"]


@pytest.mark.parametrize("role", ["employee", "manager", "team_leader", "admin"])
def test_staff_chat_only_advertises_visible_actions(client, headers, monkeypatch, role):
    staff = headers(role)
    for query in ("你好", "谢谢你", "想聊聊", "你能做什么？"):
        answer = chat(client, staff, query)["answer"]
        assert answer and answer != assistant.GENERIC
        if role == "employee":
            assert all(word not in answer for word in ("请假", "审批", "成绩"))
        if role == "manager":
            assert all(
                word not in answer for word in ("审批", "录入", "改分", "修改成绩")
            )
    assert "工单" in answer
    if role != "employee":
        assert "请假" in answer and "成绩" in answer
    if role in ("team_leader", "admin"):
        assert "审批" in answer and "录入" in answer and "修改成绩" in answer
    if role == "manager":
        assert "升级" in answer
    remote = {"answer": "好的，请告诉我你想跟进哪一件事。"}
    monkeypatch.setattr(assistant, "invoke", lambda *args: remote)
    reply = chat(client, staff, "接单 工单")
    assert reply["source"] == "dify" and reply["answer"] == remote["answer"]


@pytest.mark.parametrize(
    "query,action,filters",
    [
        ("有哪些待审请假", "leave_list", {"status": "pending"}),
        ("帮我看一下待审请假", "leave_list", {"status": "pending"}),
        ("有哪些升级工单", "feedback_list", {"escalated_only": True}),
        ("有没有待处理工单", "feedback_list", {"status": "pending"}),
        ("已接单工单", "feedback_list", {"status": "processing"}),
        ("已解决工单", "feedback_list", {"status": "resolved"}),
        ("已通过的请假", "leave_list", {"status": "approved"}),
        (
            "查看张明宇已通过的请假",
            "leave_list",
            {"student_name": "张明宇", "status": "approved"},
        ),
    ],
)
def test_staff_status_queries(query, action, filters):
    assert assistant.slots.intent(query, student=False) is None
    assert assistant.slots.staff_filters(action, query) == filters


def test_staff_colloquial_queries_and_approval(client, headers):
    teacher = headers("team_leader")
    leaves = chat(client, teacher, "有哪些待审请假")["answer"]
    assert "急性肠胃炎" in leaves and "校医院复诊" not in leaves
    tickets = chat(client, teacher, "有没有待处理工单")["answer"]
    assert "签证进度查询" in tickets and "宿舍入住安排" not in tickets
    preview = chat(client, teacher, "同意待审请假 #1")["preview"]
    assert preview["编号"] == 1 and preview["处理结果"] == "已通过"
    chat(client, teacher, "取消")


def test_staff_colloquial_actions():
    query = "把张明宇刚请的病假批了"
    assert assistant.slots.intent(query, student=False) == "leave_preview"
    assert assistant.slots.staff_values("leave_preview", query) == {
        "student_name": "张明宇",
        "latest": True,
        "status": "approved",
    }
    query = "接单待处理工单 #5"
    assert assistant.slots.intent(query, student=False) == "feedback_update"
    assert assistant.slots.staff_values("feedback_update", query) == {
        "id": 5,
        "status": "processing",
    }


def test_staff_leave_selection_edit_and_confirm(client, headers):
    student, teacher = headers("student"), headers("team_leader")
    path = "/api/junqin/leave/requests"
    form = {
        "leave_type": "sick",
        "start_time": "2027-03-01T09:00",
        "end_time": "2027-03-01T12:00",
        "reason": "复核化验单",
    }
    item = client.post(path, headers=student, json=form).json()["data"]["id"]
    choices = chat(client, teacher, "同意张明宇的请假")
    assert choices["pending_action"]["stage"] == "collecting"
    assert f"#{item} · 张明宇 · 复核化验单" in choices["answer"]
    assert "采集指纹" in choices["answer"] and "校医院复诊" not in choices["answer"]
    first = chat(client, teacher, f"#{item}")["pending_action"]
    final = chat(client, teacher, "改为驳回，原因是材料不齐")["pending_action"]
    assert final["fields"]["编号"] == item
    assert final["fields"]["处理结果"] == "已驳回"
    assert final["fields"]["审批意见"] == "材料不齐"
    assert first["revision"] != final["revision"]
    old = {"query": "确认", "pending_action": first}
    assert client.post(CHAT, headers=teacher, json=old).status_code == 409
    url = f"{path}/{item}"
    assert client.get(url, headers=student).json()["data"]["status"] == "pending"
    chat(client, teacher, "确认执行")
    assert client.get(url, headers=student).json()["data"]["status"] == "rejected"
    with transaction() as db:
        db.execute(
            """SELECT audit_status,payload_snapshot->>'$.confirmed_by_human' AS confirmed
            FROM ai_audit_log WHERE target_table='student_admin_service' AND target_id=%s
            AND payload_snapshot->>'$.action'='reject'""",
            (item,),
        )
        assert list(db.fetchall()) == [{"audit_status": "approved", "confirmed": "1"}]
    notices = client.get("/api/junqin/notifications", headers=student).json()["data"]
    assert [
        n["title"]
        for n in notices
        if n["related_type"] == "student_admin_service" and n["related_id"] == item
    ] == ["请假已驳回"]


def test_staff_leave_latest_and_list_filters(client, headers):
    teacher = headers("team_leader")
    params = {"student_name": "张明宇", "status": "approved"}
    preview = execute(
        client, teacher, "leave_preview", "同意张明宇最近的请假", **params, latest=True
    )
    assert "采集指纹" in preview and "急性肠胃炎" not in preview
    result = execute(client, teacher, "leave_list", "查看张明宇已通过的请假", **params)
    assert (
        "校医院复诊" in result and "采集指纹" not in result and "李欣怡" not in result
    )
    hidden = execute(
        client, headers("teacher2"), "leave_preview", "同意张明宇的请假", **params
    )
    assert "暂无" in hidden and "采集指纹" not in hidden


def test_staff_partial_rejection_stays_on_original_leave(client, headers):
    teacher = headers("team_leader")
    first = chat(client, teacher, "同意张明宇最新一条请假")["pending_action"]
    prompt = chat(client, teacher, "改为驳回")["pending_action"]
    assert prompt["stage"] == "collecting" and "意见" in prompt["summary"]
    assert "补齐" in chat(client, teacher, "确认")["answer"]
    final = chat(client, teacher, "材料不足")["pending_action"]
    assert final["stage"] == "awaiting_confirm"
    assert final["fields"]["编号"] == first["fields"]["编号"]
    assert final["fields"]["审批意见"] == "材料不足"
    chat(client, teacher, "取消提交")


def test_staff_ticket_choices_and_manager_escalation(client, headers):
    student, teacher = headers("student"), headers("team_leader")
    manager = headers("manager")
    path = "/api/junqin/feedback/tickets"
    first, second = [
        client.post(path, headers=student, json={"content": content}).json()["data"][
            "id"
        ]
        for content in ("班车晚点", "班车改道")
    ]
    params = {"student_name": "张明宇", "keyword": "班车", "status": "processing"}
    choices = execute(
        client, teacher, "feedback_update", "受理张明宇的班车工单", **params
    )
    assert all(f"#{n}" in choices for n in (first, second)) and "签证" not in choices
    assert chat(client, teacher, f"#{second}")["preview"]["编号"] == second
    chat(client, teacher, "取消")
    # 临时将教务部门交给张经理，仅升级较早那条，验证 latest 不能绕过升级限制。
    with transaction() as db:
        db.execute("UPDATE sys_organization SET manager_id=2 WHERE id=3")
        db.execute(
            "UPDATE student_feedback_ticket SET escalated_level=2 WHERE id=%s", (first,)
        )
    try:
        escalated = chat(client, teacher, "有哪些升级工单")["answer"]
        assert "班车晚点" in escalated and "班车改道" not in escalated
        filters = {"status": "pending", "escalated_only": True, "keyword": "班车"}
        result = execute(client, manager, "feedback_list", "查升级工单", **filters)
        assert "班车晚点" in result and "班车改道" not in result
        preview = execute(
            client,
            manager,
            "feedback_update",
            "接单最新的班车工单",
            **params,
            latest=True,
        )
        assert f"#{first}" in preview and f"#{second}" not in preview
        chat(client, manager, "确认提交")
        resolution = {"status": "resolved", "keyword": "班车", "solution": "已协调"}
        execute(client, manager, "feedback_update", "解决班车工单", **resolution)
        execute(client, manager, "feedback_update", "方案换成已补班", solution="已补班")
        chat(client, manager, "确认")
        assert (
            client.get(f"{path}/{first}", headers=student).json()["data"]["solution"]
            == "已补班"
        )
        assert (
            client.get(f"{path}/{second}", headers=student).json()["data"]["status"]
            == "pending"
        )
    finally:
        with transaction() as db:
            db.execute("UPDATE sys_organization SET manager_id=3 WHERE id=3")


def test_staff_score_names_and_duplicates_never_guess(client, headers):
    teacher = headers("team_leader")
    target = {
        "student_name": "张明宇",
        "course_name": "历史",
        "semester": "2027-1",
    }
    params = {**target, "score": 80}
    with transaction() as db:
        db.execute(
            "UPDATE sys_user SET real_name='张明宇' WHERE username='stu_lixinyi'"
        )
    try:
        choices = execute(
            client, teacher, "score_create", "录入张明宇历史成绩", **params, latest=True
        )
        for sid in (1, 2):
            assert f"#{sid} · 张明宇 · SG202600{sid}" in choices
        assert chat(client, teacher, "#3")["pending_action"]["stage"] == "collecting"
        selected = chat(client, teacher, "#2")["preview"]
        assert selected["学生编号"] == "2" and selected["课程"] == "历史"
        chat(client, teacher, "取消")
    finally:
        with transaction() as db:
            db.execute(
                "UPDATE sys_user SET real_name='李欣怡' WHERE username='stu_lixinyi'"
            )
    execute(client, teacher, "score_create", "给张明宇录入历史成绩", **params)
    execute(client, teacher, "score_create", "分数调到85", score=85, student_id=2)
    chat(client, teacher, "确认")
    result = execute(client, teacher, "score_list", "查询张明宇历史成绩", **target)
    assert "历史" in result and "85 分" in result and "学术英语" not in result
    change = {
        "student_name": "张明宇",
        "latest": True,
        "score": 90,
        "remark": "卷面复查",
    }
    choices = execute(client, teacher, "score_preview", "改张明宇的成绩", **change)
    assert "#1 · 张明宇 · 学术英语写作 I · 2026-2027-1 · 86.5" in choices
    assert "商业统计" in choices and "雅思听说强化" not in choices
    selected = chat(client, teacher, "#1")["preview"]
    assert selected["编号"] == 1 and selected["备注"] == "卷面复查"
    chat(client, teacher, "取消")
    execute(
        client,
        teacher,
        "score_preview",
        "历史改成90",
        **target,
        score=90,
        remark="复查",
    )
    execute(client, teacher, "score_preview", "改成91", score=91, id=1)
    chat(client, teacher, "确认")
    result = execute(client, teacher, "score_list", "查历史成绩", **target)
    assert "91 分" in result and "85 分" not in result


def test_staff_score_query_limits_results_after_filtering(client, headers):
    teacher = headers("team_leader")
    result = chat(client, teacher, "查询张明宇的成绩")["answer"]
    assert "学术英语" in result and "雅思听说强化" not in result
    assert chat(client, teacher, "查张明宇成绩")["answer"] == result
    with transaction() as db:
        db.executemany(
            """INSERT INTO student_score (student_id,course_name,semester,score,recorded_by)
                       VALUES (2,%s,'2027-1',90,3)""",
            [(f"实践课{n}",) for n in range(9)],
        )
    result = execute(client, teacher, "score_list", "查询实践课成绩", keyword="实践课")
    assert "9 条" in result and result.count("实践课") == 8
    assert "工作台" in result and "筛选" in result


def test_staff_local_score_and_changes(client, headers):
    teacher = headers("team_leader")
    draft = chat(client, teacher, "给张明宇录入历史成绩，学期2027-1，85分")
    assert draft["preview"]["学生"] == "张明宇"
    assert draft["preview"]["课程"] == "历史"
    updated = chat(client, teacher, "成绩改成90分")["preview"]
    assert updated["分数"] == "90.0" and updated["学生编号"] == "1"
    assert chat(client, teacher, "备注换成复核")["preview"]["备注"] == "复核"
    chat(client, teacher, "取消本次操作")
    preview = chat(client, teacher, "把张明宇的商业统计成绩改成89分，原因是复核")
    assert preview["preview"]["备注"] == "复核"
    assert preview["preview"]["课程"] == "商业统计"
    updated = chat(client, teacher, "分数调到90")["preview"]
    assert updated["分数"] == "90.0" and updated["编号"] == preview["preview"]["编号"]


def test_smalltalk_keeps_pending_and_business_starts_fresh_context(
    client, headers, monkeypatch
):
    calls = []

    def workflow(key, uid, query, history, scope):
        calls.append((query, json.loads(history)))
        return json.dumps(
            {"mode": "chat", "reply": "今天辛苦了，先缓一口气。"},
            ensure_ascii=False,
        )

    monkeypatch.setattr(settings, "dify_assistant_api_key", "dedicated-test-key")
    monkeypatch.setattr(assistant_chat, "assistant_workflow", workflow)
    monkeypatch.setattr(assistant_chat, "conversations", ConversationStore())
    student = headers("student")
    first = chat(client, student, "你好")
    cid = first["conversation_id"]
    second = client.post(
        CHAT, headers=student, json={"query": "今天有点累", "conversation_id": cid}
    ).json()["data"]
    assert second["source"] == "dify_assistant" and second["conversation_id"] == cid
    assert calls[-1][1] == [
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "今天辛苦了，先缓一口气。"},
    ]

    # 明确办理动词进入原有业务流程，同时清掉闲聊上下文，不把两份历史混用。
    pending = chat(client, student, "请病假 2027-08-10 09:00 到 2027-08-10 15:00 复查")
    assert pending["pending_action"]["stage"] == "awaiting_confirm"
    assert assistant_chat.conversations.count() == 0
    before = len(calls)
    protected = chat(client, student, "今天天气不错")
    assert protected["source"] == "local_rule"
    assert protected["pending_action"]["revision"] == pending["pending_action"]["revision"]
    assert "确认" in protected["answer"] and "取消" in protected["answer"]
    assert len(calls) == before and assistant_chat.conversations.count() == 0
    confirmed = chat(client, student, "确认")
    assert "已确认" in confirmed["answer"]
    fresh = client.post(
        CHAT, headers=student, json={"query": "你好", "conversation_id": cid}
    ).json()["data"]
    assert fresh["conversation_id"] != cid and calls[-1][1] == []
