"""项目查询/推荐、活动报名测试。"""
from __future__ import annotations

from backend.lvqing_service.models import CourseProject, EventLecture
from conftest import seed_business_data


def test_projects_list_and_recommend(client, app):
    seed_business_data(app)
    r = client.get("/api/lvqing/projects")
    projects = r.json()["data"]["projects"]
    assert len(projects) == 2

    r = client.get("/api/lvqing/projects", params={"keyword": "新加坡"})
    assert len(r.json()["data"]["projects"]) == 1
    assert "新加坡" in r.json()["data"]["projects"][0]["project_name"]

    r = client.post(
        "/api/lvqing/recommend",
        json={"education": "高中", "country": "新加坡", "budget_max": 100000},
    )
    data = r.json()["data"]
    assert data["recommendations"]
    assert data["slots"]["country"] == "新加坡"
    first = data["recommendations"][0]
    assert "新加坡" in first["project_name"]
    assert first["reasons"]
    assert data["disclaimer"]
    assert data["lead_prompt"]


def test_recommend_missing_slots(client, app):
    seed_business_data(app)
    r = client.post("/api/lvqing/recommend", json={})
    assert r.json()["code"] == 0
    data = r.json()["data"]
    assert data["need_more_info"] is True
    assert data["missing"] == ["education", "country"]
    assert "学历" in data["question"]
    assert "国家" in data["question"]
    assert data["recommendations"] == []


def test_recommendation_only_claims_timeline_match_with_project_evidence(client, app):
    seed_business_data(app)
    request = {
        "education": "高中",
        "country": "新加坡",
        "timeline": "2027年秋季",
    }

    without_schedule = client.post("/api/lvqing/recommend", json=request).json()["data"]
    item = without_schedule["recommendations"][0]
    assert not any("相关时间安排" in reason for reason in item["reasons"])
    assert any("未注明与「2027年秋季」匹配" in risk for risk in item["risks"])

    db = app.state.database.session()
    try:
        project = (
            db.query(CourseProject)
            .filter(CourseProject.project_name == "新加坡国际本科直通车计划")
            .one()
        )
        project.description += " 项目计划于2027年秋季开学。"
        db.commit()
    finally:
        db.close()

    with_schedule = client.post("/api/lvqing/recommend", json=request).json()["data"]
    item = with_schedule["recommendations"][0]
    assert any("项目资料注明「2027年秋季」相关时间安排" in reason for reason in item["reasons"])
    assert not any("未注明与「2027年秋季」匹配" in risk for risk in item["risks"])


def test_recommendation_flags_project_with_unknown_price_for_budget_check(client, app):
    seed_business_data(app)
    db = app.state.database.session()
    try:
        db.add(
            CourseProject(
                project_name="新加坡高中升学咨询项目",
                category="国际本科",
                description="面向高中毕业生的新加坡升学规划。",
                target_audience="高中",
                price=None,
                duration="待确认",
                tags=["新加坡", "高中"],
                status=1,
            )
        )
        db.commit()
    finally:
        db.close()

    result = client.post(
        "/api/lvqing/recommend",
        json={"education": "高中", "country": "新加坡", "budget_max": 100000},
    ).json()["data"]
    unknown_price = next(item for item in result["recommendations"] if item["price"] is None)
    assert any("未标明总费用" in risk for risk in unknown_price["risks"])


def test_recommendation_uses_major_when_project_data_supports_it(client, app):
    seed_business_data(app)
    db = app.state.database.session()
    try:
        project = (
            db.query(CourseProject)
            .filter(CourseProject.project_name == "新加坡国际本科直通车计划")
            .one()
        )
        project.description += " 可衔接计算机专业方向。"
        db.commit()
    finally:
        db.close()

    result = client.post(
        "/api/lvqing/recommend",
        json={"education": "高中", "country": "新加坡", "major": "计算机"},
    ).json()["data"]
    item = result["recommendations"][0]
    assert any("专业方向「计算机」相关" in reason for reason in item["reasons"])


def test_recommendation_applies_country_alias_and_budget_as_hard_filters(client, app):
    seed_business_data(app)
    australia = client.post(
        "/api/lvqing/recommend",
        json={"education": "本科", "country": "澳洲", "budget_max": 100000},
    ).json()["data"]
    assert australia["slots"]["country"] == "澳洲"
    assert all("新加坡" not in item["project_name"] for item in australia["recommendations"])

    over_budget = client.post(
        "/api/lvqing/recommend",
        json={"education": "高中", "country": "新加坡", "budget_max": 50000},
    ).json()["data"]
    assert over_budget["recommendations"] == []


def test_project_not_found(client):
    r = client.get("/api/lvqing/projects/99999")
    assert r.status_code == 404
    assert r.json()["code"] == 4041


def test_inactive_project_is_hidden_from_detail(client, app):
    seed_business_data(app)
    db = app.state.database.session()
    try:
        project = db.query(CourseProject).first()
        project.status = 0
        project_id = project.id
        db.commit()
    finally:
        db.close()

    response = client.get(f"/api/lvqing/projects/{project_id}")
    assert response.status_code == 404
    assert response.json()["code"] == 4041


def test_events_list_register_cancel_and_mask(client, app):
    seed_business_data(app)
    r = client.get("/api/lvqing/events")
    events = r.json()["data"]["events"]
    assert len(events) == 1
    event_id = events[0]["id"]

    r = client.post(
        f"/api/lvqing/events/{event_id}/register",
        json={"customer_name": "张三", "contact_info": "13812345678"},
    )
    body = r.json()
    assert body["code"] == 0
    reg = body["data"]
    assert reg["status"] == "registered"
    reg_id = reg["registration"]["id"]
    assert "13812345678" not in str(reg)
    assert reg["event"]["current_participants"] == 1

    # 重复报名被拒绝
    r = client.post(
        f"/api/lvqing/events/{event_id}/register",
        json={"customer_name": "张三", "contact_info": "13812345678"},
    )
    assert r.status_code == 409
    assert r.json()["code"] != 0

    # 我的报名（脱敏）
    r = client.get("/api/lvqing/registrations", params={"contact_info": "13812345678"})
    rows = r.json()["data"]["registrations"]
    assert len(rows) == 1

    # 取消
    r = client.post(
        f"/api/lvqing/events/registrations/{reg_id}/cancel",
        json={"contact_info": "13812345678"},
    )
    assert r.json()["code"] == 0
    assert r.json()["data"]["registration"]["status"] == "cancelled"


def test_full_event_waitlist_is_promoted_after_cancellation(client, app):
    seed_business_data(app)
    db = app.state.database.session()
    try:
        event = db.query(EventLecture).first()
        event.max_participants = 1
        db.commit()
        event_id = event.id
    finally:
        db.close()

    first = client.post(
        f"/api/lvqing/events/{event_id}/register",
        json={"customer_name": "张三", "contact_info": "13812345678"},
    ).json()["data"]
    second = client.post(
        f"/api/lvqing/events/{event_id}/register",
        json={"customer_name": "李四", "contact_info": "13912345678"},
    ).json()["data"]
    assert first["status"] == "registered"
    assert second["status"] == "waitlisted"
    assert second["waitlist_position"] == 1

    cancelled = client.post(
        f"/api/lvqing/events/registrations/{first['registration']['id']}/cancel",
        json={"contact_info": "13812345678"},
    ).json()["data"]
    assert cancelled["promoted"]["customer_name"] == "李四"
    assert cancelled["promoted"]["status"] == "registered"
    assert cancelled["event"]["current_participants"] == 1


def test_event_register_validation(client, app):
    seed_business_data(app)
    r = client.post(
        "/api/lvqing/events/1/register",
        json={"customer_name": "A", "contact_info": "123"},
    )
    assert r.status_code == 400
    assert r.json()["code"] != 0

    r = client.post(
        "/api/lvqing/events/99999/register",
        json={"customer_name": "张三", "contact_info": "13812345678"},
    )
    assert r.status_code == 404
    assert r.json()["code"] == 4040
