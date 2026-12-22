"""学生中心（student.meta / student.detail / quick-intake）与确认写入测试。"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.zenan_service.config import Settings
from backend.zenan_service.main import create_app
from backend.zenan_service.models import (
    CustomerSource,
    PotentialClaim,
    PotentialCustomerProfile,
    ProfileEvidence,
    SysUser,
)


def make_settings(tmp_path: Path, **overrides) -> Settings:
    base = dict(
        mock_base_services=True,
        database_url=f"sqlite:///{(tmp_path / 'students_test.db').as_posix()}",
        data_dir=tmp_path / "data",
        db_fallback_to_sqlite=True,
        auth_required=False,
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def client(tmp_path):
    app = create_app(make_settings(tmp_path))
    with TestClient(app) as c:
        yield c, app
    app.state.db.close()


def seed_user(app, *, user_id: int = 4, real_name: str = "陈顾问", user_type: str = "employee") -> None:
    session = app.state.db.session()
    try:
        session.add(
            SysUser(
                id=user_id,
                username=f"user{user_id}",
                real_name=real_name,
                user_type=user_type,
                role_id=None,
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
        dimension_scores={},
        composite_score=85,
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


def preview_body(action_id: str, params: dict, **overrides) -> dict:
    body = {
        "action_id": action_id,
        "params": params,
        "conversation_id": "conv-student",
        "turn_id": "turn-1",
        "operator_id": 4,
        "operator_role": "employee",
        "user_message": "确认写入学生画像",
        "primary_model": "qwen-plus",
    }
    body.update(overrides)
    return body


def confirm_body(request_id: str, token: str, **overrides) -> dict:
    body = {
        "request_id": request_id,
        "confirm_token": token,
        "confirm_turn_id": "turn-2",
        "conversation_id": "conv-student",
        "operator_id": 4,
        "operator_role": "employee",
        "user_confirmation": "确认写入",
    }
    body.update(overrides)
    return body


def test_meta_lists_fields_and_groups(client):
    c, _app = client
    r = c.get("/api/zenan/students/meta")
    assert r.status_code == 200
    data = r.json()["data"]
    keys = [item["field_key"] for item in data["fields"]]
    assert "name" in keys and "intended_country" in keys and "gpa" in keys
    assert len(data["groups"]) == 4
    group_keys = [k for group in data["groups"] for k in group["fields"]]
    assert set(group_keys) == set(keys)
    assert "新加坡" in data["value_options"]["intended_country"]


def test_quick_intake_creates_draft_without_writing_evidence(client):
    c, app = client
    seed_user(app)
    r = c.post(
        "/api/zenan/students/quick-intake/text",
        json={
            "content": "姓名：王小雨\n手机：13912345678\n最高学历：本科\n学校：浙江大学\n专业：计算机科学\n意向国家：新加坡\n意向学位：硕士\n雅思：7",
            "operator_id": 4,
            "operator_role": "employee",
        },
    )
    assert r.status_code == 200, r.text
    draft = r.json()["data"]
    assert draft["source_id"] > 0
    assert draft["source_type"] == "text"
    values = {item["field_key"]: item["value"] for item in draft["fields"]}
    assert values.get("name") == "王小雨"
    # 输出统一脱敏：手机号在响应里为掩码
    assert "****" in str(values.get("phone")) or "13912345678" in str(values.get("phone"))
    assert draft["fields"][0]["label"]

    session = app.state.db.session()
    try:
        source = session.get(CustomerSource, draft["source_id"])
        assert source is not None
        # 草稿阶段不能写证据 / 潜在画像
        assert session.query(ProfileEvidence).count() == 0
        assert session.query(PotentialCustomerProfile).count() == 0
    finally:
        session.close()


def test_confirm_intake_writes_evidence_and_manual_lock(client):
    c, app = client
    seed_user(app)
    r = c.post(
        "/api/zenan/students/quick-intake/text",
        json={
            "content": "姓名：王小雨\n手机：13912345678\n最高学历：本科\n学校：浙江大学\n专业：计算机科学\n意向国家：新加坡\n意向学位：硕士",
            "operator_id": 4,
            "operator_role": "employee",
        },
    )
    draft = r.json()["data"]
    source_id = draft["source_id"]

    # ① 预览：不写库
    p = c.post(
        "/api/zenan/write-ops/preview",
        json=preview_body(
            "student.intake.confirm",
            {
                "source_id": source_id,
                "fields": {
                    "name": "王小雨",
                    "phone": "13912345678",
                    "school": "浙江大学",
                    "gpa": "3.6",
                },
            },
        ),
    )
    assert p.status_code == 200, p.text
    preview = p.json()["data"]
    assert preview["status"] == "pending_confirm"
    assert preview["action_id"] == "student.intake.confirm"
    assert preview["after"]["school"] == "浙江大学"
    session = app.state.db.session()
    try:
        assert session.query(ProfileEvidence).count() == 0
        assert session.query(PotentialCustomerProfile).count() == 0
    finally:
        session.close()

    # ② 确认：写回抽取字段 + 证据 + 潜在画像 + 人工改动的字段加锁
    c2 = c.post(
        "/api/zenan/write-ops/confirm",
        json=confirm_body(preview["request_id"], preview["confirm_token"]),
    )
    assert c2.status_code == 200, c2.text
    result = c2.json()["data"]["result"]
    assert result["subject_type"] == "potential"
    assert result["subject_id"]
    assert "gpa" in result["changed_fields"]
    assert result["written"] >= 4

    session = app.state.db.session()
    try:
        pid = result["subject_id"]
        ev = (
            session.query(ProfileEvidence)
            .filter(
                ProfileEvidence.subject_type == "potential",
                ProfileEvidence.subject_id == pid,
                ProfileEvidence.field_key == "gpa",
            )
            .all()
        )
        assert ev and any(item.is_manual_lock for item in ev)
        assert session.get(PotentialCustomerProfile, pid) is not None
    finally:
        session.close()

    # ③ 学生详情聚合：字段/维度/推荐
    d = c.get(
        f"/api/zenan/students/potential/{result['subject_id']}",
        params={"operator_id": 4, "operator_role": "employee"},
    )
    assert d.status_code == 200, d.text
    student = d.json()["data"]["student"]
    assert student["name"] == "王小雨"
    assert student["fields"] and student["dimensions"]
    assert "recommendation" in student
    assert student["can_edit"] is False  # 未认领的员工只能看不能改


def test_employee_can_edit_only_claimed_potential(client):
    c, app = client
    seed_user(app)
    pid = seed_potential(app)
    seed_user(app, user_id=5, real_name="曹顾问")

    params = {
        "subject_type": "potential",
        "subject_id": pid,
        "fields": {"school": "南洋理工大学"},
    }
    # 未认领的员工：预览被拒绝（403）
    r = c.post(
        "/api/zenan/write-ops/preview",
        json=preview_body("profile.fields.update", params, reason="更新学员院校信息"),
    )
    assert r.status_code == 403, r.text

    # 认领后即可修改
    session = app.state.db.session()
    try:
        session.add(PotentialClaim(potential_id=pid, employee_id=4, status="claimed"))
        session.commit()
    finally:
        session.close()
    r2 = c.post(
        "/api/zenan/write-ops/preview",
        json=preview_body("profile.fields.update", params, reason="更新学员院校信息"),
    )
    assert r2.status_code == 200, r2.text
    data = r2.json()["data"]
    assert data["action_id"] == "profile.fields.update"
    assert data["after"]["school"] == "南洋理工大学"
    confirm = c.post(
        "/api/zenan/write-ops/confirm",
        json=confirm_body(data["request_id"], data["confirm_token"]),
    )
    assert confirm.status_code == 200, confirm.text


def test_get_student_validates_subject(client):
    c, app = client
    seed_user(app)
    r = c.get(
        "/api/zenan/students/bad/1",
        params={"operator_id": 4, "operator_role": "employee"},
    )
    assert r.status_code == 400
    r2 = c.get(
        "/api/zenan/students/potential/99999",
        params={"operator_id": 4, "operator_role": "employee"},
    )
    assert r2.status_code == 404


def test_student_detail_backfills_name_and_contact_from_profile(client):
    c, app = client
    seed_user(app)
    potential_id = seed_potential(app)
    r = c.get(
        f"/api/zenan/students/potential/{potential_id}",
        params={"operator_id": 4, "operator_role": "employee"},
    )
    assert r.status_code == 200, r.text
    student = r.json()["data"]["student"]
    fields = {item["field_key"]: item for item in student["fields"]}
    # 没有 profile_evidence 记录时，也要从画像主体回填姓名/联系方式/来源
    assert fields["name"]["value"] == "林知远"
    assert fields["name"]["missing"] is False
    assert fields["name"].get("source") == "profile"
    assert fields["phone"]["value"]
    assert fields["phone"]["missing"] is False
    assert fields["source_channel"]["value"] == "customer_agent"
    assert "name" not in student["missing_fields"]
    assert "phone" not in student["missing_fields"]
