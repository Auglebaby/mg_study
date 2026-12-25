"""Read-only AI analysis of the employee's current daily-report text.

The analysis never writes a report, submits a report, sends a notification or
creates a management observation.  Output is strict JSON and every numeric
mention must also occur in the employee's original text.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

import httpx

from config import Settings
from services.daily_report_service import _checked_day, _ensure_internal
from services.report_permissions import Actor
from services.report_service import ReportServiceError
from services.voice_draft import _BAD_CONTROL, _unique_object

UNAVAILABLE, VALIDATION, UPSTREAM = 4004, 422, 502
_KEYS = ("overall", "completed", "risks_or_gaps", "manager_brief", "suggestions")
_LIST_KEYS = ("completed", "risks_or_gaps", "suggestions")
_TEXT_KEYS = ("overall", "manager_brief")
_LIST_LIMITS = {"completed": 12, "risks_or_gaps": 8, "suggestions": 4}

_ARABIC = re.compile(r"(?P<num>\d+(?:,\d{3})*(?:\.\d+)?)")
_CHINESE = re.compile(
    r"(?P<prefix>百分之)?(?P<num>[零〇一二两三四五六七八九十百千万亿]+)"
    r"(?P<dec>点[零〇一二两三四五六七八九十]+)?"
    r"(?P<pct>[%％])?"
    r"(?P<unit>小时|分钟|个|份|项|次|位|名|天|日|周|月|年|条|笔|批|类|种|套|层|轮|页|段|处|家|所|张|元)?"
)
_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000, "亿": 100000000}


def _ready(s: Settings) -> bool:
    base = str(s.dify_daily_analysis_base_url or "").strip()
    key = str(s.dify_daily_analysis_api_key or "").strip()
    return base.startswith("https://") and bool(key) and key.isascii()


def _unavailable(s: Settings) -> ReportServiceError:
    return ReportServiceError(
        UNAVAILABLE,
        "日报 AI 分析服务尚未配置，本次未分析；原文与保存状态均未改变，可继续手工填写或使用已有功能。",
        {"available": False, "required_env": ["DIFY_DAILY_ANALYSIS_BASE_URL", "DIFY_DAILY_ANALYSIS_API_KEY"]},
    )


def normalize_analysis(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str) or len(raw) > 30000:
        raise ValueError("invalid report_analysis")
    value = json.loads(raw, object_pairs_hook=_unique_object)
    if not isinstance(value, dict) or set(value) != set(_KEYS):
        raise ValueError("invalid keys")
    out: dict[str, Any] = {}
    for key in _TEXT_KEYS:
        text = value[key]
        if not isinstance(text, str) or _BAD_CONTROL.search(text):
            raise ValueError("invalid analysis text")
        text = text.strip()
        if not 10 <= len(text) <= 1600:
            raise ValueError("invalid analysis text length")
        out[key] = text
    for key in _LIST_KEYS:
        rows = value[key]
        if not isinstance(rows, list) or len(rows) > _LIST_LIMITS[key]:
            raise ValueError("invalid analysis list")
        cleaned: list[str] = []
        for item in rows:
            if not isinstance(item, str) or _BAD_CONTROL.search(item):
                raise ValueError("invalid analysis item")
            item = item.strip()
            if not item or len(item) > 500:
                raise ValueError("invalid analysis item length")
            cleaned.append(item)
        out[key] = cleaned
    return out


def _cn_integer(chars: str) -> int:
    total = 0
    section = 0
    number = 0
    for char in chars:
        if char in _CN_DIGITS:
            number = number * 10 + _CN_DIGITS[char]
            continue
        unit = _CN_UNITS[char]
        if unit >= 10000:
            section = (section + number) * unit
            total += section
            section = 0
            number = 0
        else:
            if number == 0 and unit == 10:
                number = 1
            section += number * unit
            number = 0
    return total + section + number


def _decimal_text(number: Decimal) -> str:
    return format(number.normalize(), "f")


def _numeric_tokens(text: str) -> set[str]:
    """Best-effort numeric grounding for Arabic and Chinese count expressions.

    Values, not spellings, are compared: 三份 and 3份 denote the same number.
    Percent signs remain significant so 50 and 50% are different claims.
    Common single-character Chinese function words (一致/一些/第一) are not
    interpreted as counts unless followed by a count unit or a percent phrase.
    """
    tokens: set[str] = set()
    for match in _ARABIC.finditer(text):
        try:
            value = Decimal(match.group("num").replace(",", ""))
        except InvalidOperation:
            continue
        prefix = text[max(0, match.start() - 3):match.start()]
        percent = text[match.end():match.end() + 1] in {"%", "％"} or prefix == "百分之"
        tokens.add(("p:" if percent else "n:") + _decimal_text(value))
    for match in _CHINESE.finditer(text):
        number = match.group("num")
        fraction = match.group("dec")
        percent = bool(match.group("prefix")) or match.group("pct") in {"%", "％"}
        counted = bool(match.group("unit")) or percent or len(number) > 1 or fraction is not None
        if not counted:
            continue
        try:
            value = Decimal(_cn_integer(number))
            if fraction:
                digits = "".join(str(_CN_DIGITS[ch]) for ch in fraction[1:])
                value += Decimal("0." + digits)
        except (KeyError, InvalidOperation):
            continue
        tokens.add(("p:" if percent else "n:") + _decimal_text(value))
    return tokens


def analysis_strings(analysis: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for key in _TEXT_KEYS:
        values.append(analysis[key])
    for key in _LIST_KEYS:
        values.extend(analysis[key])
    return values


def validate_numeric_grounding(source: str, analysis: dict[str, Any]) -> None:
    allowed = _numeric_tokens(source)
    mentioned = _numeric_tokens("\n".join(analysis_strings(analysis)))
    if mentioned - allowed:
        raise ValueError("analysis contains numbers absent from source")


def _call_workflow(s: Settings, inputs: dict[str, str], actor: Actor) -> dict[str, Any]:
    key = s.dify_daily_analysis_api_key.strip()
    url = s.dify_daily_analysis_base_url.strip().rstrip("/") + "/workflows/run"
    with httpx.Client(
        timeout=max(1.0, float(s.dify_daily_analysis_timeout_seconds)),
        verify=not s.dify_daily_analysis_insecure_tls,
        follow_redirects=False,
    ) as client:
        response = client.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            json={"inputs": inputs, "response_mode": "blocking", "user": f"junjie-daily-analysis-{actor.id}"},
        )
        if response.status_code != 200:
            raise ValueError("upstream status")
        outer = response.json()
    if not isinstance(outer, dict):
        raise ValueError("not object")
    return outer


def build_daily_analysis(
    s: Settings,
    actor: Actor,
    text: str,
    report_date: str,
    *,
    workflow_caller: Callable[[Settings, dict[str, str], Actor], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    _ensure_internal(actor)
    if not _ready(s):
        raise _unavailable(s)
    day = _checked_day(s, report_date)
    text = text.strip() if isinstance(text, str) else ""
    if not text or len(text) > 4000 or _BAD_CONTROL.search(text):
        raise ReportServiceError(VALIDATION, "日报原文为空、过长或含非法控制字符，未生成分析。")
    employee_name = getattr(actor, "real_name", None) or getattr(actor, "name", None) or ""
    inputs = {"raw_text": text, "work_date": day.isoformat(), "employee_name": str(employee_name)[:100]}
    caller = workflow_caller or _call_workflow
    try:
        outer = caller(s, inputs, actor)
        data = outer.get("data") if isinstance(outer, dict) else None
        if not isinstance(data, dict) or data.get("status") != "succeeded":
            raise ValueError("not succeeded")
        outputs = data.get("outputs")
        if not isinstance(outputs, dict) or set(outputs) != {"report_analysis"}:
            raise ValueError("outputs mismatch")
        analysis = normalize_analysis(outputs["report_analysis"])
        validate_numeric_grounding(text, analysis)
    except (httpx.HTTPError, OSError, TimeoutError):
        raise ReportServiceError(UPSTREAM, "日报 AI 分析服务暂时不可用，本次未展示任何结果；原文和保存状态均未改变。", {"available": True}) from None
    except (TypeError, ValueError, KeyError):
        raise ReportServiceError(UPSTREAM, "AI 分析结果未通过结构或数字依据校验，本次未展示；原文和保存状态均未改变。", {"available": True}) from None
    run_id = outer.get("workflow_run_id") or data.get("id")
    elapsed = data.get("elapsed_time")
    tokens = data.get("total_tokens")
    return {
        "analysis": analysis,
        "source": "daily_ai_analysis",
        "persisted": False,
        "formal": False,
        "workflow_run_id": run_id if isinstance(run_id, str) else "",
        "elapsed_time": elapsed if isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool) else None,
        "total_tokens": tokens if isinstance(tokens, int) and not isinstance(tokens, bool) else None,
        "notice": "AI 分析可能有错漏，仅供本人核对；未保存、未提交，也不会自动发送给管理者。",
    }
