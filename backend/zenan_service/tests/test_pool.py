"""潜在客户池（potential.list/detail + potential.claim 写操作）测试。"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.zenan_service.config import Settings
from backend.zenan_service.main import create_app
from backend.zenan_service.models import (
    CrmLead,
    PotentialClaim,
    PotentialCustomerProfile,
    ProfileEvidence,
    SysUser,
)
from backend.zenan_service.services.audit_dify_client import AuditModelResult
from backend.zenan_service.services.audit_service import AuditService


class FakeAuditClient:
    def __init__(self, result: AuditModelResult | None = None):
        self.result = result or ok_result()
        self.calls = 0

    def evaluate(self, inputs: dict[str, str], timeout: float) -> AuditModelResult:
        self.calls += 1
        return self.result


def ok_result(**overrides) -> AuditModelResult:
    data = dict(
        audit_status="approved",
        decision="approved",
        risk_level="medium",
        reason="校验通过",
        violations=[],
        missing_info=[],
        suggested_fix=None,
        confidence=0.95,
        audit_model="deepseek-v4-flash",
        latency_ms=5,
        audit_log_id=101,
    )
    data.update(overrides)
    return AuditModelResult(**data)


def make_settings(tmp_path: Path, **overrides) -> Settings:
    base = dict(
        mock_base_services=False,
        audit_model_name="deepseek-v4-flash",
        dify_base_url="http://dify.local/v1",
        dify_api_key="app-test",
        database_url=f"sqlite:///{(tmp_path / 'pool_test.db').as_posix()}",
        data_dir=tmp_path / "data",
        db_fallback_to_sqlite=True,
        auth_required=False,
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def env(tmp_path):
    created = []

    def _make(result: AuditModelResult | None = None, **overrides):
        settings = make_settings(tmp_path, **overrides)
        fake = FakeAuditClient(result)
        audit_service = AuditService(settings, fake, audit_model=settings.audit_model_name)
        app = create_app(settings, audit_service=audit_service)
        entry = {
            "app": app,
            "client": TestClient(app),
            "fake": fake,
            "settings": settings,
        }
        created.append(entry)
        return entry

    yield _make
    for entry in created:
        entry["app"].state.db.close()


def seed_user(app, *, user_id: int, real_name: str, user_type: str, role_id: int | None = None) -> None:
    session = app.state.db.session()
    try:
        session.add(
            SysUser(
                id=user_id,
                username=f"user{user_id}",
                real_name=real_name,
                user_type=user_type,
                role_id=role_id,
                status="normal",
            )
        )
        session.commit()
    finally:
        session.close()


def seed_potential(app, **overrides) -> int:
    data = dict(
        customer_name="林知远",
        contact_info="13912340011",
        source_channel="customer_agent",
        dimension_scores={"budget": 80, "urgency": 70, "language": 65},
        composite_score=91,
        threshold_level="high_intent",
    )
    data.update(overrides)
    session = app.state.db.session()
    try:
        row = PotentialCustomerProfile(**data)
        session.add(row)
        session.commit()
        return int(row.id)
    finally:
        session.close()


def seed_lead(app, **overrides) -> int:
    data = dict(
        customer_name="张三",
        contact_info="13800000000",
        status="new",
        owner_employee_id=4,
        is_merged=0,
    )
    data.update(overrides)
    session = app.state.db.session()
    try:
        row = CrmLead(**data)
        session.add(row)
        session.commit()
        return int(row.id)
    finally:
        session.close()


def seed_evidence(app, *, potential_id: int, field_key: str, value) -> None:
    session = app.state.db.session()
    try:
        session.add(
            ProfileEvidence(
                subject_type="potential",
                subject_id=potential_id,
                field_key=field_key,
                value_json=value,
                raw_value=str(value),
                source_type="import",
                evidence_key=f"pool-test-{potential_id}-{field_key}",
                status="active",
            )
        )
        session.commit()
    finally:
        session.close()


def preview_body(potential_id: int, **overrides) -> dict:
    body = {
        "action_id": "potential.claim",
        "params": {"potential_id": potential_id, "owner_employee_id": 4},
        "conversation_id": "conv-pool",
        "turn_id": "turn-1",
        "operator_id": 4,
        "operator_role": "employee",
        "user_message": "我把这条潜在客户认领了",
        "primary_model": "qwen-plus",
    }
    body.update(overrides)
    return body


def confirm_body(request_id: str, token: str, **overrides) -> dict:
    body = {
        "request_id": request_id,
        "confirm_token": token,
        "confirm_turn_id": "turn-2",
        "conversation_id": "conv-pool",
        "operator_id": 4,
        "operator_role": "employee",
        "user_confirmation": "确认认领",
    }
    body.update(overrides)
    return body


def test_pool_list_counts_levels_and_claim_block_reasons(env):
    e = env()
    app = e["app"]
    seed_user(app, user_id=4, real_name="陈顾问", user_type="employee")
    seed_user(app, user_id=5, real_name="曹顾问", user_type="employee")
    p_ok = seed_potential(app)
    p_missing = seed_potential(app, customer_name="无联系方式", contact_info=None, threshold_level="watch", composite_score=60)
    p_dup = seed_potential(app, customer_name="重复同学", contact_info="13800000009", threshold_level="intervene", composite_score=75)
    seed_lead(app, customer_name="重复同学", contact_info="13800000009")
    p_claimed = seed_potential(app, customer_name="已被认领", contact_info="13900000088", threshold_level="high_intent")
    lead_claimed = seed_lead(
        app,
        customer_name="已被认领",
        contact_info="13900000088",
        owner_employee_id=5,
    )
    session = app.state.db.session()
    try:
        session.add(PotentialClaim(potential_id=p_claimed, employee_id=5, lead_id=lead_claimed))
        session.commit()
    finally:
        session.close()

    r = e["client"].get("/api/zenan/pool", params={"operator_id": 4, "operator_role": "employee"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["total"] == 4
    assert data["counts"]["by_level"]["high_intent"] == 2
    assert data["counts"]["by_level"]["intervene"] == 1
    assert data["counts"]["by_level"]["watch"] == 1
    assert data["counts"]["available"] == 1
    assert data["counts"]["claimed"] == 1
    by_id = {item["potential_id"]: item for item in data["items"]}
    assert by_id[p_ok]["can_claim"] is True
    assert by_id[p_ok]["level_label"] == "高意向"
    assert by_id[p_ok]["level_color"] == "#A23D2C"
    assert "联系方式" in (by_id[p_missing]["claim_block_reason"] or "")
    assert "重复线索" in (by_id[p_dup]["claim_block_reason"] or "")
    assert by_id[p_claimed]["claim_status"] == "claimed"
    assert by_id[p_claimed]["claimed_by_name"] == "曹顾问"
    assert by_id[p_claimed]["can_claim"] is False

    # 按级别筛选 + 只看可认领
    r2 = e["client"].get(
        "/api/zenan/pool",
        params={"operator_id": 4, "operator_role": "employee", "level": "high_intent", "claim_status": "available"},
    )
    assert [item["potential_id"] for item in r2.json()["data"]["items"]] == [p_ok]
    # 学生角色不可访问
    r3 = e["client"].get("/api/zenan/pool", params={"operator_id": 6, "operator_role": "student"})
    assert r3.status_code == 400


def test_pool_detail_fields_and_masking(env):
    e = env()
    app = e["app"]
    seed_user(app, user_id=4, real_name="陈顾问", user_type="employee")
    pid = seed_potential(app)
    seed_evidence(app, potential_id=pid, field_key="school", value="某大学")
    r = e["client"].get(f"/api/zenan/pool/{pid}", params={"operator_id": 4, "operator_role": "employee"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["potential_id"] == pid
    assert data["fields"] == [
        {
            "field_key": "school",
            "value": "某大学",
            "raw_value": "某大学",
            "source_type": "import",
            "is_manual_lock": False,
        }
    ]
    assert "*" in data["contact_info"]
    assert data["dimensions"][0]["label"] == "预算充足度"
    r2 = e["client"].get("/api/zenan/pool/99999", params={"operator_id": 4, "operator_role": "employee"})
    assert r2.status_code == 404


def test_claim_through_write_ops_creates_claim_and_lead(env):
    e = env()
    app = e["app"]
    seed_user(app, user_id=4, real_name="陈顾问", user_type="employee")
    pid = seed_potential(app)
    seed_evidence(app, potential_id=pid, field_key="school", value="某大学")
    seed_evidence(app, potential_id=pid, field_key="intended_country", value="新加坡")
    client = e["client"]

    r = client.post("/api/zenan/write-ops/preview", json=preview_body(pid))
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["status"] == "pending_confirm"
    assert data["action_id"] == "potential.claim"
    assert data["after"]["customer_name"] == "林知远"
    assert "新加坡" in data["summary"]
    session = app.state.db.session()
    try:
        assert session.query(CrmLead).filter(CrmLead.customer_name == "林知远").count() == 0
        assert session.query(PotentialClaim).count() == 0
    finally:
        session.close()

    r2 = client.post(
        "/api/zenan/write-ops/confirm",
        json=confirm_body(data["request_id"], data["confirm_token"]),
    )
    assert r2.status_code == 200
    result = r2.json()["data"]["result"]
    assert result["potential_id"] == pid
    assert result["owner_employee_id"] == 4
    assert result["status"] == "new"
    assert result["receipt_no"].startswith("RL-")
    session = app.state.db.session()
    try:
        claim = session.query(PotentialClaim).filter(PotentialClaim.potential_id == pid).first()
        assert claim is not None
        assert claim.employee_id == 4
        assert claim.lead_id == result["lead_id"]
        lead = session.query(CrmLead).filter(CrmLead.id == result["lead_id"]).first()
        assert lead is not None
        assert lead.customer_name == "林知远"
        assert lead.contact_info == "13912340011"
        assert lead.owner_employee_id == 4
        assert "新加坡" in (lead.remark or "")
    finally:
        session.close()

    r3 = client.get(f"/api/zenan/pool/{pid}", params={"operator_id": 4, "operator_role": "employee"})
    detail = r3.json()["data"]
    assert detail["claim_status"] == "claimed"
    assert detail["claimed_by_employee_id"] == 4
    assert detail["lead_id"] == result["lead_id"]
    assert detail["lead"]["owner_name"] == "陈顾问"

    # 二次认领被阻断
    r4 = client.post("/api/zenan/write-ops/preview", json=preview_body(pid, operator_id=5) | {"operator_role": "employee"})
    assert r4.status_code == 400
    assert "已被认领" in r4.json()["message"]


def test_claim_blocks_duplicate_missing_contact_and_cross_owner(env):
    e = env()
    app = e["app"]
    seed_user(app, user_id=4, real_name="陈顾问", user_type="employee")
    seed_user(app, user_id=5, real_name="曹顾问", user_type="employee")
    client = e["client"]

    p_dup = seed_potential(app, customer_name="张三", contact_info="13800000000")
    seed_lead(app, customer_name="张三", contact_info="13800000000")
    r = client.post("/api/zenan/write-ops/preview", json=preview_body(p_dup))
    assert r.status_code == 400
    assert "重复" in r.json()["message"]

    p_missing = seed_potential(app, customer_name="资料缺失", contact_info=None)
    r2 = client.post("/api/zenan/write-ops/preview", json=preview_body(p_missing))
    assert r2.status_code == 400
    assert "资料不完整" in r2.json()["message"]

    p_ok = seed_potential(app, customer_name="李四", contact_info="13900000000")
    # 员工不能认领给别的顾问
    r3 = client.post(
        "/api/zenan/write-ops/preview",
        json=preview_body(p_ok, params={"potential_id": p_ok, "owner_employee_id": 5}),
    )
    assert r3.status_code == 403
    assert "只能" in r3.json()["message"]

    # 非员工账号不能作为认领顾问（admin 自己 user_type=admin）
    seed_user(app, user_id=1, real_name="管理员", user_type="admin")
    r4 = client.post(
        "/api/zenan/write-ops/preview",
        json=preview_body(p_ok, operator_id=1, operator_role="admin", params={"potential_id": p_ok}),
    )
    assert r4.status_code == 400
    assert "员工账号" in r4.json()["message"]
