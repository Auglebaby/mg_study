"""审计载荷脱敏：在送去审计模型、写入日志之前去除敏感字段。"""
from __future__ import annotations

import json
import re
from typing import Any

# 值整体替换为 *** 的键（小写、去掉下划线/连字符后比较）
_SECRET_KEY_TOKENS = (
    "password",
    "passwd",
    "pwd",
    "secret",
    "token",
    "apikey",
    "apikey",
    "authorization",
    "privatekey",
    "accesskey",
)

_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
_EMAIL_RE = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})")
_ID_CARD_RE = re.compile(r"(?<![0-9A-Za-z])(\d{4})\d{10}(\d{3}[\dXx])(?![0-9A-Za-z])")
_SK_RE = re.compile(r"(?i)\b(sk-|app-)[A-Za-z0-9_-]{6,}")
_BEARER_RE = re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._\-]{6,}")
_KV_SECRET_RE = re.compile(r"(?i)\b(api[_-]?key|token|secret|password)\s*([=:])\s*([\"']?)[^\s,\"']{4,}")


def mask_string(text: str) -> str:
    """对字符串做规则脱敏：密钥、身份证、手机号、邮箱。"""
    if not isinstance(text, str) or not text:
        return text
    result = _SK_RE.sub(lambda m: m.group(1) + "***", text)
    result = _BEARER_RE.sub(lambda m: m.group(1) + "***", result)
    result = _KV_SECRET_RE.sub(lambda m: m.group(1) + m.group(2) + m.group(3) + "***", result)
    result = _ID_CARD_RE.sub(lambda m: m.group(1) + "*" * 10 + m.group(2), result)
    result = _PHONE_RE.sub(lambda m: m.group(1) + "****" + m.group(2), result)
    result = _EMAIL_RE.sub(lambda m: m.group(1) + "***" + m.group(2), result)
    return result


def _is_secret_key(key: str) -> bool:
    normalized = re.sub(r"[_-]", "", key.strip().lower())
    return any(token in normalized for token in _SECRET_KEY_TOKENS)


def mask_object(value: Any) -> Any:
    """递归脱敏 dict / list / str。"""
    if isinstance(value, dict):
        masked: dict[str, Any] = {}
        for key, item in value.items():
            key_str = str(key)
            if _is_secret_key(key_str) and isinstance(item, (str, int, float)) and not isinstance(item, bool):
                masked[key_str] = "***"
            else:
                masked[key_str] = mask_object(item)
        return masked
    if isinstance(value, (list, tuple)):
        return [mask_object(item) for item in value]
    if isinstance(value, str):
        return mask_string(value)
    return value


def mask_payload(payload: dict[str, Any], max_chars: int) -> tuple[dict[str, Any], bool]:
    """脱敏并截断审计载荷。返回 (脱敏后的载荷, 是否被截断)。"""
    masked = mask_object(payload or {})
    try:
        text = json.dumps(masked, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = str(masked)
    if len(text) <= max_chars:
        return masked, False
    return {"_truncated": True, "preview": text[:max_chars]}, True
