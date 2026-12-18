"""初始化客服意图配置（intent_config）。"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import IntentConfig
from .intent_service import CUSTOMER_INTENTS, INTENT_KEYWORDS, SPECIAL_INTENTS


def seed_intent_configs(db: Session) -> int:
    existing = {
        (row.intent_code, row.scene)
        for row in db.query(IntentConfig).filter(IntentConfig.scene == "customer_service").all()
    }
    added = 0
    for code, name in CUSTOMER_INTENTS.items():
        if (code, "customer_service") in existing:
            continue
        db.add(
            IntentConfig(
                intent_code=code,
                intent_name=name,
                scene="customer_service",
                system_prompt=(
                    f"当前用户意图：{name}。请用亲切、准确的中文回答；"
                    "涉及政策、费用、录取、签证时以知识库资料为准，不夸大承诺，必要时引导转人工顾问。"
                ),
                routing_rule={"keywords": INTENT_KEYWORDS.get(code, [])},
                status=1,
            )
        )
        added += 1
    if added:
        db.commit()
    return added


def list_special_intents() -> dict:
    return dict(SPECIAL_INTENTS)
