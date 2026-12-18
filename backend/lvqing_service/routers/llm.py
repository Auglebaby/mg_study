"""模型接入与场景配置路由（M0-06）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..deps import get_db, ok
from ..errors import AppError
from ..schemas import LlmInvokeRequest, LlmModelUpdateRequest, SceneUpdateRequest
from ..services.llm_service import SCENES

router = APIRouter(prefix="/api/lvqing/llm", tags=["模型接入"])

SCENE_ALIASES = {
    "customer_service": "chat",
    "customer_agent": "chat",
    "knowledge": "faq",
    "knowledge_qa": "faq",
    "recommendation": "recommend",
    "recommend": "recommend",
    "summary": "summary",
    "handoff": "handoff",
    "intent": "intent",
    "faq": "faq",
    "chat": "chat",
}


def _normalize_scene(scene: str) -> str:
    value = (scene or "chat").strip().lower()
    if value in SCENE_ALIASES:
        return SCENE_ALIASES[value]
    return value if value in SCENES else "chat"


@router.post("/invoke")
def llm_invoke(req: LlmInvokeRequest, request: Request, db: Session = Depends(get_db)):
    llm = request.app.state.llm
    messages = list(req.messages or [])
    if req.prompt:
        messages.append({"role": "user", "content": req.prompt})
    if not messages:
        raise AppError("prompt 或 messages 至少提供一个", code=4001)
    scene = _normalize_scene(req.scene)
    res = llm.invoke(db, scene, messages, allow_fallback=req.allow_fallback)
    data = dict(res)
    data["reply"] = res.get("content", "")
    data["scene"] = scene
    return ok(data)


@router.get("/models")
def list_models(request: Request, db: Session = Depends(get_db)):
    return ok(request.app.state.llm.list_models(db))


@router.get("/models/health")
def models_health(request: Request, db: Session = Depends(get_db)):
    return ok(request.app.state.llm.health(db))


@router.put("/models/{model_code}")
def update_model(
    model_code: str,
    req: LlmModelUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    llm = request.app.state.llm
    row = llm.update_model(db, model_code, req.model_dump(exclude_none=True))
    if row is None:
        raise AppError("模型不存在", code=4040, http_status=404)
    item = next(
        (m for m in llm.list_models(db) if m.get("model_code") == model_code), None
    )
    return ok(item)


@router.post("/models/{model_code}/reset")
def reset_model(model_code: str, request: Request, db: Session = Depends(get_db)):
    llm = request.app.state.llm
    row = llm.get_model(db, model_code)
    if row is None:
        raise AppError("模型不存在", code=4040, http_status=404)
    row.status = 1
    row.fail_count = 0
    db.commit()
    llm._runtime.pop(model_code, None)
    item = next(
        (m for m in llm.list_models(db) if m.get("model_code") == model_code), None
    )
    return ok(item)


@router.get("/scenes")
def list_scenes(request: Request):
    return ok(request.app.state.llm.scene_config())


@router.put("/scenes/{scene}")
def update_scene(scene: str, req: SceneUpdateRequest, request: Request):
    updated = request.app.state.llm.update_scene(
        scene, req.model_dump(exclude_none=True)
    )
    if updated is None:
        raise AppError("场景不存在", code=4040, http_status=404)
    return ok(updated)
