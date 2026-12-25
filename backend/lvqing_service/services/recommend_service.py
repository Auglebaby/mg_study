"""M2-06 个性化推荐：结合学历/国家/专业/预算/时间线，缺条件先追问，不夸大承诺。"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from ..models import CourseProject
from .slot_service import clarify_question, missing_for_recommend

logger = logging.getLogger("lvqing.recommend")

DISCLAIMER = "以上建议仅供参考，最终录取、签证与费用以院校及官方最新政策为准。"
SCHEDULE_MARKERS = (
    "入学时间",
    "开学时间",
    "招生时间",
    "申请时间",
    "招生季",
    "申请季",
    "入学",
    "开学",
    "招生",
    "开课",
    "开班",
    "入读",
)
COUNTRY_ALIASES = {
    "澳大利亚": ("澳大利亚", "澳洲"),
    "澳洲": ("澳洲", "澳大利亚"),
}


def _norm_target(text: str) -> str:
    return (text or "").replace("应往届", "").replace("毕业生", "").replace("毕业", "")


def _timeline_matches(timeline: str, project_text: str) -> bool:
    requested = (timeline or "").strip().casefold()
    available = (project_text or "").casefold()
    if not requested or not available:
        return False
    if not any(marker in available for marker in SCHEDULE_MARKERS):
        return False

    year = re.search(r"20\d{2}", requested)
    season = next((term for term in ("春", "夏", "秋", "冬") if term in requested), None)
    if year:
        if season is None:
            return year.group(0) in available
        year_season = re.compile(
            rf"(?:{year.group(0)}.{{0,12}}{season}|{season}.{{0,12}}{year.group(0)})"
        )
        return bool(year_season.search(available))
    if season:
        return season in available

    if any(term in requested for term in ("尽快", "越快越好", "马上", "近期", "下个月")):
        return any(
            term in available
            for term in ("尽快", "越快越好", "马上", "近期", "下个月")
        )
    return requested in available


def recommend(
    db: Session, slots: Dict[str, Any], top_k: int = 3
) -> Dict[str, Any]:
    missing = missing_for_recommend(slots)
    if missing:
        return {
            "need_more_info": True,
            "missing": missing,
            "question": clarify_question(missing),
            "recommendations": [],
            "disclaimer": DISCLAIMER,
            "lead_prompt": "",
        }

    rows = (
        db.query(CourseProject)
        .filter(CourseProject.status == 1)
        .all()
    )
    education = slots.get("education") or ""
    country = slots.get("country") or ""
    major = slots.get("major") or ""
    budget_max = slots.get("budget_max")
    timeline = slots.get("timeline") or ""

    scored: List[Dict[str, Any]] = []
    for row in rows:
        text = " ".join(
            str(x or "")
            for x in (
                row.project_name,
                row.category,
                row.description,
                row.target_audience,
                " ".join(row.tags or []) if isinstance(row.tags, list) else row.tags,
            )
        )
        score = 0.0
        reasons: List[str] = []
        risks: List[str] = []

        if country:
            country_names = COUNTRY_ALIASES.get(country, (country,))
            if not any(name.casefold() in text.casefold() for name in country_names):
                # 用户指定的目的国家是硬条件，不推荐明显属于其他国家的项目。
                continue
            score += 0.35
            reasons.append(f"项目方向匹配您的意向国家「{country}」")

        if education:
            target = _norm_target(row.target_audience or "")
            if education in target or education in text:
                score += 0.25
                reasons.append(f"招生对象包含「{education}」层次")
            else:
                score -= 0.12
                risks.append(f"目标人群为「{row.target_audience or '未注明'}」，请核对是否符合")

        if major:
            if major in text or f"{major}类" in text:
                score += 0.15
                reasons.append(f"与您的专业方向「{major}」相关")
            else:
                risks.append(f"项目资料未明确提到「{major}」方向，建议向顾问确认匹配度")

        price = float(row.price) if row.price is not None else None
        if budget_max is not None:
            if price is None:
                risks.append("项目资料未标明总费用，暂无法核对是否符合预算")
            elif price <= float(budget_max):
                score += 0.15
                reasons.append(f"总费用约 {int(price):,} 元，在预算范围内")
            else:
                continue  # 超出预算，不推荐

        if timeline:
            if _timeline_matches(timeline, text):
                score += 0.05
                reasons.append(f"项目资料注明「{timeline}」相关时间安排")
            else:
                risks.append(f"项目资料未注明与「{timeline}」匹配的招生时间，需向顾问确认")

        if score <= 0:
            continue
        scored.append(
            {
                "id": row.id,
                "project_name": row.project_name,
                "category": row.category,
                "description": row.description,
                "target_audience": row.target_audience,
                "price": price,
                "duration": row.duration,
                "tags": row.tags,
                "match_score": round(min(score, 1.0), 3),
                "reasons": reasons,
                "risks": risks,
            }
        )

    scored.sort(key=lambda x: (-x["match_score"], x["id"]))
    top = scored[:top_k]

    if not top:
        summary = (
            f"结合您的情况（学历：{education}，意向国家：{country}"
            + (f"，专业：{major}" if major else "")
            + "），目前暂未找到完全匹配的在招项目。建议由顾问进一步评估，您也可以考虑其他国家或相近方向。"
        )
    else:
        summary = "为您筛选出以下较匹配的项目，均附匹配理由，供参考："
    return {
        "need_more_info": False,
        "missing": [],
        "question": "",
        "summary": summary,
        "recommendations": top,
        "disclaimer": DISCLAIMER,
        "lead_prompt": "如果您愿意，可以留下姓名和联系方式，我帮您安排顾问提供更详细的方案。",
    }
