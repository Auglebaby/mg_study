"""zenan_service 涉及的数据库表（与 sql/base_sql、sql/zenan_ddl.sql 保持一致，仅定义需要的列）。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase

MYSQL_TABLE_ARGS = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"}
BigIntPK = BigInteger().with_variant(Integer, "sqlite")
BigInt = BigInteger().with_variant(Integer, "sqlite")


class Base(DeclarativeBase):
    pass


class CrmLead(Base):
    """意向客户表 crm_lead 的子集映射（Owner: zenan，完整 DDL 见 sql/base_sql）。"""

    __tablename__ = "crm_lead"
    __table_args__ = MYSQL_TABLE_ARGS

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    customer_name = Column(String(64), nullable=False)
    contact_info = Column(String(128), nullable=True)
    status = Column(String(16), nullable=False, default="new")
    customer_profile_id = Column(BigInt, nullable=True)
    owner_employee_id = Column(BigInt, nullable=False)
    lost_reason = Column(String(255), nullable=True)
    remark = Column(Text, nullable=True)
    create_time = Column(DateTime, nullable=True, server_default=func.now())
    update_time = Column(DateTime, nullable=True, server_default=func.now())


class WriteOperationLog(Base):
    """写操作日志表：一次预览对应一行，记录预案、确认与审计结论。"""

    __tablename__ = "write_operation_log"
    __table_args__ = MYSQL_TABLE_ARGS

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    request_id = Column(String(64), nullable=False, unique=True, index=True)
    operation_kind = Column(String(16), nullable=False, default="normal")  # normal | compensate
    compensate_of_request_id = Column(String(64), nullable=True)
    action_id = Column(String(64), nullable=False)
    module_name = Column(String(64), nullable=False)
    title = Column(String(128), nullable=True)
    summary = Column(String(512), nullable=True)
    conversation_id = Column(String(64), nullable=False)
    turn_id = Column(String(64), nullable=False)
    confirm_turn_id = Column(String(64), nullable=True)
    operator_id = Column(BigInt, nullable=False)
    operator_role = Column(String(16), nullable=False)
    primary_model = Column(String(64), nullable=False)
    action_type = Column(String(16), nullable=False)
    target_table = Column(String(64), nullable=False)
    target_id = Column(String(64), nullable=True)
    target_label = Column(String(255), nullable=True)
    before_json = Column(JSON, nullable=True)
    after_json = Column(JSON, nullable=True)
    changes_json = Column(JSON, nullable=True)
    params_json = Column(JSON, nullable=True)
    warnings_json = Column(JSON, nullable=True)
    risk_level = Column(String(16), nullable=False)
    requires_reason = Column(Boolean, nullable=False, default=False)
    reversible = Column(Boolean, nullable=False, default=False)
    reason = Column(String(512), nullable=True)
    user_message = Column(Text, nullable=True)
    user_confirmation = Column(Text, nullable=True)
    plan_hash = Column(String(64), nullable=False)
    status = Column(String(24), nullable=False, default="pending_confirm")
    compensated_by_request_id = Column(String(64), nullable=True)
    confirm_token_hash = Column(String(64), nullable=True)
    confirm_expire_at = Column(DateTime, nullable=True)
    confirmed_by = Column(BigInt, nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    audit_status = Column(String(16), nullable=True)
    audit_model = Column(String(64), nullable=True)
    audit_reason = Column(Text, nullable=True)
    audit_risk_level = Column(String(16), nullable=True)
    audit_violations = Column(JSON, nullable=True)
    audit_log_id = Column(BigInt, nullable=True)
    audit_json = Column(JSON, nullable=True)
    result_json = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    create_time = Column(DateTime, nullable=False, default=datetime.now, server_default=func.now())
    update_time = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now, server_default=func.now())


class WriteOperationEvent(Base):
    """写操作事件表：proposed / confirmed / audit_* / executed / failed / ... 只追加。"""

    __tablename__ = "write_operation_event"
    __table_args__ = MYSQL_TABLE_ARGS

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    operation_id = Column(BigInt, nullable=False, index=True)
    request_id = Column(String(64), nullable=False, index=True)
    event_type = Column(String(24), nullable=False)
    operator_id = Column(BigInt, nullable=True)
    detail_json = Column(JSON, nullable=True)
    create_time = Column(DateTime, nullable=False, default=datetime.now, server_default=func.now())


class AiAuditLog(Base):
    """操作审计与 AI 日志表 ai_audit_log（完整 DDL 见 sql/base_sql / docs/db_init.sql）。"""

    __tablename__ = "ai_audit_log"
    __table_args__ = MYSQL_TABLE_ARGS

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    module_name = Column(String(64), nullable=False)
    operator_id = Column(BigInt, nullable=True)
    action_type = Column(String(32), nullable=False)
    target_table = Column(String(64), nullable=True)
    target_id = Column(BigInt, nullable=True)
    primary_model = Column(String(64), nullable=True)
    audit_model = Column(String(64), nullable=True)
    audit_status = Column(String(16), nullable=False, default="pending")
    audit_reason = Column(Text, nullable=True)
    manual_override = Column(Boolean, nullable=False, default=False)
    payload_snapshot = Column(JSON, nullable=True)
    create_time = Column(DateTime, nullable=False, default=datetime.now, server_default=func.now())


class ProfileRule(Base):
    """客户画像判定规则表 profile_rule（Owner: zenan，完整 DDL 见 sql/base_sql）。"""

    __tablename__ = "profile_rule"
    __table_args__ = MYSQL_TABLE_ARGS

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    product_line = Column(String(128), nullable=False)
    rule_name = Column(String(128), nullable=False)
    rule_content = Column(JSON, nullable=True)
    match_prompt = Column(Text, nullable=True)
    priority = Column(Integer, nullable=False, default=0)
    status = Column(Integer, nullable=False, default=1)
    create_time = Column(DateTime, nullable=False, default=datetime.now, server_default=func.now())
    update_time = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now, server_default=func.now())


class CustomerSource(Base):
    """客户信息来源表 customer_source（Owner: zenan，完整 DDL 见 docs/db_init.sql）。"""

    __tablename__ = "customer_source"
    __table_args__ = MYSQL_TABLE_ARGS

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    source_type = Column(String(16), nullable=False, default="text")
    raw_content = Column(Text, nullable=True)
    file_url = Column(String(512), nullable=True)
    file_name = Column(String(255), nullable=True)
    parse_status = Column(String(16), nullable=False, default="pending")
    parse_result = Column(JSON, nullable=True)
    parse_error = Column(Text, nullable=True)
    operator_id = Column(BigInt, nullable=True)
    create_time = Column(DateTime, nullable=False, default=datetime.now, server_default=func.now())
    update_time = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now, server_default=func.now())


class PotentialCustomerProfile(Base):
    """潜在客户画像表 potential_customer_profile（完整 DDL 见 docs/db_init.sql）。"""

    __tablename__ = "potential_customer_profile"
    __table_args__ = MYSQL_TABLE_ARGS

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    visitor_session_id = Column(String(64), nullable=True)
    customer_name = Column(String(64), nullable=True)
    contact_info = Column(String(128), nullable=True)
    source_channel = Column(String(32), nullable=False, default="customer_agent")
    dimension_scores = Column(JSON, nullable=True)
    composite_score = Column(Numeric(5, 2), nullable=True)
    threshold_level = Column(String(32), nullable=False, default="unreached")
    has_competitor_flag = Column(Integer, nullable=False, default=0)
    formal_profile_id = Column(BigInt, nullable=True)
    create_time = Column(DateTime, nullable=False, default=datetime.now, server_default=func.now())
    update_time = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now, server_default=func.now())


class CustomerProfile(Base):
    """正式客户画像表 customer_profile（完整 DDL 见 docs/db_init.sql）。"""

    __tablename__ = "customer_profile"
    __table_args__ = MYSQL_TABLE_ARGS

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    customer_name = Column(String(64), nullable=True)
    contact_info = Column(String(128), nullable=True)
    source_id = Column(BigInt, nullable=True)
    rule_id = Column(BigInt, nullable=True)
    background_info = Column(JSON, nullable=True)
    match_result = Column(String(32), nullable=True)
    matched_product = Column(String(128), nullable=True)
    match_score = Column(Numeric(5, 2), nullable=True)
    match_reason = Column(Text, nullable=True)
    recommended_programs = Column(JSON, nullable=True)
    profile_stage = Column(String(16), nullable=False, default="formal")
    confidence_score = Column(Numeric(5, 2), nullable=True, default=100)
    is_reviewed = Column(Integer, nullable=False, default=0)
    review_comment = Column(String(512), nullable=True)
    evaluator_id = Column(BigInt, nullable=True)
    create_time = Column(DateTime, nullable=False, default=datetime.now, server_default=func.now())
    update_time = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now, server_default=func.now())


class ProfileEvidence(Base):
    """M1-03 画像证据账本：只追加，历史证据置 superseded，不物理删除。"""

    __tablename__ = "profile_evidence"
    __table_args__ = MYSQL_TABLE_ARGS

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    subject_type = Column(String(16), nullable=False)
    subject_id = Column(BigInt, nullable=False)
    field_key = Column(String(64), nullable=False)
    value_json = Column(JSON, nullable=True)
    raw_value = Column(String(1000), nullable=True)
    source_type = Column(String(32), nullable=False)
    source_ref = Column(String(128), nullable=True)
    operator_id = Column(BigInt, nullable=True)
    observed_at = Column(DateTime, nullable=False, default=datetime.now)
    base_prior = Column(Float, nullable=True)
    is_override = Column(Boolean, nullable=False, default=False)
    is_manual_lock = Column(Boolean, nullable=False, default=False)
    evidence_key = Column(String(191), nullable=False, unique=True)
    status = Column(String(16), nullable=False, default="active")
    create_time = Column(DateTime, nullable=False, default=datetime.now, server_default=func.now())


class ProfileEvalSnapshot(Base):
    """M1-03 引擎评估快照：带主体评估时落历史，便于对比与追溯。"""

    __tablename__ = "profile_eval_snapshot"
    __table_args__ = MYSQL_TABLE_ARGS

    id = Column(BigIntPK, primary_key=True, autoincrement=True)
    subject_type = Column(String(16), nullable=False)
    subject_id = Column(BigInt, nullable=False)
    product_line = Column(String(128), nullable=False, default="")
    rule_id = Column(BigInt, nullable=True)
    rule_version = Column(String(64), nullable=True)
    catalog_version = Column(String(32), nullable=True)
    input_hash = Column(String(64), nullable=True)
    result_json = Column(JSON, nullable=False)
    create_time = Column(DateTime, nullable=False, default=datetime.now, server_default=func.now())
