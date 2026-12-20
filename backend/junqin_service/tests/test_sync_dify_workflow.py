import base64
import json
from uuid import uuid4

import httpx
import pytest
import yaml

from scripts import sync_dify_workflow as sync

APP = str(uuid4())
CLI = ["--app-id", APP]
BASE = f"/console/api/apps/{APP}"
TOOL = "/console/api/workspaces/current/tool-provider/workflow"
GET_TOOL = ("GET", TOOL + "/get")
UPDATE_TOOL = ("POST", TOOL + "/update")
REFRESH = [GET_TOOL, UPDATE_TOOL, GET_TOOL]
PUBLISH = ("POST", BASE + "/workflows/publish")
TOKEN = uuid4().hex
CSRF = uuid4().hex


@pytest.fixture(scope="module", autouse=True)
def database():
    """覆盖服务级自动建库，离线测试不需要 MySQL。"""


@pytest.fixture
def workflow():
    return "m4-01"


@pytest.fixture
def published():
    return []


@pytest.fixture
def tool(workflow):
    student = workflow == "m4-01"
    return {
        "workflow_tool_id": str(uuid4()),
        "name": "junqin_student_v1" if student else "junqin_enterprise_v1",
        "label": "学生服务" if student else "企业综管",
        "icon": {"content": "📚", "background": "#FFFFFF"},
        "description": "远端工具说明",
        "labels": ["education"],
        "privacy_policy": "仅限本工作区",
        "parameters": [
            {
                "name": name,
                "description": f"字段 {name}",
                "form": "form" if required else "llm",
            }
            for name, _, required, _ in reversed(sync.INPUTS)
        ],
    }


@pytest.fixture
def updates():
    return []


@pytest.fixture
def console(tmp_path, monkeypatch, workflow, published, tool, updates):
    monkeypatch.setattr(sync, "BACKUPS", tmp_path / "backups")
    monkeypatch.setenv("DIFY_CONSOLE_URL", "https://console.invalid")
    monkeypatch.setenv("DIFY_CONSOLE_TOKEN", TOKEN)
    monkeypatch.setenv("DIFY_CONSOLE_CSRF_TOKEN", CSRF)
    dsl, prefix = sync.WORKFLOWS[workflow]
    draft = yaml.safe_load(dsl.read_text(encoding="utf-8"))["workflow"]
    draft.update(id=str(uuid4()), hash="old", features={"opening_statement": "remote"})
    nodes = sync.checked_nodes(draft["graph"], workflow)
    nodes[prefix + "02"]["model"].update(provider="example", name="chat")
    nodes[prefix + "04"]["url"] = "https://gateway.invalid/prefix" + sync.CALLBACK
    nodes[prefix + "07"]["code"] = "old version"
    calls = []

    def handle(request):
        path = request.url.path
        calls.append((request.method, path))
        if path == "/console/api/login":
            assert (
                base64.b64decode(json.loads(request.content)["password"]).decode()
                == TOKEN
            )
            return httpx.Response(
                200,
                json={"result": "success"},
                headers=[
                    ("Set-Cookie", f"__Host-csrf_token={CSRF}; Secure; Path=/"),
                    ("Set-Cookie", f"__Host-access_token={TOKEN}; Secure; Path=/"),
                ],
            )
        assert request.headers["X-CSRF-Token"] == CSRF
        assert CSRF in request.headers["cookie"]
        assert (
            request.headers.get("Authorization") == f"Bearer {TOKEN}"
            or TOKEN in request.headers["cookie"]
        )
        if path == TOOL + "/get":
            assert request.url.params == httpx.QueryParams(workflow_app_id=APP)
            if status := draft.get("tool_error"):
                return httpx.Response(status, text=TOKEN)
            synced = bool(updates) and not draft.get("unsynced")
            return httpx.Response(200, json={"synced": synced, **tool})
        if path == TOOL + "/update":
            updates.append(json.loads(request.content))
            if status := draft.get("update_error"):
                return httpx.Response(
                    status, json={"result": "failed", "message": TOKEN}
                )
            return httpx.Response(200, json={"result": "success"})
        if path == BASE + "/export":
            assert request.url.params == httpx.QueryParams(
                format="yaml", include_secret="false"
            )
            if draft.get("export_error"):
                return httpx.Response(403, text=TOKEN)
            return httpx.Response(
                200, json={"data": yaml.safe_dump({"workflow": draft})}
            )
        if path == BASE + "/workflows/draft":
            if request.method == "GET":
                return httpx.Response(200, json=draft)
            payload = json.loads(request.content)
            assert set(payload) == {
                "hash",
                "graph",
                "features",
                "conversation_variables",
            }
            assert payload["hash"] == draft["hash"]
            assert any(sync.BACKUPS.glob("*.draft.json"))
            assert any(sync.BACKUPS.glob("*.yml"))
            draft.update(payload)
            draft["hash"] = "concurrent" if draft.get("changed") else "saved"
            return httpx.Response(200, json={"result": "success", "hash": "saved"})
        assert path == BASE + "/workflows/publish"
        published.append(json.loads(request.content)["marked_name"])
        return httpx.Response(200, json={"result": "success"})

    client_cls = httpx.Client

    def console_client(**kwargs):
        assert kwargs.get("trust_env") is False
        return client_cls(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(httpx, "Client", console_client)
    return draft, calls


def test_backup_only(console):
    draft, calls = console
    sync.main(CLI + ["--backup-only"])
    assert all(method == "GET" for method, _ in calls)
    (path,) = sync.BACKUPS.glob("*.draft.json")
    assert json.loads(path.read_text(encoding="utf-8")) == {**draft, "app_id": APP}
    (dsl,) = sync.BACKUPS.glob("*.yml")
    assert yaml.safe_load(dsl.read_text(encoding="utf-8"))["workflow"] == draft


@pytest.mark.parametrize("workflow", ["m4-01", "m3-08"])
def test_dry_run_password_login(console, workflow, monkeypatch, capsys):
    _, calls = console
    monkeypatch.delenv("DIFY_CONSOLE_TOKEN")
    monkeypatch.setenv("DIFY_CONSOLE_EMAIL", "demo@example.invalid")
    monkeypatch.setenv("DIFY_CONSOLE_PASSWORD", TOKEN)
    sync.main(CLI + ["--workflow", workflow, "--dry-run", "--insecure"])
    assert calls == [
        ("POST", "/console/api/login"),
        ("GET", BASE + "/workflows/draft"),
        GET_TOOL,
    ]
    assert not sync.BACKUPS.exists()
    output = capsys.readouterr().out
    assert "synced=False" in output
    assert TOKEN not in output and CSRF not in output


@pytest.mark.parametrize("workflow", ["m4-01", "m3-08"])
def test_sync_and_rollback(console, workflow, published, tool, updates, capsys):
    draft, calls = console
    cli = CLI if workflow == "m4-01" else CLI + ["--workflow", workflow]
    dsl, prefix = sync.WORKFLOWS[workflow]
    original = dsl.read_bytes()
    old = sync.checked_nodes(draft["graph"], workflow)
    sync.main(cli + ["--sync"])
    new = sync.checked_nodes(draft["graph"], workflow)
    assert new[prefix + "02"]["model"] == old[prefix + "02"]["model"]
    assert new[prefix + "04"]["url"] == old[prefix + "04"]["url"]
    assert new[prefix + "07"]["code"] != old[prefix + "07"]["code"]
    assert draft["features"] == {"opening_statement": "remote"}
    assert dsl.read_bytes() == original
    assert calls[-4:] == [PUBLISH, *REFRESH]
    assert updates == [tool]
    assert "synced=True" in capsys.readouterr().out
    (path,) = sync.BACKUPS.glob("*.draft.json")
    calls.clear()
    sync.main(cli + ["--rollback", str(path)])
    assert sync.checked_nodes(draft["graph"], workflow) == old
    assert len(list(sync.BACKUPS.glob("*.draft.json"))) == 2
    assert calls[-4:] == [PUBLISH, *REFRESH]
    assert updates == [tool, tool]
    assert "synced=True" in capsys.readouterr().out
    assert published == [f"{workflow.upper()} sync", f"{workflow.upper()} rollback"]


@pytest.mark.parametrize("workflow", ["m4-01", "m3-08"])
def test_sync_tool_only(console, workflow, tool, updates, tmp_path):
    _, calls = console
    tool.pop("labels")
    tool.pop("privacy_policy")
    params = tool.pop("parameters")
    tool["tool"] = {"parameters": params}
    params[0] = {
        "name": params[0]["name"],
        "llm_description": "补充说明",
        "type": "string",
    }
    params[1] = {"name": params[1]["name"]}
    sync.main(
        CLI
        + [
            "--workflow",
            workflow,
            "--sync-tool-only",
            "--dsl",
            str(tmp_path / "missing.yml"),
        ]
    )
    assert calls == [("GET", BASE + "/workflows/draft"), *REFRESH]
    assert not sync.BACKUPS.exists()
    (payload,) = updates
    assert payload["labels"] == [] and payload["privacy_policy"] == ""
    assert payload["parameters"] == [
        {"name": params[0]["name"], "description": "补充说明", "form": "llm"},
        {"name": params[1]["name"], "description": params[1]["name"], "form": "llm"},
        *params[2:],
    ]


def test_missing_tool(console, capsys):
    draft, calls = console
    draft["tool_error"] = 404
    sync.main(CLI + ["--dry-run"])
    assert "无需刷新" in capsys.readouterr().out
    sync.main(CLI + ["--sync"])
    assert calls[-2:] == [PUBLISH, GET_TOOL]
    assert "未绑定工作流工具" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="请先在控制台发布为工具"):
        sync.main(CLI + ["--sync-tool-only"])
    assert UPDATE_TOOL not in calls


@pytest.mark.parametrize("key", ["workflow_tool_id", "name", "label", "parameters"])
def test_invalid_tool_metadata(console, tool, key, capsys):
    _, calls = console
    if key == "parameters":
        tool[key][0]["name"] = TOKEN
    else:
        tool[key] = " "
    with pytest.raises(SystemExit, match="参数" if key == "parameters" else key) as exc:
        sync.main(CLI + ["--sync-tool-only"])
    assert TOKEN not in str(exc.value) + capsys.readouterr().out
    assert calls[-1] == GET_TOOL and UPDATE_TOOL not in calls


@pytest.mark.parametrize(
    "flag, value, error, last_call",
    [
        ("tool_error", 403, "HTTP 403", GET_TOOL),
        ("update_error", 500, "HTTP 500", UPDATE_TOOL),
        ("update_error", 200, "未返回成功标记", UPDATE_TOOL),
        ("unsynced", True, "synced=False", GET_TOOL),
    ],
)
def test_tool_failure_is_redacted(console, capsys, flag, value, error, last_call):
    draft, calls = console
    draft[flag] = value
    with pytest.raises(SystemExit, match=error) as exc:
        sync.main(CLI + ["--sync-tool-only"])
    assert calls[-1] == last_call
    captured = capsys.readouterr()
    output = str(exc.value) + captured.out + captured.err
    assert TOKEN not in output and CSRF not in output


@pytest.mark.parametrize("workflow", ["m3-08"])
def test_reject_mixed_workflows(console, workflow):
    draft, calls = console
    cli = CLI + ["--workflow", workflow]
    with pytest.raises(SystemExit, match="M4-01"):
        sync.main(CLI + ["--sync"])
    with pytest.raises(SystemExit, match="M3-08"):
        sync.main(cli + ["--sync", "--dsl", str(sync.DSL)])
    nodes = sync.checked_nodes(draft["graph"], workflow)
    nodes["3006"]["outputs"][0]["value_selector"] = ["2005", "answer"]
    with pytest.raises(SystemExit, match="3006 输出契约"):
        sync.main(cli + ["--dry-run"])
    assert all(method == "GET" for method, _ in calls)


@pytest.mark.parametrize("key", ["2001", "2006", "2011"])
def test_reject_changed_contract(console, key, tmp_path):
    _, calls = console
    dsl = yaml.safe_load(sync.DSL.read_text(encoding="utf-8"))
    node = sync.checked_nodes(dsl["workflow"]["graph"])[key]
    node["variables" if key == "2001" else "outputs"][0]["variable"] = "wrong"
    file = tmp_path / "changed.yml"
    file.write_text(yaml.safe_dump(dsl), encoding="utf-8")
    with pytest.raises(SystemExit, match="契约"):
        sync.main(CLI + ["--sync", "--dsl", str(file)])
    assert all(method == "GET" for method, _ in calls)


@pytest.mark.parametrize("mode", ["--sync", "--sync-tool-only"])
def test_reject_miswired_remote_answer(console, mode):
    draft, calls = console
    nodes = sync.checked_nodes(draft["graph"])
    nodes["2006"]["outputs"][0]["value_selector"] = ["2001", "session_token"]
    with pytest.raises(SystemExit, match="输出契约"):
        sync.main(CLI + [mode])
    assert calls == [("GET", BASE + "/workflows/draft")]


def test_export_failure_stops_sync_without_echoing_body(console):
    draft, calls = console
    draft["export_error"] = True
    with pytest.raises(SystemExit, match="403") as exc:
        sync.main(CLI + ["--sync"])
    assert TOKEN not in str(exc.value)
    assert all(method == "GET" for method, _ in calls)


def test_other_app_backup_rejected(console, tmp_path):
    draft, calls = console
    file = tmp_path / "foreign.draft.json"
    file.write_text(json.dumps({**draft, "app_id": str(uuid4())}), encoding="utf-8")
    with pytest.raises(SystemExit, match="ID"):
        sync.main(CLI + ["--rollback", str(file)])
    assert all(method == "GET" for method, _ in calls)


@pytest.mark.parametrize("workflow", ["m4-01", "m3-08"])
def test_draft_changed_before_publish(console, workflow):
    draft, calls = console
    draft["changed"] = True
    with pytest.raises(SystemExit, match="版本不一致"):
        sync.main(CLI + ["--workflow", workflow, "--sync"])
    assert ("POST", BASE + "/workflows/publish") not in calls
