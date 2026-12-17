"""Gateway to the external audit-decision interface.

junjie_service does NOT implement an audit LLM and never calls an
LLM-provider API. The audit decision is owned by zenan_service (EX-01,
port 8002). This module only sends the collected evidence to the
configured HTTP endpoint and normalises its verdict.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from config import Settings

logger = logging.getLogger("junjie.audit.external")


class AuditServiceUnavailable(RuntimeError):
    """The external audit interface could not produce a valid verdict."""


@dataclass(frozen=True)
class AuditOutcome:
    status: str  # approved | rejected
    reason: str
    model: str
    model_version: str | None = None
    mock: bool = False
    raw: Any | None = None
    risk_level: str | None = None
    violations: list[str] = field(default_factory=list)


APPROVED_WORDS = {"approved", "approve", "pass", "passed", "ok", "通过"}
REJECTED_WORDS = {"rejected", "reject", "fail", "failed", "deny", "denied", "驳回", "不通过"}


def _verdict_payload(payload: Any) -> dict[str, Any]:
    """Accept a direct verdict or the system's unified {code,message,data}."""

    if not isinstance(payload, dict):
        raise AuditServiceUnavailable("外部审计接口返回不是 JSON 对象")

    code = payload.get("code")
    if isinstance(code, int) and not isinstance(code, bool):
        if code != 0:
            message = payload.get("message") or payload.get("msg") or "外部审计接口返回错误"
            raise AuditServiceUnavailable(f"外部审计接口返回 code={code}：{str(message)[:200]}")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise AuditServiceUnavailable("外部审计接口返回缺少 data 对象")
        payload = data

    audit = payload.get("audit")
    if isinstance(audit, dict):
        merged = dict(payload)
        merged.pop("audit", None)
        merged.update(audit)
        payload = merged
    return payload


def _coerce_verdict(payload: dict[str, Any]) -> tuple[bool, str, str, str | None, str | None, list[str]]:
    raw_status = payload.get("audit_status")
    if raw_status is None:
        raw_status = payload.get("status")
    approved_flag = payload.get("approved")
    if approved_flag is None and isinstance(payload.get("rejected"), bool):
        approved_flag = not payload["rejected"]

    approved: bool | None = None
    if isinstance(raw_status, bool):
        approved = raw_status
    elif isinstance(raw_status, str):
        value = raw_status.strip().lower()
        if value in APPROVED_WORDS:
            approved = True
        elif value in REJECTED_WORDS:
            approved = False
        elif value:
            raise AuditServiceUnavailable(f"外部审计接口返回了未知审核结论：{raw_status}")
    if approved is None:
        if isinstance(approved_flag, bool):
            approved = approved_flag
    if approved is None:
        raise AuditServiceUnavailable("外部审计接口返回缺少明确审核结论（approved 或 audit_status）")
    if isinstance(approved_flag, bool) and approved_flag != approved:
        raise AuditServiceUnavailable("外部审计接口的 approved 与 audit_status 不一致")

    reason = payload.get("audit_reason") or payload.get("reason") or payload.get("message")
    if not isinstance(reason, str) or not reason.strip():
        reason = "审计通过" if approved else "审计驳回"

    model_name = payload.get("audit_model") or payload.get("model") or "zenan:EX-01"
    model_version = (
        payload.get("audit_model_version")
        or payload.get("model_version")
        or payload.get("version")
    )
    if model_version is not None:
        model_version = str(model_version)
    risk_level = payload.get("risk_level")
    if risk_level is not None and not isinstance(risk_level, str):
        risk_level = str(risk_level)
    violations = payload.get("violations")
    if not isinstance(violations, list):
        violations = []

    return (
        approved,
        reason.strip(),
        str(model_name),
        model_version,
        risk_level,
        [str(item) for item in violations if item is not None],
    )


def call_external_audit(
    *,
    subject: dict[str, Any],
    request_id: str,
    settings: Settings,
) -> AuditOutcome:
    """POST audit evidence to the external interface and parse its verdict.

    Raises AuditServiceUnavailable for missing config, network/HTTP errors,
    non-zero envelopes, malformed JSON, or a missing/ambiguous verdict.
    The caller decides whether MOCK fallback applies.
    """

    url = settings.audit_interface_url
    if not url:
        raise AuditServiceUnavailable(
            "外部审计接口未配置（设置 AUDIT_LLM_BASE_URL / AUDIT_LLM_REVIEW_PATH）"
        )
    if not url.startswith(("http://", "https://")):
        raise AuditServiceUnavailable("外部审计接口 URL 必须使用 http:// 或 https://")

    request_body = {
        "request_id": request_id,
        "module_name": subject.get("module_name"),
        "action_type": subject.get("action_type"),
        "operator_id": subject.get("operator_id"),
        "target_table": subject.get("target_table"),
        "target_id": subject.get("target_id"),
        "primary_model": subject.get("primary_model"),
        "input": subject.get("input"),
        "output": subject.get("output"),
        "references": subject.get("references") or [],
        "context": subject.get("context") or {},
        "human_confirmation": subject.get("human_confirmation"),
    }
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Request-Id": request_id,
    }
    if settings.audit_llm_service_token:
        headers["Authorization"] = f"Bearer {settings.audit_llm_service_token}"

    request = urllib.request.Request(
        url,
        data=json.dumps(request_body, ensure_ascii=False, default=str).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=settings.audit_llm_timeout_seconds) as response:
            raw_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        logger.warning("external audit HTTP error %s: %s", exc.code, detail)
        raise AuditServiceUnavailable(f"外部审计接口调用失败：HTTP {exc.code}") from exc
    except Exception as exc:  # timeout, DNS, connection refused, ...
        logger.warning("external audit call failure: %s", type(exc).__name__)
        raise AuditServiceUnavailable(f"外部审计接口调用异常：{type(exc).__name__}") from exc

    try:
        envelope = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise AuditServiceUnavailable("外部审计接口返回不是合法 JSON") from exc

    try:
        payload = _verdict_payload(envelope)
        approved, reason, model_name, model_version, risk_level, violations = _coerce_verdict(payload)
    except AuditServiceUnavailable:
        raise
    except Exception as exc:  # defensive: malformed values
        raise AuditServiceUnavailable(f"外部审计接口返回不符合约定：{exc}") from exc

    return AuditOutcome(
        status="approved" if approved else "rejected",
        reason=reason,
        model=model_name,
        model_version=model_version,
        mock=False,
        raw=payload,
        risk_level=risk_level,
        violations=violations,
    )


def mock_outcome(reason: str) -> AuditOutcome:
    """Fallback verdict used only when MOCK_BASE_SERVICES is enabled."""

    return AuditOutcome(
        status="approved",
        reason=reason,
        model="MOCK",
        model_version="MOCK",
        mock=True,
    )
