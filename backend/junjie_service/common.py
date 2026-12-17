"""Unified response helpers and small shared utilities."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

BJT = timezone(timedelta(hours=8))

CODE_OK = 0
CODE_PARAM = 4001
CODE_AUDIT_REJECTED = 4003
CODE_INTERNAL = 5000


def ok(data: Any = None, message: str = "ok") -> dict[str, Any]:
    return {"code": CODE_OK, "message": message, "data": data}


def fail(code: int, message: str, data: Any = None) -> dict[str, Any]:
    return {"code": code, "message": message, "data": data}


def now_bjt() -> datetime:
    return datetime.now(BJT)


def fmt_dt(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)
