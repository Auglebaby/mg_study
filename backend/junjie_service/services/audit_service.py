"""M0-04 audit service: write-before-log, external audit gateway, query, override."""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from config import Settings
from db import db_cursor
from schemas.audit import AuditCheckRequest, AuditOverrideRequest
from services.external_audit import (
    AuditServiceUnavailable,
    call_external_audit,
    mock_outcome,
)

logger = logging.getLogger("junjie.audit.service")

BJT = timezone(timedelta(hours=8))
ACTION_TYPES = ("db_write", "db_read", "llm_audit", "manual_override", "high_risk")
AUDIT_STATUSES = ("approved", "rejected", "pending", "bypassed")

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)(\d{4})(\d{4})(?!\d)")
ID_CARD_RE = re.compile(r"(?<!\d)(\d{6})(\d{8})(\d{3}[\dXx])(?!\d)")
SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|secret|token|api[_-]?key|authorization|id[_-]?card|身份证)",
    re.IGNORECASE,
)


class AuditServiceError(Exception):
    """Expected business/validation error returned through the unified envelope."""

    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _mask_text(value: str) -> str:
    value = ID_CARD_RE.sub(lambda m: m.group(1) + "********" + m.group(3), value)
    value = PHONE_RE.sub(lambda m: m.group(1) + "****" + m.group(3), value)
    value = EMAIL_RE.sub(
        lambda m: (m.group(0)[0] + "***@" + m.group(0).split("@", 1)[1]),
        value,
    )
    return value


def mask_snapshot(value: Any, key: Any = None) -> Any:
    """Mask obvious PII/secrets before persisting the audit snapshot.

    The external audit service still receives the raw subject so it can judge
    the risk; only the database snapshot is masked.
    """

    if key is not None and SENSITIVE_KEY_RE.search(str(key)):
        return "***" if value is not None else None
    if isinstance(value, dict):
        return {k: mask_snapshot(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_snapshot(v) for v in value]
    if isinstance(value, str):
        return _mask_text(value)
    return value


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _decode_json(value: Any) -> Any:
    if value is None:
        return {}
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return {"_raw": value}
    return {}


def _parse_datetime(value: str | None, *, end_of_day: bool = False) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if len(text) == 10:
            day = date.fromisoformat(text)
            return datetime.combine(day, time(23, 59, 59) if end_of_day else time(0, 0, 0))
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AuditServiceError(
            4001,
            "时间格式应为 ISO 8601，例如 2026-12-17 或 2026-12-17 09:00:00",
        ) from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(BJT).replace(tzinfo=None)
    return parsed.replace(microsecond=0)


def _coerce_operator_id(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = int(value)
    except (TypeError, ValueError):
        return None
    return result if result >= 1 else None


def _normalise_human_confirmation(value: dict[str, Any] | None) -> dict[str, Any]:
    result = dict(value) if isinstance(value, dict) else {}
    if not result:
        result = {"confirmed": False, "confirmed_by": None, "confirmed_at": None}
    else:
        result.setdefault("confirmed", False)
        result.setdefault("confirmed_by", None)
        result.setdefault("confirmed_at", None)
    return result


def _build_snapshot(
    req: AuditCheckRequest,
    *,
    request_id: str,
    operator_id: int,
    input_data: Any,
    output_data: Any,
    human_confirmation: dict[str, Any],
) -> dict[str, Any]:
    context = req.context or {}
    return {
        "module": req.module_name,
        "action": req.action_type,
        "request_id": request_id,
        "masked": True,
        "context": mask_snapshot(context),
        "session_id": context.get("session_id"),
        "customer_id": context.get("customer_id"),
        "input": mask_snapshot(input_data),
        "output": mask_snapshot(output_data),
        "references": mask_snapshot(req.references or []),
        "model_version": req.model_version or req.primary_model,
        "human_confirmation": human_confirmation,
        "audit": {
            "status": "pending",
            "reason": None,
            "model": None,
            "model_version": None,
            "mock": False,
            "source": "zenan_service",
        },
    }


def perform_audit_check(req: AuditCheckRequest, settings: Settings) -> dict[str, Any]:
    """Record a pending log, request the external audit decision, then update the verdict."""

    context = dict(req.context or {})
    operator_id = req.operator_id or _coerce_operator_id(context.get("operator_id"))
    if operator_id is None:
        raise AuditServiceError(4001, "operator_id 必填（请求体或 context.operator_id）")

    request_id = req.request_id or f"req_{uuid.uuid4().hex[:16]}"
    input_data = req.input if req.input is not None else req.payload
    output_data = req.output if req.output is not None else req.primary_output
    human_confirmation = _normalise_human_confirmation(req.human_confirmation)

    snapshot = _build_snapshot(
        req,
        request_id=request_id,
        operator_id=operator_id,
        input_data=input_data,
        output_data=output_data,
        human_confirmation=human_confirmation,
    )

    # 1) Write-before-log: commit a pending row before any model call.
    insert_sql = """
        INSERT INTO ai_audit_log
            (module_name, operator_id, action_type, target_table, target_id,
             primary_model, audit_model, audit_status, audit_reason,
             manual_override, payload_snapshot)
        VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending', NULL, 0, %s)
    """
    with db_cursor(settings) as cur:
        cur.execute(
            insert_sql,
            (
                req.module_name,
                operator_id,
                req.action_type,
                req.target_table,
                req.target_id,
                req.primary_model,
                None,
                _dumps(snapshot),
            ),
        )
        audit_log_id = int(cur.lastrowid)

    subject = {
        "module_name": req.module_name,
        "action_type": req.action_type,
        "operator_id": operator_id,
        "target_table": req.target_table,
        "target_id": req.target_id,
        "primary_model": req.primary_model,
        # Only the masked copies leave junjie for the external audit workflow.
        "input": snapshot["input"],
        "output": snapshot["output"],
        "references": snapshot["references"],
        "context": snapshot["context"],
        "human_confirmation": mask_snapshot(human_confirmation),
    }

    unavailable_reason: str | None = None
    outcome = None
    try:
        outcome = call_external_audit(
            subject=subject,
            request_id=request_id,
            settings=settings,
        )
    except AuditServiceUnavailable as exc:
        unavailable_reason = str(exc)
        logger.warning("[audit] external audit interface unavailable: %s", exc)

    if outcome is None:
        if settings.mock_base_services:
            outcome = mock_outcome(
                f"[MOCK] 外部审计接口不可用：{unavailable_reason or '未知原因'}；"
                "MOCK_BASE_SERVICES=true，按降级契约返回 approved"
            )
            logger.warning("[MOCK] audit fallback for %s: %s", request_id, unavailable_reason)
        else:
            error_reason = f"[外部审计不可用] {unavailable_reason or '未知原因'}"
            snapshot["audit"] = {
                "status": "pending",
                "reason": error_reason,
                "model": None,
                "model_version": None,
                "mock": False,
                "error": unavailable_reason,
                "source": "zenan_service",
            }
            try:
                with db_cursor(settings) as cur:
                    cur.execute(
                        "UPDATE ai_audit_log SET audit_status = 'pending', audit_reason = %s, audit_model = %s, payload_snapshot = %s WHERE id = %s",
                        (error_reason, None, _dumps(snapshot), audit_log_id),
                    )
            except Exception:
                logger.exception("failed to persist unavailable-audit state for id=%s", audit_log_id)
            return {
                "code": 5000,
                "message": "外部审计接口不可用，未放行；审计日志保留为 pending",
                "data": {
                    "audit_log_id": audit_log_id,
                    "audit_status": "pending",
                    "audit_model": None,
                    "audit_source": "zenan_service",
                    "audit_status_detail": "pending",
                    "audit_reason": error_reason,
                    "request_id": request_id,
                    "mock": False,
                },
            }

    snapshot["audit"] = {
        "status": outcome.status,
        "reason": outcome.reason,
        "model": outcome.model,
        "model_version": outcome.model_version,
        "mock": outcome.mock,
        "source": "MOCK" if outcome.mock else "zenan_service",
        "risk_level": outcome.risk_level,
        "violations": outcome.violations,
        "raw": outcome.raw,
    }

    update_sql = """
        UPDATE ai_audit_log
        SET audit_status = %s, audit_reason = %s, audit_model = %s, payload_snapshot = %s
        WHERE id = %s
    """
    with db_cursor(settings) as cur:
        cur.execute(
            update_sql,
            (outcome.status, outcome.reason, outcome.model, _dumps(snapshot), audit_log_id),
        )

    data = {
        "audit_log_id": audit_log_id,
        "audit_status": outcome.status,
        "audit_model": outcome.model,
        "audit_model_version": outcome.model_version,
        "audit_reason": outcome.reason,
        "request_id": request_id,
        "mock": outcome.mock,
        "audit_source": "MOCK" if outcome.mock else "zenan_service",
        "manual_override": False,
        "risk_level": outcome.risk_level,
        "violations": outcome.violations,
    }
    if outcome.status == "approved":
        return {"code": 0, "message": "ok", "data": data}
    if outcome.status == "pending":
        return {"code": 4003, "message": "审计待人工复核，未放行", "data": data}
    return {"code": 4003, "message": "审计未通过", "data": data}


def _format_log_row(row: dict[str, Any]) -> dict[str, Any]:
    payload = _decode_json(row.get("payload_snapshot"))
    if not isinstance(payload, dict):
        payload = {"_raw": payload}

    event = payload.get("manual_override")
    if not isinstance(event, dict):
        history = payload.get("manual_override_history")
        event = history[-1] if isinstance(history, list) and history and isinstance(history[-1], dict) else {}
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    audit_info = payload.get("audit") if isinstance(payload.get("audit"), dict) else {}

    return {
        "id": row.get("id"),
        "module_name": row.get("module_name"),
        "operator_id": row.get("operator_id"),
        "operator_name": row.get("operator_name") or row.get("operator_username"),
        "action_type": row.get("action_type"),
        "target_table": row.get("target_table"),
        "target_id": row.get("target_id"),
        "primary_model": row.get("primary_model"),
        "audit_model": row.get("audit_model"),
        "audit_status": row.get("audit_status"),
        "audit_reason": row.get("audit_reason"),
        "manual_override": bool(row.get("manual_override")),
        "manual_override_reason": event.get("reason") if event else None,
        "manual_override_by": event.get("by") if event else None,
        "manual_override_time": event.get("at") if event else None,
        "request_id": payload.get("request_id"),
        "session_id": payload.get("session_id") or context.get("session_id"),
        "customer_id": payload.get("customer_id") if payload.get("customer_id") is not None else context.get("customer_id"),
        "input": payload.get("input"),
        "output": payload.get("output"),
        "references": payload.get("references") if isinstance(payload.get("references"), list) else [],
        "model_version": payload.get("model_version"),
        "human_confirmation": payload.get("human_confirmation"),
        "audit": payload.get("audit"),
        "audit_source": audit_info.get("source"),
        "payload_snapshot": payload,
        "create_time": row.get("create_time").strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(row.get("create_time"), datetime)
        else row.get("create_time"),
    }


def _get_log_row(audit_id: int, settings: Settings) -> dict[str, Any] | None:
    sql = """
        SELECT l.*, u.real_name AS operator_name, u.username AS operator_username
        FROM ai_audit_log l
        LEFT JOIN sys_user u ON u.id = l.operator_id
        WHERE l.id = %s
    """
    with db_cursor(settings) as cur:
        cur.execute(sql, (audit_id,))
        return cur.fetchone()


def get_audit_log_item(audit_id: int, settings: Settings) -> dict[str, Any]:
    row = _get_log_row(audit_id, settings)
    if row is None:
        raise AuditServiceError(4001, f"审计记录 {audit_id} 不存在")
    return _format_log_row(row)


def list_audit_logs(
    settings: Settings,
    *,
    module: str | None = None,
    action: str | None = None,
    status: str | None = None,
    operator_id: int | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    session_id: str | None = None,
    customer_id: int | None = None,
    manual_override: bool | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    if action and action not in ACTION_TYPES:
        raise AuditServiceError(4001, f"action 仅支持：{', '.join(ACTION_TYPES)}")
    if status and status not in AUDIT_STATUSES:
        raise AuditServiceError(4001, f"status 仅支持：{', '.join(AUDIT_STATUSES)}")
    if not isinstance(page, int) or page < 1:
        raise AuditServiceError(4001, "page 必须为大于等于 1 的整数")
    if not isinstance(page_size, int) or page_size < 1 or page_size > 100:
        raise AuditServiceError(4001, "page_size 必须在 1 到 100 之间")

    start_dt = _parse_datetime(start_time)
    end_dt = _parse_datetime(end_time, end_of_day=True)
    if start_dt and end_dt and start_dt > end_dt:
        raise AuditServiceError(4001, "start_time 不能晚于 end_time")

    where: list[str] = []
    params: list[Any] = []
    if module:
        where.append("l.module_name = %s")
        params.append(module)
    if action:
        where.append("l.action_type = %s")
        params.append(action)
    if status:
        where.append("l.audit_status = %s")
        params.append(status)
    if operator_id is not None:
        where.append("l.operator_id = %s")
        params.append(operator_id)
    if start_dt:
        where.append("l.create_time >= %s")
        params.append(start_dt)
    if end_dt:
        where.append("l.create_time <= %s")
        params.append(end_dt)
    if session_id:
        where.append("JSON_UNQUOTE(JSON_EXTRACT(l.payload_snapshot, '$.session_id')) = %s")
        params.append(session_id)
    if customer_id is not None:
        where.append("JSON_UNQUOTE(JSON_EXTRACT(l.payload_snapshot, '$.customer_id')) = %s")
        params.append(str(customer_id))
    if manual_override is not None:
        where.append("l.manual_override = %s")
        params.append(1 if manual_override else 0)

    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    count_sql = f"SELECT COUNT(*) AS total FROM ai_audit_log l{where_sql}"
    select_sql = f"""
        SELECT l.*, u.real_name AS operator_name, u.username AS operator_username
        FROM ai_audit_log l
        LEFT JOIN sys_user u ON u.id = l.operator_id
        {where_sql}
        ORDER BY l.id DESC
        LIMIT %s OFFSET %s
    """
    offset = (page - 1) * page_size
    with db_cursor(settings) as cur:
        cur.execute(count_sql, params)
        total = int(cur.fetchone()["total"])
        cur.execute(select_sql, params + [page_size, offset])
        rows = cur.fetchall()

    items = [_format_log_row(row) for row in rows]
    pages = (total + page_size - 1) // page_size if total else 0
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


def override_audit_log(
    audit_id: int,
    req: AuditOverrideRequest,
    settings: Settings,
    *,
    operator_id: int | None = None,
) -> dict[str, Any]:
    if req.audit_status not in ("approved", "rejected"):
        raise AuditServiceError(4001, "audit_status 仅支持 approved 或 rejected")
    actor = operator_id or req.operator_id
    if actor is None:
        raise AuditServiceError(4001, "operator_id 必填（请求体或 X-Operator-Id 头）")
    reason = (req.reason or "").strip()
    if not reason:
        raise AuditServiceError(4001, "改判原因 reason 不能为空")

    now = datetime.now(BJT)
    update_sql = """
        UPDATE ai_audit_log
        SET audit_status = %s, audit_reason = %s, manual_override = 1, payload_snapshot = %s
        WHERE id = %s
    """
    with db_cursor(settings) as cur:
        cur.execute("SELECT * FROM ai_audit_log WHERE id = %s FOR UPDATE", (audit_id,))
        row = cur.fetchone()
        if row is None:
            raise AuditServiceError(4001, f"审计记录 {audit_id} 不存在")

        payload = _decode_json(row.get("payload_snapshot"))
        if not isinstance(payload, dict):
            payload = {"_raw": payload}

        # Preserve the original AI verdict when overriding a legacy seed row.
        if not isinstance(payload.get("audit"), dict):
            payload["audit"] = {
                "status": row.get("audit_status"),
                "reason": row.get("audit_reason"),
                "model": row.get("audit_model"),
                "model_version": payload.get("model_version"),
                "mock": row.get("audit_model") == "MOCK",
            }

        event = {
            "by": actor,
            "reason": reason,
            "at": now.strftime("%Y-%m-%d %H:%M:%S"),
            "previous_status": row.get("audit_status"),
            "new_status": req.audit_status,
        }
        history = payload.get("manual_override_history")
        if not isinstance(history, list):
            history = []
        history.append(event)
        payload["manual_override_history"] = history
        payload["manual_override"] = event

        cur.execute(
            update_sql,
            (req.audit_status, f"[人工改判] {reason}", _dumps(payload), audit_id),
        )

    return get_audit_log_item(audit_id, settings)
