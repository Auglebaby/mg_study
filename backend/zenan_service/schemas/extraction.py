"""M1-02 信息抽取与标准化相关 schema。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ExtractRequest(BaseModel):
    text: str | None = Field(default=None, max_length=200000)
    source_id: str | None = None
    operator_id: str | None = None


class BatchExtractRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=100)
    operator_id: str | None = None


class ExtractResultData(BaseModel):
    fields: dict[str, Any]
    missing_fields: list[str]
    ambiguous_fields: list[str]
    warnings: list[str]
    needs_review: bool
    meta: dict[str, Any]
    source_id: str | None = None


class ExtractEnvelope(BaseModel):
    code: int = 0
    message: str = "ok"
    data: ExtractResultData


class BatchExtractData(BaseModel):
    total: int
    results: list[dict[str, Any]]


class BatchExtractEnvelope(BaseModel):
    code: int = 0
    message: str = "ok"
    data: BatchExtractData


class ExtractExcelRequest(BaseModel):
    source_ids: list[str] = Field(min_length=1, max_length=1000)
    operator_id: str | None = None


class ExtractExcelData(BaseModel):
    total: int
    results: list[dict[str, Any]]


class ExtractExcelEnvelope(BaseModel):
    code: int = 0
    message: str = "ok"
    data: ExtractExcelData
