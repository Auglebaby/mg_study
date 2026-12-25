"""M3-12 通用写操作安全服务。

流程：预案（preview，只读）→ 用户确认（confirm，一次性令牌）→ 独立模型审计 →
事务写库（apply）→ 操作事件日志 → 可选补偿（compensate，管理员/经理）。

LLM 只能调用 preview；confirm / cancel / compensate 由编排层的确认处理器或管理员调用，
且 confirm 不暴露为 LLM 工具。写库前所有校验（角色、状态机、摘要、幂等、令牌、审计）都在
同一事务锁内完成；写库失败整体回滚并记录 failed。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.zenan_service.config import Settings
from backend.zenan_service.db import Database
from backend.zenan_service.errors import (
    ConflictError,
    NotFoundError,
    PermissionDenied,
    ValidationFailed,
    WriteOpsError,
)
from backend.zenan_service.models import SysUser, WriteOperationEvent, WriteOperationLog
from backend.zenan_service.schemas.audit import AuditData, AuditRequest
from backend.zenan_service.schemas.write_ops import (
    CancelWriteRequest,
    CompensateProposeRequest,
    ConfirmWriteRequest,
    ProposeWriteRequest,
)
from backend.zenan_service.services.audit_service import AuditOutcome, AuditService
from backend.zenan_service.services.crm_actions import build_default_registry
from backend.zenan_service.services.write_actions import (
    VALID_ROLES,
    ActionContext,
    ActionRegistry,
    OperatorContext,
    PreviousOperation,
    WriteAction,
    WritePlan,
    plan_fingerprint,
    validate_plan,
)

CANCELABLE_STATUSES = ("pending_confirm", "pending_audit")


@dataclass
class WriteOperationOutcome:
    code: int
    message: str
    http_status: int
    data: dict[str, Any]

    def to_body(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "data": self.data}


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _json_value(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return value


def _to_naive(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.replace(tzinfo=None)
    return value


def _iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return value.isoformat(timespec="seconds")


def _int_or_none(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class WriteOpsService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        audit_service: AuditService,
        registry: Optional[ActionRegistry] = None,
    ):
        self.settings = settings
        self.db = db
        self.audit_service = audit_service
        self.registry = registry or build_default_registry()
        self._db_ready = False
        if getattr(audit_service, "db", None) is None:
            audit_service.db = db

    # ---------- 对外方法 ----------
    def catalog(self) -> list[dict[str, Any]]:
        return [action.catalog_entry() for action in self.registry.list()]

    def propose(self, req: ProposeWriteRequest) -> WriteOperationOutcome:
        self._validate_operator(req.operator_id, req.operator_role)
        action = self._require_action(req.action_id)
        operator = OperatorContext(req.operator_id, req.operator_role)
        params = dict(req.params or {})
        now = datetime.now()
        request_id = uuid.uuid4().hex
        token = secrets.token_urlsafe(32)
        ctx = ActionContext(
            conversation_id=req.conversation_id,
            turn_id=req.turn_id,
            user_message=req.user_message,
            reason=req.reason,
            primary_model=req.primary_model,
            request_id=request_id,
            operation_kind="normal",
        )
        session = self.db.session()
        try:
            try:
                plan = action.build_plan(session, params, operator, ctx)
            except WriteOpsError:
                session.rollback()
                raise
            validate_plan(plan)
            if plan.requires_reason and not (req.reason or "").strip():
                raise ValidationFailed("该操作为高风险，必须填写变更原因 reason")
            log = self._create_operation_log(
                session,
                plan=plan,
                action=action,
                request_id=request_id,
                conversation_id=req.conversation_id,
                turn_id=req.turn_id,
                operator_id=req.operator_id,
                operator_role=req.operator_role,
                primary_model=req.primary_model,
                reason=req.reason or "",
                user_message=req.user_message or "",
                now=now,
                token=token,
                operation_kind="normal",
                compensate_of_request_id=None,
                params=params,
            )
            session.commit()
            return WriteOperationOutcome(
                0,
                "写操作预案已生成，等待用户确认",
                200,
                _operation_view(
                    log,
                    include_token=token,
                    confirm_ttl_seconds=self.settings.write_confirm_ttl_seconds,
                ),
            )
        except WriteOpsError:
            session.rollback()
            raise
        finally:
            session.close()

    def confirm(self, req: ConfirmWriteRequest) -> WriteOperationOutcome:
        self._validate_operator(req.operator_id, req.operator_role)
        operator = OperatorContext(req.operator_id, req.operator_role)
        session = self.db.session()
        try:
            log = self._find_for_update(session, req.request_id)
            if log is None:
                raise NotFoundError(f"写操作申请不存在：{req.request_id}")
            if log.conversation_id != req.conversation_id:
                raise ValidationFailed("确认请求与写操作申请不属于同一会话")

            # 幂等返回：已执行 / 已驳回不重复审计、不重复写库
            if log.status == "executed":
                if log.confirmed_by is not None and log.confirmed_by != req.operator_id:
                    raise PermissionDenied("该写操作已由其他用户确认")
                return WriteOperationOutcome(
                    0,
                    "写操作已执行（重复确认，幂等返回）",
                    200,
                    _operation_view(log, duplicate=True, events=self._events(session, log.request_id)),
                )
            if log.status == "rejected":
                return WriteOperationOutcome(
                    4003,
                    "该写操作已被审计驳回，未写入数据（重复确认，幂等返回）",
                    200,
                    _operation_view(log, events=self._events(session, log.request_id)),
                )
            if log.status == "cancelled":
                raise ConflictError("该写操作已取消，请重新发起")
            if log.status in ("compensated", "compensating"):
                raise ConflictError("该写操作已完成或正在补偿，不能再次确认")

            if log.operator_id != req.operator_id:
                raise PermissionDenied("只有发起人可以确认该写操作")
            if not log.confirm_token_hash:
                raise ConflictError("写操作缺少确认令牌，请重新发起")
            if not hmac.compare_digest(_hash_token(req.confirm_token), log.confirm_token_hash):
                raise PermissionDenied("确认令牌不正确")
            now = datetime.now()
            if log.confirm_expire_at is None or now > _to_naive(log.confirm_expire_at):
                raise ConflictError(
                    f"确认已过期（超过 {self.settings.write_confirm_ttl_seconds} 秒），请重新发起"
                )

            action = self._require_action(log.action_id)
            operation_kind = log.operation_kind or "normal"
            ctx = ActionContext(
                conversation_id=log.conversation_id,
                turn_id=log.turn_id or "",
                user_message=log.user_message or "",
                reason=log.reason or "",
                primary_model=log.primary_model,
                request_id=log.request_id,
                operation_kind=operation_kind,
                confirm_turn_id=req.confirm_turn_id,
                user_confirmation=req.user_confirmation or "",
            )
            original: Optional[WriteOperationLog] = None
            try:
                if operation_kind == "compensate":
                    original = self._find_log(session, log.compensate_of_request_id or "")
                    if original is None or original.status != "executed":
                        raise ConflictError("原写操作状态异常（需为已执行），无法执行补偿")
                    if original.compensated_by_request_id:
                        raise ConflictError("原写操作已发起过补偿，不能重复补偿")
                    window = self.settings.write_compensate_window_minutes
                    confirmed_at = (
                        _to_naive(original.confirmed_at) if original.confirmed_at is not None else None
                    )
                    if confirmed_at is None:
                        raise ConflictError("原写操作缺少确认时间，无法校验补偿窗口，请人工处理")
                    if now > confirmed_at + timedelta(minutes=window):
                        raise ConflictError(f"已超过补偿/回滚时间窗口（{window} 分钟），请人工处理")
                    prev = PreviousOperation(
                        request_id=original.request_id,
                        action_id=original.action_id,
                        module_name=original.module_name,
                        target_table=original.target_table,
                        target_id=original.target_id,
                        target_label=original.target_label,
                        before=_json_value(original.before_json, {}),
                        after=_json_value(original.after_json, {}),
                        params=_json_value(original.params_json, {}),
                        risk_level=original.risk_level,
                        action_type=original.action_type,
                        confirmed_at=original.confirmed_at,
                    )
                    plan = action.build_compensate_plan(session, prev, operator, ctx)
                else:
                    params = _json_value(log.params_json, {})
                    plan = action.build_plan(session, params, operator, ctx)
            except (ValidationFailed, NotFoundError) as exc:
                log.status = "failed"
                log.error_message = f"预案已过期或目标状态已变化：{exc.message}"
                log.confirm_token_hash = None
                log.update_time = now
                self._add_event(
                    session,
                    log,
                    "plan_stale",
                    req.operator_id,
                    {"request_id": log.request_id, "reason": exc.message},
                )
                session.commit()
                raise ConflictError("预案已过期或目标状态已变化，请重新发起")
            validate_plan(plan)
            if plan_fingerprint(plan) != log.plan_hash:
                log.status = "failed"
                log.error_message = "预案已过期：目标数据在确认前被修改"
                log.confirm_token_hash = None
                log.update_time = now
                self._add_event(session, log, "plan_stale", req.operator_id, {"request_id": log.request_id})
                session.commit()
                raise ConflictError("目标数据在确认前已被修改，预案已过期，请重新发起")
            if plan.requires_reason and not (log.reason or "").strip():
                raise ValidationFailed("高风险操作缺少变更原因")
            log.confirm_turn_id = req.confirm_turn_id
            log.user_confirmation = req.user_confirmation or ""
            log.update_time = now

            audit_request = AuditRequest(
                module_name=plan.module_name or log.module_name or "zenan",
                operator_id=req.operator_id,
                action_type=plan.action_type,
                target_table=plan.target_table,
                target_id=_int_or_none(plan.target_id),
                primary_model=log.primary_model,
                payload=self._build_audit_payload(
                    log, plan, _json_value(log.params_json, {}), req.user_confirmation or ""
                ),
            )
            try:
                audit_outcome = self.audit_service.evaluate(audit_request)
            except Exception:  # noqa: BLE001
                audit_outcome = AuditOutcome(
                    code=5000,
                    message="审计调用异常",
                    data=AuditData(
                        audit_status="pending",
                        audit_model=log.audit_model or "unknown",
                        audit_reason="审计调用异常",
                        violations=["AUDIT_LLM_UNAVAILABLE"],
                        request_id=log.request_id,
                    ),
                )
            self._record_audit(log, audit_outcome)
            audit_data = audit_outcome.data

            if audit_outcome.code == 4003 or audit_data.audit_status == "rejected":
                log.status = "rejected"
                log.confirm_token_hash = None
                log.error_message = audit_outcome.message or "审计模型驳回"
                self._add_event(
                    session,
                    log,
                    "audit_rejected",
                    req.operator_id,
                    {"audit_status": audit_data.audit_status, "code": audit_outcome.code},
                )
                session.commit()
                return WriteOperationOutcome(
                    4003,
                    audit_outcome.message or "审计模型驳回",
                    200,
                    _operation_view(log, events=self._events(session, log.request_id)),
                )
            if audit_outcome.code != 0:
                log.status = "failed" if audit_data.audit_status != "pending" else "pending_audit"
                log.error_message = audit_outcome.message or "审计服务不可用"
                self._add_event(
                    session,
                    log,
                    "audit_unavailable",
                    req.operator_id,
                    {"code": audit_outcome.code, "message": audit_outcome.message},
                )
                session.commit()
                return WriteOperationOutcome(
                    5000,
                    audit_outcome.message or "审计服务暂不可用，本次未写入数据，可稍后重试",
                    503,
                    _operation_view(log, events=self._events(session, log.request_id)),
                )
            if audit_data.audit_status != "approved":
                log.status = "pending_audit"
                log.error_message = None
                self._add_event(
                    session,
                    log,
                    "audit_pending",
                    req.operator_id,
                    {"violations": audit_data.violations, "confidence": audit_data.confidence},
                )
                session.commit()
                return WriteOperationOutcome(
                    0,
                    "审计结果待人工复核，本次未写入数据",
                    200,
                    _operation_view(log, events=self._events(session, log.request_id)),
                )

            # 审计通过 → 执行写库
            try:
                result = action.apply(session, plan, operator)
                if log.target_id is None:
                    log.target_id = _int_or_none(action.resolve_target_id(result))
            except WriteOpsError as exc:
                session.rollback()
                data = self._mark_failed(log.request_id, exc.message, "execute_failed", req.operator_id, code=exc.code)
                return WriteOperationOutcome(exc.code, exc.message, exc.http_status, data)
            except Exception:  # noqa: BLE001
                session.rollback()
                data = self._mark_failed(log.request_id, "写库失败", "execute_failed", req.operator_id, code=5000)
                return WriteOperationOutcome(5000, "写库失败，操作未完成", 500, data)

            log.result_json = result
            log.status = "executed"
            log.confirmed_by = req.operator_id
            log.confirmed_at = now
            log.confirm_token_hash = None
            log.error_message = None
            self._add_event(session, log, "executed", req.operator_id, {"result": result})
            if operation_kind == "compensate" and original is not None:
                original.compensated_by_request_id = log.request_id
                original.status = "compensated"
                original.update_time = now
                self._add_event(
                    session,
                    original,
                    "compensated",
                    req.operator_id,
                    {"compensated_by_request_id": log.request_id},
                )
            session.commit()
            return WriteOperationOutcome(
                0,
                "写操作已执行",
                200,
                _operation_view(log, events=self._events(session, log.request_id)),
            )
        except WriteOpsError:
            session.rollback()
            raise
        finally:
            session.close()

    def cancel(self, req: CancelWriteRequest) -> WriteOperationOutcome:
        self._validate_operator(req.operator_id, req.operator_role)
        session = self.db.session()
        try:
            log = self._find_for_update(session, req.request_id)
            if log is None:
                raise NotFoundError(f"写操作申请不存在：{req.request_id}")
            if log.conversation_id != req.conversation_id:
                raise ValidationFailed("取消请求与写操作申请不属于同一会话")
            allowed = log.operator_id == req.operator_id or req.operator_role in ("admin", "manager")
            if not allowed:
                raise PermissionDenied("只有发起人、管理员或经理可以取消该写操作")
            if log.status == "cancelled":
                return WriteOperationOutcome(
                    0,
                    "写操作已取消（重复取消，幂等返回）",
                    200,
                    _operation_view(
                        log,
                        already_cancelled=True,
                        events=self._events(session, log.request_id),
                    ),
                )
            if log.status not in CANCELABLE_STATUSES:
                raise ConflictError(f"当前状态（{log.status}）不可取消")
            now = datetime.now()
            log.status = "cancelled"
            log.confirm_token_hash = None
            log.error_message = (req.reason or "").strip() or None
            log.update_time = now
            self._add_event(session, log, "cancelled", req.operator_id, {"reason": req.reason})
            session.commit()
            return WriteOperationOutcome(
                0,
                "写操作已取消",
                200,
                _operation_view(log, events=self._events(session, log.request_id)),
            )
        except WriteOpsError:
            session.rollback()
            raise
        finally:
            session.close()

    def propose_compensation(self, req: CompensateProposeRequest) -> WriteOperationOutcome:
        self._validate_operator(req.operator_id, req.operator_role)
        if req.operator_role not in ("admin", "manager"):
            raise PermissionDenied("权限不足：只有管理员或经理可以发起补偿/回滚")
        if not (req.reason or "").strip():
            raise ValidationFailed("撤销/补偿必须填写原因 reason")
        operator = OperatorContext(req.operator_id, req.operator_role)
        session = self.db.session()
        try:
            original = self._find_for_update(session, req.request_id)
            if original is None:
                raise NotFoundError(f"原写操作不存在：{req.request_id}")
            if original.conversation_id != req.conversation_id:
                raise ValidationFailed("补偿请求与原写操作不属于同一会话")
            if original.operation_kind != "normal":
                raise ValidationFailed("只能对普通写操作发起补偿，不能链式补偿")
            if original.status != "executed":
                raise ConflictError(
                    f"原写操作状态为 {original.status}，只有已执行（executed）的操作才能补偿"
                )
            if original.compensated_by_request_id:
                raise ConflictError("该写操作已发起过补偿，不能重复补偿")
            now = datetime.now()
            window = self.settings.write_compensate_window_minutes
            confirmed_at = _to_naive(original.confirmed_at) if original.confirmed_at is not None else None
            if confirmed_at is None:
                raise ConflictError("原写操作缺少确认时间，无法校验补偿窗口，请人工处理")
            if now > confirmed_at + timedelta(minutes=window):
                raise ConflictError(f"已超过补偿/回滚时间窗口（{window} 分钟），请人工处理")

            action = self._require_action(original.action_id)
            request_id = uuid.uuid4().hex
            token = secrets.token_urlsafe(32)
            ctx = ActionContext(
                conversation_id=req.conversation_id,
                turn_id=req.turn_id,
                user_message=req.user_message,
                reason=req.reason,
                primary_model=req.primary_model,
                request_id=request_id,
                operation_kind="compensate",
            )
            prev = PreviousOperation(
                request_id=original.request_id,
                action_id=original.action_id,
                module_name=original.module_name,
                target_table=original.target_table,
                target_id=original.target_id,
                target_label=original.target_label,
                before=_json_value(original.before_json, {}),
                after=_json_value(original.after_json, {}),
                params=_json_value(original.params_json, {}),
                risk_level=original.risk_level,
                action_type=original.action_type,
                confirmed_at=original.confirmed_at,
            )
            try:
                plan = action.build_compensate_plan(session, prev, operator, ctx)
            except WriteOpsError:
                session.rollback()
                raise
            validate_plan(plan)
            log = self._create_operation_log(
                session,
                plan=plan,
                action=action,
                request_id=request_id,
                conversation_id=req.conversation_id,
                turn_id=req.turn_id,
                operator_id=req.operator_id,
                operator_role=req.operator_role,
                primary_model=req.primary_model,
                reason=req.reason,
                user_message=req.user_message or "",
                now=now,
                token=token,
                operation_kind="compensate",
                compensate_of_request_id=original.request_id,
                params={},
            )
            session.commit()
            return WriteOperationOutcome(
                0,
                "补偿预案已生成，等待用户确认",
                200,
                _operation_view(
                    log,
                    include_token=token,
                    confirm_ttl_seconds=self.settings.write_confirm_ttl_seconds,
                ),
            )
        except WriteOpsError:
            session.rollback()
            raise
        finally:
            session.close()

    def get(self, request_id: str) -> WriteOperationOutcome:
        session = self.db.session()
        try:
            log = self._find_log(session, request_id)
            if log is None:
                raise NotFoundError(f"写操作申请不存在：{request_id}")
            return WriteOperationOutcome(
                0,
                "ok",
                200,
                _operation_view(log, events=self._events(session, request_id)),
            )
        finally:
            session.close()

    def list_operations(
        self,
        *,
        operator_id: int,
        operator_role: str,
        status: Optional[str] = None,
        action_id: Optional[str] = None,
        operation_kind: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> WriteOperationOutcome:
        """写操作记录列表：按角色限定可见范围（管理员/经理全部、组长同部门、员工本人）。"""
        self._validate_operator(operator_id, operator_role)
        if limit < 1 or limit > 100:
            raise ValidationFailed("limit 必须在 1~100 之间")
        if offset < 0:
            raise ValidationFailed("offset 不能为负数")
        session = self.db.session()
        try:
            visible_ids = self._visible_operator_ids(session, operator_id, operator_role)
            query = select(WriteOperationLog)
            if visible_ids is not None:
                query = query.where(WriteOperationLog.operator_id.in_(sorted(visible_ids)))
            if status:
                query = query.where(WriteOperationLog.status == status)
            if action_id:
                query = query.where(WriteOperationLog.action_id == action_id)
            if operation_kind:
                query = query.where(WriteOperationLog.operation_kind == operation_kind)
            total = session.execute(
                select(func.count()).select_from(query.subquery())
            ).scalar_one()
            rows = (
                session.execute(
                    query.order_by(WriteOperationLog.create_time.desc(), WriteOperationLog.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
                .scalars()
                .all()
            )
            items = [
                _operation_view(row, events=self._events(session, row.request_id))
                for row in rows
            ]
            return WriteOperationOutcome(
                0,
                "ok",
                200,
                {
                    "total": int(total),
                    "limit": limit,
                    "offset": offset,
                    "scope": {
                        "operator_id": operator_id,
                        "operator_role": operator_role,
                        "restricted": visible_ids is not None,
                    },
                    "items": items,
                },
            )
        finally:
            session.close()

    def _visible_operator_ids(
        self, session: Session, operator_id: int, operator_role: str
    ) -> Optional[set[int]]:
        """返回可见操作人集合；None 表示不限制。"""
        if operator_role in ("admin", "manager"):
            return None
        if operator_role == "employee":
            return {int(operator_id)}
        if operator_role == "team_leader":
            operator = session.get(SysUser, operator_id)
            if operator is None:
                raise PermissionDenied("权限不足：无法确认操作人所属部门")
            department = (operator.department or "").strip()
            if not department:
                raise PermissionDenied("权限不足：操作人未设置部门，无法确定可见范围")
            rows = session.execute(
                select(SysUser.id).where(SysUser.department == department)
            ).scalars().all()
            return {int(item) for item in rows}
        raise PermissionDenied(f"权限不足：角色 {operator_role} 不能查询写操作记录")

    # ---------- 内部辅助 ----------
    def _validate_operator(self, operator_id: Any, operator_role: str) -> None:
        if isinstance(operator_id, bool) or not isinstance(operator_id, int) or operator_id <= 0:
            raise ValidationFailed("operator_id 必须是正整数")
        if operator_role not in VALID_ROLES:
            raise ValidationFailed(f"operator_role 非法：{operator_role}")

    def _require_action(self, action_id: str) -> WriteAction:
        action = self.registry.get(action_id)
        if action is None:
            available = ", ".join(a.action_id for a in self.registry.list()) or "（空）"
            raise ValidationFailed(f"未知写操作 action_id：{action_id}，可用：{available}")
        return action

    def _find_log(self, session: Session, request_id: str) -> Optional[WriteOperationLog]:
        return session.execute(
            select(WriteOperationLog).where(WriteOperationLog.request_id == request_id)
        ).scalars().first()

    def _find_for_update(self, session: Session, request_id: str) -> Optional[WriteOperationLog]:
        return session.execute(
            select(WriteOperationLog)
            .where(WriteOperationLog.request_id == request_id)
            .with_for_update()
        ).scalars().first()

    def _create_operation_log(
        self,
        session: Session,
        *,
        plan: WritePlan,
        action: WriteAction,
        request_id: str,
        conversation_id: str,
        turn_id: str,
        operator_id: int,
        operator_role: str,
        primary_model: str,
        reason: str,
        user_message: str,
        now: datetime,
        token: str,
        operation_kind: str,
        compensate_of_request_id: Optional[str],
        params: dict[str, Any],
    ) -> WriteOperationLog:
        log = WriteOperationLog(
            request_id=request_id,
            operation_kind=operation_kind,
            compensate_of_request_id=compensate_of_request_id,
            action_id=plan.action_id,
            module_name=plan.module_name,
            title=action.title or plan.action_id,
            summary=plan.summary[:512],
            conversation_id=conversation_id,
            turn_id=turn_id,
            operator_id=operator_id,
            operator_role=operator_role,
            primary_model=primary_model,
            action_type=plan.action_type,
            target_table=plan.target_table,
            target_id=plan.target_id,
            target_label=plan.target_label,
            before_json=plan.before,
            after_json=plan.after,
            changes_json=plan.changes,
            params_json=params,
            warnings_json=plan.warnings,
            risk_level=plan.risk_level,
            requires_reason=bool(plan.requires_reason),
            reversible=bool(plan.reversible),
            reason=reason or "",
            user_message=user_message or "",
            plan_hash=plan_fingerprint(plan),
            status="pending_confirm",
            confirm_token_hash=_hash_token(token),
            confirm_expire_at=now + timedelta(seconds=self.settings.write_confirm_ttl_seconds),
            create_time=now,
            update_time=now,
        )
        session.add(log)
        session.flush()
        self._add_event(
            session,
            log,
            "proposed",
            operator_id,
            {"action_id": plan.action_id, "risk_level": plan.risk_level, "request_id": log.request_id},
        )
        return log

    def _add_event(
        self,
        session: Session,
        log: WriteOperationLog,
        event_type: str,
        operator_id: Optional[int],
        detail: Optional[dict[str, Any]] = None,
    ) -> None:
        session.add(
            WriteOperationEvent(
                operation_id=log.id,
                request_id=log.request_id,
                event_type=event_type,
                operator_id=operator_id,
                detail_json=detail or {},
                create_time=datetime.now(),
            )
        )

    def _events(self, session: Session, request_id: str) -> list[dict[str, Any]]:
        rows = session.execute(
            select(WriteOperationEvent)
            .where(WriteOperationEvent.request_id == request_id)
            .order_by(WriteOperationEvent.id.asc())
        ).scalars().all()
        return [
            {
                "event_id": row.id,
                "operation_id": row.operation_id,
                "request_id": row.request_id,
                "event_type": row.event_type,
                "operator_id": row.operator_id,
                "detail": _json_value(row.detail_json, {}),
                "create_time": _iso(row.create_time),
            }
            for row in rows
        ]

    def _build_audit_payload(
        self,
        log: WriteOperationLog,
        plan: WritePlan,
        params: dict[str, Any],
        user_confirmation: str,
    ) -> dict[str, Any]:
        scope = plan.scope or [
            {
                "table": plan.target_table,
                "target_id": plan.target_id,
                "purpose": plan.summary,
            }
        ]
        audit_params = plan.metadata.get("resolved_params")
        if not isinstance(audit_params, dict):
            audit_params = params
        payload = {
            "request_id": log.request_id,
            "operation_kind": log.operation_kind or "normal",
            "compensate_of_request_id": log.compensate_of_request_id,
            "title": log.title,
            "summary": plan.summary,
            "target_table": plan.target_table,
            "target_id": plan.target_id,
            "target_label": plan.target_label,
            "scope": scope,
            "permission_check": plan.metadata.get("permission_check", ""),
            "confirmation": {
                "operator_id": log.operator_id,
                "operator_role": log.operator_role,
                "confirm_turn_id": log.confirm_turn_id,
                "confirmed_at": _iso(log.update_time),
            },
            "changes": plan.changes,
            "before": plan.before,
            "after": plan.after,
            "params": audit_params,
            "reason": log.reason or "",
            "user_input": log.user_message or "",
            "user_confirmation": user_confirmation or "",
            "operator": {"operator_id": log.operator_id, "operator_role": log.operator_role},
        }
        if log.action_id in ("crm.lead.append_inquiry", "crm.lead.inquiry_progress"):
            # 仅在本机比对档案与员工主键。审计快照保留关系、操作范围和原状态，不含客户和负责人编号。
            if (plan.after["employee_id"] != log.operator_id
                    or plan.after["lead_id"] != plan.metadata["locked_lead_id"]):
                raise ConflictError("跟进客户或记录人与核验结果不一致")
            customer_ref = "customer-" + secrets.token_hex(8)
            actor_ref = "actor-" + secrets.token_hex(8)
            payload["operator"]["actor_ref"] = actor_ref
            local_db = self.db.engine.url.host in ("localhost", "127.0.0.1", "::1")
            content = plan.after["content"].partition("] ")[2]
            entry = {"lead_id": customer_ref, "employee_id": actor_ref,
                     "follow_type": plan.after["follow_type"], "content": content}
            payload.update(
                operation="INSERT",
                summary="追加一条咨询，crm_follow_up.id 为自增主键，新增前没有 target_id。",
                target_label="本次升学咨询跟进",
                scope=[{"table": "crm_follow_up", "target_id": "new", "purpose": "仅新增一条本人记录"}],
                runtime={"development_stack_with_demo_login": self.settings.dev_stack_quick_login,
                         "database_on_loopback": local_db, "persistent_write": True},
                references="本次审计使用一次性代号。lead_id 对应 locked_customer.ref，employee_id 对应 operator.actor_ref。"
                           "后端逐项比对数据库主键，不相等时终止操作。",
                locked_customer={"ref": customer_ref, "status": plan.metadata["prior_status"],
                                 "creator_is_owner": plan.metadata["creator_is_owner"],
                                 "match": "按完整联系方式锁定一份未合并档案并逐字核对姓名",
                                 "registration_exists": False},
                permission_check="仅经理或客户负责人可录入。跟进表 employee_id 指本次记录人，"
                                 "由登录账号确定。客户表 owner_employee_id 是长期负责人，不参与写入。",
                params={"source_channel": "qimei_upsell"}, after=entry,
                changes=[{"field": key, "before": None, "after": value} for key, value in entry.items()],
            )
            if log.action_id == "crm.lead.inquiry_progress":
                payload["summary"] = "追加一条学生可见的咨询进度，主键自增，不改原负责人和状态，不发送通知。"
                payload["locked_customer"].update(
                    registration_exists=True, match="本人登记已授权，原审计回执、登记和未合并客户的关联一致")
        if log.action_id == "crm.lead.create" and audit_params.get("source_channel") == "qimei_upsell":
            # CRM 预案保留真实值，审计快照中连同摘要、变更明细和 scope 一起脱敏。
            private = [(plan.after.get("contact_info"), "[联系方式已隐藏]"),
                       (plan.after.get("customer_name"), "[学生姓名已隐藏]"),
                       (plan.metadata.get("owner_name"), "[员工姓名已隐藏]")]

            def redact(value):
                if isinstance(value, dict):
                    return {k: redact(v) for k, v in value.items()}
                if isinstance(value, list):
                    return [redact(v) for v in value]
                if isinstance(value, str):
                    for raw, replacement in private:
                        if raw:
                            value = value.replace(raw, replacement)
                return value

            payload = redact(payload)
        return payload

    def _record_audit(self, log: WriteOperationLog, outcome: AuditOutcome) -> None:
        data = outcome.data
        log.audit_status = data.audit_status
        log.audit_model = data.audit_model
        log.audit_reason = data.audit_reason
        log.audit_risk_level = data.risk_level
        log.audit_violations = list(data.violations or [])
        log.audit_log_id = data.audit_log_id
        log.audit_json = {
            "audit_status": data.audit_status,
            "audit_model": data.audit_model,
            "audit_log_id": data.audit_log_id,
            "confidence": data.confidence,
            "latency_ms": data.latency_ms,
            "prompt_version": data.prompt_version,
            "truncated": bool(data.truncated),
            "suggested_fix": data.suggested_fix,
            "violations": list(data.violations or []),
            "risk_level": data.risk_level,
            "code": outcome.code,
            "message": outcome.message,
            "request_id": data.request_id,
        }
        log.update_time = datetime.now()

    def _mark_failed(
        self,
        request_id: str,
        message: str,
        event_type: str,
        operator_id: Optional[int],
        code: int = 5000,
    ) -> dict[str, Any]:
        session = self.db.session()
        try:
            log = self._find_log(session, request_id)
            if log is None:
                return {}
            log.status = "failed"
            log.error_message = (message or "")[:1000]
            log.update_time = datetime.now()
            self._add_event(session, log, event_type, operator_id, {"code": code, "message": message})
            session.commit()
            return _operation_view(log, events=self._events(session, request_id))
        finally:
            session.close()


def _operation_view(
    log: WriteOperationLog,
    *,
    include_token: Optional[str] = None,
    confirm_ttl_seconds: Optional[int] = None,
    duplicate: bool = False,
    already_cancelled: bool = False,
    events: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "request_id": log.request_id,
        "operation_kind": log.operation_kind or "normal",
        "compensate_of_request_id": log.compensate_of_request_id,
        "action_id": log.action_id,
        "module_name": log.module_name,
        "title": log.title,
        "summary": log.summary,
        "conversation_id": log.conversation_id,
        "turn_id": log.turn_id,
        "operator_id": log.operator_id,
        "operator_role": log.operator_role,
        "target_table": log.target_table,
        "target_id": log.target_id,
        "target_label": log.target_label,
        "before": _json_value(log.before_json, {}),
        "after": _json_value(log.after_json, {}),
        "changes": _json_value(log.changes_json, []),
        "params": _json_value(log.params_json, {}),
        "warnings": _json_value(log.warnings_json, []),
        "risk_level": log.risk_level,
        "action_type": log.action_type,
        "requires_reason": bool(log.requires_reason),
        "reversible": bool(log.reversible),
        "reason": log.reason or "",
        "status": log.status,
        "audit_status": log.audit_status,
        "audit_model": log.audit_model,
        "audit_reason": log.audit_reason,
        "audit_violations": list(_json_value(log.audit_violations, [])),
        "audit_log_id": log.audit_log_id,
        "result": _json_value(log.result_json, None) if log.result_json is not None else None,
        "error_message": log.error_message,
        "confirm_expire_at": _iso(log.confirm_expire_at),
        "confirmed_by": log.confirmed_by,
        "confirmed_at": _iso(log.confirmed_at),
        "create_time": _iso(log.create_time),
        "update_time": _iso(log.update_time),
    }
    if include_token is not None:
        data["confirm_token"] = include_token
        if confirm_ttl_seconds is not None:
            data["confirm_ttl_seconds"] = confirm_ttl_seconds
    if duplicate:
        data["duplicate"] = True
    if already_cancelled:
        data["already_cancelled"] = True
    if events is not None:
        data["events"] = events
    return data
