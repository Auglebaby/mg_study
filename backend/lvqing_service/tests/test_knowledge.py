"""知识库入库、检索、问答测试。"""
from __future__ import annotations

import pytest

from backend.lvqing_service.models import KnowledgeBase
from backend.lvqing_service.services.embedding import serialize_vector

INGEST_KEYS = [
    "docs/公司信息/企业信息.docx",
    "docs/公司信息/问答对文本版.txt",
]


def test_embedding_warmup_failure_is_visible_in_health_state(app, monkeypatch):
    def fail_query(_text):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(app.state.knowledge, "_embed_query", fail_query)
    with pytest.raises(RuntimeError):
        app.state.knowledge.warmup_embedding()

    status = app.state.knowledge.embedding_status()
    assert status["ready"] is False
    assert status["error"] == "RuntimeError"


def test_knowledge_ingest_search_answer(client):
    r = client.post(
        "/api/lvqing/knowledge/ingest",
        json={"keys": INGEST_KEYS, "version": "v1", "effective_date": "2026-12-15"},
    )
    body = r.json()
    assert body["code"] == 0
    result = body["data"]
    assert result["ingested_chunks"] > 0
    assert result["ingested_documents"] >= 1

    stats = client.get("/api/lvqing/knowledge/stats").json()["data"]
    assert stats["total_chunks"] > 0
    assert stats["by_category"]

    manifest = client.get("/api/lvqing/knowledge/manifest").json()["data"]
    assert manifest["documents"]

    r = client.get("/api/lvqing/knowledge/search", params={"query": "公司地址", "top_k": 3})
    hits = r.json()["data"]["hits"]
    assert hits
    assert any("地址" in h["content"] for h in hits)

    r = client.post("/api/lvqing/knowledge/answer", json={"query": "公司的地址是什么？"})
    answer = r.json()["data"]
    assert answer["found"] is True
    assert answer["answer"]
    assert answer["citations"]
    # citations 不下发原文
    assert all("content" not in c for c in answer["citations"])


def test_knowledge_search_no_hit(client):
    r = client.get(
        "/api/lvqing/knowledge/search",
        params={"query": "zzqqxx不存在的词汇组合", "min_score": 0.95},
    )
    assert r.json()["data"]["hits"] == []


def _knowledge_row(
    app, *, category, title, content, source_file, status=1, with_vector=True
):
    vector = None
    if with_vector:
        vector = serialize_vector(
            app.state.knowledge._embed_document(f"{title}\n{content}"),
            app.state.knowledge.embedding_model_id,
        )
    return KnowledgeBase(
        category=category,
        title=title,
        content=content,
        source_file=source_file,
        chunk_index=0,
        embedding_vector=vector,
        status=status,
    )


def test_knowledge_read_only_stats_separates_usable_empty_and_missing_vector(
    client, app
):
    db = app.state.database.session()
    try:
        db.add_all(
            [
                _knowledge_row(
                    app,
                    category="company_info",
                    title="企业联系信息",
                    content="公司地址在广州。",
                    source_file="test/company.txt",
                ),
                _knowledge_row(
                    app,
                    category="faq",
                    title="工作时间",
                    content="人工客服工作日提供服务。",
                    source_file="test/faq.txt",
                    with_vector=False,
                ),
                _knowledge_row(
                    app,
                    category="faq",
                    title="",
                    content="",
                    source_file="test/empty.txt",
                    with_vector=False,
                ),
                _knowledge_row(
                    app,
                    category="company_info",
                    title="已下架条目",
                    content="不计入有效统计。",
                    source_file="test/inactive.txt",
                    status=0,
                ),
            ]
        )
        db.commit()
    finally:
        db.close()

    response = client.get("/api/lvqing/knowledge/stats")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["total_chunks"] == 3
    assert data["usable_chunks"] == 2
    assert data["ignored_empty_chunks"] == 1
    assert data["missing_embedding"] == 1
    assert data["by_category"] == {"company_info": 1, "faq": 1}


def test_knowledge_read_only_search_ranks_matching_source_first(client, app):
    db = app.state.database.session()
    try:
        db.add_all(
            [
                _knowledge_row(
                    app,
                    category="company_info",
                    title="企业信息 · 公司地址",
                    content="公司地址：广州市越秀区高教大厦二楼。",
                    source_file="test/company.txt",
                ),
                _knowledge_row(
                    app,
                    category="company_info",
                    title="业务介绍",
                    content="公司提供国际教育和留学咨询服务。",
                    source_file="test/business.txt",
                ),
                _knowledge_row(
                    app,
                    category="company_info",
                    title="已下架旧地址",
                    content="公司地址：旧地址。",
                    source_file="test/inactive.txt",
                    status=0,
                ),
            ]
        )
        db.commit()
    finally:
        db.close()

    response = client.get(
        "/api/lvqing/knowledge/search",
        params={"query": "公司地址", "top_k": 3, "min_score": 0},
    )
    assert response.status_code == 200
    hits = response.json()["data"]["hits"]
    assert hits
    assert hits[0]["source_file"] == "test/company.txt"
    assert "公司地址" in hits[0]["content"]
    assert all(hit["source_file"] != "test/inactive.txt" for hit in hits)


def test_policy_answer_filters_stale_threshold_and_preserves_citation_metadata(client, app):
    source_file = "docs/留学政策/新加坡留学政策指南.docx"
    db = app.state.database.session()
    try:
        db.add(
            _knowledge_row(
                app,
                category="policy",
                title="新加坡本科入学要求",
                content=(
                    "若高考成绩超过一本线100—150分则可申请。"
                    "英语成绩还应符合院校要求。"
                ),
                source_file=source_file,
            )
        )
        db.commit()
    finally:
        db.close()
    app.state.knowledge.save_manifest(
        {
            "documents": {
                source_file: {
                    "version": "m2-05-test-v2",
                    "effective_date": "未核验",
                }
            }
        }
    )

    response = client.post(
        "/api/lvqing/knowledge/answer",
        json={"query": "新加坡本科入学要求", "category": "policy", "min_score": 0},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["found"] is True
    assert "一本线" not in data["answer"]
    assert "100—150分" not in data["answer"]
    assert "目标院校、专业及申请年度的官方招生页面" in data["answer"]
    assert "英语成绩还应符合院校要求" in data["answer"]
    citation = data["citations"][0]
    assert citation["source_file"] == source_file
    assert citation["version"] == "m2-05-test-v2"
    assert citation["effective_date"] == "未核验"
    assert citation["updated_at"]


def test_knowledge_reindex_and_validation(client):
    client.post("/api/lvqing/knowledge/ingest", json={"keys": INGEST_KEYS})
    r = client.post("/api/lvqing/knowledge/reindex")
    assert r.json()["code"] == 0
    assert r.json()["data"]["reindexed"] >= 1

    r = client.post("/api/lvqing/knowledge/answer", json={"query": ""})
    assert r.status_code == 400
    assert r.json()["code"] == 4001


def test_knowledge_invalid_source_reports_error(client):
    response = client.post(
        "/api/lvqing/knowledge/ingest",
        json={"keys": ["docs/不存在的文档.docx"]},
    )
    assert response.status_code == 400
    assert response.json()["code"] == 4001


def test_knowledge_ignores_empty_seed_chunks(client, app):
    db = app.state.database.session()
    try:
        db.add(
            KnowledgeBase(
                category="company_info",
                title="",
                content="",
                source_file="docs/knowledge/company_info_01.docx",
                chunk_index=0,
                status=1,
            )
        )
        db.commit()
    finally:
        db.close()

    response = client.get(
        "/api/lvqing/knowledge/search",
        params={"query": "公司地址", "min_score": 0},
    )
    assert response.json()["data"]["hits"] == []
    stats = client.get("/api/lvqing/knowledge/stats").json()["data"]
    assert stats["usable_chunks"] == 0
    assert stats["ignored_empty_chunks"] == 1
    assert client.post("/api/lvqing/knowledge/reindex").json()["data"]["reindexed"] == 0
