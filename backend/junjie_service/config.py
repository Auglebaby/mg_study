"""Configuration for junjie_service (M3-06 / M5-07 / M5-06 / M5-02 input).

Priority: process environment > backend/junjie_service/.env > repo-root .env.
The report service is pure Python/SQL; notifications only call wenhao's HTTP
interface when NOTIFICATION_BASE_URL is configured (otherwise the caller keeps
an explicit stub record).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

SERVICE_DIR = Path(__file__).resolve().parent
REPO_ROOT = SERVICE_DIR.parents[1]

load_dotenv(SERVICE_DIR / ".env", override=False)
load_dotenv(REPO_ROOT / ".env", override=False)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    mysql_host: str
    mysql_port: int
    mysql_database: str
    mysql_user: str
    mysql_password: str
    # M5-06 scheduler / notification settings (defaults preserve existing callers)
    report_scheduler_enabled: bool = True
    report_timezone: str = "Asia/Shanghai"
    notification_base_url: str = ""
    notification_send_path: str = "/api/wenhao/notify/send"
    notification_service_token: str = ""
    notification_timeout_seconds: float = 3.0
    # M5-08 按需 AI 解读：调用外部 Dify 通用分析工作流；两项留空即明确未启用。
    # 该工作流不是四份专项 M5 报告 DSL 的一部分，需在 Dify 单独发布后配置。
    dify_m5_08_api_url: str = ""
    dify_m5_08_api_key: str = ""
    dify_m5_08_timeout_seconds: float = 45.0
    # 四份通用报告的 AI 草稿：只调用各自已发布的专项工作流，结果经校验后
    # 仅存为非正式草稿，不接入现有自动生成/确认/调度管线。
    dify_m5_base_url: str = ""
    dify_m5_01_api_key: str = ""
    dify_m5_02_api_key: str = ""
    dify_m5_03_api_key: str = ""
    dify_m5_05_api_key: str = ""
    dify_m5_timeout_seconds: float = 90.0
    dify_m5_insecure_tls: bool = False
    dify_m5_08_insecure_tls: bool = False
    # M3-07 新人入职指引：只读知识问答，凭据仅在服务端；未配置时明确拒绝。
    dify_m3_07_base_url: str = ""
    dify_m3_07_api_key: str = ""
    dify_m3_07_timeout_seconds: float = 60.0
    dify_m3_07_insecure_tls: bool = False
    # M3-05 管理日报摘要：只读分析，不落库；凭据仅在服务端。
    dify_m3_05_base_url: str = ""
    dify_m3_05_api_key: str = ""
    dify_m3_05_timeout_seconds: float = 60.0
    dify_m3_05_insecure_tls: bool = False
    dify_m3_05_model: str = "deepseek-v4-flash"
    # M3-04: 语音由独立 ASR 服务转写，再由 Dify 工作流整理成待人工确认的草稿。
    # 注意：ASR 与 M3-04 Dify 应用不是同一个上游；未配置时语音接口明确拒绝。
    dify_m3_04_base_url: str = ""
    dify_m3_04_api_key: str = ""
    dify_m3_04_timeout_seconds: float = 60.0
    dify_m3_04_insecure_tls: bool = False
    # 独立“日报分析”工作流：只读取本次输入并返回非正式分析，不保存、不提交日报。
    dify_daily_analysis_base_url: str = ""
    dify_daily_analysis_api_key: str = ""
    dify_daily_analysis_timeout_seconds: float = 60.0
    dify_daily_analysis_insecure_tls: bool = False
    dify_asr_base_url: str = ""
    dify_asr_api_key: str = ""
    dify_asr_timeout_seconds: float = 60.0
    dify_asr_insecure_tls: bool = False
    # 离线语音转写：ASR_PROVIDER=local_whisper 时只在本机运行，不发送音频到外部；
    # asr_model_path 指向已下载的 CTranslate2 Whisper 目录（例如 .../small）。
    asr_provider: str = "disabled"
    asr_model: str = "small"
    asr_model_path: str = ""
    asr_model_cache_dir: str = ""
    asr_device: str = "cpu"
    asr_compute_type: str = "int8"
    asr_cpu_threads: int = 4
    asr_language: str = "zh"
    asr_ffmpeg_path: str = ""
    asr_timeout_seconds: float = 120.0
    onboarding_handoff_fallback_user_ids: str = ""
    # M0-04 independent audit. Credentials stay server-side; the caller never
    # chooses which audit model is used.
    audit_service_token: str = ""
    audit_dify_base_url: str = ""
    audit_dify_api_key: str = ""
    audit_dify_review_path: str = "/workflows/run"
    audit_dify_model: str = "deepseek-v4-flash"
    audit_dify_timeout_seconds: float = 45.0
    audit_dify_insecure_tls: bool = False
    audit_dify_ca_file: str = ""

    @property
    def notification_url(self) -> str:
        base = (self.notification_base_url or "").strip().rstrip("/")
        path = (self.notification_send_path or "").strip()
        if not base:
            return ""
        if path.startswith("http://") or path.startswith("https://"):
            return path
        if not path:
            return base
        return f"{base}/{path.lstrip('/')}"

    @property
    def audit_dify_url(self) -> str:
        base = (self.audit_dify_base_url or "").strip().rstrip("/")
        path = (self.audit_dify_review_path or "").strip()
        if not base:
            return ""
        if path.startswith("http://") or path.startswith("https://"):
            return path
        if not path:
            return base
        return f"{base}/{path.lstrip('/')}"

    @property
    def audit_ready(self) -> bool:
        return bool(
            self.audit_service_token.strip()
            and self.audit_dify_url
            and self.audit_dify_api_key.strip()
            and self.audit_dify_model.strip()
        )


def load_settings() -> Settings:
    return Settings(
        mysql_host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        mysql_port=_env_int("MYSQL_PORT", 3306),
        mysql_database=os.getenv("MYSQL_DATABASE", "education_service"),
        mysql_user=os.getenv("MYSQL_USER", "root"),
        mysql_password=os.getenv("MYSQL_PASSWORD", ""),
        report_scheduler_enabled=_env_bool("REPORT_SCHEDULER_ENABLED", True),
        report_timezone=os.getenv("REPORT_TIMEZONE", "Asia/Shanghai"),
        notification_base_url=os.getenv("NOTIFICATION_BASE_URL", ""),
        notification_send_path=os.getenv(
            "NOTIFICATION_SEND_PATH", "/api/wenhao/notify/send"
        ),
        notification_service_token=os.getenv("NOTIFICATION_SERVICE_TOKEN", ""),
        notification_timeout_seconds=_env_float("NOTIFICATION_TIMEOUT_SECONDS", 3.0),
        dify_m5_08_api_url=os.getenv("DIFY_M5_08_API_URL", "").strip(),
        dify_m5_08_api_key=os.getenv("DIFY_M5_08_API_KEY", "").strip(),
        dify_m5_08_timeout_seconds=_env_float("DIFY_M5_08_TIMEOUT_SECONDS", 45.0),
        dify_m5_base_url=os.getenv("DIFY_M5_BASE_URL", "").strip(),
        dify_m5_01_api_key=os.getenv("DIFY_M5_01_API_KEY", "").strip(),
        dify_m5_02_api_key=os.getenv("DIFY_M5_02_API_KEY", "").strip(),
        dify_m5_03_api_key=os.getenv("DIFY_M5_03_API_KEY", "").strip(),
        dify_m5_05_api_key=os.getenv("DIFY_M5_05_API_KEY", "").strip(),
        dify_m5_timeout_seconds=_env_float("DIFY_M5_TIMEOUT_SECONDS", 90.0),
        dify_m5_insecure_tls=_env_bool("DIFY_M5_INSECURE_TLS", False),
        dify_m5_08_insecure_tls=_env_bool("DIFY_M5_08_INSECURE_TLS", False),
        dify_m3_07_base_url=os.getenv("DIFY_M3_07_BASE_URL", "").strip(),
        dify_m3_07_api_key=os.getenv("DIFY_M3_07_API_KEY", "").strip(),
        dify_m3_07_timeout_seconds=_env_float("DIFY_M3_07_TIMEOUT_SECONDS", 60.0),
        dify_m3_07_insecure_tls=_env_bool("DIFY_M3_07_INSECURE_TLS", False),
        dify_m3_05_base_url=os.getenv("DIFY_M3_05_BASE_URL", "").strip(),
        dify_m3_05_api_key=os.getenv("DIFY_M3_05_API_KEY", "").strip(),
        dify_m3_05_timeout_seconds=_env_float("DIFY_M3_05_TIMEOUT_SECONDS", 60.0),
        dify_m3_05_insecure_tls=_env_bool("DIFY_M3_05_INSECURE_TLS", False),
        dify_m3_05_model=os.getenv("DIFY_M3_05_MODEL", "deepseek-v4-flash").strip(),
        dify_m3_04_base_url=os.getenv("DIFY_M3_04_BASE_URL", "").strip(),
        dify_m3_04_api_key=os.getenv("DIFY_M3_04_API_KEY", "").strip(),
        dify_m3_04_timeout_seconds=_env_float("DIFY_M3_04_TIMEOUT_SECONDS", 60.0),
        dify_m3_04_insecure_tls=_env_bool("DIFY_M3_04_INSECURE_TLS", False),
        dify_daily_analysis_base_url=os.getenv("DIFY_DAILY_ANALYSIS_BASE_URL", "").strip(),
        dify_daily_analysis_api_key=os.getenv("DIFY_DAILY_ANALYSIS_API_KEY", "").strip(),
        dify_daily_analysis_timeout_seconds=_env_float("DIFY_DAILY_ANALYSIS_TIMEOUT_SECONDS", 60.0),
        dify_daily_analysis_insecure_tls=_env_bool("DIFY_DAILY_ANALYSIS_INSECURE_TLS", False),
        dify_asr_base_url=os.getenv("DIFY_ASR_BASE_URL", "").strip(),
        dify_asr_api_key=os.getenv("DIFY_ASR_API_KEY", "").strip(),
        dify_asr_timeout_seconds=_env_float("DIFY_ASR_TIMEOUT_SECONDS", 60.0),
        dify_asr_insecure_tls=_env_bool("DIFY_ASR_INSECURE_TLS", False),
        asr_provider=os.getenv("ASR_PROVIDER", "disabled").strip().lower(),
        asr_model=os.getenv("ASR_MODEL", "small").strip(),
        asr_model_path=os.getenv("ASR_MODEL_PATH", "").strip(),
        asr_model_cache_dir=os.getenv("ASR_MODEL_CACHE_DIR", "").strip(),
        asr_device=os.getenv("ASR_DEVICE", "cpu").strip().lower(),
        asr_compute_type=os.getenv("ASR_COMPUTE_TYPE", "int8").strip(),
        asr_cpu_threads=_env_int("ASR_CPU_THREADS", 4),
        asr_language=os.getenv("ASR_LANGUAGE", "zh").strip(),
        asr_ffmpeg_path=os.getenv("ASR_FFMPEG_PATH", "").strip(),
        asr_timeout_seconds=_env_float("ASR_TIMEOUT_SECONDS", 120.0),
        onboarding_handoff_fallback_user_ids=os.getenv("ONBOARDING_HANDOFF_FALLBACK_USER_IDS", "").strip(),
        audit_service_token=os.getenv("AUDIT_SERVICE_TOKEN", "").strip(),
        audit_dify_base_url=os.getenv("AUDIT_DIFY_BASE_URL", "").strip(),
        audit_dify_api_key=os.getenv("AUDIT_DIFY_API_KEY", "").strip(),
        audit_dify_review_path=os.getenv("AUDIT_DIFY_REVIEW_PATH", "/workflows/run").strip(),
        audit_dify_model=os.getenv("AUDIT_DIFY_MODEL", "deepseek-v4-flash").strip(),
        audit_dify_timeout_seconds=_env_float("AUDIT_DIFY_TIMEOUT_SECONDS", 45.0),
        audit_dify_ca_file=os.getenv("AUDIT_DIFY_CA_FILE", "").strip(),
        audit_dify_insecure_tls=_env_bool("AUDIT_DIFY_INSECURE_TLS", False),
    )
