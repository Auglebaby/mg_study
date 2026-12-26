"""Dify 配置格式校验。"""
from __future__ import annotations

import pytest

from backend.lvqing_service.config import get_dify_settings


def test_dify_settings_reject_non_ascii_api_key(monkeypatch):
    monkeypatch.setenv("DIFY_APP_API_KEY", "test-key-invalid-密钥")
    monkeypatch.setenv("DIFY_API_BASE_URL", "http://127.0.0.1/v1")

    with pytest.raises(ValueError, match="ASCII"):
        get_dify_settings()


def test_dify_settings_accept_ascii_api_key(monkeypatch):
    monkeypatch.setenv("DIFY_APP_API_KEY", "test-key-valid-123")
    monkeypatch.setenv("DIFY_API_BASE_URL", "http://127.0.0.1/v1")

    settings = get_dify_settings()
    assert settings.api_key == "test-key-valid-123"
    assert settings.base_url == "http://127.0.0.1/v1"
