"""写操作安全（M3-12）的请求模型。"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

OperatorRole = Literal["admin", "employee", "manager", "team_leader", "student"]
OperationKind = Literal["normal", "compensate"]


class ProposeWriteRequest(BaseModel):
    """业务助手识别写意图后提交的写操作预案请求（只生成预案，不写库）。"""

    model_config = ConfigDict(extra="ignore")

    action_id: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    conversation_id: str = Field(min_length=1, max_length=64)
    turn_id: str = Field(min_length=1, max_length=64, description="识别到写意图的那一轮消息 turn_id")
    operator_id: int = Field(gt=0)
    operator_role: OperatorRole = "employee"
    reason: str = Field(default="", max_length=512)
    user_message: str = Field(default="", max_length=4000)
    primary_model: str = Field(default="qwen-plus", min_length=1, max_length=64)


class ConfirmWriteRequest(BaseModel):
    """用户在新一轮消息中确认后，由编排层的确认处理器调用（禁止 LLM 自由调用）。"""

    model_config = ConfigDict(extra="ignore")

    request_id: str = Field(min_length=1, max_length=64)
    confirm_token: str = Field(min_length=1, max_length=256)
    confirm_turn_id: str = Field(min_length=1, max_length=64, description="用户确认那一轮消息 turn_id")
    conversation_id: str = Field(min_length=1, max_length=64)
    operator_id: int = Field(gt=0)
    operator_role: OperatorRole = "employee"
    user_confirmation: str = Field(default="", max_length=2000)


class CancelWriteRequest(BaseModel):
    """取消尚未确认或待人工复核的写操作（不会写业务表）。"""

    model_config = ConfigDict(extra="ignore")

    request_id: str = Field(min_length=1, max_length=64)
    conversation_id: str = Field(min_length=1, max_length=64)
    turn_id: str = Field(default="", max_length=64)
    operator_id: int = Field(gt=0)
    operator_role: OperatorRole = "employee"
    reason: str = Field(default="", max_length=512)


class CompensateProposeRequest(BaseModel):
    """针对已执行写操作发起补偿/回滚预览（需管理员或经理）。"""

    model_config = ConfigDict(extra="ignore")

    conversation_id: str = Field(min_length=1, max_length=64)
    turn_id: str = Field(min_length=1, max_length=64)
    request_id: str = Field(min_length=1, max_length=64, description="要补偿的原写操作 request_id")
    operator_id: int = Field(gt=0)
    operator_role: OperatorRole = "employee"
    reason: str = Field(min_length=1, max_length=512)
    user_message: str = Field(default="", max_length=4000)
    primary_model: str = Field(default="qwen-plus", min_length=1, max_length=64)
