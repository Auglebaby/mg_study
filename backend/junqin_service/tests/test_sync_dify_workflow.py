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
TOKEN = uuid4().hex
CSRF = uuid4().hex


@pytest.fixture(scope="module", autouse=True)
def database():
    """覆盖服务级自动建库，离线测试不需要 MySQL。"""


@pytest.fixture
def console(tmp_path, monkeypatch):
    monkeypatch.setattr(sync, "BACKUPS", tmp_path / "backups")
    monkeypatch.setenv("DIFY_CONSOLE_URL", "https://console.invalid")
    monkeypatch.setenv("DIFY_CONSOLE_TOKEN", TOKEN)
    monkeypatch.setenv("DIFY_CONSOLE_CSRF_TOKEN", CSRF)
    draft = yaml.safe_load(sync.DSL.read_text(encoding="utf-8"))["workflow"]
    draft.update(id=str(uuid4()), hash="old", features={"opening_statement": "remote"})
    nodes = sync.checked_nodes(draft["graph"])
    nodes["2002"]["model"].update(provider="example", name="chat")
    nodes["2004"]["url"] = "https://gateway.invalid/prefix" + sync.CALLBACK
    nodes["2007"]["code"] = "old version"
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


def test_dry_run_password_login(console, monkeypatch, capsys):
    _, calls = console
    monkeypatch.delenv("DIFY_CONSOLE_TOKEN")
    monkeypatch.setenv("DIFY_CONSOLE_EMAIL", "demo@example.invalid")
    monkeypatch.setenv("DIFY_CONSOLE_PASSWORD", TOKEN)
    sync.main(CLI + ["--dry-run", "--insecure"])
    assert calls == [("POST", "/console/api/login"), ("GET", BASE + "/workflows/draft")]
    assert not sync.BACKUPS.exists()
    output = capsys.readouterr().out
    assert TOKEN not in output and CSRF not in output


def test_sync_and_rollback(console):
    draft, calls = console
    original = sync.DSL.read_bytes()
    old = sync.checked_nodes(draft["graph"])
    sync.main(CLI + ["--sync"])
    new = sync.checked_nodes(draft["graph"])
    assert new["2002"]["model"] == old["2002"]["model"]
    assert new["2004"]["url"] == old["2004"]["url"]
    assert new["2007"]["code"] != old["2007"]["code"]
    assert draft["features"] == {"opening_statement": "remote"}
    assert sync.DSL.read_bytes() == original
    assert calls[-1] == ("POST", BASE + "/workflows/publish")
    (path,) = sync.BACKUPS.glob("*.draft.json")
    calls.clear()
    sync.main(CLI + ["--rollback", str(path)])
    assert sync.checked_nodes(draft["graph"]) == old
    assert len(list(sync.BACKUPS.glob("*.draft.json"))) == 2
    assert calls[-1] == ("POST", BASE + "/workflows/publish")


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


def test_reject_miswired_remote_answer(console):
    draft, calls = console
    nodes = sync.checked_nodes(draft["graph"])
    nodes["2006"]["outputs"][0]["value_selector"] = ["2001", "session_token"]
    with pytest.raises(SystemExit, match="输出契约"):
        sync.main(CLI + ["--sync"])
    assert all(method == "GET" for method, _ in calls)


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


def test_draft_changed_before_publish(console):
    draft, calls = console
    draft["changed"] = True
    with pytest.raises(SystemExit, match="版本不一致"):
        sync.main(CLI + ["--sync"])
    assert ("POST", BASE + "/workflows/publish") not in calls
