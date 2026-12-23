"""M5-07 智能报告数据底座 / M5-06 报告通用能力请求模型。"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator

REPORT_TYPES = (
    "customer_ops",
    "daily_summary",
    "weekly_summary",
    "psych_weekly",
    "complaint_weekly",
)


class TemplateConfig(BaseModel):
    """报告模板的可选展示配置（只影响标题/说明/页脚，不改变统计口径）。"""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=120)
    subtitle: str | None = Field(default=None, max_length=200)
    footer: str | None = Field(default=None, max_length=300)

    @field_validator("title", "subtitle", "footer")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class DailySummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_date: date = Field(
        ...,
        description="日报所属日期（YYYY-MM-DD）；必须已在库中存在有效记录才能生成快照",
        examples=["2026-11-02"],
    )
    generated_by: int | None = Field(
        default=None,
        ge=1,
        description="兼容 M5-07 历史请求的可选生成人标识；不参与鉴权，受保护接口的操作人只取自已校验的统一会话",
    )
    department_scope: str | None = Field(
        default=None,
        max_length=128,
        description="数据范围（sys_organization.org_name）；管理员不传表示全公司，经理只能本部门",
    )
    template_config: TemplateConfig | None = Field(
        default=None,
        description="可选模板配置：title / subtitle / footer",
    )


class RerunReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_config: TemplateConfig | None = Field(default=None)


class ReportPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_type: Literal[
        "customer_ops",
        "daily_summary",
        "weekly_summary",
        "psych_weekly",
        "complaint_weekly",
    ] = "daily_summary"
    report_date: date = Field(..., description="报告统计日期（YYYY-MM-DD）")
    department_scope: str | None = Field(
        default=None,
        max_length=128,
        description="数据范围（sys_organization.org_name）；当前 daily_summary 仅支持全公司（不传）",
    )
    template_config: TemplateConfig | None = Field(default=None)


class AIReportDraftRequest(BaseModel):
    """四份通用报告的 AI 草稿请求；身份、口径和上游配置均由服务端决定。"""

    model_config = ConfigDict(extra="forbid")

    report_type: Literal[
        "customer_ops",
        "daily_summary",
        "weekly_summary",
        "complaint_weekly",
    ]
    report_date: date = Field(..., description="报告观察日（YYYY-MM-DD）")


class DailyReportSaveRequest(BaseModel):
    """员工本人日报的草稿/确认提交载荷；身份与状态只由服务端决定。"""

    model_config = ConfigDict(extra="forbid")

    raw_text: StrictStr | None = Field(
        default=None,
        max_length=4000,
        description="单框日报原文；与旧版三栏互斥。可含任意段落与换行，由服务端按原文保存",
    )
    structured_sections: dict | None = Field(
        default=None,
        description="可选：用户明确采用的 AI 整理建议（五类字符串数组），仅与 raw_text 一并提交；原文保持不变",
    )
    content: StrictStr = Field(
        default="", max_length=4000, description="旧版三栏：今日完成的工作，每行一项"
    )
    risks: StrictStr = Field(
        default="", max_length=4000, description="问题与风险，每行一项；没有可留空"
    )
    next_plan: StrictStr = Field(
        default="", max_length=4000, description="明日计划，每行一项；没有可留空"
    )
    expected_update_time: StrictStr | None = Field(
        default=None, max_length=128, description="编辑已有记录时必填；取自最近一次保存返回的不透明 update_time 修订值"
    )


class DailyReportWithdrawRequest(BaseModel):
    """仅本人撤回今天已提交日报；必须带上次读到的修订令牌。"""

    model_config = ConfigDict(extra="forbid")

    expected_update_time: StrictStr = Field(
        ..., min_length=1, max_length=128, description="已提交日报的当前修订令牌"
    )


class OnboardingChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: StrictStr = Field(..., min_length=1, max_length=1000, description="希望向入职指引询问的问题")


class ScheduleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_type: Literal[
        "customer_ops",
        "daily_summary",
        "weekly_summary",
        "psych_weekly",
        "complaint_weekly",
    ]
    schedule_name: str | None = Field(default=None, max_length=128)
    schedule_cron: str = Field(..., min_length=1, max_length=64)
    recipients: list[StrictInt] = Field(..., min_length=1, max_length=100)
    status: Literal[0, 1] = 1
    template_config: TemplateConfig | None = Field(default=None)
    department_scope: str | None = Field(default=None, max_length=128)

    @field_validator("schedule_cron")
    @classmethod
    def _strip_cron(cls, value: str) -> str:
        return value.strip()

    @field_validator("status", mode="before")
    @classmethod
    def _status_strict_bool(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("status 必须为整数 0（停用）或 1（启用）")
        return value

    @field_validator("recipients")
    @classmethod
    def _recipients_positive(cls, value: list[StrictInt]) -> list[StrictInt]:
        if any(item <= 0 for item in value):
            raise ValueError("recipients 必须为正整数 sys_user.id")
        return value


class ScheduleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_type: Literal[
        "customer_ops",
        "daily_summary",
        "weekly_summary",
        "psych_weekly",
        "complaint_weekly",
    ] | None = None
    schedule_name: str | None = Field(default=None, max_length=128)
    schedule_cron: str | None = Field(default=None, min_length=1, max_length=64)
    recipients: list[StrictInt] | None = Field(default=None, min_length=1, max_length=100)
    status: Literal[0, 1] | None = None
    template_config: TemplateConfig | None = Field(default=None)
    department_scope: str | None = Field(default=None, max_length=128)

    @field_validator("schedule_cron")
    @classmethod
    def _strip_cron(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @field_validator("status", mode="before")
    @classmethod
    def _status_strict_bool(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("status 必须为整数 0（停用）或 1（启用）")
        return value

    @field_validator("recipients")
    @classmethod
    def _recipients_positive(cls, value: list[StrictInt] | None) -> list[StrictInt] | None:
        if value is not None and any(item <= 0 for item in value):
            raise ValueError("recipients 必须为正整数 sys_user.id")
        return value
