from backend.lvqing_service.models import LegacyProjectTags
from backend.lvqing_service.services.intent_service import classify
import pytest


@pytest.mark.parametrize("encoding", ["utf-8", "gb18030"])
def test_legacy_tags_decode(encoding):
    assert LegacyProjectTags().process_result_value('["新加坡"]'.encode(encoding), None) == ["新加坡"]


@pytest.mark.parametrize("query", ["新加坡本科申请要求", "新加坡本科申请要求是什么？"])
def test_application_requirements_route(query):
    assert classify(query)["primary"] == "policy_query"


def test_explicit_knowledge_category_search(client):
    r = client.get("/api/lvqing/knowledge/search", params={"query": "公司信息", "min_score": 0})
    assert r.status_code == 200


def test_company_address_excludes_policy_noise(client, app):
    from test_knowledge import _knowledge_row

    with app.state.database.session() as db:
        db.add(_knowledge_row(app, category="policy", title="公司地址",
                              content="公司地址不是留学申请政策。", source_file="test/policy.txt"))
        db.commit()
    result = client.get("/api/lvqing/knowledge/search",
                        params={"query": "公司地址", "min_score": 0}).json()["data"]
    assert result["hits"] == []
