"""日报分层管理、企业助手组织查询与只读管理摘要的请求模型。"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr


class OrgQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: StrictStr = Field(..., min_length=1, max_length=500, description="组织/部门/负责人查询问题")


class ManagementSummaryRequest(BaseModel):
    """只选择对象与日期；身份、范围、权威数据与工作流输入全部由后端生成。"""

    model_config = ConfigDict(extra="forbid")

    report_date: date = Field(..., description="单个自然日 YYYY-MM-DD")
    target_type: Literal["employee", "department", "company"]
    target_id: StrictInt | None = Field(default=None, ge=1)
