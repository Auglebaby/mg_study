"""Gateway to zenan's Dify workflow EX-01_审计审核.

junjie does not implement an audit LLM and never calls an LLM provider directly.
The audit decision is produced by the Dify workflow application owned by zenan
(app id 16acc6ca-d3db-4ae0-a2f2-95ddfe3fc5ba). Dify's public workflow endpoint is:

    POST {AUDIT_LLM_BASE_URL}{AUDIT_LLM_REVIEW_PATH}
    Authorization: Bearer <Dify app API key>
    {"inputs": {...}, "response_mode": "blocking", "user": "junjie"}

The audit app is internal and served with a self-signed certificate; for that
endpoint only, local configuration may set AUDIT_LLM_INSECURE_TLS=true. When the
workflow returns a normalised verdict, this module maps it to an AuditOutcome.
When the call fails, returns an unexpected envelope, or has an unknown verdict,
AuditServiceUnavailable is raised so the caller can apply the MOCK policy.
"""

from __future__ import annotations

import json
import logging
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from config import Settings

logger = logging.getLogger("junjie.audit.external")

DIFY_DEFAULT_AUDIT_MODEL = "deepseek-v4-flash"
DIFY_DEFAULT_PRIMARY_MODEL = "unspecified"
DIFY_DEFAULT_CONFIDENCE_THRESHOLD = "0.8"
DIFY_WORKFLOW_USER = "junjie"

_APPROVED_WORDS = {
    "approved",
    "approve",
    "pass",
    "passed",
    "ok",
    "通过",
    "允许",
}
_REJECTED_WORDS = {
    "rejected",
    "reject",
    "fail",
    "failed",
    "deny",
    "denied",
    "驳回",
    "不通过",
    "拒绝",
}
_PENDING_WORDS = {
    "pending",
    "pending_review",
    "manual_review",
    "needs_review",
    "need_review",
    "human_review",
    "review_required",
    "hold",
    "待审核",
    "待处理",
    "待人工复核",
    "待复核",
    "人工复核",
}
_VERDICT_WRAPPER_KEYS = (
    "result",
    "result_json",
    "output",
    "output_json",
    "normalized",
    "normalised",
    "verdict",
    "audit",
    "audit_result",
)


class AuditServiceUnavailable(RuntimeError):
    """The external audit decision could not be obtained or understood."""


@dataclass(frozen=True)
class AuditOutcome:
    status: str  # approved | rejected | pending
    reason: str
    model: str
    model_version: str | None = None
    mock: bool = False
    raw: Any | None = None
    risk_level: str | None = None
    violations: list[str] = field(default_factory=list)


def mock_outcome(reason: str) -> AuditOutcome:
    """Return the explicitly marked local fallback verdict."""

    return AuditOutcome(
        status="approved",
        reason=reason,
        model="MOCK",
        model_version="MOCK",
        mock=True,
    )


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value).strip()


def _first_text(*values: Any) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _shorten(text: str, limit: int = 300) -> str:
    compact = " ".join(str(text).split())
    return compact if len(compact) <= limit else compact[:limit] + "…"


def _dify_error_detail(value: Any) -> str:
    """Extract readable error text without logging request headers or tokens."""

    if isinstance(value, str):
        return _shorten(value)
    if isinstance(value, dict):
        parts: list[str] = []
        for key in ("code", "message", "msg", "error"):
            if value.get(key):
                parts.append(f"{key}={_shorten(_as_text(value.get(key)), 180)}")
        if not parts:
            return _shorten(_as_text(value))
        return _shorten("; ".join(parts), 400)
    return _shorten(_as_text(value))


def _dify_http_error_detail(raw_body: bytes) -> str:
    text = raw_body.decode("utf-8", errors="replace").strip()
    if not text:
        return ""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return _shorten(text, 240)
    if isinstance(payload, dict):
        return _dify_error_detail(payload)
    return _shorten(_as_text(payload), 240)


def _decode_jsonish(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text or text[0] not in "{[":
        return value
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return value


def _unwrap_workflow_outputs(outputs: dict[str, Any]) -> dict[str, Any]:
    """Accept the workflow's flat outputs or a JSON/nested wrapper from the code node."""

    verdict_keys = {"decision", "audit_status", "status", "approved", "rejected"}
    if any(key in outputs for key in verdict_keys):
        payload = dict(outputs)
    else:
        extracted: dict[str, Any] = {}
        for key in _VERDICT_WRAPPER_KEYS:
            if key not in outputs:
                continue
            candidate = _decode_jsonish(outputs[key])
            if isinstance(candidate, dict):
                extracted.update(candidate)
            elif isinstance(candidate, list) and candidate and isinstance(candidate[0], dict):
                extracted.update(candidate[0])
        if not extracted:
            # Tolerate a single string output that is itself a JSON object.
            if len(outputs) == 1:
                candidate = _decode_jsonish(next(iter(outputs.values())))
                if isinstance(candidate, dict):
                    extracted.update(candidate)
        if not extracted:
            extracted = dict(outputs)
        else:
            merged = dict(outputs)
            merged.update(extracted)
            extracted = merged
        payload = extracted

    nested_audit = payload.get("audit")
    if isinstance(nested_audit, dict):
        merged = dict(payload)
        merged.pop("audit", None)
        merged.update(nested_audit)
        payload = merged
    return payload


def _coerce_verdict(payload: dict[str, Any]) -> tuple[str, str, str, str | None, str | None, list[str]]:
    """Normalise Dify outputs into status/reason/model/version/risk/violations."""

    if not isinstance(payload, dict):
        raise AuditServiceUnavailable("Dify 工作流输出不是 JSON 对象")

    raw_status = payload.get("decision")
    if raw_status is None:
        raw_status = payload.get("audit_status")
    if raw_status is None:
        raw_status = payload.get("status")

    approved_flag = payload.get("approved")
    if approved_flag is None and isinstance(payload.get("rejected"), bool):
        approved_flag = not bool(payload.get("rejected"))

    status: str | None = None
    if isinstance(raw_status, bool):
        status = "approved" if raw_status else "rejected"
    elif isinstance(raw_status, str) and raw_status.strip():
        word = raw_status.strip().lower()
        if word in _APPROVED_WORDS:
            status = "approved"
        elif word in _REJECTED_WORDS:
            status = "rejected"
        elif word in _PENDING_WORDS:
            status = "pending"
        else:
            raise AuditServiceUnavailable(f"Dify 工作流返回了未知审核结论：{raw_status[:80]}")

    if status is None and isinstance(approved_flag, bool):
        status = "approved" if approved_flag else "rejected"
    if status is None:
        raise AuditServiceUnavailable("Dify 工作流输出缺少明确审核结论（decision / approved / audit_status）")

    if isinstance(approved_flag, bool):
        if status == "approved" and not approved_flag:
            raise AuditServiceUnavailable("Dify 工作流的 decision 与 approved 不一致")
        if status == "rejected" and approved_flag:
            raise AuditServiceUnavailable("Dify 工作流的 decision 与 approved 不一致")
        if status == "pending" and approved_flag:
            raise AuditServiceUnavailable("Dify 工作流返回 pending 但同时标记 approved=true，结论不一致")

    reason = _first_text(
        payload.get("audit_reason"),
        payload.get("reason"),
        payload.get("decision_reason"),
        payload.get("risk_reason"),
        payload.get("conclusion"),
        payload.get("explanation"),
        payload.get("summary"),
        payload.get("message"),
        payload.get("comment"),
    )
    if not reason:
        reason = {
            "approved": "外部审计通过。",
            "rejected": "外部审计未通过。",
            "pending": "外部审计建议人工复核。",
        }[status]

    model_name = _first_text(payload.get("audit_model"), payload.get("model_name"), payload.get("model"))
    if not model_name:
        model_name = DIFY_DEFAULT_AUDIT_MODEL

    raw_version = payload.get("audit_model_version")
    if raw_version is None:
        raw_version = payload.get("model_version")
    if raw_version is None:
        raw_version = payload.get("version")
    model_version = _as_text(raw_version) or None

    risk_level = payload.get("risk_level")
    if risk_level is None:
        risk_level = payload.get("risk")
    risk_text: str | None = None
    if risk_level is not None and not isinstance(risk_level, bool):
        risk_text = _as_text(risk_level) or None

    # Dify's current EX-01 normaliser emits `violated_rules`; keep the older
    # `violations` spelling first for compatibility with earlier integrations.
    raw_violations = payload.get("violations")
    if raw_violations is None:
        raw_violations = payload.get("violated_rules")
    violations: list[str] = []
    if isinstance(raw_violations, list):
        violations = [_as_text(item) for item in raw_violations if _as_text(item)]
    elif isinstance(raw_violations, str):
        cleaned = raw_violations.strip()
        if cleaned and cleaned.lower() not in {"none", "null", "[]", "无", "没有"}:
            violations = [cleaned]
    elif raw_violations not in (None, False):
        text = _as_text(raw_violations)
        if text:
            violations = [text]

    return status, reason, model_name, model_version, risk_text, violations


def _extract_workflow_outputs(envelope: Any) -> dict[str, Any]:
    if not isinstance(envelope, dict):
        raise AuditServiceUnavailable("Dify 工作流响应不是 JSON 对象")

    if "data" not in envelope or not isinstance(envelope.get("data"), dict):
        top_code = envelope.get("code")
        top_message = envelope.get("message") or envelope.get("msg")
        if top_code is not None or top_message:
            detail_parts: list[str] = []
            if top_code is not None:
                detail_parts.append(_shorten(_as_text(top_code), 120))
            if top_message:
                detail_parts.append(_shorten(_as_text(top_message), 240))
            raise AuditServiceUnavailable(f"Dify 工作流返回错误：{'：'.join(detail_parts)}")
        raise AuditServiceUnavailable("Dify 工作流响应缺少 data 对象")

    data = envelope["data"]
    run_status = data.get("status")
    if not isinstance(run_status, str) or run_status.strip().lower() != "succeeded":
        detail = _dify_error_detail(data.get("error")) if data.get("error") else ""
        msg = f"Dify 工作流执行未成功（status={run_status or 'unknown'}）"
        if detail:
            msg += f"：{detail}"
        raise AuditServiceUnavailable(msg)

    outputs = data.get("outputs")
    if not isinstance(outputs, dict):
        raise AuditServiceUnavailable("Dify 工作流响应缺少 outputs 对象")
    return outputs


def _build_workflow_inputs(subject: dict[str, Any], request_id: str) -> dict[str, str]:
    """Map junjie evidence to the EX-01_审计审核 start-node inputs (all text)."""

    context = subject.get("context") if isinstance(subject.get("context"), dict) else {}
    references = subject.get("references") if isinstance(subject.get("references"), list) else []
    human_confirmation = subject.get("human_confirmation")

    module_name = _as_text(subject.get("module_name"))
    action_type = _as_text(subject.get("action_type"))
    target_table = _as_text(subject.get("target_table"))
    target_id = _as_text(subject.get("target_id"))
    operator_id = _as_text(subject.get("operator_id"))
    # `/api/junjie/audit/check` already rejects a missing/blank primary_model
    # with 4001. Keep this non-empty fallback at the gateway boundary too so a
    # direct internal caller can never send an empty Dify-required input.
    primary_model = _as_text(subject.get("primary_model")) or DIFY_DEFAULT_PRIMARY_MODEL
    request_id_value = _first_text(request_id, context.get("request_id"))

    audit_model = _first_text(context.get("audit_model")) or DIFY_DEFAULT_AUDIT_MODEL

    # Keep aliases from the team's audit-subject vocabulary so the workflow's
    # 整理审计输入 code node can consume either naming convention.
    evidence: dict[str, Any] = {
        "request_id": request_id_value,
        "module_name": module_name,
        "action_type": action_type,
        "operator_id": subject.get("operator_id"),
        "target_table": subject.get("target_table"),
        "target_id": subject.get("target_id"),
        "primary_model": primary_model,
        "audit_model": audit_model,
        "input": subject.get("input"),
        "output": subject.get("output"),
        "input_snapshot": subject.get("input"),
        "output_snapshot": subject.get("output"),
        "primary_output": subject.get("output"),
        "references": references,
        "context": context,
        "human_confirmation": human_confirmation,
    }
    payload_json = json.dumps(evidence, ensure_ascii=False, default=str)

    raw_keywords = context.get("keywords")
    if isinstance(raw_keywords, list):
        keywords = ", ".join(_as_text(item) for item in raw_keywords if _as_text(item))
    elif raw_keywords:
        keywords = _as_text(raw_keywords)
    else:
        keywords = " ".join(part for part in (module_name, action_type, target_table) if part)
    keywords = keywords[:512]

    context_lines = [
        f"模块：{module_name}；动作：{action_type}",
        f"目标：{target_table or '-'}" + (f"#{target_id}" if target_id else ""),
        f"操作人：{operator_id}；主模型：{primary_model}",
    ]
    reference_texts = [_as_text(item) for item in references if _as_text(item)]
    if reference_texts:
        context_lines.append("引用来源：" + "；".join(reference_texts))
    if human_confirmation is not None:
        context_lines.append("人工确认：" + _as_text(human_confirmation))
    if context:
        context_lines.append("上下文：" + _as_text(context))
    context_text = "\n".join(context_lines)

    confidence_threshold = _as_text(context.get("confidence_threshold")) or DIFY_DEFAULT_CONFIDENCE_THRESHOLD
    rule_version = _as_text(context.get("rule_version"))

    # Dify declares the start inputs as text-input/paragraph (11 text-input and
    # 2 paragraph: payload_json, context_text); every value is sent as a string,
    # including numeric-looking values, to avoid invalid_param rejections.
    return {
        "module_name": module_name,
        "action_type": action_type,
        "target_table": target_table,
        "target_id": target_id,
        "operator_id": operator_id,
        "primary_model": primary_model,
        "audit_model": audit_model,
        "payload_json": payload_json,
        "keywords": keywords,
        "context_text": context_text,
        "rule_version": rule_version,
        "confidence_threshold": confidence_threshold,
        "request_id": request_id_value,
    }


def call_external_audit(
    *,
    subject: dict[str, Any],
    request_id: str,
    settings: Settings,
) -> AuditOutcome:
    """Call zenan's Dify workflow endpoint and normalise its verdict."""

    url = settings.audit_interface_url
    if not url:
        raise AuditServiceUnavailable(
            "外部审计接口未配置（设置 AUDIT_LLM_BASE_URL / AUDIT_LLM_REVIEW_PATH）"
        )
    if not url.lower().startswith(("http://", "https://")):
        raise AuditServiceUnavailable("外部审计接口 URL 必须使用 http:// 或 https://")

    inputs = _build_workflow_inputs(subject, request_id)
    workflow_body = {
        "inputs": inputs,
        "response_mode": "blocking",
        "user": DIFY_WORKFLOW_USER,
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
        data=json.dumps(workflow_body, ensure_ascii=False, default=str).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    ssl_context = None
    if url.lower().startswith("https://") and settings.audit_llm_insecure_tls:
        # The EX-01 Dify instance is on the internal network with a self-signed
        # certificate. Keep this opt-in so trusted endpoints are still verified.
        ssl_context = ssl._create_unverified_context()

    open_kwargs: dict[str, Any] = {"timeout": settings.audit_llm_timeout_seconds}
    if ssl_context is not None:
        open_kwargs["context"] = ssl_context

    try:
        with urllib.request.urlopen(request, **open_kwargs) as response:
            response_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        try:
            error_body = exc.read(4096)
        except Exception:
            error_body = b""
        detail = _dify_http_error_detail(error_body)
        logger.warning("external audit HTTP error %s: %s", exc.code, detail)
        message = f"外部审计接口调用失败：HTTP {exc.code}"
        if detail:
            message += f"：{detail}"
        raise AuditServiceUnavailable(message) from exc
    except Exception as exc:
        logger.warning("external audit call failure: %s", type(exc).__name__)
        raise AuditServiceUnavailable(f"外部审计接口调用异常：{type(exc).__name__}") from exc

    try:
        envelope = json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise AuditServiceUnavailable("外部审计接口返回不是合法 JSON") from exc

    try:
        outputs = _extract_workflow_outputs(envelope)
        payload = _unwrap_workflow_outputs(outputs)
        status, reason, model_name, model_version, risk_level, violations = _coerce_verdict(payload)
    except AuditServiceUnavailable:
        raise
    except Exception as exc:  # defensive: malformed Dify data must not crash the caller
        raise AuditServiceUnavailable(f"外部审计接口返回不符合约定：{type(exc).__name__}") from exc

    return AuditOutcome(
        status=status,
        reason=reason,
        model=model_name,
        model_version=model_version,
        mock=False,
        raw=payload,
        risk_level=risk_level,
        violations=violations,
    )
