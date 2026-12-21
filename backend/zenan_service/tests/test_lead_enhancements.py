"""三件补齐：按线索查适配产品、批量导入→线索衔接（link_lead）、批量任务转线索。"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.zenan_service.config import Settings
from backend.zenan_service.main import create_app
from backend.zenan_service.models import (
    CrmLead,
    PotentialCustomerProfile,
    ProfileEvidence,
    SysUser,
)
from backend.zenan_service.services.audit_dify_client import AuditModelResult
from backend.zenan_service.services.audit_service import AuditService
from backend.zenan_service.services.profile_rule_service import sync_rules


class FakeAuditClient:
    def __init__(self, result: AuditModelResult | None = None):
        self.result = result or AuditModelResult(
            audit_status="approved",
            decision="approved",
            risk_level="high",
            reason="校验通过",
            violations=[],
            missing_info=[],
            suggested_fix=None,
            confidence=0.95,
            audit_model="deepseek-v4-flash",
            audit_log_id=101,
            latency_ms=5,
        )
        self.calls = 0

    def evaluate(self, inputs: dict[str, str], timeout: float) -> AuditModelResult:
        self.calls += 1
        return self.result


def make_settings(tmp_path: Path, **overrides) -> Settings:
    base = dict(
        mock_base_services=False,
        auth_required=False,
        audit_model_name="deepseek-v4-flash",
        dify_base_url="http://dify.local/v1",
        dify_api_key="app-test",
        database_url=f"sqlite:///{(tmp_path / 'enhance_test.db').as_posix()}",
        data_dir=tmp_path / "data",
        db_fallback_to_sqlite=True,
    )
    base.update(overrides)
    return Settings(**base)


def seed_user(app, *, user_id: int, real_name: str, user_type: str, department: str = "留学一部"):
    session = app.state.db.session()
    try:
        session.add(
            SysUser(
                id=user_id,
                username=f"user{user_id}",
                real_name=real_name,
                user_type=user_type,
                department=department,
                status="normal",
            )
        )
        session.commit()
    finally:
        session.close()


def seed_lead(app, **overrides) -> int:
    data = dict(
        customer_name="张三",
        contact_info="13800000000",
        status="new",
        owner_employee_id=7,
        intended_country="新加坡",
    )
    data.update(overrides)
    session = app.state.db.session()
    try:
        lead = CrmLead(**data)
        session.add(lead)
        session.commit()
        return int(lead.id)
    finally:
        session.close()


def seed_potential(app, *, contact: str, fields: dict) -> int:
    session = app.state.db.session()
    try:
        row = PotentialCustomerProfile(
            customer_name="潜在学员",
            contact_info=contact,
            source_channel="customer_agent",
        )
        session.add(row)
        session.flush()
        for key, value in fields.items():
            session.add(
                ProfileEvidence(
                    subject_type="potential",
                    subject_id=int(row.id),
                    field_key=key,
                    value_json=value,
                    raw_value=str(value),
                    source_type="agent_chat",
                    evidence_key=f"potential:{row.id}:{key}",
                )
            )
        session.commit()
        return int(row.id)
    finally:
        session.close()


@pytest.fixture
def env(tmp_path):
    created = []

    def _make(audit_result: AuditModelResult | None = None):
        settings = make_settings(tmp_path)
        fake = FakeAuditClient(audit_result)
        audit_service = AuditService(settings, fake, audit_model=settings.audit_model_name)
        app = create_app(settings, audit_service=audit_service)
        sync_rules(app.state.db)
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


# ---------- 按线索查适配产品 ----------
def test_lead_recommendation_from_lead_fields(env):
    e = env()
    seed_user(e["app"], user_id=7, real_name="王顾问", user_type="employee")
    lead_id = seed_lead(
        e["app"],
        customer_name="张三",
        contact_info="13800000000",
        education_level="本科毕业",
        age=22,
        intended_country="新加坡",
        background_info='{"ielts": 6.5}',
    )
    r = e["client"].get(
        f"/api/zenan/leads/{lead_id}/recommendation",
        params={"operator_id": 7, "operator_role": "employee", "top_n": 2},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["code"] == 0
    data = body["data"]
    assert data["lead_id"] == lead_id
    assert data["profile_source"] == "lead_fields"
    assert data["subject"] is None
    assert data["recommendation"]["recommendations"]
    assert data["recommendation"]["view"] == "external"
    # 全局脱敏：手机号已掩码
    assert data["lead"]["contact_info"] != "13800000000"


def test_lead_recommendation_resolves_potential_profile_by_contact(env):
    e = env()
    seed_user(e["app"], user_id=7, real_name="王顾问", user_type="employee")
    potential_id = seed_potential(
        e["app"],
        contact="13800000000",
        fields={
            "name": "张三",
            "phone": "13800000000",
            "age": 17,
            "education": "senior_high_graduated",
            "budget": 30,
        },
    )
    lead_id = seed_lead(e["app"], contact_info="13800000000")
    r = e["client"].get(
        f"/api/zenan/leads/{lead_id}/recommendation",
        params={"operator_id": 7, "operator_role": "employee", "top_n": 1},
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["profile_source"] == "potential_profile"
    assert data["subject"] == {"subject_type": "potential", "subject_id": potential_id}
    assert data["recommendation"]["recommendations"]


def test_lead_recommendation_respects_visibility(env):
    e = env()
    seed_user(e["app"], user_id=7, real_name="王顾问", user_type="employee")
    seed_user(e["app"], user_id=8, real_name="赵顾问", user_type="employee", department="留学二部")
    lead_id = seed_lead(e["app"], owner_employee_id=7)
    r = e["client"].get(
        f"/api/zenan/leads/{lead_id}/recommendation",
        params={"operator_id": 8, "operator_role": "employee"},
    )
    assert r.status_code == 403
    assert r.json()["code"] == 4030

    r2 = e["client"].get(
        "/api/zenan/leads/99999/recommendation",
        params={"operator_id": 7, "operator_role": "employee"},
    )
    assert r2.status_code == 404


def test_lead_recommendation_rejects_bad_view(env):
    e = env()
    seed_user(e["app"], user_id=7, real_name="王顾问", user_type="employee")
    lead_id = seed_lead(e["app"], owner_employee_id=7)
    r = e["client"].get(
        f"/api/zenan/leads/{lead_id}/recommendation",
        params={"operator_id": 7, "operator_role": "employee", "view": "bogus"},
    )
    assert r.status_code == 400
    assert r.json()["code"] == 4001


# ---------- 批量导入 → 线索衔接 ----------
def _csv() -> bytes:
    return "姓名,手机号,意向国家,学历\n张三,13800000001,新加坡,本科\n李四,13900000002,德国,高中\n".encode(
        "utf-8-sig"
    )


def _lead_count(app) -> int:
    session = app.state.db.session()
    try:
        return session.query(CrmLead).count()
    finally:
        session.close()


def test_excel_upload_without_link_lead_does_not_create_leads(env):
    e = env()
    seed_user(e["app"], user_id=7, real_name="王顾问", user_type="employee")
    r = e["client"].post(
        "/api/zenan/batch/jobs/excel",
        files={"file": ("students.csv", _csv(), "text/csv")},
        data={"run_async": "false", "created_by": "7", "created_role": "employee"},
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["succeeded"] == 2
    assert data["params"]["link_lead"] is False
    assert all("lead" not in item["result"] for item in data["items"])
    assert _lead_count(e["app"]) == 0


def test_excel_upload_link_lead_creates_leads_per_item(env):
    e = env()
    seed_user(e["app"], user_id=7, real_name="王顾问", user_type="employee")
    r = e["client"].post(
        "/api/zenan/batch/jobs/excel",
        files={"file": ("students.csv", _csv(), "text/csv")},
        data={
            "run_async": "false",
            "created_by": "7",
            "created_role": "employee",
            "link_lead": "true",
        },
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["succeeded"] == 2
    assert data["params"]["link_lead"] is True
    leads = [item["result"].get("lead") for item in data["items"]]
    assert all(lead and lead["created"] is True for lead in leads)
    assert all(lead["lead_id"] for lead in leads)
    assert _lead_count(e["app"]) == 2

    session = e["app"].state.db.session()
    try:
        rows = session.query(CrmLead).order_by(CrmLead.id.asc()).all()
        assert [row.customer_name for row in rows] == ["张三", "李四"]
        assert rows[0].owner_employee_id == 7
        assert rows[0].status == "new"
        assert rows[0].contact_info == "13800000001"
    finally:
        session.close()


def test_batch_job_to_leads_is_idempotent(env):
    e = env()
    seed_user(e["app"], user_id=7, real_name="王顾问", user_type="employee")
    r = e["client"].post(
        "/api/zenan/batch/jobs/excel",
        files={"file": ("students.csv", _csv(), "text/csv")},
        data={"run_async": "false", "created_by": "7", "created_role": "employee"},
    )
    job_id = r.json()["data"]["job_id"]
    assert _lead_count(e["app"]) == 0

    r2 = e["client"].post(
        f"/api/zenan/batch/jobs/{job_id}/to-leads",
        json={"operator_id": 7, "operator_role": "employee"},
    )
    assert r2.status_code == 200, r2.text
    data = r2.json()["data"]
    assert (data["total"], data["linked"], data["skipped"], data["failed"]) == (2, 2, 0, 0)
    assert _lead_count(e["app"]) == 2

    r3 = e["client"].post(
        f"/api/zenan/batch/jobs/{job_id}/to-leads",
        json={"operator_id": 7, "operator_role": "employee"},
    )
    data3 = r3.json()["data"]
    assert (data3["linked"], data3["skipped"]) == (0, 2)
    assert _lead_count(e["app"]) == 2


def test_batch_link_lead_duplicate_blocked_per_item_and_allow_duplicate(env):
    e = env()
    seed_user(e["app"], user_id=7, real_name="王顾问", user_type="employee")
    seed_lead(e["app"], customer_name="张三", contact_info="13800000001", owner_employee_id=7)
    r = e["client"].post(
        "/api/zenan/batch/jobs/excel",
        files={"file": ("students.csv", _csv(), "text/csv")},
        data={
            "run_async": "false",
            "created_by": "7",
            "created_role": "employee",
            "link_lead": "true",
        },
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    # 抽取本身全部成功；只有线索创建受重复影响
    assert data["succeeded"] == 2
    leads = [item["result"].get("lead") for item in data["items"]]
    assert leads[0]["created"] is False
    assert leads[0]["status"] == "failed"
    assert "重复" in leads[0]["message"]
    assert leads[1]["created"] is True
    assert _lead_count(e["app"]) == 2

    # 重试同批并显式允许重复：张三也能建出来
    r2 = e["client"].post(
        f"/api/zenan/batch/jobs/{data['job_id']}/to-leads",
        json={
            "operator_id": 7,
            "operator_role": "employee",
            "allow_duplicate": True,
        },
    )
    data2 = r2.json()["data"]
    assert data2["linked"] == 1
    assert data2["skipped"] == 1
    assert _lead_count(e["app"]) == 3


def test_batch_link_lead_audit_rejected_does_not_create_lead(env):
    rejected = AuditModelResult(
        audit_status="rejected",
        decision="rejected",
        risk_level="high",
        reason="越权写库",
        violations=[],
        missing_info=[],
        suggested_fix=None,
        confidence=0.95,
        audit_model="deepseek-v4-flash",
        latency_ms=5,
    )
    e = env(rejected)
    seed_user(e["app"], user_id=7, real_name="王顾问", user_type="employee")
    r = e["client"].post(
        "/api/zenan/batch/jobs/excel",
        files={"file": ("students.csv", _csv(), "text/csv")},
        data={
            "run_async": "false",
            "created_by": "7",
            "created_role": "employee",
            "link_lead": "true",
        },
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["succeeded"] == 2
    leads = [item["result"].get("lead") for item in data["items"]]
    assert all(lead["created"] is False for lead in leads)
    assert all(lead["status"] == "rejected" for lead in leads)
    assert _lead_count(e["app"]) == 0
    assert e["fake"].calls == 2


def test_batch_to_leads_rejects_non_extract_job(env):
    e = env()
    seed_user(e["app"], user_id=7, real_name="王顾问", user_type="employee")
    r = e["client"].post(
        "/api/zenan/batch/jobs",
        json={
            "job_type": "evaluate_subject",
            "items": [{"subject_type": "potential", "subject_id": 1}],
            "run_async": False,
            "created_by": 7,
            "created_role": "employee",
        },
    )
    job_id = r.json()["data"]["job_id"]
    r2 = e["client"].post(
        f"/api/zenan/batch/jobs/{job_id}/to-leads",
        json={"operator_id": 7, "operator_role": "employee"},
    )
    assert r2.status_code == 400
    assert r2.json()["code"] == 4001
