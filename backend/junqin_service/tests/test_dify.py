"""离线校验俊钦工作流及其实际内嵌 Python，不调用 Dify 或模型。"""

import inspect
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from app.core.auth import CAPABILITIES, allowed_actions

ROOT = Path(__file__).resolve().parents[3] / "dify" / "junqin"
FLOWS = {
    p.stem: yaml.safe_load(p.read_text(encoding="utf8"))["workflow"]
    for p in ROOT.glob("*.yml")
}
NODES = {n["id"]: n["data"] for flow in FLOWS.values() for n in flow["graph"]["nodes"]}


def code_main(node_id):
    namespace = {}
    # 仅执行仓库中六份工作流自带的 Python 节点。
    source = compile(NODES[str(node_id)]["code"], str(node_id), "exec")
    exec(source, namespace)  # noqa: S102
    return namespace["main"]


def run(node_id, **inputs):
    data = NODES[str(node_id)]
    result = code_main(node_id)(**inputs)
    assert result.keys() == data["outputs"].keys()
    assert all(isinstance(v, str) for v in result.values())
    return result


def test_graphs_and_code():
    assert set(FLOWS) == {
        "M0-05_auth_verify_tool",
        "M0-05_pre_auth_router",
        "M4-01_student_workflow",
        "M3-08_enterprise_workflow",
        "M3-08_enterprise_chat",
        "M4-03_complaint_summary_workflow",
    }
    for flow in FLOWS.values():
        graph = flow["graph"]
        nodes = {n["id"]: n["data"] for n in graph["nodes"]}
        assert len(nodes) == len(graph["nodes"])
        for edge in graph["edges"]:
            for side in ("source", "target"):
                assert nodes[edge[side]]["type"] == edge["data"][side + "Type"]
        for key, data in nodes.items():
            if data["type"] != "start":
                assert any(e["target"] == key for e in graph["edges"])
            if data["type"] not in ("answer", "end"):
                assert any(e["source"] == key for e in graph["edges"])
            if data["type"] == "code":
                variables = data["variables"]
                assert set(inspect.signature(code_main(key)).parameters) == {
                    v["variable"] for v in variables
                }
                for v in variables:
                    source, field = v["value_selector"]
                    if source != "conversation" and nodes[source]["type"] == "code":
                        assert field in nodes[source]["outputs"]
            if data["type"] == "end":
                for v in data["outputs"]:
                    source, field = v["value_selector"]
                    assert field in nodes[source]["outputs"]


def test_auth_tool():
    assert (
        NODES["5003"]["url"]
        == "http://host.docker.internal:8000/api/junqin/auth/verify-context"
    )
    payload = json.loads(run(5002, session_token="stub")["request"])
    assert payload["include_profile"] is True and payload["required_permission"] is None
    payload = json.loads(
        run(
            5002,
            session_token="stub",
            include_profile="false",
            required_permission="score.view",
        )["request"]
    )
    assert (
        payload["include_profile"] is False
        and payload["required_permission"] == "score.view"
    )
    data = {
        "valid": True,
        "authorized": True,
        "capabilities": ["score.view"],
        "identity": {
            "user_id": 5,
            "student_id": 1,
            "role_code": "student",
            "real_name": "张明宇",
        },
        "basic_profile": {"school": "学校"},
        "profile_summary": {"deadline_count": 1},
    }
    verified = run(5004, body=json.dumps({"code": 0, "data": data}))
    assert verified["authorized"] == "true" and verified["user_id"] == "5"
    assert json.loads(verified["permissions_json"]) == ["score.view"]
    for key in ("basic_profile", "profile_summary"):
        assert json.loads(verified[key + "_json"]) == data[key]
    data["authorized"] = False
    for body in ("invalid", json.dumps({"code": 0, "data": data})):
        denied = run(5004, body=body)
        assert denied["authorized"] == "false" and denied["fallback_message"]
        assert denied["user_id"] == "" and denied["basic_profile_json"] == "{}"


def test_router_isolates_state_and_binds_tools():
    flow = FLOWS["M0-05_pre_auth_router"]
    defaults = {v["name"]: v["value"] for v in flow["conversation_variables"]}
    data = {
        "valid": True,
        "user_id": 5,
        "student_id": 1,
        "role_code": "student",
        "capabilities": CAPABILITIES["student"],
        "basic_profile": {"school": "学校"},
    }
    state = {
        "active_slot": '{"rounds":1}',
        "intent_queue": '[{"action":"score_list"}]',
        "preview_action": "leave_create",
    }
    args = dict(
        body=json.dumps({"code": 0, "data": data}),
        token="a",
        prior_token="a",
        prior_role="student",
        **state,
    )
    result = run(1004, **args)
    assert all(result[k] == v for k, v in state.items())
    assert json.loads(result["basic_profile_json"]) == data["basic_profile"]
    assert json.loads(result["permissions_json"]) == data["capabilities"]
    for change in ({"prior_role": "employee"}, {"prior_token": "b"}, {"body": "{}"}):
        result = run(1004, **{**args, **change})
        assert (
            result["active_slot"] == "{}"
            and result["intent_queue"] == "[]"
            and not result["preview_action"]
        )
    for tool_id, start in [(1007, 2001), (1011, 3001)]:
        tool = NODES[str(tool_id)]
        assert set(tool["tool_parameters"]) == {
            v["variable"] for v in NODES[str(start)]["variables"]
        }
        for key in state:
            assert tool["tool_parameters"][key]["value"] == ["conversation", key]
        restored = run(tool_id + 1, raw=json.dumps(dict(answer="ok", **state)))
        assert all(restored[k] == v for k, v in state.items())
        assert {
            i["variable_selector"][1] for i in NODES[str(tool_id + 2)]["items"]
        } == set(state)
    assert defaults["intent_queue"] == "[]" and defaults["active_slot"] == "{}"


def fast(role, query, state=None):
    state = state or {}
    return run(
        2007 if role == "student" else 3007,
        query=query,
        role_code=role,
        permissions_json=json.dumps(CAPABILITIES[role]),
        intent_queue=state.get("intent_queue", "[]"),
        active_slot=state.get("active_slot", "{}"),
        preview_action=state.get("preview_action", ""),
    )


def turn(role, query, state=None, model=None):
    pre = fast(role, query, state)
    assert bool(pre["fast"]) == (model is None)
    node = 2003 if role == "student" else 3003
    inputs = {v["variable"] for v in NODES[str(node)]["variables"]}
    return run(
        node,
        raw=pre["fast"] or json.dumps(model),
        query=query,
        **{k: v for k, v in pre.items() if k in inputs},
    )


def test_student_calendar_and_leave_preview():
    clock = fast("student", "你好")["current_time"]
    today = datetime.now(timezone(timedelta(hours=8))).date()
    for offset in range(8):
        day = today + timedelta(days=offset)
        assert f"{day} 周{'一二三四五六日'[day.weekday()]}" in clock
    assert "{{#2007.current_time#}}" in NODES["2002"]["prompt_template"][0]["text"]
    tomorrow = today + timedelta(days=1)
    params = {
        "leave_type": "sick",
        "start_time": f"{tomorrow}T09:00:00",
        "end_time": f"{tomorrow}T18:00:00",
        "reason": "腿受伤了，去医院看骨科",
    }
    model = {"action": "leave_create", "params": params, "confidence": 0.95}
    preview = turn("student", "我腿受伤了，明天请一天病假去医院看骨科", model=model)
    assert json.loads(preview["request"])["params"] == params
    edit = turn("student", "改成上午", preview, model={**model, "params": {}})
    assert json.loads(edit["request"]) == {
        "action": "leave_create",
        "params": {},
        "query": "改成上午",
    }
    for query in ("确认提交", "确认执行"):
        assert (
            json.loads(turn("student", query, edit)["request"])["action"] == "confirm"
        )
        assert not turn("student", query)["request"]
    assert (
        json.loads(turn("student", "取消操作", edit)["request"])["action"] == "cancel"
    )


def test_student_chat_skips_execution_and_keeps_slot():
    initial = turn(
        "student", "我想请假", model={"action": "leave_create", "confidence": 1}
    )
    chat = {"action": "chat", "reply": "你好呀，今天想办点什么？"}
    result = turn("student", "你好", initial, model=chat)
    assert result["answer"] == chat["reply"] and not result["request"]
    assert result["active_slot"] == initial["active_slot"]


@pytest.mark.parametrize(
    "query,action,params",
    [
        (
            "我要投诉宿舍停水",
            "feedback_create",
            {"ticket_type": "complaint", "content": "宿舍停水"},
        ),
        (
            "提交建议延长开放时间",
            "feedback_create",
            {"ticket_type": "suggestion", "content": "延长开放时间"},
        ),
        (
            "提交咨询工单问换课流程",
            "feedback_create",
            {"ticket_type": "consult", "content": "换课流程"},
        ),
        (
            "查询秋季英语期末成绩",
            "score_list",
            {"course_name": "英语", "semester": "秋季", "keyword": "期末"},
        ),
        ("撤销刚请的假", "leave_cancel", {"latest": True}),
        ("我要销假", "leave_return", {}),
        ("补充工单，仍然停水", "feedback_supplement", {"content": "仍然停水"}),
        ("最近那条工单给四星", "feedback_rate", {"latest": True, "satisfaction": 4}),
    ],
)
def test_student_optional_fields(query, action, params):
    model = {
        "action": action,
        "params": {**params, "student_id": 7},
        "confidence": 0.75,
    }
    result = turn("student", query, model=model)
    assert json.loads(result["request"])["params"] == params
    assert result["preview_action"] == ("" if action == "score_list" else action)


@pytest.mark.parametrize("role", ["employee", "manager", "team_leader", "admin"])
def test_staff_chat_keeps_visible_context(role):
    pre = fast(role, "你好")
    actions = json.loads(pre["actions"])
    assert "北京时间" in pre["current_time"] and pre["current_time"].count(" 周") == 8
    prompt = NODES["3002"]["prompt_template"][0]["text"]
    assert "{{#3007.current_time#}}" in prompt and "{{#3007.actions#}}" in prompt
    if role == "employee":
        assert all(word not in pre["actions"] for word in ("请假", "成绩"))
    assert ("仅跟进已升级" in actions["feedback_update"]) == (role == "manager")
    model = {"action": "feedback_update", "confidence": 1}
    state = turn(role, "处理工单", model=model)
    chat = {"action": "chat", "reply": "你好，可以帮你查询工单。"}
    result = turn(role, "你能做什么？", state, chat)
    assert not result["request"] and result["answer"] == chat["reply"]
    assert result["active_slot"] == state["active_slot"]
    model["params"] = {"status": "processing"}
    preview = turn(role, "接单", result, model)
    result = turn(role, "你好", preview, chat)
    assert not result["request"] and result["preview_action"] == "feedback_update"
    for query in (" 确认提交 ", "确认执行"):
        assert json.loads(turn(role, query, result)["request"])["action"] == "confirm"
        assert not turn(role, query)["request"]
    for query in ("取消操作", "取消提交", "取消本次操作"):
        assert json.loads(turn(role, query, result)["request"])["action"] == "cancel"


@pytest.mark.parametrize(
    "role,hidden", [("employee", "请假和成绩"), ("manager", "请假审批和改分")]
)
def test_staff_chat_does_not_repeat_hidden_capabilities(role, hidden):
    model = {"action": "chat", "reply": f"我不能帮你办理{hidden}。"}
    result = turn(role, "能做什么", model=model)
    assert not result["request"] and "工单" in result["answer"]
    assert all(word not in result["answer"] for word in hidden.split("和"))


@pytest.mark.parametrize(
    "action,params",
    [
        ("leave_list", {"student_name": "张明宇", "status": "pending"}),
        ("feedback_list", {"keyword": "住宿", "escalated_only": True}),
        (
            "score_list",
            {"student_name": "张明宇", "course_name": "英语", "semester": "秋季"},
        ),
    ],
)
def test_staff_filters(action, params):
    model = {"action": action, "params": {**params, "latest": True, "id": 3}}
    result = turn("manager", "按条件查询", model=model)
    assert json.loads(result["request"])["params"] == params
    assert not result["preview_action"]


@pytest.mark.parametrize(
    "action,params,query,change",
    [
        (
            "leave_preview",
            {"status": "approved", "student_name": "张明宇", "latest": True},
            "改为驳回，缺材料",
            {"status": "rejected", "approval_comment": "缺材料"},
        ),
        (
            "feedback_update",
            {"status": "resolved", "keyword": "住宿", "solution": "调宿"},
            "方案换成退款",
            {"solution": "退款"},
        ),
        (
            "score_create",
            {
                "student_name": "张明宇",
                "course_name": "英语",
                "semester": "秋季",
                "score": 80,
                "remark": "期末",
            },
            "分数调到 85",
            {"score": 85},
        ),
        (
            "score_preview",
            {"course_name": "英语", "semester": "秋季", "score": 90, "remark": "复核"},
            "改成 95",
            {"score": 95},
        ),
    ],
)
def test_staff_preview_selection_and_edit(action, params, query, change):
    role = "team_leader"
    model = {"action": action, "confidence": 0.75, "params": params.copy()}
    if action.startswith("score"):
        model["params"]["latest"] = True
    result = turn(role, "办理", model=model)
    assert json.loads(result["request"])["params"] == params
    assert result["preview_action"] == action
    choice = json.loads(turn(role, " #12 ", result)["request"])
    key = "student_id" if action == "score_create" else "id"
    assert choice["action"] == action and choice["params"] == {key: 12}
    model["params"] = change
    edit = turn(role, query, result, model)
    assert json.loads(edit["request"]) == {
        "query": query,
        "action": action,
        "params": {**change, "preview": True},
    }
    model["confidence"] = 0.74
    assert not turn(role, query, result, model)["request"]


def test_staff_rejection_comment_reaches_backend_draft():
    state = {"preview_action": "leave_preview"}
    model = {
        "action": "leave_preview",
        "params": {"approval_comment": "材料不足"},
        "confidence": 0.9,
    }
    result = turn("team_leader", "材料不足", state, model)
    assert result["request"]
    assert json.loads(result["request"]) == {
        "query": "材料不足",
        "action": "leave_preview",
        "params": {"approval_comment": "材料不足"},
    }


@pytest.mark.parametrize(
    "action,params,missing",
    [
        ("leave_preview", {"status": "rejected"}, "approval_comment"),
        ("feedback_update", {"status": "resolved"}, "solution"),
        (
            "score_create",
            {"course_name": "英语", "semester": "秋季", "score": 0},
            "student_id",
        ),
        ("score_preview", {"score": 80}, "remark"),
    ],
)
def test_staff_required_fields(action, params, missing):
    model = {"action": action, "confidence": 1, "params": params}
    result = turn("admin", "办理", model=model)
    assert not result["request"]
    assert json.loads(result["active_slot"])["missing"] == [missing]


@pytest.mark.parametrize("role", CAPABILITIES)
def test_only_authorized_actions_reach_model(role):
    actions = json.loads(fast(role, "测试")["actions"])
    assert set(actions) == set(allowed_actions(CAPABILITIES[role])) - {
        "help",
        "cancel",
        "confirm",
    }
    flow = FLOWS[
        "M4-01_student_workflow" if role == "student" else "M3-08_enterprise_workflow"
    ]
    targets = {
        e["sourceHandle"]: NODES[e["target"]]["type"]
        for e in flow["graph"]["edges"]
        if e["data"]["sourceType"] == "if-else"
        and NODES[e["source"]]["title"] == "命中规则"
    }
    assert targets == {"true": "variable-aggregator", "false": "llm"}
    prompt = NODES["2002" if role == "student" else "3002"]["prompt_template"][0][
        "text"
    ]
    assert (
        ".actions#" in prompt
        and "confidence" in prompt
        and "session_token" not in prompt
    )


@pytest.mark.parametrize(
    "role,query,action",
    [
        ("student", "我的请假", "leave_list"),
        ("student", "我的工单", "feedback_list"),
        ("student", "我的成绩", "score_list"),
        ("team_leader", "待审请假", "leave_list"),
        ("employee", "待处理工单", "feedback_list"),
        ("employee", "待审请假", "help"),
    ],
)
def test_quick_commands(role, query, action):
    request = json.loads(turn(role, query)["request"])
    assert request["action"] == action
    if query.startswith("待") and action != "help":
        assert request["params"] == {"status": "pending"}


def test_queue_permissions_and_confirmation():
    result = turn(
        "student",
        "查请假、成绩，评价工单",
        model={
            "action": "leave_list",
            "secondary": [
                "leave_preview",
                "score_list",
                {
                    "action": "feedback_rate",
                    "confidence": 0.75,
                    "params": {"id": 2, "satisfaction": 4, "ignored": True},
                },
            ],
        },
    )
    assert json.loads(result["request"])["action"] == "leave_list"
    assert len(json.loads(result["intent_queue"])) == 2
    reply = run(
        2005,
        body=json.dumps({"code": 0, "data": {"answer": "ok"}}),
        status_code=200,
        following=result["following"],
        preview_action=result["preview_action"],
    )
    assert "回复「继续」即可办理下一项：查询成绩" in reply["answer"]
    score = turn("student", "继续", result)
    assert json.loads(score["request"])["action"] == "score_list"
    rate = turn("student", "继续", score)
    assert json.loads(rate["request"])["params"] == {"id": 2, "satisfaction": 4}
    assert rate["intent_queue"] == "[]" and rate["preview_action"] == "feedback_rate"
    assert json.loads(turn("student", "确认", rate)["request"])["action"] == "confirm"
    cancelled = turn("student", "取消", rate)
    assert json.loads(cancelled["request"])["action"] == "cancel"
    assert not turn("student", "确认", cancelled)["request"]
    assert not turn("student", "继续", rate)["request"]


@pytest.mark.parametrize(
    "role,action,view",
    [
        ("student", "leave_create", "leave"),
        ("employee", "feedback_update", "feedback"),
        ("team_leader", "score_create", "scores"),
    ],
)
def test_confidence_and_three_round_limit(role, action, view):
    low = turn(role, "填表", model={"action": action, "confidence": 0.74})
    assert not low["request"] and low["answer"] and low["active_slot"] == "{}"
    state = None
    for i in range(1, 4):
        state = turn(role, "填表", state, model={"action": action, "confidence": 0.9})
        assert not state["request"]
        if i < 3:
            assert json.loads(state["active_slot"])["rounds"] == i
    assert (
        state["active_slot"] == "{}"
        and f"/wechat_app/h5/?view={view}" in state["answer"]
    )


def test_low_confidence_cannot_replace_slot_or_restart_rounds():
    initial = {"action": "feedback_rate", "confidence": 0.9, "params": {"id": 3}}
    state = turn("student", "评价工单3", model=initial)
    unsure = {**initial, "confidence": 0.4, "params": {"id": 5, "satisfaction": 4}}
    state = turn("student", "也许四星", state, model=unsure)
    slot = json.loads(state["active_slot"])
    assert slot["filled"] == {"id": 3} and slot["rounds"] == 2
    state = turn("student", "不确定", state, model=unsure)
    assert not state["request"] and state["active_slot"] == "{}"
    assert "/wechat_app/h5/?view=feedback" in state["answer"]


def test_slot_merge_and_reset():
    role = "team_leader"
    state = turn(
        role,
        "审批 #2",
        model={"action": "leave_preview", "confidence": 0.9, "params": {"id": 2}},
    )
    assert "status" in json.loads(state["active_slot"])["missing"]
    merged = turn(
        role,
        "同意",
        state,
        model={
            "action": "leave_preview",
            "confidence": 0.9,
            "params": {"status": "approved"},
        },
    )
    assert json.loads(merged["request"])["params"] == {"id": 2, "status": "approved"}
    assert merged["active_slot"] == "{}"
    assert turn(role, "取消", state)["active_slot"] == "{}"
    assert turn(role, "待处理工单", state)["active_slot"] == "{}"
    changed = turn(
        role,
        "改分",
        state,
        model={"action": "score_preview", "confidence": 0.9, "params": {"score": 78}},
    )
    assert json.loads(changed["active_slot"])["filled"] == {"score": 78}
