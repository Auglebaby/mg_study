import json
from argparse import Namespace

from scripts import dev_stack


def _runtime(env_file=None):
    return {
        "env_file": env_file or {"MYSQL_DATABASE": "education_service"},
        "secrets": {},
        "ports": dict(dev_stack.DEFAULT_PORTS),
        "db_name": "education_service",
        "junqin_py": "python",
        "int_py": "python",
        "dify_root": "",
        "dify_v1": "",
        "overrides_path": None,
        "gateway_host": "0.0.0.0",
        "mock": True,
        "quick_login": True,
        "schedulers": False,
        "cvm_target": "",
        "cvm_public_url": "",
        "cvm_host": "",
        "cvm_dify_port": 8080,
        "tunnel_port": 18000,
        "dify_tunnel_port": 18080,
    }


def test_mock_defaults_to_env_without_local_config(monkeypatch):
    monkeypatch.delenv("MOCK_BASE_SERVICES", raising=False)
    assert dev_stack._resolve_mock_mode(Namespace(mock=None), {}, False)
    assert not dev_stack._resolve_mock_mode(
        Namespace(mock=None), {"MOCK_BASE_SERVICES": "false"}, False
    )
    assert not dev_stack._resolve_mock_mode(Namespace(mock=None), {}, True)
    assert dev_stack._resolve_mock_mode(Namespace(mock=True), {}, True)
    assert not dev_stack._resolve_mock_mode(Namespace(mock=False), {}, False)


def test_default_local_config_is_under_ignored_state_dir():
    assert dev_stack.DEFAULT_LOCAL_CONFIG == (
        dev_stack.REPO_ROOT / "tmp" / "dev_stack" / "local_config.json"
    )


def test_load_runtime_reads_config_path_from_root_env(tmp_path, monkeypatch):
    config_path = tmp_path / "private" / "dev-config.json"
    config_path.parent.mkdir()
    config_path.write_text(json.dumps({"db_name": "local_dev"}), encoding="utf-8")
    (tmp_path / ".env").write_text(
        f"DEV_STACK_CONFIG={config_path}\n", encoding="utf-8"
    )
    monkeypatch.setattr(dev_stack, "REPO_ROOT", tmp_path)
    monkeypatch.delenv("DEV_STACK_CONFIG", raising=False)

    runtime = dev_stack._load_runtime(Namespace(config="", mock=None))

    assert runtime["config_path"] == config_path
    assert runtime["db_name"] == "local_dev"
    assert runtime["mock"] is False


def test_root_env_keys_fill_service_specs_without_runtime_secrets():
    env = {
        "WECOM_FLOW_KEYS": '{"m2_customer_service":"flow"}',
        "WENHAO_SERVICE_KEY": "notify",
        "AUDIT_SERVICE_TOKEN": "audit",
        "DIFY_API_KEY_JUNQIN": "router",
        "DIFY_API_KEY_ZENAN_EXTRACT": "extract",
        "DIFY_M2_CHATFLOW_API_KEY": "chatflow",
    }
    specs = dev_stack._build_specs(_runtime(env))
    assert specs["junqin"].env["DIFY_API_KEY_JUNQIN"] == "router"
    assert specs["junqin"].env["WECOM_FLOW_KEYS"] == env["WECOM_FLOW_KEYS"]
    assert specs["zenan"].env["DIFY_API_KEY_ZENAN_EXTRACT"] == "extract"
    assert specs["lvqing"].env["DIFY_M2_CHATFLOW_API_KEY"] == "chatflow"
    assert specs["wenhao"].env["WENHAO_SERVICE_KEY"] == "notify"
    assert specs["junjie"].env["AUDIT_SERVICE_TOKEN"] == "audit"


def test_database_environment_overrides_dotenv(monkeypatch, tmp_path):
    monkeypatch.setattr(dev_stack, "REPO_ROOT", tmp_path)
    (tmp_path / ".env").write_text("MYSQL_PORT=3306\nMYSQL_DATABASE=old\n")
    monkeypatch.setenv("MYSQL_PORT", "3308")
    monkeypatch.setenv("MYSQL_DATABASE", "override_db")
    monkeypatch.setenv("MYSQL_HOST", "mysql")
    monkeypatch.setenv("MYSQL_USER", "tester")
    monkeypatch.setenv("MYSQL_PASSWORD", "synthetic:fixture")
    runtime = dev_stack._load_runtime(Namespace(config="", mock=True))
    specs = dev_stack._build_specs(runtime)
    for name in ("junqin", "zenan", "lvqing", "wenhao", "junjie", "qimei"):
        env = specs[name].env
        assert env["MYSQL_DATABASE"] == "override_db"
        assert "tester:synthetic%3Afixture@mysql:3308/override_db" in env["DB_DSN"]


def test_parser_accepts_exclusive_mock_switches():
    parser = dev_stack.build_parser()
    assert parser.parse_args(["start", "--mock"]).mock is True
    assert parser.parse_args(["start", "--no-mock"]).mock is False


def test_missing_cvm_target_stays_local(monkeypatch):
    monkeypatch.delenv("CVM_SSH_TARGET", raising=False)
    assert dev_stack._start_tunnel(_runtime(), False, {"processes": {}}) == (
        False,
        False,
    )
