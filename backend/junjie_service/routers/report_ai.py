"""M5-01/02/03/05 AI 草稿入口；身份仅取统一会话，密钥仅由服务端配置。"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from common import ok
from config import Settings
from deps import get_settings
from schemas.report import AIReportDraftRequest
from routers.report import get_report_actor
from services.report_ai import generate_ai_report_draft
from services.report_permissions import Actor

router = APIRouter(prefix="/report", tags=["M5 通用报告 AI 草稿"])


@router.post("/ai-drafts", summary="调用已发布 Dify 工作流并保存经独立审计放行的非正式 AI 草稿")
def create_ai_draft(
    payload: AIReportDraftRequest,
    actor: Actor = Depends(get_report_actor),
    settings: Settings = Depends(get_settings),
):
    return ok(
        generate_ai_report_draft(
            settings,
            actor,
            report_type=payload.report_type,
            report_date=payload.report_date,
        )
    )
