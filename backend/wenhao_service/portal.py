"""Run the integrated portal from a read-only Git revision, without editing team files."""

import argparse
import os
import subprocess
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import httpx
import uvicorn
from fastapi import FastAPI, Header
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(__file__).parent / "tmp"
PATCH = Path(__file__).with_name("portal-workbench.patch")
# All 20 portal assets matched the public site on 2026-12-22.
BASE = "22f4b547e05cb51563c8a9a23fff19597d7dc4da"
SITE = os.getenv("PUBLIC_SITE_URL", "http://127.0.0.1:8000").rstrip("/")
PAGES = ("portal", "workbench")


@contextmanager
def integrated_files(ref=BASE):
    TMP.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=TMP) as folder:
        target = Path(folder)
        archive = subprocess.check_output(
            [
                "git",
                "archive",
                "--format=zip",
                ref,
                "--",
                *("frontend/junqin_web/" + page for page in PAGES),
            ],
            cwd=ROOT,
        )
        with ZipFile(BytesIO(archive)) as files:
            files.extractall(target)
        subprocess.run(
            [
                "git",
                "apply",
                "--directory=" + target.relative_to(ROOT).as_posix(),
                str(PATCH),
            ],
            cwd=ROOT,
            check=True,
        )
        yield target / "frontend/junqin_web"


def public_catalog(path, store):
    # Never proxy credentials, arbitrary URLs, or writes to the public server.
    def read():
        try:
            response = httpx.get(SITE + path, timeout=6, trust_env=False)
            response.raise_for_status()
            result = response.json()
            if path == "/api/junqin/portal/faqs" and result["code"] == 0:
                store.portal_faqs = {
                    int(row["id"]): row
                    for row in result["data"]["faqs"]
                    if isinstance(row.get("question"), str)
                    and isinstance(row.get("answer"), str)
                }
            return result
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            from .main import error

            return error(502, "暂时无法读取官网目录")

    return read


def demo_app(directory):
    from .__main__ import Store, configure, create_app, examples, install
    from .assistant.portal_chat import OwlQuestion, answer
    from .main import error, ok

    db = configure(Store("sqlite:///" + (TMP / "portal-demo.db").as_posix()), True)
    install(db)
    examples(db)
    app = create_app(db)

    # The original owl expects this path. The integrated gateway still routes
    # it to Junqin, including student sessions and registration confirmations.
    @app.post("/api/junqin/portal/chat")
    def owl(body: OwlQuestion):
        return answer(db, body)

    for path in (
        "/api/junqin/portal/faqs",
        "/api/lvqing/projects",
        "/api/lvqing/events?include_ended=false",
    ):
        app.get(path.partition("?")[0], include_in_schema=False)(
            public_catalog(path, db)
        )

    # Only the isolated preview offers a test employee identity.
    @app.get("/api/junqin/auth/me")
    def employee(x_session_token: str = Header("")):
        if x_session_token != "mock_admin":
            return error(401, "请使用本机演示入口")
        return ok(
            {
                "role_code": "admin",
                "user_id": 1,
                "real_name": "本机演示",
                "capabilities": [],
                "visible_modules": [],
            }
        )

    @app.post("/api/junqin/auth/logout")
    def logout():
        return ok(None)

    workbench = directory / "workbench/index.html"
    workbench.write_text(
        workbench.read_text("utf8").replace(
            '<script type="module" src="./app.js"></script>',
            """<script type="module">
              if (location.search === '?demo=1') {
                sessionStorage.setItem('workbench:session', 'mock_admin')
                history.replaceState(null, '', '/workbench/#today')
              }
              if (sessionStorage.getItem('workbench:session') === 'mock_admin') {
                import('./app.js')
              } else {
                document.querySelector('main').innerHTML =
                  '<a class="jump" href="?demo=1">体验本机消息与待办工作台</a>'
              }
            </script>""",
            1,
        ),
        encoding="utf8",
    )

    # Keep the preview notice out of the integration patch.
    index = directory / "portal/index.html"
    index.write_text(
        index.read_text("utf8").replace(
            '<main class="wrap">',
            '<main class="wrap"><p style="font-size:14px;color:var(--muted);margin-top:12px">'
            '本机可向猫头鹰提问。<a style="text-decoration:underline" '
            f'href="{SITE}/portal/" target="_blank" rel="noreferrer">去官网登录或报名</a></p>',
            1,
        ),
        encoding="utf8",
    )

    return app


def integrated_app(directory, demo=False):
    app = demo_app(directory) if demo else FastAPI(docs_url=None, openapi_url=None)
    for page in PAGES:
        app.mount("/" + page, StaticFiles(directory=directory / page, html=True))
    if not demo:
        # Preserve the gateway's original routes, headers and upstream selection.
        from gateway.main import app as gateway

        app.mount("/", gateway)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default=BASE, help="已拉取的门户 Git 版本")
    parser.add_argument(
        "--demo", action="store_true", help="隔离演示，仅从公网读取目录"
    )
    parser.add_argument("--port", type=int, default=18747)
    args = parser.parse_args()
    with integrated_files(args.ref) as directory:
        print("门户副本", directory, flush=True)
        uvicorn.run(
            integrated_app(directory, args.demo), host="127.0.0.1", port=args.port
        )
