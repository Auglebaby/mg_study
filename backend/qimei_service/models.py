"""SQLAlchemy 模型。

说明：
- `StudentInfo`、`AcademicDeadline`、`StudentPsychProfile/Record/Alert`、
  `ApplicationProgress`、`OverseasLifeKnowledge` 为齐镁 Owner 表（可写）。
- `SysUser`、`SysRole`、`StudentScore`、`CourseProject`、`IntentConfig` 等
  为只读表，仅 SELECT，不在本服务写库。
- 带“新增”注释的表是本次为满足会议新增需求（老带新、业务高危、聊天记录、
  通知出站记录、提醒设置等）在齐镁模块内新增的表，不修改 docs/db_init.sql。
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Enum,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from db import Base


def _id() -> Mapped[int]:
    return mapped_column(BigInteger, primary_key=True, autoincrement=True)


def _ct() -> Mapped[datetime]:
    return mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))


def _ut() -> Mapped[datetime]:
    return mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=datetime.now,
    )


# ============================================================
# 公共底座（只读）
# ============================================================
class SysUser(Base):
    __tablename__ = "sys_user"

    id: Mapped[int] = _id()
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    real_name: Mapped[str] = mapped_column(String(64), nullable=False)
    user_type: Mapped[str] = mapped_column(String(32), nullable=False)
    role_id: Mapped[int | None] = mapped_column(BigInteger)
    department: Mapped[str | None] = mapped_column(String(128))
    contact_info: Mapped[str | None] = mapped_column(String(128))
    wechat_openid: Mapped[str | None] = mapped_column(String(128))
    wecom_userid: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")


class SysRole(Base):
    __tablename__ = "sys_role"

    id: Mapped[int] = _id()
    role_code: Mapped[str] = mapped_column(String(32), nullable=False)
    role_name: Mapped[str] = mapped_column(String(64), nullable=False)


# ============================================================
# 齐镁 Owner 表（原有）
# ============================================================
class StudentInfo(Base):
    __tablename__ = "student_info"

    id: Mapped[int] = _id()
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    student_no: Mapped[str | None] = mapped_column(String(64))
    school: Mapped[str | None] = mapped_column(String(128))
    major: Mapped[str | None] = mapped_column(String(128))
    grade: Mapped[str | None] = mapped_column(String(32))
    abroad_country: Mapped[str | None] = mapped_column(String(64))
    class_teacher_id: Mapped[int | None] = mapped_column(BigInteger)
    enroll_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class AcademicDeadline(Base):
    __tablename__ = "academic_deadline"

    id: Mapped[int] = _id()
    student_id: Mapped[int | None] = mapped_column(BigInteger)
    deadline_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # 2026-12 需求：学业考务按“国家 + 考试名称”消歧查询（齐镁 Owner 表，自动迁移补列）
    country: Mapped[str | None] = mapped_column(String(64))
    exam_name: Mapped[str | None] = mapped_column(String(128))
    deadline: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    reminder_enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reminder_days: Mapped[list | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentPsychProfile(Base):
    __tablename__ = "student_psych_profile"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    latest_emotion_tag: Mapped[str | None] = mapped_column(String(64))
    emotion_score: Mapped[int | None] = mapped_column(Integer)
    last_interaction_time: Mapped[datetime | None] = mapped_column(DateTime)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    weekly_summary: Mapped[dict | None] = mapped_column(JSON)
    emotion_degree: Mapped[str | None] = mapped_column(String(16))
    last_morning_greeting_date: Mapped[date | None] = mapped_column(Date)
    last_class_reminder_date: Mapped[date | None] = mapped_column(Date)
    last_silence_recall_time: Mapped[datetime | None] = mapped_column(DateTime)
    last_mood_check_date: Mapped[date | None] = mapped_column(Date)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentPsychRecord(Base):
    __tablename__ = "student_psych_record"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    emotion_tag: Mapped[str | None] = mapped_column(String(64))
    emotion_score: Mapped[int | None] = mapped_column(Integer)
    emotion_degree: Mapped[str | None] = mapped_column(String(16))
    source: Mapped[str | None] = mapped_column(String(32), default="chat")
    session_id: Mapped[int | None] = mapped_column(BigInteger)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    interaction_content: Mapped[str | None] = mapped_column(Text)
    trigger_keywords: Mapped[list | None] = mapped_column(JSON)
    record_date: Mapped[date] = mapped_column(Date, nullable=False)
    create_time: Mapped[datetime] = _ct()


class StudentPsychAlert(Base):
    __tablename__ = "student_psych_alert"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    trigger_reason: Mapped[str] = mapped_column(Text, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="high")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    teacher_id: Mapped[int | None] = mapped_column(BigInteger)
    follow_record: Mapped[str | None] = mapped_column(Text)
    resolved_time: Mapped[datetime | None] = mapped_column(DateTime)
    # 该列由本服务自动迁移补充（误报标记）
    is_false_positive: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    emotion_degree: Mapped[str | None] = mapped_column(String(16))
    handover_user_id: Mapped[int | None] = mapped_column(BigInteger)
    handover_role: Mapped[str | None] = mapped_column(String(32))
    handover_at: Mapped[datetime | None] = mapped_column(DateTime)
    create_time: Mapped[datetime] = _ct()


class ApplicationProgress(Base):
    __tablename__ = "application_progress"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    target_school: Mapped[str | None] = mapped_column(String(128))
    target_major: Mapped[str | None] = mapped_column(String(128))
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    progress_detail: Mapped[str | None] = mapped_column(Text)
    deadline: Mapped[date | None] = mapped_column(Date)
    next_action: Mapped[str | None] = mapped_column(String(255))
    handler_id: Mapped[int | None] = mapped_column(BigInteger)
    # P0 阳光服务链：节点 SLA 天数（超时预警），startup 自动补列
    sla_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class OverseasLifeKnowledge(Base):
    __tablename__ = "overseas_life_knowledge"

    id: Mapped[int] = _id()
    country: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


# ============================================================
# 只读的他人 Owner 表
# ============================================================
class StudentScore(Base):
    __tablename__ = "student_score"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    course_name: Mapped[str] = mapped_column(String(128), nullable=False)
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    semester: Mapped[str | None] = mapped_column(String(32))
    credit: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    recorded_by: Mapped[int | None] = mapped_column(BigInteger)
    create_time: Mapped[datetime] = _ct()


class StudentAdminService(Base):
    """教务服务记录（请假/考务查询）—— 他人模块表，只读。"""

    __tablename__ = "student_admin_service"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_type: Mapped[str] = mapped_column(String(32), nullable=False)
    leave_type: Mapped[str | None] = mapped_column(String(32))
    start_time: Mapped[datetime | None] = mapped_column(DateTime)
    end_time: Mapped[datetime | None] = mapped_column(DateTime)
    reason: Mapped[str | None] = mapped_column(Text)
    attachment_url: Mapped[str | None] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    approver_id: Mapped[int | None] = mapped_column(BigInteger)
    approval_comment: Mapped[str | None] = mapped_column(String(512))
    approval_time: Mapped[datetime | None] = mapped_column(DateTime)
    related_academic_id: Mapped[int | None] = mapped_column(BigInteger)
    create_time: Mapped[datetime] = _ct()


class CourseProject(Base):
    __tablename__ = "course_project"

    id: Mapped[int] = _id()
    project_name: Mapped[str] = mapped_column(String(128), nullable=False)
    category: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)
    target_audience: Mapped[str | None] = mapped_column(String(255))
    price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    duration: Mapped[str | None] = mapped_column(String(64))
    tags: Mapped[list | None] = mapped_column(JSON)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class IntentConfig(Base):
    __tablename__ = "intent_config"

    id: Mapped[int] = _id()
    intent_code: Mapped[str] = mapped_column(String(64), nullable=False)
    intent_name: Mapped[str] = mapped_column(String(128), nullable=False)
    scene: Mapped[str] = mapped_column(String(32), nullable=False)
    system_prompt: Mapped[str | None] = mapped_column(Text)
    routing_rule: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


# ============================================================
# 本次新增的齐镁模块表（不改公共 db_init.sql，启动时自动创建/迁移）
# ============================================================
class StudentChatSession(Base):
    __tablename__ = "student_chat_session"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    title: Mapped[str | None] = mapped_column(String(255))
    last_intent: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentChatMessage(Base):
    __tablename__ = "student_chat_message"

    id: Mapped[int] = _id()
    session_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user/assistant/teacher/system
    content: Mapped[str] = mapped_column(Text, nullable=False)
    intent_code: Mapped[str | None] = mapped_column(String(64))
    create_time: Mapped[datetime] = _ct()


class StudentHighRiskAlert(Base):
    """业务高危预警：退费/退单、退学、家庭破产/变故等（心理类仍写 student_psych_alert）。"""

    __tablename__ = "student_high_risk_alert"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    risk_type: Mapped[str] = mapped_column(String(32), nullable=False)  # refund/dropout/family_bankruptcy/other
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="high")
    trigger_reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_message: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    is_false_positive: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    teacher_id: Mapped[int | None] = mapped_column(BigInteger)
    follow_record: Mapped[str | None] = mapped_column(Text)
    notified: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="chat")
    resolved_time: Mapped[datetime | None] = mapped_column(DateTime)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentUpsellConsent(Base):
    __tablename__ = "student_upsell_consent"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    consent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    contact_preference: Mapped[str | None] = mapped_column(String(64))
    last_prompt_time: Mapped[datetime | None] = mapped_column(DateTime)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentUpsellLead(Base):
    """增值线索本地台账：等待/调用 zenan 的线索 API 后回填 zenan_lead_id。"""

    __tablename__ = "student_upsell_lead"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    interest_type: Mapped[str] = mapped_column(String(64), nullable=False, default="升学")
    intended_country: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="chat")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_consent")
    zenan_lead_id: Mapped[int | None] = mapped_column(BigInteger)
    push_response: Mapped[str | None] = mapped_column(Text)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentReferral(Base):
    """老带新推荐/优惠记录。"""

    __tablename__ = "student_referral"

    id: Mapped[int] = _id()
    referrer_student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    referral_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    referee_name: Mapped[str] = mapped_column(String(64), nullable=False)
    referee_contact: Mapped[str | None] = mapped_column(String(128))
    referee_student_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="invited")  # invited/registered/enrolled/cancelled
    reward_type: Mapped[str] = mapped_column(String(32), nullable=False, default="discount")
    referrer_discount_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    referee_discount_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    referrer_discount_code: Mapped[str | None] = mapped_column(String(32), unique=True)
    referee_discount_code: Mapped[str | None] = mapped_column(String(32), unique=True)
    reward_status: Mapped[str] = mapped_column(String(16), nullable=False, default="none")  # none/pending/issued/used/expired
    note: Mapped[str | None] = mapped_column(String(255))
    enrolled_at: Mapped[datetime | None] = mapped_column(DateTime)
    rewarded_at: Mapped[datetime | None] = mapped_column(DateTime)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentDeadlineSetting(Base):
    __tablename__ = "student_deadline_setting"
    __table_args__ = (UniqueConstraint("student_id", "deadline_id", name="uk_student_deadline"),)

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    deadline_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    remind_days: Mapped[list | None] = mapped_column(JSON)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentDeadlineReminderLog(Base):
    __tablename__ = "student_deadline_reminder_log"
    __table_args__ = (
        UniqueConstraint(
            "deadline_id", "student_id", "remind_days_before", "sent_date",
            name="uk_deadline_reminder_daily",
        ),
    )

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    deadline_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    remind_days_before: Mapped[int] = mapped_column(Integer, nullable=False)
    sent_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="sent")
    create_time: Mapped[datetime] = _ct()


class StudentNotifyOutbox(Base):
    """本服务调用文浩通知中心的出站记录（Mock 阶段也留痕便于演示）。"""

    __tablename__ = "student_notify_outbox"

    id: Mapped[int] = _id()
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    notification_type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    target_url: Mapped[str | None] = mapped_column(String(512))
    channels: Mapped[list | None] = mapped_column(JSON)
    related_type: Mapped[str | None] = mapped_column(String(64))
    related_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="sent")
    is_mock: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    response: Mapped[str | None] = mapped_column(Text)
    is_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
    create_time: Mapped[datetime] = _ct()


class EmotionKnowledge(Base):
    """情绪判断知识库（DUTIR/PHQ-9/GAD-7/Chinese-MentalBERT 等公开来源整理）。"""

    __tablename__ = "emotion_knowledge"

    id: Mapped[int] = _id()
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    emotion_tag: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str | None] = mapped_column(String(64))
    degree: Mapped[str] = mapped_column(String(16), nullable=False, default="轻度")  # 轻度/中度/重度
    severity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # 1-5
    keywords: Mapped[list | None] = mapped_column(JSON)
    description: Mapped[str | None] = mapped_column(Text)
    suggested_response: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(255))
    source_url: Mapped[str | None] = mapped_column(String(512))
    is_crisis: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class WellbeingContent(Base):
    """心理关怀主动推送内容库：问候/网络热梗/国家宣传视频/鼓励语。"""

    __tablename__ = "wellbeing_content"

    id: Mapped[int] = _id()
    content_type: Mapped[str] = mapped_column(String(32), nullable=False)  # greeting/meme/video/encouragement
    country: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str | None] = mapped_column(Text)
    media_url: Mapped[str | None] = mapped_column(String(512))
    tags: Mapped[list | None] = mapped_column(JSON)
    source: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentChatFlow(Base):
    """多轮对话状态机：学业考务查询/考试申请/自定义提醒/生活兴趣等槽位收集。"""

    __tablename__ = "student_chat_flow"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    session_id: Mapped[int | None] = mapped_column(BigInteger)
    flow_type: Mapped[str] = mapped_column(String(32), nullable=False)
    slots: Mapped[dict | None] = mapped_column(JSON)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="collecting")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentExamApplication(Base):
    """学生考试/考务报名申请。"""

    __tablename__ = "student_exam_application"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    country: Mapped[str] = mapped_column(String(64), nullable=False)
    exam_name: Mapped[str] = mapped_column(String(128), nullable=False)
    exam_type: Mapped[str | None] = mapped_column(String(64))
    exam_date: Mapped[date | None] = mapped_column(Date)
    exam_location: Mapped[str | None] = mapped_column(String(128))
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="submitted")
    source: Mapped[str | None] = mapped_column(String(32), default="chat")
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentCustomReminder(Base):
    """学生自定义提醒（如“明天早上提醒我交材料”）及考试倒计时提醒。"""

    __tablename__ = "student_custom_reminder"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    remind_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    repeat_rule: Mapped[str] = mapped_column(String(16), nullable=False, default="once")  # once/daily
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="custom")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")  # pending/sent/cancelled
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    related_id: Mapped[int | None] = mapped_column(BigInteger)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class OverseasStudyPolicy(Base):
    """海外升学政策库（供生活支持关键词触发与个性化推荐）。"""

    __tablename__ = "overseas_study_policy"

    id: Mapped[int] = _id()
    country: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    target_audience: Mapped[str | None] = mapped_column(String(255))
    discount_policy: Mapped[str | None] = mapped_column(Text)
    video_url: Mapped[str | None] = mapped_column(String(512))
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class OverseasPromoVideo(Base):
    """各国家/地区宣传短视频库。"""

    __tablename__ = "overseas_promo_video"

    id: Mapped[int] = _id()
    country: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    video_url: Mapped[str] = mapped_column(String(512), nullable=False)
    cover_url: Mapped[str | None] = mapped_column(String(512))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentLifeInterest(Base):
    """学生在生活支持/升学政策中表达的兴趣线索（含是否感兴趣与顾问跟进状态）。"""

    __tablename__ = "student_life_interest"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    country: Mapped[str | None] = mapped_column(String(64))
    keyword: Mapped[str | None] = mapped_column(String(128))
    matched_policy_id: Mapped[int | None] = mapped_column(BigInteger)
    interested: Mapped[int | None] = mapped_column(Integer)  # None=待确认, 1=感兴趣, 0=不感兴趣
    preferred_country: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="asked")  # asked/interested/not_interested/recommended/handover
    consultant_id: Mapped[int | None] = mapped_column(BigInteger)
    note: Mapped[str | None] = mapped_column(Text)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentHumanHandover(Base):
    """人工转接记录：负责老师优先，无老师时转对应顾问。"""

    __tablename__ = "student_human_handover"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)  # psych_crisis/business_risk/life_interest/exam_apply
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)
    handover_user_id: Mapped[int | None] = mapped_column(BigInteger)
    handover_role: Mapped[str | None] = mapped_column(String(32))  # teacher/consultant
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")  # pending/accepted/closed
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentGuardianAuthorization(Base):
    """家长/监护人单独访问授权（默认无权限，逐人授权）。"""

    __tablename__ = "student_guardian_authorization"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    guardian_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    relation: Mapped[str | None] = mapped_column(String(32))
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default="read")  # read
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")  # active/revoked
    authorized_by: Mapped[int | None] = mapped_column(BigInteger)
    authorized_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


# ============================================================
# P0 阳光服务链：进度时间轴证据 / SLA 超时 / 文书确认 / 顾问交接
# ============================================================
class StudentProgressEvent(Base):
    """申请进度时间轴事件（含证据附件：网申截图、邮件原文、回执、文书版本等）。"""

    __tablename__ = "student_progress_event"

    id: Mapped[int] = _id()
    progress_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, default="update")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)
    stage: Mapped[str | None] = mapped_column(String(32))
    evidence: Mapped[list | None] = mapped_column(JSON)  # [{name,url,note}]
    operator_id: Mapped[int | None] = mapped_column(BigInteger)
    operator_name: Mapped[str | None] = mapped_column(String(64))
    create_time: Mapped[datetime] = _ct()


class StudentProgressSlaLog(Base):
    """SLA 超时预警发送去重日志（同一节点/级别/天只发一次）。"""

    __tablename__ = "student_progress_sla_log"
    __table_args__ = (
        UniqueConstraint("progress_id", "level", "sent_date", name="uk_progress_sla_daily"),
    )

    id: Mapped[int] = _id()
    progress_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)  # warning/overdue
    reason: Mapped[str | None] = mapped_column(Text)
    sent_date: Mapped[date] = mapped_column(Date, nullable=False)
    create_time: Mapped[datetime] = _ct()


class StudentDocument(Base):
    """文书版本库：学生/监护人确认后生效，每次修改保留历史版本。"""

    __tablename__ = "student_document"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    content: Mapped[str | None] = mapped_column(Text)
    file_url: Mapped[str | None] = mapped_column(String(512))
    change_note: Mapped[str | None] = mapped_column(String(255))
    previous_id: Mapped[int | None] = mapped_column(BigInteger)
    is_current: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # pending_student/pending_guardian/confirmed/rejected
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending_student")
    student_confirmed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    student_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    student_comment: Mapped[str | None] = mapped_column(Text)
    guardian_confirmed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    guardian_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    guardian_comment: Mapped[str | None] = mapped_column(Text)
    rejected_by_role: Mapped[str | None] = mapped_column(String(16))
    reject_reason: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[int | None] = mapped_column(BigInteger)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


class StudentDocumentConfirmation(Base):
    """文书确认/驳回留痕（学生与授权监护人分别确认）。"""

    __tablename__ = "student_document_confirmation"

    id: Mapped[int] = _id()
    document_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    confirmer_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    confirmer_role: Mapped[str] = mapped_column(String(16), nullable=False)  # student/guardian
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # confirmed/rejected
    comment: Mapped[str | None] = mapped_column(Text)
    create_time: Mapped[datetime] = _ct()


class StudentConsultantHandover(Base):
    """顾问数字交接包：规划思路/已做决策/待办/风险提示 + 自动快照。"""

    __tablename__ = "student_consultant_handover"

    id: Mapped[int] = _id()
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    from_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    to_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    plan_summary: Mapped[str | None] = mapped_column(Text)
    decisions: Mapped[str | None] = mapped_column(Text)
    todos: Mapped[list | None] = mapped_column(JSON)  # [{title,due_date,status}]
    risk_notes: Mapped[str | None] = mapped_column(Text)
    snapshot: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")  # pending/accepted/cancelled
    created_by: Mapped[int | None] = mapped_column(BigInteger)
    accepted_by: Mapped[int | None] = mapped_column(BigInteger)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    create_time: Mapped[datetime] = _ct()
    update_time: Mapped[datetime] = _ut()


# 新表清单（用于启动迁移）
NEW_TABLES = [
    StudentChatSession,
    StudentChatMessage,
    StudentHighRiskAlert,
    StudentUpsellConsent,
    StudentUpsellLead,
    StudentReferral,
    StudentDeadlineSetting,
    StudentDeadlineReminderLog,
    StudentNotifyOutbox,
    EmotionKnowledge,
    WellbeingContent,
    StudentChatFlow,
    StudentExamApplication,
    StudentCustomReminder,
    OverseasStudyPolicy,
    OverseasPromoVideo,
    StudentLifeInterest,
    StudentHumanHandover,
    StudentGuardianAuthorization,
    StudentProgressEvent,
    StudentProgressSlaLog,
    StudentDocument,
    StudentDocumentConfirmation,
    StudentConsultantHandover,
]
