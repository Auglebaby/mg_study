"""M1-01 多格式输入路由：文本/语音/文档/表格/导入 record/模板下载。"""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.responses import Response

from backend.zenan_service.schemas.sources import (
    ImportRecordRequest,
    SourceEnvelope,
    SourceListEnvelope,
    TextInputRequest,
    VoiceResponse,
)
from backend.zenan_service.services.parsers import (
    ParseError,
    template_csv_bytes,
    template_xlsx_bytes,
)
from backend.zenan_service.errors import ValidationFailed

router = APIRouter(prefix="/api/zenan/sources", tags=["sources"])


def _read_upload(file: UploadFile, max_bytes: int) -> bytes:
    content = file.file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise ValidationFailed(f"文件超过大小上限（{max(1, max_bytes // (1024 * 1024))}MB）")
    return content


def _auto_extract(request, data: dict, operator_id: str | None) -> dict:
    """输入落库成功后（默认开启）同步跑规则+LLM 抽取，并把结果写回 parse_result['extraction']。

    抽取失败不影响已落库的 source，只在 parse_result['warnings'] 追加提示。
    """
    if not data or data.get("parse_status") != "success" or not data.get("id"):
        return data
    source_service = request.app.state.source_service
    extraction_service = request.app.state.extraction_service
    sid = data["id"]
    try:
        _, text, segments, record = source_service.get_source_row_data(sid)
        extraction = extraction_service.extract(text, segments=segments, record=record, operator_id=operator_id)
        source_service.save_extraction(sid, extraction)
    except Exception as exc:  # noqa: BLE001 抽取为增强能力，失败不推翻已成功的输入落库
        result = dict(data.get("parse_result") or {})
        warnings = list(result.get("warnings") or [])
        warnings.append(f"同步抽取失败：{str(exc)[:200]}")
        result["warnings"] = warnings
        data["parse_result"] = result
        return data
    result = dict(data.get("parse_result") or {})
    result["extraction"] = extraction
    data["parse_result"] = result
    return data


@router.post("/text", response_model=SourceEnvelope)
def input_text(payload: TextInputRequest, request: Request):
    service = request.app.state.source_service
    data = service.ingest_text(
        payload.content,
        source_type=payload.source_type,
        operator_id=payload.operator_id,
    )
    if payload.auto_extract:
        data = _auto_extract(request, data, payload.operator_id)
    return {"code": 0, "message": "ok", "data": data}


@router.post("/voice", response_model=VoiceResponse)
def input_voice(
    request: Request,
    file: UploadFile = File(...),
    operator_id: str | None = Form(None),
    auto_extract: bool = Form(True),
):
    service = request.app.state.source_service
    settings = request.app.state.settings
    content = _read_upload(file, settings.max_audio_bytes)
    data = service.ingest_voice(content, file.filename, operator_id=operator_id)
    if auto_extract:
        data = _auto_extract(request, data, operator_id)
    return {"code": 0, "message": "ok", "data": data}


@router.post("/file")
def input_file(
    request: Request,
    file: UploadFile = File(...),
    operator_id: str | None = Form(None),
    auto_extract: bool = Form(True),
):
    """上传 txt/md/docx/pdf 返回单条 source；上传 xlsx/csv 每行落一条 source 返回 items。"""
    service = request.app.state.source_service
    settings = request.app.state.settings
    content = _read_upload(file, settings.max_upload_bytes)
    name = (file.filename or "").lower()
    if name.endswith(".xlsx") or name.endswith(".csv"):
        data = service.ingest_spreadsheet(content, file.filename, operator_id=operator_id)
        return {"code": 0, "message": "ok", "data": data}
    data = service.ingest_document(content, file.filename, operator_id=operator_id)
    if auto_extract:
        data = _auto_extract(request, data, operator_id)
    return {"code": 0, "message": "ok", "data": data}


@router.post("/import", response_model=SourceEnvelope)
def input_import(payload: ImportRecordRequest, request: Request):
    service = request.app.state.source_service
    data = service.ingest_import_row(payload.record, operator_id=payload.operator_id)
    if payload.auto_extract:
        data = _auto_extract(request, data, payload.operator_id)
    return {"code": 0, "message": "ok", "data": data}


@router.get("", response_model=SourceListEnvelope)
def list_sources(
    request: Request,
    operator_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
):
    service = request.app.state.source_service
    data = service.list_sources(operator_id=operator_id, limit=limit)
    return {"code": 0, "message": "ok", "data": data}


@router.get("/templates/profile.csv")
def template_csv():
    content = template_csv_bytes()
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="profile_import_template.csv"'},
    )


@router.get("/templates/profile.xlsx")
def template_xlsx():
    content = template_xlsx_bytes()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="profile_import_template.xlsx"'},
    )


@router.get("/{source_id}", response_model=SourceEnvelope)
def get_source(source_id: str, request: Request):
    service = request.app.state.source_service
    data = service.get_source(source_id)
    return {"code": 0, "message": "ok", "data": data}
