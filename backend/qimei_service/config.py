"""齐镁服务配置。

配置来源优先级：环境变量 > backend/qimei_service/.env > 仓库根目录 .env > 默认值。
不修改任何公共文件，只读取环境与可选 .env。
"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parents[1]


def _load_dotenv(path: Path) -> None:
    """极简 .env 解析，不引入额外依赖（只在变量未设置时生效）。"""
    if not path.is_file():
        return
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.lower().startswith("export "):
                line = line[7:].strip()
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and value:
                os.environ.setdefault(key, value)
    except OSError:
        pass


for _p in (BASE_DIR / ".env", REPO_ROOT / ".env"):
    _load_dotenv(_p)


def _env(name: str, default: str) -> str:
    value = os.getenv(name)
    return default if value is None or value == "" else value


def _env_bool(name: str, default: bool) -> bool:
    return _env(name, "true" if default else "false").strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    service_name = "qimei_service"
    service_port = int(_env("QIMEI_PORT", _env("PORT", "8006")))

    # --- MySQL / DB ---
    mysql_host = _env("MYSQL_HOST", "127.0.0.1")
    mysql_port = _env("MYSQL_PORT", "3306")
    mysql_user = _env("MYSQL_USER", "root")
    mysql_password = _env("MYSQL_PASSWORD", "")
    mysql_database = _env("MYSQL_DATABASE", "education_service")
    db_url = _env(
        "QIMEI_DB_URL",
        _env(
            "DB_URL",
            f"mysql+pymysql://{mysql_user}:{mysql_password}@{mysql_host}:{mysql_port}/{mysql_database}?charset=utf8mb4",
        ),
    )

    # --- 跨组接口 ---
    mock_base_services = _env_bool("MOCK_BASE_SERVICES", True)
    lvqing_base_url = _env("LVQING_BASE_URL", "http://127.0.0.1:8003").rstrip("/")
    wenhao_base_url = _env("WENHAO_BASE_URL", "http://127.0.0.1:8004").rstrip("/")
    junjie_base_url = _env("JUNJIE_BASE_URL", "http://127.0.0.1:8005").rstrip("/")
    zenan_base_url = _env("ZENAN_BASE_URL", "http://127.0.0.1:8002").rstrip("/")
    zenan_lead_push_path = _env("ZENAN_LEAD_PUSH_PATH", "/api/zenan/crm/lead")
    http_timeout = float(_env("QIMEI_HTTP_TIMEOUT", "8"))
    # --- 多语言助手：翻译（Google 公开接口 → MyMemory 公开接口，无需 Key） ---
    translation_enabled = _env_bool("QIMEI_TRANSLATION_ENABLED", True)
    translation_timeout = float(_env("QIMEI_TRANSLATION_TIMEOUT", "6"))
    # --- DeepSeek-V4.1-Flash 兜底模型（OpenAI 兼容 chat/completions） ---
    # 业务数据库/知识库检索不到或与常见问题不相关时调用；未配置 Key 或调用失败自动降级为原规则回复
    deepseek_enabled = _env_bool("QIMEI_DEEPSEEK_ENABLED", True)
    deepseek_api_key = _env(
        "QIMEI_DEEPSEEK_API_KEY",
        _env("DEEPSEEK_API_KEY", _env("PRIMARY_LLM_API_KEY", "")),
    )
    deepseek_api_url = _env(
        "QIMEI_DEEPSEEK_API_URL", "https://api.deepseek.com/v1/chat/completions"
    )
    deepseek_model = _env("QIMEI_DEEPSEEK_MODEL", "deepseek-flash")
    deepseek_timeout = float(_env("QIMEI_DEEPSEEK_TIMEOUT", "20"))
    deepseek_max_tokens = int(_env("QIMEI_DEEPSEEK_MAX_TOKENS", "800"))
    deepseek_daily_limit = int(_env("QIMEI_DEEPSEEK_DAILY_LIMIT", "30"))

    # --- 鉴权 ---
    jwt_secret = _env("JWT_SECRET", "qimei-dev-secret-change-me")
    jwt_exp_minutes = int(_env("JWT_EXPIRE_MINUTES", "1440"))
    dev_login_enabled = _env_bool("QIMEI_DEV_LOGIN", True)
    # 统一身份：请求头 X-Session-Token 经 backend/shared/auth_client.py 校验；本地开发登录保留为降级
    shared_auth_enabled = _env_bool("QIMEI_SHARED_AUTH_ENABLED", True)
    trust_gateway_headers = _env_bool("QIMEI_TRUST_GATEWAY_HEADERS", False)
    dify_api_key = _env("QIMEI_DIFY_KEY", "qimei-dify-local-key")

    # --- 业务配置 ---
    auto_migrate = _env_bool("QIMEI_AUTO_MIGRATE", True)
    # 生活社区同学一对一私信：记录在库的同时，永久追加保存到本机磁盘文件
    private_chat_dir = _env(
        "QIMEI_PRIVATE_CHAT_DIR", str(BASE_DIR / "data" / "private_chats")
    )
    referral_referrer_percent = float(_env("REFERRAL_REFERRER_PERCENT", "5"))
    referral_referee_percent = float(_env("REFERRAL_REFEREE_PERCENT", "5"))
    reminder_scan_on_startup = _env_bool("QIMEI_REMINDER_SCAN_ON_STARTUP", False)
    upsell_prompt_cooldown_days = int(_env("QIMEI_UPSELL_COOLDOWN_DAYS", "3"))

    # --- 主动推送 / 定时任务（心理关怀与学业提醒） ---
    scheduler_enabled = _env_bool("QIMEI_SCHEDULER_ENABLED", True)
    scheduler_interval_seconds = int(_env("QIMEI_SCHEDULER_INTERVAL", "60"))
    morning_greeting_time = _env("QIMEI_MORNING_GREETING_TIME", "07:00")
    class_reminder_time = _env("QIMEI_CLASS_REMINDER_TIME", "07:50")
    class_start_time = _env("QIMEI_CLASS_START_TIME", "08:00")
    workdays = [int(x) for x in _env("QIMEI_WORKDAYS", "1,2,3,4,5").split(",") if x.strip().isdigit()]
    silence_recall_days = int(_env("QIMEI_SILENCE_RECALL_DAYS", "7"))


settings = Settings()
