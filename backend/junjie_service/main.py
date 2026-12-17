"""junjie_service — M0-04 操作审计与 AI 日志演示服务.

Run from this directory:
    python -m uvicorn main:app --host 127.0.0.1 --port 8005
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from common import CODE_INTERNAL, CODE_PARAM, fail, ok
from config import SERVICE_DIR, Settings, load_settings
from db import ping_database
from routers.audit import router as audit_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("junjie.main")

DEMO_DIR = Path(__file__).resolve().parent / "demo"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    app.state.settings = settings
    database_ok = ping_database(settings)
    logger.info(
        "junjie_service started | db=%s:%s/%s | db_ok=%s | mock=%s | external_audit=%s",
        settings.mysql_host,
        settings.mysql_port,
        settings.mysql_database,
        database_ok,
        settings.mock_base_services,
        settings.audit_interface_url or "not configured",
    )
    yield


app = FastAPI(
    title="教育服务系统 · junjie_service",
    description="M0-04 操作审计与 AI 日志：写前留痕、外部审计接口对接、日志详情/查询、人工改判。",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(audit_router, prefix="/api/junjie")

if DEMO_DIR.is_dir():
    app.mount("/demo", StaticFiles(directory=str(DEMO_DIR), html=True), name="demo")


@app.get("/", include_in_schema=False)
def demo_index():
    index_file = DEMO_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return ok({"service": "junjie_service", "module": "M0-04", "docs": "/docs"})


@app.get("/health", summary="服务与数据库健康检查")
def health(request: Request):
    settings: Settings = request.app.state.settings
    database_ok = ping_database(settings)
    data = {
        "service": "junjie_service",
        "module": "M0-04",
        "database": database_ok,
        "mock_base_services": settings.mock_base_services,
        "external_audit_configured": settings.audit_interface_configured,
        "external_audit_interface": settings.audit_interface_url or None,
        "external_audit_owner": "zenan_service · EX-01（审计审核 LLM）",
    }
    if database_ok:
        return ok(data)
    return JSONResponse(status_code=503, content=fail(CODE_INTERNAL, "数据库不可用", data))


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", []))
        errors.append({"field": location, "message": str(error.get("msg", "参数不合法"))})
    return JSONResponse(
        status_code=200,
        content=fail(CODE_PARAM, "参数校验失败", {"errors": errors}),
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        return JSONResponse(status_code=404, content=fail(CODE_PARAM, "接口不存在"))
    return JSONResponse(status_code=exc.status_code, content=fail(CODE_INTERNAL, str(exc.detail)))


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content=fail(CODE_INTERNAL, "服务内部错误"))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8005, reload=False)
