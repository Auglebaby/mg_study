"""M1-02 规则抽取通道：结构化 record、标签式、无标签模式/关键词，输出带原文依据的候选字段。"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from backend.zenan_service.services.parsers import Segment
from backend.zenan_service.services.profile_fields import (
    FIELD_LABELS,
    RECORD_KEY_TO_FIELD,
    is_same_value,
    normalize_field,
    normalize_gpa,
)


@dataclass
class FieldHit:
    field: str
    value: Any
    raw_value: str
    status: str
    confidence: float
    source: str
    evidence: list[dict[str, Any]]
    method: str
    priority: int

    def candidate(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "raw_value": self.raw_value,
            "source": self.source,
            "confidence": round(self.confidence, 3),
        }


def _evidence_rule(
    text: str,
    *,
    seg: Segment | None = None,
    start: int | None = None,
    end: int | None = None,
    col: str | None = None,
) -> dict[str, Any]:
    ev: dict[str, Any] = {
        "source": "rule",
        "segment_index": seg.index if seg is not None else None,
        "page": seg.page if seg is not None else None,
        "row": seg.row if seg is not None else None,
        "col": col if col is not None else (seg.col if seg is not None else None),
        "text": text,
        "char_start": start,
        "char_end": end,
    }
    return ev


def _label_pattern(labels: list[str]) -> re.Pattern[str]:
    alts = "|".join(re.escape(label) for label in sorted(labels, key=len, reverse=True))
    return re.compile(r"(?<![A-Za-z0-9])(" + alts + r")\s*[:：]\s*([^\n；;，,]+?)(?=\s+[\u4e00-\u9fa5A-Za-z/]{1,10}\s*[:：]|[\n；;，,]|$)", re.I)


def _summary_pattern(labels: list[str]) -> re.Pattern[str]:
    alts = "|".join(re.escape(label) for label in sorted(labels, key=len, reverse=True))
    return re.compile(r"(?<![A-Za-z0-9])(" + alts + r")\s*[:：]\s*(.+?)(?=\s+[\u4e00-\u9fa5A-Za-z/]{1,10}\s*[:：]|$)", re.I)


# 无标签兜底规则：(field, compiled_regex, confidence, method)
_UNLABELED_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    ("phone", re.compile(r"(?<!\d)(?:\+?86[-\s]?)?1[3-9]\d{9}(?!\d)"), 0.85),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), 0.85),
    ("age", re.compile(r"(\d{1,2})\s*岁"), 0.85),
    ("age", re.compile(r"((?:19|20)\d{2})\s*年出生"), 0.8),
    ("gpa", re.compile(r"(?:GPA|gpa|均分|平均分|绩点)\s*(?:[:：]|为|是|约|达到|成绩)?\s*(\d{1,3}(?:\.\d+)?)(?:\s*/\s*(\d{1,3}(?:\.\d+)?))?"), 0.88),
    ("ielts", re.compile(r"(?:雅思|IELTS|ielts)(?:成绩|分数|得分)?\s*[:：]?\s*([0-9](?:\.[0-9])?)"), 0.88),
    ("toefl", re.compile(r"(?:托福|TOEFL|toefl)(?:成绩|分数|得分)?\s*[:：]?\s*(\d{2,3})"), 0.88),
    ("german_level", re.compile(r"(?:德语|German)\s*[:：]?\s*(A1|A2|B1|B2|C1|C2)"), 0.8),
    ("language_scores", re.compile(r"(德福\s*\d{1,2})"), 0.8),
    ("intended_country", re.compile(r"(新加坡|留新|德国|留德|中德|英国|美国|澳洲|澳大利亚|加拿大|香港|澳门|日本|韩国|欧洲|爱尔兰|新西兰|法国|荷兰|马来西亚|泰国)"), 0.75),
    ("intended_degree", re.compile(r"(?:意向|目标|申请)?学位\s*[:：]?\s*(本科|硕士|研究生|学士|bachelor|master)", re.I), 0.75),
    ("budget", re.compile(r"(\d+(?:\.\d+)?\s*(?:-|~|至|—|–|―|－)\s*\d+(?:\.\d+)?\s*万(?:元)?(?:人民币)?(?:\s*/\s*年)?)"), 0.8),
    ("budget", re.compile(r"(?:预算|费用)\s*(?:[:：]|为|约|约为|大约)?\s*(\d+(?:\.\d+)?\s*万(?:元)?(?:人民币)?(?:\s*/\s*年)?)"), 0.75),
    ("timeline", re.compile(r"(20\d{2}\s*年\s*\d{1,2}\s*月|20\d{2}\s*年\s*(?:秋|春|夏|冬)|20\d{2}\s*[-\/]\s*\d{1,2})"), 0.75),
    ("location", re.compile(r"(?:现居|常住|所在城市|所在地)\s*[:：]?\s*([\u4e00-\u9fa5]{2,10})"), 0.75),
]

# 自由文本兜底规则（四元组：字段、正则、置信度、取哪个捕获组）
_FREEFORM_PATTERNS: list[tuple[str, re.Pattern[str], float, int]] = [
    (
        "name",
        re.compile(r"^\s*([\u4e00-\u9fa5·]{2,6})\s*[，,、]\s*(?=(?:男|女|男性|女性)(?:[，,。；;\s]|$))"),
        0.82,
        1,
    ),
    (
        "name",
        re.compile(r"(?:我叫|姓名是|名字是|学员叫)\s*([\u4e00-\u9fa5·]{2,6})"),
        0.8,
        1,
    ),
    (
        "gender",
        re.compile(r"(?:^|[，,。；;、\s])(男|女)(?=[，,。；;、\s]|$)"),
        0.85,
        1,
    ),
    (
        "school",
        re.compile(r"(?:就读于|毕业于|在读于|来自)\s*([\u4e00-\u9fa5A-Za-z·]{2,30}?(?:大学|学院|学校))"),
        0.8,
        1,
    ),
    (
        "major",
        re.compile(r"(?:大学|学院|学校)\s*([\u4e00-\u9fa5A-Za-z()（）·]{2,20}?)(?:专业)?(?=本科|专科|硕士|研究生|在读|毕业|[，,。；;\s]|$)"),
        0.78,
        1,
    ),
    (
        "major",
        re.compile(r"(?:所学专业|本科专业|专业)\s*(?:为|是|[:：])\s*([\u4e00-\u9fa5A-Za-z()（）·]{2,20}?)(?=本科|专科|硕士|研究生|在读|毕业|[，,。；;、\s]|$)"),
        0.85,
        1,
    ),
    (
        "intended_major",
        re.compile(r"专业方向\s*(?:为|是|[:：])\s*([\u4e00-\u9fa5A-Za-z()（）·/或和、及与\s]{2,40}?)(?=[，,。；;\n]|$)"),
        0.82,
        1,
    ),
    (
        "intended_major",
        re.compile(
            r"(?:申请|攻读|意向|计划读|想读)\s*(?:[^，。；;\n]{0,20}?的)?\s*"
            r"([\u4e00-\u9fa5A-Za-z()（）·、或和/及与]{2,30}?)\s*方向\s*(?:硕士|本科|研究生)?"
        ),
        0.8,
        1,
    ),
    (
        "intended_degree",
        re.compile(r"(?:申请|攻读|意向|目标)\s*(?:[^，。；;\n]{0,30}?)(本科|硕士|研究生|学士)"),
        0.82,
        1,
    ),
    (
        "intended_degree",
        re.compile(r"(?:读|就读|攻读|目标为?)\s*(本科|硕士|研究生|学士)"),
        0.78,
        1,
    ),
]

_EDUCATION_CONTEXT_PATTERNS: list[tuple[re.Pattern[str], dict[str, str]]] = [
    (
        re.compile(r"(?:目前|现在|现)?\s*(?:就读于?|在读于?|在读|读)\s*(?:[^，。；;\n]{0,40}?)(本科|专科|大专|硕士|研究生)"),
        {"本科": "本科在读", "专科": "专科在读", "大专": "专科在读", "硕士": "硕士在读", "研究生": "硕士在读"},
    ),
    (
        re.compile(r"(本科|专科|大专|硕士|研究生)\s*在读"),
        {"本科": "本科在读", "专科": "专科在读", "大专": "专科在读", "硕士": "硕士在读", "研究生": "硕士在读"},
    ),
    (
        re.compile(r"(?:目前|现在|现)?\s*读\s*(大一|大二|大三|大四|研一|研二|研三)"),
        {"大一": "本科在读", "大二": "本科在读", "大三": "本科在读", "大四": "本科在读",
         "研一": "硕士在读", "研二": "硕士在读", "研三": "硕士在读"},
    ),
]

_MAJOR_REJECT_WORDS = ("期间", "担任", "获得", "参加", "学习", "生活", "时候", "毕业", "在读", "本科", "专科", "硕士", "研究生", "学生", "专业")

_SOURCE_CHANNEL_KEYWORDS = ["官网", "顾问", "中介", "线下活动", "线下", "讲座", "展会", "自主填报", "自填", "表单"]
_DEMAND_KEYWORDS = ["升学", "就业", "移民", "永居", "工作", "学历提升"]
_EDUCATION_SCAN = [
    "初中在读",
    "初三在读",
    "初中毕业",
    "高二在读",
    "高二",
    "应往届高中毕业",
    "应往届高中",
    "高中毕业",
    "普通高中",
    "普高",
    "职高在读",
    "中专在读",
    "中职在读",
    "技校在读",
    "职高毕业",
    "中专毕业",
    "中职毕业",
    "技校毕业",
    "职高",
    "中专",
    "中职",
    "技校",
    "专科在读",
    "大专在读",
    "专科毕业",
    "大专毕业",
    "专科",
    "大专",
    "本科在读",
    "大学在读",
    "本科",
    "初中",
    "其他",
]


class RuleBasedExtractor:
    """只做确定性抽取，不编造；每个字段带 evidence。"""

    def extract(
        self,
        text: str,
        segments: list[Segment],
        record: dict[str, Any] | None = None,
    ) -> dict[str, list[FieldHit]]:
        hits: dict[str, list[FieldHit]] = defaultdict(list)

        if record:
            self._from_record(record, hits)
        self._from_labels(segments, hits)
        self._from_unlabeled(segments, hits)
        return {field: self._dedupe(field_hits) for field, field_hits in hits.items() if field_hits}

    # ---------- 结构化 record ----------
    def _add_hit(
        self,
        hits: dict[str, list[FieldHit]],
        field: str,
        value: Any,
        raw_value: str,
        *,
        method: str,
        priority: int,
        confidence: float,
        evidence: list[dict[str, Any]],
    ) -> None:
        normalized = normalize_field(field, value)
        if normalized is None:
            return
        norm_value, status = normalized
        hits[field].append(
            FieldHit(
                field=field,
                value=norm_value,
                raw_value=raw_value,
                status=status,
                confidence=confidence,
                source="rule",
                evidence=evidence,
                method=method,
                priority=priority,
            )
        )
        if field == "gpa":
            parsed = normalize_gpa(value)
            if parsed and parsed[1] is not None:
                scale = parsed[1]
                hits["gpa_scale"].append(
                    FieldHit(
                        field="gpa_scale",
                        value=scale,
                        raw_value=raw_value,
                        status="extracted",
                        confidence=confidence,
                        source="rule",
                        evidence=evidence,
                        method=method,
                        priority=priority,
                    )
                )

    def _from_record(self, record: dict[str, Any], hits: dict[str, list[FieldHit]]) -> None:
        for key, raw in record.items():
            field = RECORD_KEY_TO_FIELD.get(str(key).strip().lower())
            if not field or raw is None:
                continue
            raw_text = str(raw).strip()
            if not raw_text:
                continue
            ev = _evidence_rule(raw_text, col=str(key), start=0, end=len(raw_text))
            self._add_hit(
                hits,
                field,
                raw_text,
                raw_text,
                method="structured",
                priority=0,
                confidence=0.95,
                evidence=[ev],
            )

    # ---------- 标签式 ----------
    def _from_labels(self, segments: list[Segment], hits: dict[str, list[FieldHit]]) -> None:
        for field, labels in FIELD_LABELS.items():
            if field in ("gpa_scale",):
                continue
            pattern = _summary_pattern(labels) if field == "profile_summary" else _label_pattern(labels)
            for seg in segments:
                for m in pattern.finditer(seg.text):
                    raw = (m.group(2) or "").strip()
                    if not raw:
                        continue
                    value_text = m.group(2)
                    leading = len(value_text) - len(value_text.lstrip())
                    start = m.start(2) + leading
                    end = start + len(raw)
                    ev = _evidence_rule(raw, seg=seg, start=start, end=end)
                    before = len(hits[field])
                    self._add_hit(
                        hits,
                        field,
                        raw,
                        raw,
                        method="label",
                        priority=1,
                        confidence=0.9,
                        evidence=[ev],
                    )
                    if field == "german_level" and len(hits["german_level"]) == before and "德福" in raw:
                        self._add_hit(
                            hits,
                            "language_scores",
                            raw,
                            raw,
                            method="label",
                            priority=1,
                            confidence=0.85,
                            evidence=[ev],
                        )

    # ---------- 无标签兜底 ----------
    def _from_unlabeled(self, segments: list[Segment], hits: dict[str, list[FieldHit]]) -> None:
        for field, pattern, confidence in _UNLABELED_PATTERNS:
            if hits.get(field):
                continue
            for seg in segments:
                m = pattern.search(seg.text)
                if not m:
                    continue
                raw = m.group(0).strip()
                if field == "language_scores":
                    raw = re.sub(r"\s+", "", raw)
                if field == "age" and "出生" in m.group(0):
                    year = int(m.group(1))
                    age = datetime.now().year - year
                    if not (10 <= age <= 70):
                        continue
                    raw = f"{age}岁（{m.group(1)}年出生）"
                ev = _evidence_rule(raw, seg=seg, start=m.start(), end=m.end())
                self._add_hit(
                    hits,
                    field,
                    raw,
                    raw,
                    method="pattern",
                    priority=2,
                    confidence=confidence,
                    evidence=[ev],
                )
                if hits.get(field):
                    break

        # 自由文本补充（姓名、性别、院校、专业、意向专业、意向学位）
        for field, pattern, confidence, group in _FREEFORM_PATTERNS:
            if hits.get(field):
                continue
            for seg in segments:
                m = pattern.search(seg.text)
                if not m:
                    continue
                raw = (m.group(group) or "").strip()
                if not raw:
                    continue
                if field == "name" and raw in ("本人", "家长", "学生", "学员", "客户", "咨询", "孩子"):
                    continue
                if field == "major" and any(word in raw for word in _MAJOR_REJECT_WORDS):
                    continue
                value = raw
                if field == "intended_major":
                    value = re.sub(r"\s*(?:或|和|与|/|及|、)\s*", "、", raw).strip("、")
                    value = re.sub(r"、{2,}", "、", value)
                ev = _evidence_rule(raw, seg=seg, start=m.start(group), end=m.end(group))
                self._add_hit(
                    hits,
                    field,
                    value,
                    raw,
                    method="pattern",
                    priority=2,
                    confidence=confidence,
                    evidence=[ev],
                )
                if hits.get(field):
                    break

        # 学历上下文（在读 / 年级）
        if not hits.get("education"):
            for seg in segments:
                matched: tuple[re.Match[str], str] | None = None
                for pattern, mapping in _EDUCATION_CONTEXT_PATTERNS:
                    m = pattern.search(seg.text)
                    if not m:
                        continue
                    value = mapping.get(m.group(1))
                    if value:
                        matched = (m, value)
                        break
                if not matched:
                    continue
                m, value = matched
                raw = m.group(0).strip()
                ev = _evidence_rule(raw, seg=seg, start=m.start(), end=m.end())
                self._add_hit(
                    hits,
                    "education",
                    value,
                    raw,
                    method="context",
                    priority=2,
                    confidence=0.86,
                    evidence=[ev],
                )
                if hits.get("education"):
                    break

        # 学历关键词
        if not hits.get("education"):
            for seg in segments:
                text = seg.text
                matched = None
                for kw in _EDUCATION_SCAN:
                    idx = text.find(kw)
                    if idx >= 0:
                        matched = (kw, idx)
                        break
                if not matched:
                    continue
                kw, idx = matched
                ev = _evidence_rule(kw, seg=seg, start=idx, end=idx + len(kw))
                self._add_hit(
                    hits,
                    "education",
                    kw,
                    kw,
                    method="keyword",
                    priority=3,
                    confidence=0.78,
                    evidence=[ev],
                )
                break

        # 来源渠道关键词
        if not hits.get("source_channel"):
            for seg in segments:
                for kw in _SOURCE_CHANNEL_KEYWORDS:
                    idx = seg.text.find(kw)
                    if idx >= 0:
                        ev = _evidence_rule(kw, seg=seg, start=idx, end=idx + len(kw))
                        self._add_hit(
                            hits,
                            "source_channel",
                            kw,
                            kw,
                            method="keyword",
                            priority=3,
                            confidence=0.72,
                            evidence=[ev],
                        )
                        break
                if hits.get("source_channel"):
                    break

        # 核心需求关键词（可多值）
        if not hits.get("core_demand"):
            found: list[str] = []
            first_ev: dict[str, Any] | None = None
            for seg in segments:
                for kw in _DEMAND_KEYWORDS:
                    idx = seg.text.find(kw)
                    if idx >= 0:
                        if kw not in found:
                            found.append(kw)
                        if first_ev is None:
                            first_ev = _evidence_rule(kw, seg=seg, start=idx, end=idx + len(kw))
            if found and first_ev is not None:
                joined = "、".join(found)
                self._add_hit(
                    hits,
                    "core_demand",
                    joined,
                    joined,
                    method="keyword",
                    priority=3,
                    confidence=0.65,
                    evidence=[first_ev],
                )

    # ---------- 去重/排序 ----------
    @staticmethod
    def _dedupe(field_hits: list[FieldHit]) -> list[FieldHit]:
        field_hits = sorted(field_hits, key=lambda h: (h.priority, -h.confidence))
        kept: list[FieldHit] = []
        for hit in field_hits:
            if any(is_same_value(hit.value, existing.value) for existing in kept):
                continue
            kept.append(hit)
        return kept
