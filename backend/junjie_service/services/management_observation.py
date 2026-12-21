"""M3-05 saved observations: explicit generation, independent audit, immutable snapshots.

The deterministic ledger and the AI observation are separate ledgers. Only this
module writes ``daily_management_ai_observation`` and every write is preceded by
a fresh generation and a server-verified approved audit record.
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from typing import Any, Callable
from uuid import uuid4

from config import Settings
from db import db_cursor
from schemas.audit import AuditCheckRequest
from schemas.daily_management import ManagementSummaryRequest
from services.audit_service import AuditError, check_audit, mask_payload
from services.daily_management import _ensure_internal
from services.management_ai import (
    CODE_UNAVAILABLE,
    CODE_VALIDATION,
    MAX_TOTAL_CHARS,
    _build_authority,
    _call_dify,
    _compact,
    _safe_meta,
    check_numeric_grounding,
    generate_management_summary,
    management_ai_available,
    validate_normalized_summary,
)
from services.report_permissions import Actor
from services.report_service import ReportServiceError

MAX_CANDIDATE_CHARS = 65536
_INVALIDATE_REASON_MAX = 500


class ObservationIntegrityError(ValueError):
    """Internal audit-row mismatch. Never echo raw evidence."""


def _is_admin(actor: Actor) -> bool:
    return actor.user_type == "admin" or actor.role_code == "admin"


def _authority_summary(authority: dict[str, Any]) -> dict[str, Any]:
    meta = authority["meta"]
    return {
        "scope": meta["target"],
        "report_date": meta["report_date"],
        "stats": meta["stats"],
        "roster_employee_ids": meta["roster_employee_ids"],
        "submitted_employee_count": meta["submitted_employee_count"],
        "inputs_sha256": meta["inputs_sha256"],
    }


def build_candidate(
    *, draft_uuid: str, actor_id: int, authority: dict[str, Any], normalized: dict[str, Any],
    workflow_run_id: str, primary_model: str, audit_model: str, snapshot_at: str,
) -> dict[str, Any]:
    return {
        "draft_uuid": draft_uuid,
        "created_by": actor_id,
        "target": authority["meta"]["target"],
        "report_date": authority["meta"]["report_date"],
        "snapshot_at": snapshot_at,
        "authority_summary": _authority_summary(authority),
        "summary": normalized,
        "workflow_run_id": workflow_run_id,
        "primary_model": primary_model,
        "audit_model": audit_model,
        "primary_provider": "dify-m3-05",
        "audit_provider": "dify-m0-04",
        "inputs_sha256": authority["meta"]["inputs_sha256"],
    }


def candidate_bytes(candidate: dict[str, Any]) -> bytes:
    return _compact(candidate).encode("utf-8")


def candidate_sha256(candidate: dict[str, Any]) -> str:
    return hashlib.sha256(candidate_bytes(candidate)).hexdigest()


def check_candidate_safety(candidate: dict[str, Any]) -> None:
    """Audit stores masked data, so only a candidate unchanged by masking is safe to bind."""
    if mask_payload(candidate) != candidate:
        raise ReportServiceError(CODE_VALIDATION, "当前观察中含有会被脱敏复核的内容，审到的内容无法与原稿逐字绑定，故不保存；请调整自述中的联系方式或敏感信息后重新生成。", {"persisted": False})
    if len(_compact(candidate)) > MAX_CANDIDATE_CHARS:
        raise ReportServiceError(CODE_VALIDATION, "当前对象证据过大，不能保存；请缩小管理范围或改为单个对象后重试。", {"persisted": False})


def verify_audit_record(
    *, row: dict[str, Any] | None, actor_id: int, candidate: dict[str, Any], request_id: str,
    primary_model: str, audit_model: str,
) -> None:
    """Validate the committed approval row; any mismatch blocks persistence."""
    if not isinstance(row, dict):
        raise ObservationIntegrityError("audit row missing")
    snapshot = row.get("payload_snapshot")
    if isinstance(snapshot, str):
        snapshot = json.loads(snapshot)
    checks = (
        row.get("audit_status") == "approved",
        row.get("module_name") == "M3-05",
        row.get("action_type") == "llm_audit",
        row.get("target_table") == "daily_management_ai_observation",
        str(row.get("operator_id")) == str(actor_id),
        str(row.get("primary_model") or "").casefold() == primary_model.casefold(),
        str(row.get("audit_model") or "").casefold() == audit_model.casefold(),
        bool(row.get("audit_model")) and str(row.get("audit_model")).casefold() != str(row.get("primary_model")).casefold(),
        isinstance(snapshot, dict),
    )
    if not all(checks):
        raise ObservationIntegrityError("audit row metadata mismatch")
    assert isinstance(snapshot, dict)
    if snapshot.get("request_id") != request_id or snapshot.get("operator_id") != actor_id:
        raise ObservationIntegrityError("audit request binding mismatch")
    stored = snapshot.get("payload")
    if not isinstance(stored, dict) or mask_payload(stored) != stored or candidate_sha256(stored) != candidate_sha256(candidate):
        raise ObservationIntegrityError("audit payload hash mismatch")


def _public(row: dict[str, Any]) -> dict[str, Any]:
    def decode(v):
        return json.loads(v) if isinstance(v, str) else v
    status = row["lifecycle_status"]
    return {
        "id": int(row["id"]),
        "draft_uuid": row["draft_uuid"],
        "created_by": int(row["created_by"]),
        "created_by_name": row.get("created_by_name") or "未披露",
        "scope": {"type": row["target_type"], "id": int(row["target_id"]) if row.get("target_id") is not None else None, "name": row["target_name"]},
        "report_date": row["report_date"].isoformat() if hasattr(row["report_date"], "isoformat") else str(row["report_date"]),
        "snapshot_at": str(row["snapshot_at"]),
        "audit_log_id": int(row["audit_log_id"]),
        "audit_model": row["audit_model"],
        "approved_payload_sha256": row["approved_payload_sha256"],
        "summary_report": decode(row["summary_json"]),
        "authority_summary": decode(row["authority_summary"]),
        "primary_model": row["primary_model"],
        "primary_provider": row["primary_provider"],
        "generation_meta": decode(row["generation_meta"]),
        "lifecycle_status": status,
        "invalidated_at": str(row["invalidated_at"]) if row.get("invalidated_at") is not None else None,
        "invalidated_by": int(row["invalidated_by"]) if row.get("invalidated_by") is not None else None,
        "invalidation_reason": row.get("invalidation_reason"),
        "supersedes_id": int(row["supersedes_id"]) if row.get("supersedes_id") is not None else None,
        "create_time": str(row["create_time"]),
        "label": "观察草稿·非正式",
        "formal": False,
        "notice": "仅为非正式管理参考，不是心理评估、绩效评级或正式归档；历史快照不随日报更新。",
    }


def _select_columns() -> str:
    return (
        "id,draft_uuid,created_by,target_type,target_id,target_name,report_date,snapshot_at,"
        "audit_log_id,audit_model,approved_payload_sha256,summary_json,authority_summary,"
        "primary_model,primary_provider,generation_meta,lifecycle_status,invalidated_at,"
        "invalidated_by,invalidation_reason,supersedes_id,create_time"
    )


def _can_read(settings: Settings, actor: Actor, row: dict[str, Any]) -> bool:
    if _is_admin(actor):
        return True
    if int(row["created_by"]) != actor.id:
        return False
    # Re-check the current role and original management scope on every read.
    try:
        _ensure_internal(actor)
        request = ManagementSummaryRequest(report_date=row["report_date"], target_type=row["target_type"], target_id=int(row["target_id"]) if row.get("target_id") is not None else None)
        _build_authority(settings, actor, request)
        return True
    except Exception:  # noqa: BLE001 - revoked scope is an authorization denial
        return False


def generate_management_observation(
    settings: Settings, actor: Actor, request: ManagementSummaryRequest, *,
    workflow_caller: Callable[[Settings, dict[str, str], Actor], dict[str, Any]] | None = None,
    audit_checker: Callable[..., dict[str, Any]] = check_audit,
    now=None,
) -> dict[str, Any]:
    """Generate, audit and save as one explicit server-side operation; never trust browser evidence."""
    _ensure_internal(actor)
    if not isinstance(request, ManagementSummaryRequest):
        raise ReportServiceError(CODE_VALIDATION, "管理观察请求不合法")
    if not management_ai_available(settings):
        raise ReportServiceError(CODE_UNAVAILABLE, "M3-05 管理日报摘要服务尚未配置，不能生成或保存观察；确定性台账不受影响。", {"available": False, "persisted": False})
    authority = None
    for _attempt in range(1):
        _, authority, inputs = _build_authority(settings, actor, request, now=now)
        payload = (workflow_caller or _call_dify)(settings, inputs, actor)
        try:
            meta = _safe_meta(payload)
            normalized = validate_normalized_summary(meta.pop("raw"))
            check_numeric_grounding(normalized, authority["evidence"])
        except ReportServiceError:
            raise
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ReportServiceError(CODE_VALIDATION, "管理摘要未通过结构或数字依据校验，本次未生成观察，也未保存。", {"available": True, "persisted": False}) from exc
    assert authority is not None
    primary_model = (settings.dify_m3_05_model or "").strip()
    audit_model = (settings.audit_dify_model or "").strip()
    if not primary_model or not audit_model or primary_model.casefold() == audit_model.casefold():
        raise ReportServiceError(CODE_UNAVAILABLE, "当前主模型与独立审计模型为同名声明，无法证明异源；本次未保存。确定性台账不受影响。", {"available": True, "persisted": False, "reason": "combined_model_identity"})
    if not meta["workflow_run_id"]:
        raise ReportServiceError(CODE_VALIDATION, "上游未返回可追溯运行号，本次未保存。", {"persisted": False})
    draft_uuid = str(uuid4())
    snapshot_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    candidate = build_candidate(draft_uuid=draft_uuid, actor_id=actor.id, authority=authority, normalized=normalized, workflow_run_id=meta["workflow_run_id"], primary_model=primary_model, audit_model=audit_model, snapshot_at=snapshot_at)
    check_candidate_safety(candidate)
    digest = candidate_sha256(candidate)
    request_id = f"m3-05-observation-{uuid4().hex}"
    audit_request = AuditCheckRequest(
        module_name="M3-05", operator_id=actor.id, action_type="llm_audit",
        target_table="daily_management_ai_observation", primary_model=primary_model,
        payload=candidate, request_id=request_id, keywords=["管理观察草稿", "非正式", "只读归纳"],
    )
    try:
        decision = audit_checker(settings, audit_request)
        if not isinstance(decision, dict) or decision.get("audit_status") != "approved":
            raise ValueError("audit decision is not approved")
        audit_log_id = int(decision["audit_log_id"])
    except AuditError as exc:
        data = dict(exc.data or {})
        data.update({"persisted": False, "available": True})
        raise ReportServiceError(int(exc.code), "独立审计未批准或不可用，本次管理观察未保存；确定性台账和员工原文不受影响。", data) from None
    except (TimeoutError, ConnectionError):
        raise ReportServiceError(CODE_UNAVAILABLE, "独立审计服务不可用，本次管理观察未保存。", {"persisted": False}) from None
    # Re-authorize after the external audit round-trip. The following transaction
    # locks the committed audit row and inserts the observation atomically.
    try:
        _, current, _ = _build_authority(settings, actor, request, now=now)
    except ReportServiceError:
        raise
    except Exception:
        raise ReportServiceError(CODE_UNAVAILABLE, "审计后权限复核失败，本次观察未保存。", {"persisted": False}) from None
    before = authority["meta"]
    after = current["meta"]
    if before["inputs_sha256"] != after["inputs_sha256"] or before["target"] != after["target"] or before["report_date"] != after["report_date"] or before["stats"] != after["stats"] or before["roster_employee_ids"] != after["roster_employee_ids"]:
        raise ReportServiceError(4090, "审计期间权限、名册或日报数据发生变化，本次观察未保存，请重新生成。", {"persisted": False})
    try:
        with db_cursor(settings) as cur:
            cur.execute("SELECT id,module_name,operator_id,action_type,target_table,primary_model,audit_model,audit_status,payload_snapshot FROM ai_audit_log WHERE id=%s FOR UPDATE", (audit_log_id,))
            audit_row = cur.fetchone()
            verify_audit_record(row=dict(audit_row) if audit_row else None, actor_id=actor.id, candidate=candidate, request_id=request_id, primary_model=primary_model, audit_model=audit_model)
            generation_meta = {
                "workflow_run_id": meta["workflow_run_id"], "elapsed_time": meta["elapsed_time"],
                "total_tokens": meta["total_tokens"], "provider": "dify", "model": primary_model,
                "model_note": "声明的业务模型；独立审计模型由审计记录单独留痕。",
            }
            cur.execute(
                "INSERT INTO daily_management_ai_observation "
                "(draft_uuid,created_by,target_type,target_id,target_name,report_date,snapshot_at,"
                "audit_log_id,audit_model,approved_payload_sha256,summary_json,authority_summary,"
                "primary_model,primary_provider,generation_meta,lifecycle_status,create_time) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'active',%s)",
                (draft_uuid, actor.id, before["target"]["type"], before["target"]["id"], before["target"]["name"],
                 before["report_date"], snapshot_at.replace("T", " "), audit_log_id, audit_model, digest,
                 _compact(normalized), _compact(_authority_summary(authority)), primary_model,
                 "dify-m3-05", _compact(generation_meta), snapshot_at.replace("T", " ")),
            )
            persisted_id = int(cur.lastrowid)
            cur.execute("SELECT " + _select_columns() + " FROM daily_management_ai_observation WHERE id=%s", (persisted_id,))
            saved_row = cur.fetchone()
    except ReportServiceError:
        raise
    except ObservationIntegrityError:
        raise ReportServiceError(4090, "独立审计回查证据与本次原稿不一致，本次观察未保存。", {"persisted": False}) from None
    except Exception as exc:  # noqa: BLE001 - database errors can contain values
        raise ReportServiceError(CODE_UNAVAILABLE, "观察保存失败，本次未落库；确定性台账和员工原文不受影响。", {"persisted": False}) from None
    if not saved_row:
        raise ReportServiceError(CODE_UNAVAILABLE, "观察保存后未能回读，请先查询历史确认是否已保存，不要重复提交。", {"persisted": False})
    saved = _public(dict(saved_row))
    return {
        "source": "m3_05_management_observation", "summary_report": normalized,
        "ledger_summary": before["stats"], "scope": before["target"], "date_range": before["report_date"],
        "ai_run": {"provider": "dify", "workflow_run_id": meta["workflow_run_id"], "model": primary_model,
                   "audit_model": audit_model, "elapsed_time": meta["elapsed_time"], "total_tokens": meta["total_tokens"],
                   "inputs_sha256": before["inputs_sha256"], "validation_passed": True, "persisted": True,
                   "audit_log_id": audit_log_id},
        "persisted": True, "persisted_id": persisted_id, "observation": saved,
        "notice": "观察草稿已通过独立审计并保存，仅为非正式管理参考；不回写员工日报或确定性台账。",
    }


def list_management_observations(settings: Settings, actor: Actor, *, report_date=None, limit: int = 20) -> dict[str, Any]:
    _ensure_internal(actor)
    where: list[str] = []
    params: list[Any] = []
    if not _is_admin(actor):
        where.append("created_by=%s")
        params.append(actor.id)
    if report_date is not None:
        where.append("report_date=%s")
        params.append(report_date.isoformat())
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with db_cursor(settings) as cur:
        cur.execute("SELECT " + _select_columns() + " FROM daily_management_ai_observation" + clause + " ORDER BY create_time DESC,id DESC LIMIT %s", tuple(params + [max(1, min(int(limit), 50))]))
        rows = [dict(r) for r in list(cur.fetchall() or [])]
    items = []
    for row in rows:
        if _can_read(settings, actor, row):
            items.append(_public(row))
    return {"items": items, "count": len(items), "formal": False, "notice": "仅列出本人有权查看的已批准观察草稿；不包含待定或驳回的审计请求，不返回原始日报。"}


def get_management_observation(settings: Settings, actor: Actor, observation_id: int) -> dict[str, Any]:
    _ensure_internal(actor)
    with db_cursor(settings) as cur:
        cur.execute("SELECT " + _select_columns() + " FROM daily_management_ai_observation WHERE id=%s", (observation_id,))
        row = cur.fetchone()
    if not row or not _can_read(settings, actor, dict(row)):
        raise ReportServiceError(4004, "观察草稿不存在或当前无权查看。")
    return {"observation": _public(dict(row)), "notice": "这是保存时的不可变快照；之后日报变化不会改写旧观察。"}


def invalidate_management_observation(settings: Settings, actor: Actor, observation_id: int, reason: str) -> dict[str, Any]:
    _ensure_internal(actor)
    reason = str(reason or "").strip()
    if not reason or len(reason) > _INVALIDATE_REASON_MAX:
        raise ReportServiceError(CODE_VALIDATION, "失效原因必填且不超过 500 字。")
    try:
        with db_cursor(settings) as cur:
            cur.execute("SELECT " + _select_columns() + " FROM daily_management_ai_observation WHERE id=%s FOR UPDATE", (observation_id,))
            row = cur.fetchone()
            if not row:
                raise ReportServiceError(4004, "观察草稿不存在或当前无权操作。")
            current = dict(row)
            if not _is_admin(actor) and int(current["created_by"]) != actor.id:
                raise ReportServiceError(4004, "观察草稿不存在或当前无权操作。")
            if not _can_read(settings, actor, current):
                raise ReportServiceError(4003, "当前账号已不再保有原管理范围或启用状态，不能继续读取或失效该观察。")
            if current["lifecycle_status"] == "invalidated":
                return {"observation": _public(current), "changed": False, "notice": "该观察已标记失效，本次未重复修改。"}
            if current["lifecycle_status"] != "active":
                raise ReportServiceError(4090, "仅有效观察可以标记失效。")
            cur.execute("UPDATE daily_management_ai_observation SET lifecycle_status='invalidated',invalidated_at=NOW(),invalidated_by=%s,invalidation_reason=%s WHERE id=%s AND lifecycle_status='active'", (actor.id, reason, observation_id))
            if cur.rowcount != 1:
                raise ReportServiceError(4090, "观察状态已变化，请刷新后重试。")
            cur.execute("SELECT " + _select_columns() + " FROM daily_management_ai_observation WHERE id=%s", (observation_id,))
            fresh = dict(cur.fetchone())
    except ReportServiceError:
        raise
    except Exception:
        raise ReportServiceError(CODE_UNAVAILABLE, "观察失效操作失败，请稍后重试；原快照和审计记录不会被删除。", {"persisted": False}) from None
    return {"observation": _public(fresh), "changed": True, "notice": "已标记失效；原摘要、统计快照和审批记录仍保留，不会物理删除。"}
