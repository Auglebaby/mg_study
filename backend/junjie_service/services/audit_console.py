"""M0-04 read models and append-only human review ledger."""
from __future__ import annotations
import json
from datetime import datetime
from typing import Any
from config import Settings
from db import db_cursor
from services.report_permissions import Actor
from services.report_service import ReportServiceError

FORBIDDEN, NOT_FOUND, CONFLICT, PARAM = 4003, 4044, 4090, 422


def _admin(actor: Actor) -> None:
    if not (isinstance(actor, Actor) and actor.status == "normal" and actor.user_type == "admin" and actor.role_code == "admin" and actor.role_status == 1):
        raise ReportServiceError(FORBIDDEN, "仅管理员可查看审计日志与提交人工复核")


def _iso(v: Any) -> str | None:
    return v.isoformat(timespec="seconds") if isinstance(v, datetime) else (str(v) if v is not None else None)


def _snapshot(raw: Any) -> Any:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            return None
    return raw if isinstance(raw, (dict, list)) else None


def _review(r: dict[str, Any]) -> dict[str, Any]:
    return {k: r.get(k) for k in ("id", "audit_log_id", "reviewer_id", "decision", "reason", "idempotency_key", "created_at")}


def _row(row: dict[str, Any], *, detail: bool = False) -> dict[str, Any]:
    latest = _review(row) if row.get("review_id") else None
    if latest:
        latest["created_at"] = _iso(latest["created_at"])
    out = {k: row.get(k) for k in ("id", "module_name", "operator_id", "action_type", "target_table", "target_id", "primary_model", "audit_model", "audit_reason")}
    out.update(original_audit_status=row.get("audit_status"), effective_status=row.get("effective_status") or row.get("audit_status"), create_time=_iso(row.get("create_time")), latest_review=latest, manual_override=bool(latest), manual_override_projection=bool(row.get("legacy_manual_override")))
    if detail:
        out.update(payload_snapshot=_snapshot(row.get("payload_snapshot")), reviews=row.get("reviews", []))
    return out


_REVIEW_SELECT = """SELECT r.id, r.audit_log_id, r.reviewer_id, r.decision, r.reason, r.idempotency_key, r.created_at
FROM ai_audit_review r WHERE r.audit_log_id=%s ORDER BY r.id DESC"""
_SELECT = """SELECT l.*, l.manual_override AS legacy_manual_override,
COALESCE(latest.decision, l.audit_status) AS effective_status, latest.id AS review_id,
latest.audit_log_id AS latest_audit_log_id, latest.reviewer_id, latest.decision, latest.reason, latest.idempotency_key, latest.created_at
FROM ai_audit_log l LEFT JOIN ai_audit_review latest ON latest.id=(SELECT r2.id FROM ai_audit_review r2 WHERE r2.audit_log_id=l.id ORDER BY r2.id DESC LIMIT 1)"""


def list_audit_logs(settings: Settings, actor: Actor, *, status: str | None = None, module_name: str | None = None, action_type: str | None = None, target_table: str | None = None, operator_id: int | None = None, start_time: datetime | None = None, end_time: datetime | None = None, page: int = 1, page_size: int = 20) -> dict[str, Any]:
    _admin(actor)
    if status and status not in {"pending", "approved", "rejected", "bypassed"}:
        raise ReportServiceError(PARAM, "审计状态筛选不合法")
    if not isinstance(page, int) or not isinstance(page_size, int) or not 1 <= page_size <= 100 or page < 1:
        raise ReportServiceError(PARAM, "分页参数不合法")
    where: list[str] = []
    args: list[Any] = []
    if status:
        # The source tables use different collations (unicode_ci / 0900_ai_ci).
        # Pin the comparison explicitly so MySQL never promotes the predicate to binary.
        where.append("COALESCE(latest.decision,l.audit_status) COLLATE utf8mb4_unicode_ci=%s"); args.append(status)
    for col, val in (("module_name", module_name), ("action_type", action_type), ("target_table", target_table)):
        if val is not None and val.strip():
            if len(val.strip()) > 64:
                raise ReportServiceError(PARAM, "筛选内容过长")
            where.append(f"l.{col} COLLATE utf8mb4_unicode_ci=%s"); args.append(val.strip())
    if operator_id is not None:
        if operator_id < 1:
            raise ReportServiceError(PARAM, "操作人编号不合法")
        where.append("l.operator_id=%s"); args.append(operator_id)
    if start_time is not None:
        where.append("l.create_time>=%s"); args.append(start_time)
    if end_time is not None:
        if start_time is not None and end_time < start_time:
            raise ReportServiceError(PARAM, "结束时间不能早于开始时间")
        where.append("l.create_time<=%s"); args.append(end_time)
    clause = " WHERE " + " AND ".join(where) if where else ""
    with db_cursor(settings) as cur:
        cur.execute("SELECT COUNT(*) AS n FROM ai_audit_log l LEFT JOIN ai_audit_review latest ON latest.id=(SELECT r2.id FROM ai_audit_review r2 WHERE r2.audit_log_id=l.id ORDER BY r2.id DESC LIMIT 1)" + clause, tuple(args))
        total = int((cur.fetchone() or {}).get("n") or 0)
        cur.execute(_SELECT + clause + " ORDER BY l.create_time DESC,l.id DESC LIMIT %s OFFSET %s", tuple(args + [page_size, (page - 1) * page_size]))
        items = [_row(dict(r)) for r in list(cur.fetchall() or [])]
    return {"items": items, "total": total, "page": page, "page_size": page_size, "read_only": True}


def get_audit_log(settings: Settings, actor: Actor, log_id: int) -> dict[str, Any]:
    _admin(actor)
    with db_cursor(settings) as cur:
        cur.execute(_SELECT + " WHERE l.id=%s", (log_id,))
        row = cur.fetchone()
        if not row:
            raise ReportServiceError(NOT_FOUND, "审计记录不存在")
        cur.execute(_REVIEW_SELECT, (log_id,))
        reviews = [_review(dict(r)) for r in list(cur.fetchall() or [])]
        for r in reviews:
            r["created_at"] = _iso(r["created_at"])
    out = _row(dict(row), detail=True)
    out["reviews"] = reviews
    out["notice"] = "AI 原始结论保持不变；当前有效结论仅取最新一条人工复核，不代表业务写入已撤销或可自动放行。"
    return out


def manual_review(settings: Settings, actor: Actor, log_id: int, decision: str, reason: str, idempotency_key: str) -> dict[str, Any]:
    _admin(actor)
    decision, reason, idempotency_key = decision.strip(), reason.strip(), idempotency_key.strip()
    if decision not in {"approved", "rejected"} or not reason or len(reason) > 500 or not idempotency_key or len(idempotency_key) > 64:
        raise ReportServiceError(PARAM, "复核参数不合法")
    replay = False
    with db_cursor(settings) as cur:
        cur.execute("SELECT id, operator_id, audit_status FROM ai_audit_log WHERE id=%s FOR UPDATE", (log_id,))
        row = cur.fetchone()
        if not row:
            raise ReportServiceError(NOT_FOUND, "审计记录不存在")
        if int(row["operator_id"]) == int(actor.id):
            raise ReportServiceError(FORBIDDEN, "复核人不能是原操作人，不能对自己提交的业务记录改判")
        if row["audit_status"] not in {"approved", "rejected"}:
            raise ReportServiceError(CONFLICT, "仅已有终态原始结论的记录可人工复核；待审、失败或无结论记录不可强制放行")
        cur.execute("SELECT id, reviewer_id, decision, reason FROM ai_audit_review WHERE audit_log_id=%s AND idempotency_key=%s FOR UPDATE", (log_id, idempotency_key))
        old = cur.fetchone()
        if old:
            if old["reviewer_id"] == actor.id and old["decision"] == decision and old["reason"] == reason:
                review_id = int(old["id"])
                replay = True
            else:
                raise ReportServiceError(CONFLICT, "该幂等键已用于不同的复核内容")
        else:
            cur.execute("INSERT INTO ai_audit_review (audit_log_id,reviewer_id,decision,reason,idempotency_key) VALUES (%s,%s,%s,%s,%s)", (log_id, actor.id, decision, reason, idempotency_key))
            review_id = int(cur.lastrowid)
    out = get_audit_log(settings, actor, log_id)
    out["last_manual_review_id"] = review_id
    out["idempotent_replay"] = replay
    out["notice"] = "人工复核已追加；AI 原始结论保持不变，历史业务事实不因事后改判而撤销，也不能以此替代未来每次独立审批。"
    return out
