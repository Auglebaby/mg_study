"""M1-02 标准字段、标准化口径、模板列与字段标签（规则与 LLM 共用同一套口径）。"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

# 标准字段（顺序即输出顺序；gpa_scale 为 gpa 的派生字段，不计入 missing）
FIELD_ORDER = [
    "name",
    "phone",
    "email",
    "gender",
    "age",
    "education",
    "school",
    "major",
    "gpa",
    "ielts",
    "toefl",
    "german_level",
    "language_scores",
    "intended_country",
    "intended_major",
    "intended_degree",
    "budget",
    "timeline",
    "source_channel",
    "location",
    "core_demand",
    "profile_summary",
]
EXTRA_FIELDS = ["gpa_scale"]
ALL_FIELDS = FIELD_ORDER + EXTRA_FIELDS

# 格式/高确定性字段：规则与 LLM 冲突时规则首选
FORMAT_FIELDS = {"phone", "email", "age", "gender", "gpa", "gpa_scale", "ielts", "toefl"}

EDUCATION_LABELS: dict[str, str] = {
    "junior_high_graduated": "初中毕业",
    "junior_high_reading": "初中/初三在读",
    "senior_high_grade2": "高二在读",
    "senior_high_graduated": "应往届高中毕业",
    "vocational_graduated": "职高/中专/中职/技校毕业",
    "vocational_student": "职高/中专/中职/技校在读",
    "college_graduated": "专科毕业",
    "college_student": "专科在读",
    "bachelor_graduated": "本科毕业",
    "bachelor_student": "本科在读",
    "other": "其他",
}

# 长词在前，保证“本科在读”先于“本科”被识别
_EDUCATION_KEYWORDS: list[tuple[str, str]] = [
    ("初中在读", "junior_high_reading"),
    ("初三在读", "junior_high_reading"),
    ("初中毕业", "junior_high_graduated"),
    ("初中", "junior_high_graduated"),
    ("高二在读", "senior_high_grade2"),
    ("高二", "senior_high_grade2"),
    ("应往届高中毕业", "senior_high_graduated"),
    ("应往届高中", "senior_high_graduated"),
    ("高中毕业", "senior_high_graduated"),
    ("普通高中", "senior_high_graduated"),
    ("普高", "senior_high_graduated"),
    ("高中", "senior_high_graduated"),
    ("职高在读", "vocational_student"),
    ("中专在读", "vocational_student"),
    ("中职在读", "vocational_student"),
    ("技校在读", "vocational_student"),
    ("职高毕业", "vocational_graduated"),
    ("中专毕业", "vocational_graduated"),
    ("中职毕业", "vocational_graduated"),
    ("技校毕业", "vocational_graduated"),
    ("职高", "vocational_graduated"),
    ("中专", "vocational_graduated"),
    ("中职", "vocational_graduated"),
    ("技校", "vocational_graduated"),
    ("专科在读", "college_student"),
    ("大专在读", "college_student"),
    ("专科毕业", "college_graduated"),
    ("大专毕业", "college_graduated"),
    ("专科", "college_graduated"),
    ("大专", "college_graduated"),
    ("本科在读", "bachelor_student"),
    ("大学在读", "bachelor_student"),
    ("本科", "bachelor_graduated"),
    ("硕士研究生", "other"),
    ("硕士", "other"),
    ("研究生", "other"),
    ("其他", "other"),
]

TEMPLATE_COLUMNS = [
    "姓名",
    "手机号",
    "邮箱",
    "性别",
    "年龄",
    "学历",
    "院校",
    "专业",
    "GPA",
    "语言成绩",
    "意向国家/地区",
    "意向专业",
    "意向学位",
    "预算",
    "时间线",
    "来源渠道",
    "原始描述",
]
TEMPLATE_REQUIRED_HINT = "姓名必填，手机号/邮箱至少填一个"
FREE_TEXT_COLUMNS = {"原始描述"}

TEMPLATE_COLUMN_TO_FIELD: dict[str, str] = {
    "姓名": "name",
    "手机号": "phone",
    "邮箱": "email",
    "性别": "gender",
    "年龄": "age",
    "学历": "education",
    "院校": "school",
    "专业": "major",
    "GPA": "gpa",
    "语言成绩": "language_scores",
    "意向国家/地区": "intended_country",
    "意向国家": "intended_country",
    "目标国家": "intended_country",
    "意向地区": "intended_country",
    "意向专业": "intended_major",
    "意向学位": "intended_degree",
    "预算": "budget",
    "时间线": "timeline",
    "来源渠道": "source_channel",
}

FIELD_LABELS: dict[str, list[str]] = {
    "name": ["姓名", "名字", "客户姓名", "学员姓名", "name"],
    "phone": ["手机号", "手机号码", "手机", "联系电话", "电话号码", "电话", "联系方式", "phone", "mobile"],
    "email": ["电子邮箱", "邮箱", "邮件", "email"],
    "gender": ["性别", "gender"],
    "age": ["年龄", "age"],
    "education": ["最高学历", "学历", "教育背景", "教育程度", "学历情况", "education"],
    "school": ["毕业院校", "就读院校", "院校", "学校", "school"],
    "major": ["所学专业", "专业", "major"],
    "gpa": ["平均分", "绩点", "均分", "GPA", "gpa"],
    "ielts": ["雅思成绩", "雅思", "IELTS", "ielts"],
    "toefl": ["托福成绩", "托福", "TOEFL", "toefl"],
    "german_level": ["德语水平", "德语等级", "German", "德语"],
    "language_scores": ["语言成绩", "language_scores"],
    "intended_country": ["意向国家/地区", "意向国家", "目标国家", "意向地区", "intended_country"],
    "intended_major": ["意向专业", "目标专业", "计划专业", "intended_major"],
    "intended_degree": ["意向学位", "目标学位", "申请学位", "intended_degree"],
    "budget": ["留学预算", "费用预算", "预算", "budget"],
    "timeline": ["入学时间", "时间线", "计划时间", "timeline"],
    "source_channel": ["来源渠道", "获客渠道", "来源", "source_channel"],
    "location": ["所在城市", "现居地", "常驻地", "所在地", "当前位置", "城市", "location"],
    "core_demand": ["核心需求", "需求", "诉求", "core_demand"],
    "profile_summary": ["个人概述", "客户概述", "自我描述", "个人描述", "概述", "简介", "profile_summary"],
    "gpa_scale": ["gpa尺度", "gpa_scale", "绩点制"],
}

RECORD_KEY_TO_FIELD: dict[str, str] = {}
for _f, _labels in FIELD_LABELS.items():
    for _l in _labels:
        RECORD_KEY_TO_FIELD[_l.strip().lower()] = _f
    RECORD_KEY_TO_FIELD[_f] = _f
for _col, _f in TEMPLATE_COLUMN_TO_FIELD.items():
    RECORD_KEY_TO_FIELD[_col.strip().lower()] = _f
RECORD_KEY_TO_FIELD.pop("原始描述", None)

_STRING_FIELDS = {
    "name",
    "school",
    "major",
    "intended_major",
    "location",
    "profile_summary",
    "language_scores",
}
_PHONE_RE = re.compile(r"1[3-9]\d{9}")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def normalize_phone(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    text = re.sub(r"[\s\-()（）]", "", text)
    if text.startswith("+86"):
        text = text[3:]
    elif text.startswith("86") and len(text) == 13:
        text = text[2:]
    m = _PHONE_RE.search(text)
    return m.group(0) if m else None


def normalize_email(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    m = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    if not m:
        return None
    email = m.group(0)
    return email if _EMAIL_RE.match(email) else None


def normalize_gender(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("m", "male", "男", "男性"):
        return "M"
    if text in ("f", "female", "女", "女性"):
        return "F"
    if text in ("u", "unknown", "未知", "其他", "不确定", ""):
        return "U" if text else None
    return None


def normalize_age(value: Any) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    m = re.search(r"(\d{1,2})\s*岁?", text)
    if not m:
        return None
    age = int(m.group(1))
    return age if 10 <= age <= 70 else None


def normalize_education(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text in EDUCATION_LABELS:
        return text
    low = text.lower()
    # 「本科（大三在读）」「目前读大三」这类写法不完全命中「本科在读」关键词：
    # 只要含本科/大学/大一二三，并带在读或年级信息，就按本科在读处理，不能落成本科毕业。
    if (
        "本科" in text
        or "大学" in text
        or "bachelor" in low
        or re.search(r"大[一二三四1-4]", text)
    ) and ("在读" in text or "student" in low or re.search(r"大[一二三四1-4]", text)):
        return "bachelor_student"
    for kw, code in _EDUCATION_KEYWORDS:
        if kw.lower() in low:
            return code
    if "bachelor" in low:
        return "bachelor_student" if ("在读" in text or "student" in low) else "bachelor_graduated"
    if "college" in low or "associate" in low:
        return "college_student" if ("在读" in text or "student" in low) else "college_graduated"
    if "vocational" in low:
        return "vocational_student" if ("在读" in text or "student" in low) else "vocational_graduated"
    if "senior high" in low or "high school" in low:
        return "senior_high_graduated"
    if "junior high" in low or "middle school" in low:
        return "junior_high_graduated"
    if "master" in low:
        return "other"
    return None


def normalize_gpa(value: Any) -> tuple[float, int | None] | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        if v < 0 or v > 100:
            return None
        return (v, 100 if v > 5 else None)
    text = str(value).strip()
    m = re.search(r"(\d{1,3}(?:\.\d+)?)(?:\s*/\s*(\d{1,3}(?:\.\d+)?))?", text)
    if not m:
        return None
    v = float(m.group(1))
    if v < 0 or v > 100:
        return None
    scale: int | None = None
    if m.group(2):
        s = float(m.group(2))
        if s != int(s) or int(s) not in (4, 5, 100):
            return None
        scale = int(s)
    if scale is None and v > 5:
        scale = 100
    if scale == 4 and v > 4.0001:
        return None
    if scale == 5 and v > 5.0001:
        return None
    if scale == 100 and v > 100:
        return None
    return (v, scale)


def normalize_gpa_scale(value: Any) -> int | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    m = re.search(r"(4|5|100)", text)
    return int(m.group(1)) if m else None


def normalize_ielts(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        v = float(value)
    else:
        m = re.search(r"(\d(?:\.\d)?)", str(value))
        if not m:
            return None
        v = float(m.group(1))
    return v if 0 <= v <= 9 else None


def normalize_toefl(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        v = float(value)
    else:
        m = re.search(r"(\d{2,3})", str(value))
        if not m:
            return None
        v = float(m.group(1))
    if v != int(v):
        return None
    iv = int(v)
    return iv if 0 <= iv <= 120 else None


def normalize_german_level(value: Any) -> str | None:
    if value is None:
        return None
    m = re.search(r"(A1|A2|B1|B2|C1|C2)", str(value).upper())
    return m.group(1) if m else None


def normalize_intended_country(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if "新加坡" in text or "留新" in text or text.lower() in ("singapore", "sg"):
        return "新加坡"
    if "德国" in text or "留德" in text or "中德" in text or text.lower() in ("germany", "de"):
        return "德国"
    others = ("英国", "美国", "澳洲", "澳大利亚", "加拿大", "香港", "澳门", "日本", "韩国", "欧洲", "亚洲", "爱尔兰", "新西兰", "法国", "荷兰", "马来西亚", "泰国", "其他", "other")
    if any(k in text for k in others):
        return "其他"
    if text.lower() in ("unknown", "未知", "不确定", "无", "none", "n/a", "-"):
        return None
    # 枚举只区分 新加坡 / 德国 / 其他：其余非空国家或地区统一归为“其他”
    return "其他"


def normalize_intended_degree(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    low = text.lower()
    if not text:
        return None
    if "本科" in text or "学士" in text or "bachelor" in low or "专升本" in text:
        return "bachelor"
    if "硕士" in text or "研究生" in text or "master" in low or "本硕连读" in text:
        return "master"
    if text in ("其他", "other", "专科", "college", "diploma"):
        return "other"
    return None


def normalize_budget(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if isinstance(value, dict) and "raw" in value:
        text = str(value.get("raw") or "").strip()
        if not text and value.get("min_rmb") is not None:
            return {
                "raw": str(value),
                "min_rmb": int(value.get("min_rmb") or 0),
                "max_rmb": int(value.get("max_rmb") or value.get("min_rmb") or 0),
                "period": value.get("period") or "unknown",
            }
    else:
        text = str(value).strip()
    if not text:
        return None
    if re.search(r"(?:/|每|一)\s*年", text):
        period = "year"
    elif re.search(r"(?:总|一共|全部|总计)", text):
        period = "total"
    else:
        period = "unknown"
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]
    if not nums:
        return None
    nums = nums[:2]
    if "万" in text or re.search(r"\dw\b", text, re.I):
        factor = 10000
    elif "元" in text:
        factor = 1
    else:
        factor = 10000 if max(nums) <= 100 else 1
    lo = int(round(nums[0] * factor))
    hi = int(round(nums[-1] * factor))
    if len(nums) == 1:
        hi = lo
    if lo > hi:
        lo, hi = hi, lo
    if lo <= 0:
        return None
    return {"raw": text, "min_rmb": lo, "max_rmb": hi, "period": period}


def normalize_timeline(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    season: int | None = None
    for kw, mm in (
        ("春", 3),
        ("秋", 9),
        ("夏", 6),
        ("冬", 12),
        ("spring", 3),
        ("fall", 9),
        ("summer", 6),
        ("winter", 12),
    ):
        if kw.lower() in text.lower():
            season = mm
            break
    m = re.search(r"(20\d{2})", text)
    if m:
        year = int(m.group(1))
        mm = re.search(r"(?:年|[-/.])\s*(\d{1,2})", text[m.end():])
        if mm and 1 <= int(mm.group(1)) <= 12:
            return f"{year}-{int(mm.group(1)):02d}"
        if season:
            return f"{year}-{season:02d}"
        return str(year)
    if "明年" in text:
        year = datetime.now().year + 1
        return f"{year}-{season:02d}" if season else str(year)
    return text


def normalize_source_channel(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    low = text.lower()
    if not text:
        return None
    if "官网" in text or "official" in low:
        return "official_web"
    if "顾问" in text or "中介" in text or "agent" in low:
        return "customer_agent"
    if "线下" in text or "活动" in text or "讲座" in text or "展会" in text or "offline" in low:
        return "offline_event"
    if "自填" in text or "自主" in text or "表单" in text or "self" in low or "form" in low:
        return "self_form"
    if text in ("其他", "other"):
        return "other"
    return None


_DEMAND_KEYWORDS = ["升学", "就业", "移民", "永居", "工作", "学历提升"]


def normalize_core_demand(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        text = "、".join(str(item) for item in value if item is not None)
    else:
        text = str(value)
    text = text.strip()
    if not text:
        return None
    found = [kw for kw in _DEMAND_KEYWORDS if kw in text]
    if not found:
        found = [text]
    return found


def _string_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        # LLM 可能把「专业方向」等回答成数组，按中文顿号拼回字符串，避免落成 Python 列表字面量。
        text = "、".join(str(item).strip() for item in value if item is not None and str(item).strip())
    else:
        text = str(value).strip()
    return text or None


def normalize_intended_major(value: Any) -> str | None:
    """意向专业允许写多个方向；把逗号/斜杠/「或」统一成顿号，便于规则与 LLM 结果比较。"""
    text = _string_value(value)
    if text is None:
        return None
    text = re.sub(r"\s*[，,、/／]\s*", "、", text)
    text = text.replace("或", "、")
    text = re.sub(r"、+", "、", text).strip("、 ")
    return text or None


def normalize_field(field: str, value: Any) -> tuple[Any, str] | None:
    """把字段原始值按标准口径归一；返回 (归一值, extracted|normalized) 或 None（非法/空）。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    raw = str(value).strip()
    if field in _STRING_FIELDS:
        if field == "intended_major":
            text = normalize_intended_major(value)
            if text is None:
                return None
            return (text, "normalized")
        text = _string_value(value)
        if text is None:
            return None
        return (text, "extracted")
    if field == "phone":
        v = normalize_phone(value)
    elif field == "email":
        v = normalize_email(value)
    elif field == "gender":
        v = normalize_gender(value)
    elif field == "age":
        v = normalize_age(value)
    elif field == "education":
        v = normalize_education(value)
    elif field == "gpa":
        parsed = normalize_gpa(value)
        v = parsed[0] if parsed else None
    elif field == "gpa_scale":
        v = normalize_gpa_scale(value)
    elif field == "ielts":
        v = normalize_ielts(value)
    elif field == "toefl":
        v = normalize_toefl(value)
    elif field == "german_level":
        v = normalize_german_level(value)
    elif field == "intended_country":
        v = normalize_intended_country(value)
    elif field == "intended_degree":
        v = normalize_intended_degree(value)
    elif field == "budget":
        v = normalize_budget(value)
    elif field == "timeline":
        v = normalize_timeline(value)
    elif field == "source_channel":
        v = normalize_source_channel(value)
    elif field == "core_demand":
        v = normalize_core_demand(value)
    else:
        v = _string_value(value)
    if v is None:
        return None
    if isinstance(v, (dict, list)):
        status = "normalized"
    elif field == "phone" or field == "email":
        status = "extracted" if raw == str(v) else "normalized"
    else:
        status = "extracted" if raw == str(v) else "normalized"
    return (v, status)


def is_same_value(a: Any, b: Any) -> bool:
    """归一值相等判断（list 按元素集合、budget 按金额区间比较）。"""
    if isinstance(a, list) and isinstance(b, list):
        return sorted(str(x) for x in a) == sorted(str(x) for x in b)
    if isinstance(a, dict) and isinstance(b, dict):
        keys = ("min_rmb", "max_rmb", "period")
        return all(a.get(k) == b.get(k) for k in keys)
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) < 1e-9
        except (TypeError, ValueError):
            return a == b
    return a == b
