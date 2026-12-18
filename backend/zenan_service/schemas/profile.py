"""M1-03 用户画像规则引擎接口模型。"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class DimensionPreviewRequest(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    llm_dimensions: dict[str, Any] | None = None
    source_type: str = "agent_chat"


class ProfileEvaluateRequest(BaseModel):
    stage: Literal["potential", "formal"] = "potential"
    fields: dict[str, Any] = Field(default_factory=dict)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    llm_dimensions: dict[str, Any] | None = None
    source_type: str = "agent_chat"
    product_lines: list[str] | None = None


class RuleValidateRequest(BaseModel):
    rule_content: Any = None
    product_line: str | None = None
    rule_name: str | None = None
    match_prompt: str | None = None
    priority: int | None = None
