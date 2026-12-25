"""学生中心（顾问工作台）聚合接口 schema。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class QuickIntakeTextRequest(BaseModel):
    content: str = Field(..., min_length=1, description="学生咨询/简历等文本内容")
    source_channel: str | None = Field(None, description="来源渠道，如 顾问录入/企业微信/电话咨询")
    operator_id: int | None = None
    operator_role: str | None = None


class QuickIntakeConfirmRequest(BaseModel):
    source_id: int = Field(..., ge=1, description="抽取草稿所属的 customer_source 主键")
    fields: dict = Field(
        default_factory=dict,
        description="确认后的字段字典 field_key→value；未提交的字段沿用抽取结果",
    )
    operator_id: int | None = None
    operator_role: str | None = None


class StudentChatMessage(BaseModel):
    role: str = Field(default="user", description="user / assistant")
    content: str = Field(default="", description="消息内容")


class StudentChatRequest(BaseModel):
    message: str = Field(..., min_length=1, description="顾问给紫南辅导员的提问")
    history: list[StudentChatMessage] = Field(default_factory=list, description="最近若干轮对话")
    operator_id: int | None = None
    operator_role: str | None = None
