"""M2-06/M2-09 槽位抽取：学历、国家、专业、预算、时间线、姓名、联系方式。"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from ..utils import find_contact

EDUCATION_WORDS: List[Tuple[str, List[str]]] = [
    ("博士", ["博士", "phd", "博士生"]),
    ("硕士", ["硕士", "研究生", "研一", "研二", "研三", "master"]),
    ("本科", ["本科", "大四", "大三", "大二", "大一", "在读大学", "大学生", "学士", "应届本科"]),
    ("专科", ["大专", "专科", "高职"]),
    ("高中", ["高中", "高三", "高二", "高一", "普高", "高考", "应往届高中", "中专"]),
    ("初中", ["初中", "初三", "初二", "初一", "中考", "应往届初中"]),
]

COUNTRIES = ["新加坡", "德国", "马来西亚", "英国", "澳大利亚", "澳洲", "美国", "日本", "香港", "加拿大", "法国", "韩国"]

MAJORS = [
    "计算机", "软件", "人工智能", "数据", "电子", "机械", "土木", "建筑", "金融", "会计",
    "商科", "工商管理", "市场营销", "经济学", "传媒", "设计", "艺术", "音乐", "护理",
    "医学", "法学", "教育", "英语", "翻译", "酒店管理", "旅游管理", "物流", "化学", "生物",
]

TIMELINE_PATTERNS = [
    (r"(20\d{2})\s*年?\s*([春夏秋冬])?季?", "exact"),
    (r"(今年|明年|后年)", "relative"),
    (r"(春季|秋季|9月|3月|年初|年中|年底)", "season"),
    (r"(尽快|越快越好|马上|近期|下个月|高考后|毕业后|专升本后)", "asap"),
]

BUDGET_RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|~|—|到|至)\s*(\d+(?:\.\d+)?)\s*(万|w|W|元)?")
BUDGET_SINGLE_RE = re.compile(r"(?:预算|最多|大概|不超过|控制在|准备|有)\s*(\d+(?:\.\d+)?)\s*(万|w|W|元|块)?")
BUDGET_WAN_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(万|w|W)")

NAME_RE = re.compile(r"(?:我叫|姓名是|名字是|叫我|我是)\s*([\u4e00-\u9fa5A-Za-z·]{2,12})")


def norm_country(text: str) -> Optional[str]:
    t = text or ""
    if "澳洲" in t or "澳大利亚" in t:
        return "澳大利亚"
    for c in COUNTRIES:
        if c in t:
            return c
    return None


def extract_slots(text: str, current: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    current = dict(current or {})
    slots = {
        "education": current.get("education"),
        "country": current.get("country"),
        "major": current.get("major"),
        "budget": current.get("budget"),
        "budget_max": current.get("budget_max"),
        "timeline": current.get("timeline"),
        "name": current.get("name"),
        "contact": current.get("contact"),
    }
    t = text or ""

    # 学历
    for edu, words in EDUCATION_WORDS:
        if any(w in t.lower() for w in words):
            slots["education"] = edu
            break
    # 国家
    country = norm_country(t)
    if country:
        slots["country"] = country
    # 专业
    for m in MAJORS:
        if m in t:
            slots["major"] = m
            break
    # 时间线
    for pat, _kind in TIMELINE_PATTERNS:
        m = re.search(pat, t)
        if m:
            slots["timeline"] = m.group(0).strip()
            break
    # 预算
    m = BUDGET_RANGE_RE.search(t)
    if m:
        hi = float(m.group(2))
        unit = (m.group(3) or "").lower()
        if unit in ("万", "w") or hi < 1000:
            hi *= 10000
        slots["budget"] = f"{m.group(0).strip()}"
        slots["budget_max"] = int(hi)
    else:
        m = BUDGET_WAN_RE.search(t)
        if m:
            slots["budget"] = f"{m.group(1)}{m.group(2)}"
            slots["budget_max"] = int(float(m.group(1)) * 10000)
        else:
            m = BUDGET_SINGLE_RE.search(t)
            if m:
                num = float(m.group(1))
                unit = (m.group(2) or "").lower()
                if unit in ("万", "w") or num < 100:
                    num *= 10000
                slots["budget"] = f"{m.group(0).strip()}"
                slots["budget_max"] = int(num)
    if "预算有限" in t or "便宜" in t or "免费" in t:
        slots["budget"] = "预算有限"
        if slots["budget_max"] is None:
            slots["budget_max"] = 100000

    # 姓名
    m = NAME_RE.search(t)
    if m:
        raw = m.group(1)
        # 避免把“上海”之类截进来；过滤明显不是名字的后缀
        if len(raw) >= 2 and not re.search(r"(大学|学院|高中|初中|本科|硕士|新加坡|德国|留学|咨询|问题)", raw):
            slots["name"] = raw
    # 联系方式
    contact = find_contact(t)
    if contact:
        slots["contact"] = contact
    # 从当前保留
    return slots


def missing_for_recommend(slots: Dict[str, Any]) -> List[str]:
    missing = []
    if not slots.get("education"):
        missing.append("education")
    if not slots.get("country"):
        missing.append("country")
    return missing


def clarify_question(missing: List[str]) -> str:
    labels = {"education": "目前的学历（初中/高中/本科/硕士等）", "country": "意向国家（如新加坡、德国）"}
    parts = [labels[m] for m in missing if m in labels]
    if not parts:
        return ""
    return "为了给您更合适的建议，想再确认一下：" + "、".join(parts) + "？"


def missing_for_event(slots: Dict[str, Any]) -> List[str]:
    missing = []
    if not slots.get("name"):
        missing.append("name")
    if not slots.get("contact"):
        missing.append("contact")
    return missing
