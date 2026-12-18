"""Configuration for junjie_service (M0-04).

Priority: process environment > backend/junjie_service/.env > repo-root .env.
The service-level .env is ignored by git and is only for local development.

The audit *decision* is produced by zenan's Dify workflow EX-01_审计审核. Its
base URL and workflow path are configurable here; junjie never stores or uses
an LLM-provider API key. AUDIT_LLM_SERVICE_TOKEN is the Dify app API key and
belongs only in untracked local configuration.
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


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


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


@dataclass(frozen=True)
class Settings:
    mysql_host: str
    mysql_port: int
    mysql_database: str
    mysql_user: str
    mysql_password: str
    mock_base_services: bool
    audit_llm_base_url: str
    audit_llm_review_path: str
    audit_llm_service_token: str
    audit_llm_timeout_seconds: float
    audit_llm_insecure_tls: bool = False

    @property
    def audit_interface_url(self) -> str:
        """Full URL of the external audit decision interface."""

        base = self.audit_llm_base_url.strip().rstrip("/")
        if not base:
            return ""
        path = self.audit_llm_review_path.strip()
        if not path:
            return base
        if path.startswith(("http://", "https://")):
            return path
        if base.endswith(path.rstrip("/")):
            return base
        return base + "/" + path.lstrip("/")

    @property
    def audit_interface_configured(self) -> bool:
        return bool(self.audit_interface_url)


def load_settings() -> Settings:
    audit_base_url = os.getenv("AUDIT_LLM_BASE_URL")
    if audit_base_url is None:
        audit_base_url = os.getenv("AUDIT_SERVICE_BASE_URL", "https://192.168.2.137/v1")

    audit_review_path = os.getenv("AUDIT_LLM_REVIEW_PATH")
    if audit_review_path is None:
        audit_review_path = os.getenv("AUDIT_LLM_PATH", "/workflows/run")

    return Settings(
        mysql_host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        mysql_port=_env_int("MYSQL_PORT", 3306),
        mysql_database=os.getenv("MYSQL_DATABASE", "education_service"),
        mysql_user=os.getenv("MYSQL_USER", "root"),
        mysql_password=os.getenv("MYSQL_PASSWORD", ""),
        mock_base_services=_env_bool("MOCK_BASE_SERVICES", True),
        audit_llm_base_url=audit_base_url.strip().rstrip("/"),
        audit_llm_review_path=audit_review_path.strip(),
        audit_llm_service_token=os.getenv("AUDIT_LLM_SERVICE_TOKEN", "").strip(),
        audit_llm_timeout_seconds=_env_float("AUDIT_LLM_TIMEOUT_SECONDS", 60.0),
        audit_llm_insecure_tls=_env_bool("AUDIT_LLM_INSECURE_TLS", True),
    )
