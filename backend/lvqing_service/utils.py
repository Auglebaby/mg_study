"""通用工具：手机号/邮箱脱敏、时间、文本。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Optional

SHANGHAI_TZ = timezone(timedelta(hours=8))

PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
EMAIL_RE = re.compile(r"([A-Za-z0-9])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})")
ANY_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
ANY_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def mask_phone(text: str) -> str:
    return PHONE_RE.sub(r"\1****\2", text or "")


def mask_email(text: str) -> str:
    return EMAIL_RE.sub(r"\1***\2", text or "")


def mask_text(text: str) -> str:
    """把任意文本里的手机号与邮箱脱敏。所有对外返回前调用。"""
    return mask_email(mask_phone(text or ""))


def sanitize_stale_policy_thresholds(text: str) -> str:
    """Replace known obsolete generic admission thresholds in any public answer."""
    stale_threshold = re.compile(
        r"(?:一本线|超一本线|全省前\s*1\s*%|100\s*[-—–至到]\s*150\s*分)",
        flags=re.I,
    )
    sentences = re.split(r"(?<=[。！？!?；;])", text or "")
    return "".join(
        "具体高考成绩要求请以目标院校、专业及申请年度的官方招生页面为准。"
        if stale_threshold.search(sentence)
        else sentence
        for sentence in sentences
    ).strip()


def mask_contact(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    return mask_text(value)


def mask_key(key: Optional[str]) -> str:
    """密钥脱敏展示：sk-abcdef1234 -> sk-****1234；过短则全部遮盖。"""
    if not key:
        return "未配置"
    key = key.strip()
    if len(key) <= 8:
        return "****"
    prefix = ""
    if key.startswith("sk-"):
        prefix = "sk-"
        rest = key[3:]
    else:
        rest = key
    tail = rest[-4:] if len(rest) >= 4 else ""
    return f"{prefix}****{tail}"


def now_shanghai() -> datetime:
    return datetime.now(SHANGHAI_TZ).replace(tzinfo=None)


def parse_dt(value) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
    return None


def fmt_dt(value) -> Optional[str]:
    dt = parse_dt(value)
    if dt is None:
        return None
    return dt.strftime("%Y-%m-%d %H:%M")


def is_valid_contact(value: str) -> bool:
    text = (value or "").strip()
    return bool(ANY_PHONE_RE.fullmatch(text) or ANY_EMAIL_RE.fullmatch(text))


def find_contact(text: str) -> str:
    """从文本中提取第一个手机号或邮箱（原样返回，用于内部留资）。"""
    text = text or ""
    m = ANY_PHONE_RE.search(text)
    if m:
        return m.group(0)
    m = ANY_EMAIL_RE.search(text)
    if m:
        return m.group(0)
    return ""
