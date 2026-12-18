"""HTTP endpoint for the shared model invocation contract."""

from fastapi import APIRouter, Depends

from config import get_dify_settings
from schemas.llm import LlmInvokeRequest, LlmInvokeResponse
from services.llm_service import ModelCallError, ModelService


router = APIRouter(prefix="/api/lvqing/llm", tags=["llm"])


def get_model_service() -> ModelService:
    try:
        settings = get_dify_settings()
    except ValueError as exc:
        raise ModelCallError("模型配置错误", http_status=503) from exc
    return ModelService(settings)


@router.post("/invoke", response_model=LlmInvokeResponse)
async def invoke_model(
    request: LlmInvokeRequest,
    service: ModelService = Depends(get_model_service),
) -> LlmInvokeResponse:
    return LlmInvokeResponse(data=await service.invoke(request))
