"""本地联调：向数据库插入一批信息齐全的潜在客户档案（potential_customer_profile + profile_evidence）。

用法（仓库根目录）：
    python -m backend.zenan_service.scripts.seed_complete_potentials

特性：
- 幂等：按 visitor_session_id = 'seed-complete-NN' 识别已写入的种子，存在则跳过；
- 信息齐全：22 个标准字段全部写入 profile_evidence（source_type=employee_entry），
  再由画像引擎重新计算并回填 dimension_scores / composite_score / threshold_level；
- 默认使用与 zenan_service 相同的数据库配置（DB_DSN / MYSQL_*）；
  MySQL 不可用时按 ZENAN_DB_FALLBACK 降级到本地 SQLite 自测库。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_SERVICE_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _SERVICE_DIR.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.zenan_service.config import Settings  # noqa: E402
from backend.zenan_service.db import Database  # noqa: E402
from backend.zenan_service.models import PotentialCustomerProfile, ProfileEvidence  # noqa: E402
from backend.zenan_service.services.profile_evidence_service import (  # noqa: E402
    _add_evidence_row,
    _base_prior,
    evaluate_and_write_cache,
)
from backend.zenan_service.services.profile_fields import FIELD_ORDER  # noqa: E402

SEED_TAG = "seed-complete-"
SOURCE_TYPE = "employee_entry"

# 10 位信息齐全的潜在客户（覆盖新加坡本硕 / 新加坡专升本 / 德国双元制等方向）
PERSONAS: list[dict[str, Any]] = [
    {
        "key": "linruoxi",
        "customer_name": "林若溪",
        "phone": "13700001001",
        "email": "linruoxi@example.com",
        "gender": "女",
        "age": 15,
        "education": "初中毕业",
        "school": "苏州市振华中学",
        "major": "初中课程（理科方向）",
        "gpa": "92/100",
        "ielts": 5.0,
        "toefl": 62,
        "german_level": "A1",
        "language_scores": "英语基础扎实，雅思模拟 5.0 / 托福 62；德语 A1 入门",
        "intended_country": "新加坡",
        "intended_major": "计算机科学与技术",
        "intended_degree": "本科",
        "budget": "18-22万/年",
        "timeline": "2027年3月",
        "source_channel": "official_web",
        "location": "苏州",
        "core_demand": "留学、升学",
        "profile_summary": "初三毕业，理科成绩优秀，希望提前规划新加坡 2+2 定向本科，家长支持留学，预算充足。",
    },
    {
        "key": "zhouzimo",
        "customer_name": "周子墨",
        "phone": "13700001002",
        "email": "zhouzimo@example.com",
        "gender": "男",
        "age": 18,
        "education": "高中毕业",
        "school": "南京师范大学附属中学",
        "major": "理科（物理方向）",
        "gpa": "88/100",
        "ielts": 6.0,
        "toefl": 82,
        "german_level": "A1",
        "language_scores": "雅思 6.0 / 托福 82，英语基础较好",
        "intended_country": "新加坡",
        "intended_major": "人工智能",
        "intended_degree": "本科",
        "budget": "12-15万/年",
        "timeline": "2027年9月",
        "source_channel": "offline_event",
        "location": "南京",
        "core_demand": "出国留学、就业",
        "profile_summary": "高中毕业，想尽快出国读本科，目标新加坡 0.5/1+2 项目，毕业后希望留在新加坡工作。",
    },
    {
        "key": "huangjiayi",
        "customer_name": "黄嘉怡",
        "phone": "13700001003",
        "email": "huangjiayi@example.com",
        "gender": "女",
        "age": 21,
        "education": "大专毕业",
        "school": "无锡职业技术学院",
        "major": "大数据与会计",
        "gpa": "86/100",
        "ielts": 6.0,
        "toefl": 78,
        "german_level": "A1",
        "language_scores": "雅思 6.0 / 托福 78，已通过大学英语六级",
        "intended_country": "新加坡",
        "intended_major": "会计与金融",
        "intended_degree": "本科",
        "budget": "10-15万/年",
        "timeline": "2027年3月",
        "source_channel": "customer_agent",
        "location": "无锡",
        "core_demand": "学历提升、就业",
        "profile_summary": "大专毕业，希望一年制专升本提升学历，预算中等，毕业计划在新加坡就业。",
    },
    {
        "key": "sumingxuan",
        "customer_name": "苏明轩",
        "phone": "13700001004",
        "email": "sumingxuan@example.com",
        "gender": "男",
        "age": 23,
        "education": "本科毕业",
        "school": "苏州大学",
        "major": "软件工程",
        "gpa": "3.5/4",
        "ielts": 7.0,
        "toefl": 100,
        "german_level": "A1",
        "language_scores": "雅思 7.0 / 托福 100，英语流利",
        "intended_country": "新加坡",
        "intended_major": "人工智能与数据科学",
        "intended_degree": "硕士",
        "budget": "25-30万/年",
        "timeline": "2027年9月",
        "source_channel": "self_form",
        "location": "上海",
        "core_demand": "留学、升学、就业",
        "profile_summary": "软件工程本科毕业，目标新加坡一年制硕士，希望提升学历并进入当地科技企业工作。",
    },
    {
        "key": "wuxinyi",
        "customer_name": "吴心怡",
        "phone": "13700001005",
        "email": "wuxinyi@example.com",
        "gender": "女",
        "age": 19,
        "education": "职高毕业",
        "school": "南京财经高等职业技术学校",
        "major": "高星级饭店运营与管理",
        "gpa": "85/100",
        "ielts": 5.5,
        "toefl": 70,
        "german_level": "A1",
        "language_scores": "英语口语良好，雅思 5.5 / 托福 70",
        "intended_country": "新加坡",
        "intended_major": "酒店运营",
        "intended_degree": "专科",
        "budget": "8-12万/年",
        "timeline": "2027年9月",
        "source_channel": "customer_agent",
        "location": "南京",
        "core_demand": "就业、海外就业",
        "profile_summary": "职高酒店管理专业毕业，服务意识强，希望通过新加坡 6+6 酒店运营班进入海外酒店就业。",
    },
    {
        "key": "zhaoyiming",
        "customer_name": "赵一鸣",
        "phone": "13700001006",
        "email": "zhaoyiming@example.com",
        "gender": "男",
        "age": 22,
        "education": "本科毕业",
        "school": "同济大学",
        "major": "机械工程",
        "gpa": "3.6/4",
        "ielts": 6.5,
        "toefl": 90,
        "german_level": "B1",
        "language_scores": "雅思 6.5 / 托福 90；德语 B1（歌德学院证书）",
        "intended_country": "德国",
        "intended_major": "机械工程（双元制）",
        "intended_degree": "其他",
        "budget": "10-15万/年",
        "timeline": "2027年9月",
        "source_channel": "official_web",
        "location": "上海",
        "core_demand": "就业、学历提升",
        "profile_summary": "机械工程本科毕业，倾向德国双元制职业教育，看重实践与就业前景，已自学德语 B1。",
    },
    {
        "key": "sunhaoran",
        "customer_name": "孙浩然",
        "phone": "13700001007",
        "email": "sunhaoran@example.com",
        "gender": "男",
        "age": 25,
        "education": "大专毕业",
        "school": "常州工程职业技术学院",
        "major": "汽车检测与维修技术",
        "gpa": "83/100",
        "ielts": 5.5,
        "toefl": 72,
        "german_level": "A2",
        "language_scores": "英语基础一般，雅思 5.5 / 托福 72；德语 A2",
        "intended_country": "德国",
        "intended_major": "汽车机电一体化（双元制）",
        "intended_degree": "其他",
        "budget": "8-12万/年",
        "timeline": "2027年9月",
        "source_channel": "offline_event",
        "location": "常州",
        "core_demand": "就业、工作",
        "profile_summary": "大专汽修专业毕业，有两年汽修厂实习经历，希望赴德参加双元制培训并留德就业。",
    },
    {
        "key": "maxiaodong",
        "customer_name": "马晓东",
        "phone": "13700001008",
        "email": "maxiaodong@example.com",
        "gender": "男",
        "age": 28,
        "education": "高中毕业",
        "school": "徐州市第一中学",
        "major": "理科",
        "gpa": "82/100",
        "ielts": 5.5,
        "toefl": 70,
        "german_level": "B2",
        "language_scores": "德语 B2，英语可简单交流（雅思 5.5 / 托福 70）",
        "intended_country": "德国",
        "intended_major": "机电一体化（双元制）",
        "intended_degree": "其他",
        "budget": "8-12万/年",
        "timeline": "2027年9月",
        "source_channel": "customer_agent",
        "location": "徐州",
        "core_demand": "就业、长期工作",
        "profile_summary": "高中毕业，动手能力强，已取得德语 B2 证书，希望申请德国双元制机电方向，长期在德工作。",
    },
    {
        "key": "heyutong",
        "customer_name": "何雨桐",
        "phone": "13700001009",
        "email": "heyutong@example.com",
        "gender": "女",
        "age": 20,
        "education": "职高毕业",
        "school": "杭州市旅游职业学校",
        "major": "护理",
        "gpa": "87/100",
        "ielts": 5.5,
        "toefl": 68,
        "german_level": "A1",
        "language_scores": "英语中等，雅思 5.5 / 托福 68；德语 A1 在读",
        "intended_country": "德国",
        "intended_major": "护理（双元制）",
        "intended_degree": "其他",
        "budget": "8-12万/年",
        "timeline": "2027年9月",
        "source_channel": "self_form",
        "location": "杭州",
        "core_demand": "就业、移民",
        "profile_summary": "护理职高毕业，有医院实习经历，希望去德国读双元制护理，长期留在德国发展。",
    },
    {
        "key": "zhengkai",
        "customer_name": "郑凯",
        "phone": "13700001010",
        "email": "zhengkai@example.com",
        "gender": "男",
        "age": 24,
        "education": "本科毕业",
        "school": "江苏大学",
        "major": "计算机科学与技术",
        "gpa": "3.3/4",
        "ielts": 6.5,
        "toefl": 95,
        "german_level": "B1",
        "language_scores": "雅思 6.5 / 托福 95；德语 B1",
        "intended_country": "德国",
        "intended_major": "IT 与数字化（双元制）",
        "intended_degree": "其他",
        "budget": "10-14万/年",
        "timeline": "2027年9月",
        "source_channel": "official_web",
        "location": "南京",
        "core_demand": "就业、移民、学历提升",
        "profile_summary": "计算机本科毕业，希望转轨德国双元制 IT 方向，积累海外工作经验并申请长期居留。",
    },
]


def _persona_fields(persona: dict[str, Any]) -> dict[str, Any]:
    """只取标准字段（FIELD_ORDER 22 项），确保字段齐全（name 映射自 customer_name）。"""
    fields = {key: persona.get(key) for key in FIELD_ORDER if key in persona}
    fields["name"] = persona["customer_name"]
    return {key: fields[key] for key in FIELD_ORDER}


def main() -> None:
    settings = Settings.from_env()
    db = Database(settings)
    db.init()
    print(f"数据库：{db.url_used}{'（已降级 SQLite，仅自测）' if db.fallback_used else ''}")

    created: list[tuple[str, int, str, Any]] = []
    updated: list[tuple[str, int, str, Any]] = []
    unchanged: list[str] = []
    session = db.session()
    try:
        for index, persona in enumerate(PERSONAS, start=1):
            seed_session = f"{SEED_TAG}{index:02d}"
            existing = (
                session.query(PotentialCustomerProfile)
                .filter_by(visitor_session_id=seed_session)
                .order_by(PotentialCustomerProfile.id)
                .first()
            )
            fields = _persona_fields(persona)
            is_new = existing is None
            if is_new:
                row = PotentialCustomerProfile(
                    visitor_session_id=seed_session,
                    customer_name=persona["customer_name"],
                    contact_info=persona["phone"],
                    source_channel=persona["source_channel"],
                    has_competitor_flag=0,
                )
                session.add(row)
                session.flush()
                existing_keys: set[str] = set()
            else:
                row = existing
                existing_keys = {
                    key
                    for (key,) in session.query(ProfileEvidence.field_key).filter_by(
                        subject_type="potential",
                        subject_id=row.id,
                        source_type=SOURCE_TYPE,
                        status="active",
                    )
                }

            prior = _base_prior(SOURCE_TYPE)
            added = 0
            for field_key, value in fields.items():
                if value is None or (isinstance(value, str) and not value.strip()):
                    continue
                if not is_new and field_key in existing_keys:
                    continue
                evidence = _add_evidence_row(
                    session,
                    subject_type="potential",
                    subject_id=row.id,
                    field_key=field_key,
                    value=value,
                    raw_value=value,
                    source_type=SOURCE_TYPE,
                    source_ref=f"seed:{seed_session}",
                    prior=prior,
                )
                if evidence is not None:
                    added += 1

            if not is_new and added == 0:
                unchanged.append(f"{persona['customer_name']}(id={row.id})")
                continue

            cache = evaluate_and_write_cache(session, "potential", row.id)
            session.commit()
            record = (persona["customer_name"], row.id, cache.get("threshold_level") or "unreached", cache.get("match_score"))
            if is_new:
                created.append(record)
            else:
                updated.append(record)
            print(
                f"{'已写入' if is_new else '已补全'}：{persona['customer_name']} id={row.id} "
                f"字段证据={added}/{len(fields)} 级别={cache.get('threshold_level')} "
                f"适配分={cache.get('match_score')}"
            )
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        db.close()

    print(
        f"完成：新增 {len(created)} 条，补全 {len(updated)} 条，无变化 {len(unchanged)} 条"
        + (f"（{', '.join(unchanged)}）" if unchanged else "")
    )
    for label, records in (("新增", created), ("补全", updated)):
        if not records:
            continue
        counts: dict[str, int] = {}
        for _, _, level, _ in records:
            counts[level] = counts.get(level, 0) + 1
        print(f"{label}级别分布：" + "，".join(f"{k}={v}" for k, v in sorted(counts.items())))


if __name__ == "__main__":
    main()
