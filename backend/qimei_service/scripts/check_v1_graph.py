"""离线检查 V1 Dify 导出文件，不执行节点、不访问网络。需要 PyYAML。"""
from pathlib import Path
from graphlib import TopologicalSorter

import yaml


def check():
    path = Path(__file__).resolve().parents[3] / "dify/qimei/M4_student_assistant_v1.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))["workflow"]
    keys = {env["name"]: env["value"] for env in workflow["environment_variables"]
            if env["value_type"] == "secret"}
    expected = {"M4-03": "M403_API_KEY", "EX-02": "EX02_API_KEY", "EX-01": "EX01_API_KEY"}
    assert set(keys) == {*expected.values(), "QIMEI_DIFY_KEY"} and not any(keys.values())
    graph = workflow["graph"]
    nodes = {n["id"]: n["data"] for n in graph["nodes"]}
    assert len(nodes) == len(graph["nodes"])
    parents = {i: set() for i in nodes}
    ports = {i: set() for i in nodes}
    for edge in graph["edges"]:
        parents[edge["target"]].add(edge["source"])
        ports[edge["source"]].add(edge["sourceHandle"])
    roots = [i for i, p in parents.items() if not p]
    assert len(roots) == 1 and nodes[roots[0]]["type"] == "start"
    ancestors = {}
    calls = set()
    for i in TopologicalSorter(parents).static_order():
        data = nodes[i]
        ancestors[i] = set(parents[i]).union(*(ancestors[p] for p in parents[i]))
        assert bool(ports[i]) == (data["type"] != "answer"), data["title"]
        if data["type"] == "if-else":
            assert ports[i] == {"false", *(case["case_id"] for case in data["cases"])}
        if data["type"] == "variable-aggregator":
            assert {v[0] for v in data["variables"]} == parents[i]
        if data["type"] == "code":
            compile(data["code"], data["title"], "exec")
            for v in data["variables"]:
                assert v["value_selector"][0] in ancestors[i] | {"sys"}, data["title"]
        if data["type"] != "http-request":
            continue
        assert data["method"].lower() == "post" and data["ssl_verify"]
        assert not data["retry_config"]["retry_enabled"]
        name = data["title"].split()[0]
        if name in expected:
            assert data["url"] == "{{#env.DIFY_WORKFLOW_BASE#}}/v1/workflows/run"
            key = expected[name]
        else:
            name = data["url"].rsplit("/", 1)[-1]
            assert data["url"] == "{{#env.QIMEI_API_BASE#}}/api/qimei/chat/dify/" + name
            key = "QIMEI_DIFY_KEY"
        assert data["authorization"]["config"]["api_key"] == "{{#env." + key + "#}}"
        assert name not in calls
        calls.add(name)
    assert calls == {*expected, "dispatch", "preview"}
    by_title = {node["title"]: node for node in nodes.values()}
    def run(name, *args):
        scope = {}
        exec(by_title[name]["code"], scope)
        return scope["main"](*args)
    import json
    payload = run("封装本轮对话", "test", "zh", "demo", "s", "模拟问题")["payload"]
    assert json.loads(payload)["semantic_fallback"] is True
    plan = dict(route="semantic", ticket="demo", text="我交的东西现在")
    parsed = run("解析办理状态", json.dumps(dict(code=0, data=plan)), 200)
    assert parsed["route"] == "semantic" and parsed["query"] == plan["text"]
    assert run("解析办理状态", "{}", 403)["route"] == "safe"
    for raw, expected in [("取消", "取消"), ("取消 13812345678", "业务结果核验")]:
        cancel = dict(route="review", intent="cancel", query=raw, reply="已退出当前操作。")
        pack = run("解析办理状态", json.dumps(dict(code=0, data=cancel)), 200)["pack"]
        review = json.loads(run("准备独立审核", pack)["body"])["inputs"]
        assert json.loads(review["payload_json"])["user_input"] == expected
        assert "13812345678" not in str(review)
    model = by_title["模糊意图识别"]
    assert model["default_value"][0]["value"] == "clarify"
    assert model["model"]["completion_params"]["thinking"] is False
    route_case, = [case for case in by_title["按任务选择处理方式"]["cases"]
                   if case["conditions"][0]["value"] == "semantic"]
    target, = [uid for uid, node in nodes.items() if node is model]
    source, = parents[target]
    assert nodes[source] is by_title["按任务选择处理方式"]
    assert [e["sourceHandle"] for e in graph["edges"] if e["target"] == target] == [route_case["case_id"]]
    assert [target, "text"] in by_title["汇合工作流结果"]["variables"]
    assert not model.get("memory") and "sys.query" not in str(model["prompt_template"])
    for raw, expected in [(" progress ", "progress"), ("m403", "clarify"), (None, "clarify")]:
        checked = run("校验结构化结果", raw, payload, parsed["ticket"], "semantic")
        assert json.loads(checked["body"])["outputs"] == {"intent_hint": expected}
    print(f"OK: {len(nodes)} nodes, {len(graph['edges'])} edges, {len(calls)} POST routes")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请关闭 Python 优化选项后运行检查")
    check()
