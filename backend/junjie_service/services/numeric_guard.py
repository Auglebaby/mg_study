"""AI 自由文本的数值护栏：所有量化表述必须能回指到服务端指标原值。

适用范围：M5-08 看板解读这类“后端拿到模型输出后再交付”的链路。护栏只信
服务端评估结果，不信模型自报的数字或单位；它检查摘要全部文本字段，发现
未授权数字、改写/四舍五入后的数字、单位与指标不一致、中文数字表述时拒绝。

边界：这是词法级硬校验，用来阻断编造与改写数字，不替代指标口径、时间范围和
业务因果判断；模型仍可能把两个都正确的数值放错指标名称。提示词要求逐项
对应指标，人工仍需结合标签与上下文复核。日期只允许本期/上期权威区间。
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

_FULLWIDTH_TRANSLATION = str.maketrans(
    {
        **{chr(0xFF10 + i): str(i) for i in range(10)},
        "．": ".",
        "＋": "+",
        "－": "-",
        "−": "-",
        "％": "%",
    }
)

_NUMBER_RE = re.compile(
    r"(?<![0-9A-Za-z_.])[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?:[eE][+-]?\d+)?(?![0-9])"
)
_ASCII_DIGIT_RE = re.compile(r"\d")

_ISO_DATE_RE = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_CN_FULL_DATE_RE = re.compile(r"(?<!\d)(\d{4})年(\d{1,2})月(\d{1,2})日?(?!\d)")
_CN_YEAR_MONTH_RE = re.compile(r"(?<!\d)(\d{4})年(\d{1,2})月")
_CN_MONTH_DAY_RE = re.compile(r"(?<!\d)(\d{1,2})月(\d{1,2})日")
_CN_YEAR_RE = re.compile(r"(?<!\d)(\d{4})年")
_CN_MONTH_RE = re.compile(r"(?<!\d)(\d{1,2})月")

_CN_NUMERAL = "零〇一二两三四五六七八九十百千万亿兆点"
_CN_NUMERAL_START = "零〇一二两三四五六七八九十"
_UNAUTHORIZED_CN_NUMBER_RES = (
    re.compile(rf"百分之[{_CN_NUMERAL}]+"),
    re.compile(rf"[{_CN_NUMERAL}]+分之[{_CN_NUMERAL}]+"),
    re.compile(
        rf"[{_CN_NUMERAL_START}][{_CN_NUMERAL}]*(?:(?:余|多|几)?(?:个百分点|百分点|小时|分钟|万元|亿元|元|人次|人|条|件|份|次|名|"
        r"倍|成|天|年|个月|周)|余|多|几)"
    ),
    re.compile(r"(?:数|几)[十百千万亿]+"),
)

# 单位只用于校验“数字后的显式单位”是否与指标事实匹配；不是单位的普通汉字不会命中。
_KNOWN_UNITS = {
    "%",
    "个百分点",
    "百分点",
    "小时",
    "分钟",
    "万元",
    "亿元",
    "万",
    "亿",
    "元",
    "人次",
    "人",
    "条",
    "件",
    "份",
    "次",
    "分",
    "名",
    "个",
    "项",
    "倍",
    "成",
    "天",
    "日",
    "周",
    "个月",
    "月",
    "年",
}


class SummaryNumberError(ValueError):
    """模型自由文本没有通过服务端数值护栏。"""


def _normalize_unit(unit: Any) -> str:
    if unit is None:
        return ""
    return str(unit).strip().replace("％", "%")


def _to_decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        if isinstance(value, Decimal):
            number = value
        elif isinstance(value, (int, float)):
            number = Decimal(str(value))
        elif isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            number = Decimal(text)
        else:
            return None
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _authoritative_numbers(metrics: Any) -> dict[Decimal, set[str]]:
    if not isinstance(metrics, list):
        raise SummaryNumberError("服务端缺少指标事实，无法校验摘要数字")
    allowed: dict[Decimal, set[str]] = {}
    for metric in metrics:
        if not isinstance(metric, Mapping):
            continue
        number = _to_decimal(metric.get("value"))
        if number is None:
            continue
        allowed.setdefault(number, set()).add(_normalize_unit(metric.get("unit")))
    return allowed


def _period_dates(period: Any, report_date: Any) -> set[date]:
    raw_values: list[Any] = []
    if report_date is not None:
        raw_values.append(report_date)
    if isinstance(period, Mapping):
        raw_values.extend(period.values())
    result: set[date] = set()
    for value in raw_values:
        if isinstance(value, datetime):
            result.add(value.date())
            continue
        if isinstance(value, date):
            result.add(value)
            continue
        if not isinstance(value, str):
            continue
        text = value.strip()
        if not re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", text):
            continue
        try:
            result.add(date.fromisoformat(text))
        except ValueError:
            continue
    return result


def _make_date(year: str, month: str, day: str) -> date:
    try:
        return date(int(year), int(month), int(day))
    except ValueError as exc:
        raise SummaryNumberError("摘要引用了无效日期") from exc


def _mask_dates(text: str, allowed_dates: set[date], field: str) -> str:
    """把权威区间内的日期替换为空格；区间外或无效日期直接拒绝。"""
    years = {item.year for item in allowed_dates}
    months = {item.month for item in allowed_dates}
    month_days = {(item.month, item.day) for item in allowed_dates}

    def replace(pattern: re.Pattern[str], source: str, resolver: Any) -> str:
        def callback(match: re.Match[str]) -> str:
            if not resolver(match):
                raise SummaryNumberError(f"{field} 引用了服务端指标区间外的日期")
            return " " * len(match.group(0))

        return pattern.sub(callback, source)

    def full_date(match: re.Match[str]) -> bool:
        return _make_date(match.group(1), match.group(2), match.group(3)) in allowed_dates

    def full_cn_date(match: re.Match[str]) -> bool:
        return _make_date(match.group(1), match.group(2), match.group(3)) in allowed_dates

    text = replace(_ISO_DATE_RE, text, full_date)
    text = replace(_CN_FULL_DATE_RE, text, full_cn_date)
    text = replace(_CN_YEAR_MONTH_RE, text, lambda m: int(m.group(1)) in years and int(m.group(2)) in months and 1 <= int(m.group(2)) <= 12)
    text = replace(_CN_MONTH_DAY_RE, text, lambda m: (int(m.group(1)), int(m.group(2))) in month_days)
    text = replace(_CN_YEAR_RE, text, lambda m: int(m.group(1)) in years)
    text = replace(_CN_MONTH_RE, text, lambda m: 1 <= int(m.group(1)) <= 12 and int(m.group(1)) in months)
    return text


def _check_text(
    text: str,
    *,
    field: str,
    allowed: dict[Decimal, set[str]],
    allowed_dates: set[date],
    units: list[str],
) -> None:
    normalized = text.translate(_FULLWIDTH_TRANSLATION)
    masked = _mask_dates(normalized, allowed_dates, field)
    for pattern in _UNAUTHORIZED_CN_NUMBER_RES:
        if pattern.search(masked):
            raise SummaryNumberError(f"{field} 含未经服务端指标源授权的文字数字表述")

    for match in _NUMBER_RE.finditer(masked):
        token = match.group(0)
        try:
            number = Decimal(token.replace(",", ""))
        except InvalidOperation as exc:
            raise SummaryNumberError(f"{field} 含无法解析的数字") from exc
        if not number.is_finite():
            raise SummaryNumberError(f"{field} 含非有限数字")
        if number not in allowed:
            raise SummaryNumberError(f"{field} 含未经服务端指标源授权的数字")
        remainder = masked[match.end() :].lstrip()
        unit = next((candidate for candidate in units if remainder.startswith(candidate)), "")
        if unit and unit not in allowed[number]:
            raise SummaryNumberError(f"{field} 数字与指标单位不一致")

    leftover = _NUMBER_RE.sub(" ", masked)
    if _ASCII_DIGIT_RE.search(leftover):
        raise SummaryNumberError(f"{field} 含格式异常或无法校验的数字")


def assert_summary_numbers_grounded(summary: Mapping[str, Any], evidence: Mapping[str, Any]) -> None:
    """校验 summary/highlights/risks/suggestions 的全部文本；不通过即抛异常。"""
    if not isinstance(summary, Mapping) or not isinstance(evidence, Mapping):
        raise SummaryNumberError("摘要或服务端指标事实结构异常，无法校验数字")
    metrics = evidence.get("metrics")
    allowed = _authoritative_numbers(metrics)
    allowed_dates = _period_dates(evidence.get("period"), evidence.get("report_date"))
    units = sorted(
        _KNOWN_UNITS | {_normalize_unit(item.get("unit")) for item in metrics if isinstance(item, Mapping) and item.get("unit")},
        key=len,
        reverse=True,
    )
    texts: list[tuple[str, str]] = []
    for key in ("summary", "highlights", "risks", "suggestions"):
        value = summary.get(key)
        if isinstance(value, str):
            texts.append((key, value))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                if isinstance(item, str):
                    texts.append((f"{key}[{index}]", item))
    for field, text in texts:
        _check_text(text, field=field, allowed=allowed, allowed_dates=allowed_dates, units=units)


__all__ = ["SummaryNumberError", "assert_summary_numbers_grounded"]
