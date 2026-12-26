"""Exercise the integrated portal and the real gateway without contacting upstreams."""

import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient
from wenhao_service.portal import BASE, ROOT, integrated_app, integrated_files


def test_gateway_preserves_portal_and_workbench(monkeypatch):
    from gateway import main

    if subprocess.run(
        ["git", "cat-file", "-e", BASE], cwd=ROOT, capture_output=True, check=False
    ).returncode:
        pytest.skip("缺少官网基线，请先 git fetch origin feat/junqin")

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"code": 0, "message": "ok", "data": {}})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        main.httpx,
        "AsyncClient",
        lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs),
    )
    with integrated_files() as directory, TestClient(integrated_app(directory)) as web:
        home = web.get("/")
        assert home.url.path == "/portal/"
        assert "在线咨询与评价" in home.text and "登录、报名或问助手" not in home.text
        script = web.get("/portal/app.js").text
        assert "追问镁学助手" in script and "向服务台咨询" in script
        assert "/api/junqin/portal/chat" in web.get("/portal/companion.js").text
        assert "mock_admin" not in web.get("/workbench/").text
        assert "打开消息与待办工作台" in web.get("/workbench/modules.js").text
        assert not requests
        for path in (
            "/api/lvqing/projects",
            "/api/lvqing/events?include_ended=false",
            "/api/junqin/portal/faqs",
            "/api/qimei/workspace/profile",
            "/api/wenhao/quality/context",
        ):
            web.get(path).raise_for_status()
            assert requests[-1].url.raw_path == path.encode()
        for path in (
            "/api/junqin/portal/chat",
            "/api/junqin/auth/login",
            "/api/lvqing/events/2/register",
        ):
            web.post(
                path, headers={"X-Session-Token": "test"}, content=b"{}"
            ).raise_for_status()
            assert requests[-1].method == "POST"
            assert requests[-1].url.path == path
            assert requests[-1].headers["X-Session-Token"] == "test"
            assert requests[-1].content == b"{}"
