"""在原 Dify 1.20 应用内备份、校验、发布或恢复 M4-01 或 M3-08。"""

import argparse
import base64
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[3]
DSL = ROOT / "dify/junqin/M4-01_student_workflow.yml"
WORKFLOWS = {
    "m4-01": (DSL, "20"),
    "m3-08": (ROOT / "dify/junqin/M3-08_enterprise_workflow.yml", "30"),
}
NODE_TYPES = {
    "01": "start",
    "02": "llm",
    "03": "code",
    "04": "http-request",
    "05": "code",
    "06": "end",
    "07": "code",
    "08": "if-else",
    "09": "variable-aggregator",
    "10": "if-else",
    "11": "end",
}
BACKUPS = ROOT / "tmp/dify_backups"
CALLBACK = "/api/junqin/internal/dify/execute"
INPUTS = [
    ("session_token", "text-input", True, 256),
    ("role_code", "text-input", True, 32),
    ("query", "paragraph", True, 4000),
    ("permissions_json", "paragraph", True, 100000),
    ("intent_queue", "paragraph", False, 100000),
    ("active_slot", "paragraph", False, 100000),
    ("preview_action", "text-input", False, 64),
]
OUTPUTS = ["answer", "intent_queue", "active_slot", "preview_action"]


def console_url():
    url = os.getenv("DIFY_CONSOLE_URL") or os.getenv("DIFY_BASE_URL", "")
    url = url.rstrip("/").removesuffix("/v1").removesuffix("/console/api")
    parts = urlsplit(url)
    local = parts.scheme == "http" and parts.hostname in {
        "localhost",
        "127.0.0.1",
        "::1",
    }
    if (
        not parts.hostname
        or parts.username
        or parts.query
        or parts.fragment
        or (parts.scheme != "https" and not local)
    ):
        raise SystemExit("请设置 DIFY_CONSOLE_URL 为 HTTPS 控制台地址或本机回环地址。")
    return url + "/console/api/"


def request(client, path, payload=None):
    response = client.get(path) if payload is None else client.post(path, json=payload)
    if not response.is_success:
        raise SystemExit(
            f"{path} 失败，HTTP {response.status_code}，请核对权限和草稿版本。"
        )
    data = response.json()
    if payload is not None and data.get("result") != "success":
        raise SystemExit(f"{path} 未返回成功标记，请检查控制台。")
    return data


def authenticate(client):
    if token := os.getenv("DIFY_CONSOLE_TOKEN"):
        client.headers["Authorization"] = f"Bearer {token}"
        if workspace := os.getenv("DIFY_WORKSPACE_ID"):
            client.headers["X-WORKSPACE-ID"] = workspace
        csrf = os.getenv("DIFY_CONSOLE_CSRF_TOKEN")
        if csrf:
            client.cookies.set("csrf_token", csrf)
            client.cookies.set("__Host-csrf_token", csrf)
    else:
        email = os.getenv("DIFY_CONSOLE_EMAIL")
        password = os.getenv("DIFY_CONSOLE_PASSWORD")
        if not email or not password:
            raise SystemExit(
                "请设置 DIFY_CONSOLE_TOKEN 或 DIFY_CONSOLE_EMAIL 和 DIFY_CONSOLE_PASSWORD。"
            )
        request(
            client,
            "login",
            {"email": email, "password": base64.b64encode(password.encode()).decode()},
        )
        csrf = client.cookies.get("__Host-csrf_token") or client.cookies.get(
            "csrf_token"
        )
        if not csrf:
            raise SystemExit("登录后未收到 CSRF Cookie。")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf


def checked_nodes(graph, workflow="m4-01"):
    _, prefix = WORKFLOWS[workflow]
    nodes = {node["id"]: node["data"] for node in graph["nodes"]}
    if len(nodes) != len(graph["nodes"]) or not graph["edges"]:
        raise SystemExit("节点重复或工作流缺少连线。")
    expected = {prefix + key: kind for key, kind in NODE_TYPES.items()}
    if {key: node["type"] for key, node in nodes.items()} != expected:
        raise SystemExit(f"节点与 {workflow.upper()} 不符。")
    inputs = nodes[prefix + "01"]["variables"]
    if [
        (v["variable"], v["type"], v["required"], v["max_length"]) for v in inputs
    ] != INPUTS:
        raise SystemExit(f"{prefix}01 输入契约不符。")
    for key, sources in [
        (prefix + "06", ("05", "03", "03", "05")),
        (prefix + "11", ("03",) * 4),
    ]:
        outputs = nodes[key]["outputs"]
        if [(v["variable"], v["value_type"], v["value_selector"]) for v in outputs] != [
            (name, "string", [prefix + source, name])
            for name, source in zip(OUTPUTS, sources, strict=True)
        ]:
            raise SystemExit(f"{key} 输出契约不符。")
    if nodes[prefix + "04"]["method"].lower() != "post":
        raise SystemExit(f"{prefix}04 回调必须使用 POST。")
    return nodes


def backup(client, app, draft):
    content = request(client, f"apps/{app}/export?format=yaml&include_secret=false")[
        "data"
    ]
    if not yaml.safe_load(content)["workflow"]["graph"]["nodes"]:
        raise SystemExit("DSL 导出为空，停止操作。")
    BACKUPS.mkdir(parents=True, exist_ok=True)
    prefix = f"{app}_{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"
    path = BACKUPS / f"{prefix}.draft.json"
    with (BACKUPS / f"{prefix}.yml").open("x", encoding="utf-8") as file:
        file.write(content)
    with path.open("x", encoding="utf-8") as file:
        json.dump({**draft, "app_id": str(app)}, file, ensure_ascii=False, indent=2)
    print(f"DSL 和草稿已备份，回滚文件 {path}")


def run(client, args):
    default_dsl, prefix = WORKFLOWS[args.workflow]
    llm, callback = prefix + "02", prefix + "04"
    authenticate(client)
    base = f"apps/{args.app_id}/workflows"
    draft = request(client, f"{base}/draft")
    remote = checked_nodes(draft["graph"], args.workflow)
    if not args.dry_run:
        backup(client, args.app_id, draft)
    if args.backup_only:
        return

    if args.rollback:
        source = json.loads(args.rollback.read_text(encoding="utf-8"))
        if source["app_id"] != str(args.app_id) or source["id"] != draft["id"]:
            raise SystemExit("备份与当前应用或草稿 ID 不符。")
        graph = source["graph"]
    else:
        source = draft
        dsl = args.dsl or default_dsl
        graph = yaml.safe_load(dsl.read_text(encoding="utf-8"))["workflow"]["graph"]
    nodes = checked_nodes(graph, args.workflow)
    if not args.rollback:
        nodes[llm]["model"] = remote[llm]["model"]
        nodes[callback]["url"] = remote[callback]["url"]

    model = nodes[llm]["model"]
    url = urlsplit(nodes[callback]["url"])
    if not model.get("provider") or not model.get("name"):
        raise SystemExit(f"{llm} 未绑定模型。")
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or not url.path.endswith(CALLBACK)
    ):
        raise SystemExit(f"{callback} 回调地址不符合执行接口。")
    if not draft.get("hash"):
        raise SystemExit("缺少草稿版本，禁止覆盖。")
    # 1.20 使用增量环境变量补丁。省略补丁保留原值，避免覆盖被掩码的变量。
    payload = {
        "hash": draft["hash"],
        "graph": graph,
        "features": source["features"],
        "conversation_variables": source["conversation_variables"],
    }
    if args.dry_run:
        print("7 入 4 出及模型、回调校验通过，未写入。")
        return
    saved = request(client, f"{base}/draft", payload)
    if (
        not saved.get("hash")
        or request(client, f"{base}/draft")["hash"] != saved["hash"]
    ):
        raise SystemExit("保存后草稿版本不一致，已停止发布。")
    operation = "rollback" if args.rollback else "sync"
    result = request(
        client,
        f"{base}/publish",
        {"marked_name": f"{args.workflow.upper()} {operation}"},
    )
    print("已发布，控制台有告警，请检查。" if result.get("warning") else "已发布。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--backup-only", action="store_true")
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--sync", action="store_true")
    modes.add_argument("--rollback", type=Path, metavar="BACKUP.draft.json")
    parser.add_argument("--app-id", type=UUID, required=True)
    parser.add_argument(
        "--workflow", choices=WORKFLOWS, default="m4-01", help="默认 m4-01"
    )
    parser.add_argument("--dsl", type=Path, help="覆盖所选工作流的默认 DSL 路径")
    parser.add_argument(
        "--insecure", action="store_true", help="仅自签名测试环境跳过证书校验"
    )
    args = parser.parse_args(argv)
    try:
        with httpx.Client(
            base_url=console_url(),
            verify=not args.insecure,
            timeout=30,
            trust_env=False,
        ) as client:
            run(client, args)
    except (
        httpx.HTTPError,
        httpx.InvalidURL,
        OSError,
        yaml.YAMLError,
        KeyError,
        TypeError,
        AttributeError,
        ValueError,
    ) as exc:
        # 原始错误可能包含响应、请求头或配置片段。
        raise SystemExit(
            f"操作中止（{type(exc).__name__}），请检查网络、文件和控制台草稿。"
        ) from None


if __name__ == "__main__":
    main()
