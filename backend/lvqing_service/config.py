"""Configuration for the Dify Chatflow adapter."""

import math
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values


ROOT_DIR = Path(__file__).resolve().parents[2]
SERVICE_DIR = Path(__file__).resolve().parent
DEFAULT_DIFY_BASE_URL = "http://192.168.2.137/v1"


@dataclass(frozen=True)
class DifySettings:
    api_key: str
    base_url: str
    timeout_seconds: float


def get_dify_settings() -> DifySettings:
    """Read Dify credentials from process env, service .env, then root .env."""
    service_values = dotenv_values(SERVICE_DIR / ".env")
    root_values = dotenv_values(ROOT_DIR / ".env")

    def setting(name: str, default: str = "") -> str:
        return (os.environ.get(name) or service_values.get(name) or root_values.get(name) or default).strip()

    try:
        timeout = float(setting("DIFY_API_TIMEOUT_SECONDS", "60"))
    except ValueError as exc:
        raise ValueError("DIFY_API_TIMEOUT_SECONDS must be a number") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("DIFY_API_TIMEOUT_SECONDS must be positive")

    base_url = setting("DIFY_API_BASE_URL", DEFAULT_DIFY_BASE_URL).rstrip("/")
    api_key = setting("DIFY_APP_API_KEY")
    if not base_url or not api_key:
        raise ValueError("Dify API settings are incomplete")

    return DifySettings(api_key=api_key, base_url=base_url, timeout_seconds=timeout)
