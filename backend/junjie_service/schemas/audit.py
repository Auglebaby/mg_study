"""Schemas for M0-04 audit check, log query and manual override."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ActionType = Literal["db_write", "db_read", "llm_audit", "manual_override", "high_risk"]
AuditStatus = Literal["approved", "rejected", "pending", "bypassed"]
OverrideStatus = Literal["approved", "rejected"]


class AuditCheckRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    module_name: str = Field(..., min_length=1, max_length=64, description="所属模块，例如 M1_profile")
    operator_id: int | None = Field(default=None, ge=1, description="触发人 sys_user.id；也可放在 context.operator_id")
    action_type: ActionType = Field(..., description="被审计动作类型")
    target_table: str | None = Field(default=None, max_length=64)
    target_id: int | None = Field(default=None, ge=1)
    primary_model: str = Field(..., min_length=1, max_length=64, description="主执行模型名称")

    # Guide contract: payload.{...}; plan contract: primary_output + context.
    primary_output: Any | None = None
    payload: Any | None = None

    # Structured AI evidence (stored inside payload_snapshot JSON).
    input: Any | None = None
    output: Any | None = None
    references: list[Any] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    model_version: str | None = Field(default=None, max_length=128)
    human_confirmation: dict[str, Any] | None = None
    request_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode="before")
    @classmethod
    def _accept_aliases(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data = dict(data)
            if "module_name" not in data and "module" in data:
                data["module_name"] = data["module"]
            if "action_type" not in data and "action" in data:
                data["action_type"] = data["action"]
            if "input" not in data and "input_snapshot" in data:
                data["input"] = data["input_snapshot"]
            if "output" not in data and "output_snapshot" in data:
                data["output"] = data["output_snapshot"]
            if "references" not in data and "reference" in data:
                data["references"] = data["reference"]
        return data

    @field_validator("references", mode="before")
    @classmethod
    def _normalise_references(cls, value: Any) -> Any:
        if value is None:
            return []
        if isinstance(value, str):
            return [value] if value.strip() else []
        return value

    @field_validator("context", mode="before")
    @classmethod
    def _normalise_context(cls, value: Any) -> Any:
        return value if isinstance(value, dict) else {}

    @field_validator("target_table", "model_version", "request_id", mode="before")
    @classmethod
    def _blank_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value


class AuditOverrideRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    audit_status: OverrideStatus | None = Field(default=None, description="人工改判后的状态：approved 或 rejected")
    status: OverrideStatus | None = Field(default=None, description="audit_status 的兼容别名")
    reason: str = Field(..., min_length=1, max_length=2000, description="人工改判原因")
    operator_id: int | None = Field(default=None, ge=1, description="改判人 sys_user.id；也可通过 X-Operator-Id 头传入")

    @model_validator(mode="before")
    @classmethod
    def _accept_aliases(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data = dict(data)
            if "audit_status" not in data and "status" not in data and "new_status" in data:
                data["status"] = data["new_status"]
        return data

    @model_validator(mode="after")
    def _resolve_status(self) -> "AuditOverrideRequest":
        chosen = self.audit_status or self.status
        if chosen is None:
            raise ValueError("audit_status（或 status）必填，仅支持 approved / rejected")
        if self.audit_status and self.status and self.audit_status != self.status:
            raise ValueError("audit_status 与 status 不一致")
        self.audit_status = chosen
        return self
