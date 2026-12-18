"""意图识别与配置路由（M2-04）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..deps import get_db, ok
from ..models import IntentConfig
from ..schemas import IntentClassifyRequest
from ..services.config_seed import list_special_intents, seed_intent_configs
from ..services.intent_service import CUSTOMER_INTENTS, classify

router = APIRouter(prefix="/api/lvqing", tags=["意图识别"])


@router.post("/intent/classify")
def classify_intent(req: IntentClassifyRequest, request: Request):
    return ok(classify(req.text, req.context))


@router.get("/intents")
def list_intents(request: Request, db: Session = Depends(get_db)):
    seed_intent_configs(db)
    rows = (
        db.query(IntentConfig)
        .filter(IntentConfig.scene == "customer_service")
        .order_by(IntentConfig.id.asc())
        .all()
    )
    out = [
        {
            "id": r.id,
            "intent_code": r.intent_code,
            "intent_name": r.intent_name,
            "scene": r.scene,
            "system_prompt": r.system_prompt,
            "routing_rule": r.routing_rule,
            "status": r.status,
        }
        for r in rows
    ]
    return ok(
        {
            "intents": out,
            "special_intents": list_special_intents(),
            "scene_intents": CUSTOMER_INTENTS,
        }
    )
