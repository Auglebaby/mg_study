"""Strict request contracts for the five closure flows."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class AuditManualReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=1, max_length=500)
    idempotency_key: str = Field(min_length=1, max_length=64)

    @field_validator("reason", "idempotency_key")
    @classmethod
    def strip_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("必填内容不能为空白")
        return value


class VoiceDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    text: str = Field(min_length=1, max_length=8000)

    @field_validator("text")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("请输入口述原文")
        return value


class StreamStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class DailyAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    text: str = Field(min_length=1, max_length=4000)

    @field_validator("text")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("请先填写日报，再查看 AI 分析")
        return value


class HandoffCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(min_length=1, max_length=2000)
    idempotency_key: str = Field(min_length=8, max_length=64)

    @field_validator("summary", "idempotency_key")
    @classmethod
    def stripped(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("必填内容不能为空白")
        return value


class HandoffUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["processing", "resolved"]
    version: int = Field(ge=1)


class ObservationInvalidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("请填写失效原因")
        return value
