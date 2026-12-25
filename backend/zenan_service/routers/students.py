"""学生中心聚合路由：学生详情、快速录入抽取（二次确认走写操作网关）。"""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Query, Request, UploadFile

from backend.zenan_service.auth import bind_identity
from backend.zenan_service.errors import ValidationFailed
from backend.zenan_service.routers.sources import _read_upload
from backend.zenan_service.schemas.students import (
    QuickIntakeTextRequest,
    StudentChatRequest,
)
from backend.zenan_service.services.pool_service import PoolService
from backend.zenan_service.services.student_service import StudentService

router = APIRouter(prefix="/api/zenan/students", tags=["students"])


def _ok(data):
    return {"code": 0, "message": "ok", "data": data}


def _service(request: Request) -> StudentService:
    return request.app.state.student_service


@router.get("/meta")
def student_meta(request: Request):
    """字段分组/字段标签/学历枚举等表单元信息。"""
    return _ok(_service(request).meta())


@router.get("")
def list_students(
    request: Request,
    operator_id: int | None = Query(None),
    operator_role: str | None = Query(None),
    keyword: str = Query(""),
    level: str = Query(""),
    claim: str = Query(""),
    limit: int = Query(200, ge=1, le=200),
):
    """学生列表：潜在画像（星图/列表）+ 可见正式学员。"""
    operator_id, operator_role = bind_identity(
        getattr(request.state, "actor", None),
        operator_id,
        operator_role,
        default_role="employee",
    )
    PoolService.ensure_staff_role(operator_role)
    data = _service(request).roster(
        operator_id=operator_id,
        operator_role=operator_role,
        keyword=keyword,
        level=level,
        claim=claim,
        limit=limit,
    )
    return _ok(data)


@router.get("/{subject_type}/{subject_id}")
def get_student(
    subject_type: str,
    subject_id: int,
    request: Request,
    operator_id: int | None = Query(None),
    operator_role: str | None = Query(None),
):
    """学生档案聚合：基础信息 + 级别/认领 + 画像字段 + 维度 + 产品推荐。"""
    operator_id, operator_role = bind_identity(
        getattr(request.state, "actor", None),
        operator_id,
        operator_role,
        default_role="employee",
    )
    PoolService.ensure_staff_role(operator_role)
    data = _service(request).get_student(
        subject_type,
        subject_id,
        operator_id=operator_id,
        operator_role=operator_role,
    )
    return _ok(data)


@router.post("/{subject_type}/{subject_id}/chat")
def chat_student(
    subject_type: str,
    subject_id: int,
    body: StudentChatRequest,
    request: Request,
):
    """紫南辅导员对话：基于当前学生档案与推荐结果回答。"""
    operator_id, operator_role = bind_identity(
        getattr(request.state, "actor", None),
        body.operator_id,
        body.operator_role,
        default_role="employee",
    )
    PoolService.ensure_staff_role(operator_role)
    data = _service(request).chat(
        subject_type,
        subject_id,
        message=body.message,
        history=[h.model_dump() for h in body.history],
        operator_id=operator_id,
        operator_role=operator_role,
    )
    return _ok(data)


@router.post("/quick-intake/text")
def quick_intake_text(body: QuickIntakeTextRequest, request: Request):
    """快速录入文本（咨询记录/简历文本）：抽取为草稿返回前端确认，暂不写画像。"""
    operator_id, operator_role = bind_identity(
        getattr(request.state, "actor", None),
        body.operator_id,
        body.operator_role,
        default_role="employee",
    )
    PoolService.ensure_staff_role(operator_role)
    data = _service(request).quick_intake_text(
        body.content,
        operator_id=operator_id,
        operator_role=operator_role,
        source_channel=body.source_channel,
    )
    return _ok(data)


@router.post("/quick-intake/file")
async def quick_intake_file(
    request: Request,
    file: UploadFile = File(..., description="txt / md / docx / pdf 简历或咨询记录"),
    source_channel: str | None = Form(None),
    operator_id: str | None = Form(None),
    operator_role: str | None = Form(None),
):
    """快速录入文件（txt/md/docx/pdf）：抽取为草稿返回前端确认，暂不写画像。"""
    operator_id, operator_role = bind_identity(
        getattr(request.state, "actor", None),
        operator_id,
        operator_role,
        default_role="employee",
    )
    PoolService.ensure_staff_role(operator_role)
    content = _read_upload(file, request.app.state.settings.max_upload_bytes)
    data = _service(request).quick_intake_file(
        content,
        file.filename,
        operator_id=operator_id,
        operator_role=operator_role,
        source_channel=source_channel,
    )
    return _ok(data)
