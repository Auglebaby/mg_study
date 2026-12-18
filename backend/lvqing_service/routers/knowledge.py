"""知识库路由（M2-01/05）。"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..deps import get_db, ok
from ..schemas import KnowledgeAnswerRequest, KnowledgeIngestRequest
from ..utils import mask_text

router = APIRouter(prefix="/api/lvqing/knowledge", tags=["知识库"])


@router.post("/ingest")
def ingest(
    req: KnowledgeIngestRequest, request: Request, db: Session = Depends(get_db)
):
    result = request.app.state.knowledge.ingest(
        db,
        keys=req.keys,
        version=req.version,
        effective_date=req.effective_date,
        with_embedding=req.with_embedding,
    )
    return ok(result)


@router.post("/reindex")
def reindex(request: Request, db: Session = Depends(get_db)):
    return ok(request.app.state.knowledge.reindex(db))


@router.get("/stats")
def stats(request: Request, db: Session = Depends(get_db)):
    return ok(request.app.state.knowledge.stats(db))


@router.get("/manifest")
def manifest(request: Request):
    return ok(request.app.state.knowledge.manifest_public())


@router.get("/search")
def search(
    request: Request,
    query: str = Query(..., min_length=1),
    top_k: int = Query(default=5, ge=1, le=20),
    category: Optional[str] = Query(default=None),
    min_score: Optional[float] = Query(default=None, ge=0, le=1),
    db: Session = Depends(get_db),
):
    hits = request.app.state.knowledge.search(
        db, query, top_k=top_k, category=category, min_score=min_score
    )
    return ok({"query": query, "hits": hits, "total": len(hits)})


@router.post("/answer")
def answer(
    req: KnowledgeAnswerRequest, request: Request, db: Session = Depends(get_db)
):
    result = request.app.state.knowledge.answer(
        db, req.query, top_k=req.top_k, min_score=req.min_score
    )
    if result.get("answer"):
        result["answer"] = mask_text(result["answer"])
    return ok(result)
