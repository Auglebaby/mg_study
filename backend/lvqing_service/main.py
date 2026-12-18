"""Entry point for Lvqing's FastAPI service (port 8003)."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from routers.llm_router import router as llm_router
from services.llm_service import ModelCallError


app = FastAPI(title="Lvqing Service")
app.include_router(llm_router)


@app.exception_handler(ModelCallError)
async def model_error_handler(request: Request, exc: ModelCallError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.http_status,
        content={"code": 5000, "message": str(exc), "data": None},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"code": 4001, "message": "请求参数不正确", "data": None},
    )


@app.get("/health")
async def health() -> dict[str, object]:
    return {"code": 0, "message": "ok", "data": {"service": "lvqing_service"}}
