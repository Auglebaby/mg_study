"""学生中心写操作：快速录入二次确认（写操作网关 + 独立审计）。

流程：
1. 快速录入（文本/简历）先抽取为草稿，只写 customer_source.parse_result["extraction"]，不写证据/画像；
2. 用户确认抽取字段后，走 M3-12 写操作 `student.intake.confirm`：preview → confirm → 独立审计 → 写入；
3. apply 时把确认字段写回抽取结果，追加证据（人工改动的字段加 employee_verified 人工锁），"
   并同事务回写画像缓存（维度/产品匹配），所以确认后即可看到研判与推荐。
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from backend.zenan_service.errors import NotFoundError, ValidationFailed
from backend.zenan_service.models import CustomerSource
from backend.zenan_service.services.profile_evidence_service import (
    append_evidence_from_source,
    append_manual_field_evidence,
    evaluate_and_write_cache,
)
from backend.zenan_service.services.profile_fields import (
    FIELD_LABELS,
    FIELD_ORDER,
    normalize_field,
)
from backend.zenan_service.services.write_actions import (
    ActionContext,
    OperatorContext,
    WriteAction,
    WritePlan,
    build_changes,
)


def _label(field_key: str) -> str:
    labels = FIELD_LABELS.get(field_key)
    return labels[0] if labels else field_key


def _extraction_value(fields: dict[str, Any], field_key: str) -> Any:
    raw = (fields or {}).get(field_key)
    if isinstance(raw, dict):
        return raw.get("value")
    return raw


def _load_source(session: Session, source_id: Any) -> CustomerSource:
    if isinstance(source_id, bool) or source_id is None:
        raise ValidationFailed("缺少参数 source_id")
    try:
        sid = int(source_id)
    except (TypeError, ValueError):
        raise ValidationFailed("source_id 必须是整数")
    if sid <= 0:
        raise ValidationFailed("source_id 必须是正整数")
    row = session.get(CustomerSource, sid)
    if row is None:
        raise NotFoundError(f"来源记录不存在：source_id={sid}")
    return row


class StudentIntakeConfirmAction(WriteAction):
    action_id = "student.intake.confirm"
    module_name = "zenan"
    title = "确认快速录入并写入学生画像"
    description = (
        "确认快速录入抽取的学生字段：把确认后的字段写回来源记录，"
        "追加画像证据（人工改动字段加 employee_verified 人工锁）并重算画像/产品匹配缓存。"
        "只生成预览，必须用户确认且通过独立模型审计后才会写入。"
    )
    target_table = "customer_source"
    input_schema = {
        "type": "object",
        "properties": {
            "source_id": {"type": "integer", "description": "快速录入草稿对应的来源记录主键"},
            "fields": {
                "type": "object",
                "description": "确认后的字段字典 field_key→value；缺省时沿用抽取结果",
                "additionalProperties": True,
            },
        },
        "required": ["source_id"],
        "additionalProperties": False,
    }

    def build_plan(
        self,
        session: Session,
        params: dict[str, Any],
        operator: OperatorContext,
        ctx: ActionContext,
    ) -> WritePlan:
        params = dict(params or {})
        row = _load_source(session, params.get("source_id"))
        parse_result = dict(row.parse_result or {})
        extraction = parse_result.get("extraction")
        if not isinstance(extraction, dict) or not extraction.get("fields"):
            raise ValidationFailed("该来源记录还没有抽取结果，请先完成快速录入抽取")

        extracted_fields = dict(extraction.get("fields") or {})
        before_values: dict[str, Any] = {}
        for key in FIELD_ORDER:
            value = _extraction_value(extracted_fields, key)
            if value not in (None, "", [], {}):
                before_values[key] = value

        raw_confirmed = params.get("fields") or {}
        if not isinstance(raw_confirmed, dict):
            raise ValidationFailed("参数 fields 必须是对象（字段名→值）")
        confirmed: dict[str, Any] = {}
        for key, raw_value in raw_confirmed.items():
            if not isinstance(key, str) or key not in FIELD_ORDER:
                raise ValidationFailed(
                    "参数 fields 含非法字段：" + str(key) + "，可选值：" + "/".join(FIELD_ORDER)
                )
            normalized = normalize_field(key, raw_value)
            if normalized is None:
                # 空值视为不写入/不修改
                continue
            confirmed[key] = normalized[0]

        after_values = dict(before_values)
        after_values.update(confirmed)
        changed = {
            key: value
            for key, value in after_values.items()
            if before_values.get(key) != value
        }
        if not after_values:
            raise ValidationFailed("抽取结果为空，无法写入画像；请手工补充字段")

        labels = {key: _label(key) for key in after_values}
        changes = build_changes(before_values, after_values, labels)
        warnings: list[str] = []
        if not after_values.get("name"):
            warnings.append("缺少姓名：画像主体可能无法识别，请补充姓名")
        if not (after_values.get("phone") or after_values.get("email")):
            warnings.append("缺少手机号或邮箱：可能无法关联到已有学生，请确认是否需要补充")
        preview_summary = "、".join(
            f"{_label(key)}={value}" for key, value in list(after_values.items())[:8]
        )
        return WritePlan(
            action_id=self.action_id,
            module_name=self.module_name,
            target_table=self.target_table,
            target_id=str(row.id),
            target_label=f"来源记录 #{row.id}（{row.file_name or row.source_type or 'text'}）",
            before=before_values,
            after=after_values,
            changes=changes,
            summary=(
                f"确认录入 {len(after_values)} 个字段{('，其中修改 ' + str(len(changed)) + ' 个') if changed else ''}："
                f"{preview_summary}{' 等' if len(after_values) > 8 else ''}"
            ),
            risk_level="medium",
            action_type="db_write",
            requires_reason=False,
            reversible=False,
            warnings=warnings,
            scope=[
                {
                    "table": "customer_source",
                    "target_id": str(row.id),
                    "purpose": "把确认后的字段写回 parse_result['extraction']",
                },
                {
                    "table": "profile_evidence",
                    "target_id": f"source:{row.id}",
                    "purpose": "按来源记录追加画像证据；人工改动字段追加 employee_verified 人工锁",
                },
                {
                    "table": "potential_customer_profile/customer_profile",
                    "target_id": f"subject:auto（来源 #{row.id} 关联的主体）",
                    "purpose": "确认同事务重算画像字段/维度/产品匹配并回写缓存",
                },
            ],
            metadata={
                "source_id": int(row.id),
                "fields": confirmed,
                "changed_fields": changed,
                "request_id": ctx.request_id,
            },
        )

    def apply(self, session: Session, plan: WritePlan, operator: OperatorContext) -> dict[str, Any]:
        source_id = int(plan.metadata.get("source_id"))
        row = _load_source(session, source_id)
        parse_result = dict(row.parse_result or {})
        extraction = dict(parse_result.get("extraction") or {})
        fields = dict(extraction.get("fields") or {})

        confirmed = dict(plan.metadata.get("fields") or {})
        changed = dict(plan.metadata.get("changed_fields") or {})
        # 把前端整表确认的非空值写回抽取结果（未修改字段也标记为已确认）
        for key, value in (plan.after or {}).items():
            if key not in FIELD_ORDER:
                continue
            existing = fields.get(key)
            if isinstance(existing, dict):
                updated = dict(existing)
                updated["value"] = value
                updated["status"] = "present"
                if key in changed:
                    updated["confidence"] = 1.0
                fields[key] = updated
            else:
                fields[key] = {
                    "value": value,
                    "status": "present",
                    "confidence": 1.0 if key in changed else existing,
                }
        # 空值字段（用户清空）不写入证据，从抽取结果里去掉旧的错误值
        for key in FIELD_ORDER:
            if key in fields:
                raw = fields[key]
                value = raw.get("value") if isinstance(raw, dict) else raw
                if value not in (None, "", [], {}):
                    continue
                if key not in plan.after:
                    fields[key] = {
                        **(raw if isinstance(raw, dict) else {}),
                        "value": None,
                        "status": "missing",
                    }
        extraction["fields"] = fields
        extraction["missing_fields"] = [
            key
            for key in FIELD_ORDER
            if _extraction_value(fields, key) in (None, "", [], {})
        ]
        parse_result["extraction"] = extraction
        row.parse_result = parse_result

        sync = append_evidence_from_source(
            session, row, extraction, operator_id=int(operator.operator_id)
        )
        subject_type = sync.get("subject_type")
        subject_id = sync.get("subject_id")
        if subject_type and subject_id and changed:
            for key, value in changed.items():
                append_manual_field_evidence(
                    session,
                    subject_type=subject_type,
                    subject_id=int(subject_id),
                    field_key=key,
                    value=value,
                    operator_id=int(operator.operator_id),
                    request_id=plan.metadata.get("request_id"),
                )
            cache = evaluate_and_write_cache(
                session,
                subject_type,
                int(subject_id),
                operator_id=int(operator.operator_id),
            )
            sync["cache"] = cache
        parse_result = dict(row.parse_result or {})
        parse_result["evidence_sync"] = sync
        row.parse_result = parse_result
        return {
            "source_id": source_id,
            "subject_type": subject_type,
            "subject_id": int(subject_id) if subject_id is not None else None,
            "written": sync.get("written", 0),
            "changed_fields": sorted(changed.keys()),
            "fields_total": len([v for v in plan.after.values() if v not in (None, "", [], {})]),
            "cache": sync.get("cache"),
        }
