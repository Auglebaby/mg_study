"""M1-02 信息抽取服务：规则抽取 + Dify LLM 抽取 → 校验 → 比对合并（双方候选全保留）。"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any

from backend.zenan_service.config import Settings
from backend.zenan_service.services.extractors import FieldHit, RuleBasedExtractor
from backend.zenan_service.services.parsers import Segment
from backend.zenan_service.services.profile_fields import (
    ALL_FIELDS,
    FIELD_ORDER,
    FORMAT_FIELDS,
    is_same_value,
    normalize_field,
    normalize_gpa,
)


@dataclass
class LlmField:
    field: str
    value: Any
    raw_value: str
    status: str
    confidence: float
    evidence: list[dict[str, Any]]
    candidates: list[dict[str, Any]]
    verified: bool


def _segments_from_text(text: str) -> list[Segment]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return [Segment(index=i, text=ln) for i, ln in enumerate(lines)]


def _segments_from_record(record: dict[str, Any]) -> list[Segment]:
    segs: list[Segment] = []
    for key, val in record.items():
        if val is None or not str(val).strip():
            continue
        segs.append(Segment(index=len(segs), text=f"{key}：{val}", col=str(key)))
    return segs


def _verify_quote(quote: str, segments: list[Segment]) -> dict[str, Any]:
    q = (quote or "").strip()
    if not q:
        return {"source": "llm", "quote": q, "verified": False, "segment_index": None, "char_start": None, "char_end": None}
    for seg in segments:
        idx = seg.text.find(q)
        if idx >= 0:
            ev: dict[str, Any] = {
                "source": "llm",
                "quote": q,
                "verified": True,
                "segment_index": seg.index,
                "char_start": idx,
                "char_end": idx + len(q),
            }
            if seg.page is not None:
                ev["page"] = seg.page
            if seg.row is not None:
                ev["row"] = seg.row
            if seg.col is not None:
                ev["col"] = seg.col
            return ev
    return {"source": "llm", "quote": q, "verified": False, "segment_index": None, "char_start": None, "char_end": None}


def _clamp(value: Any, default: float = 0.5) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = default
    return min(max(v, 0.0), 1.0)


class ExtractionService:
    def __init__(
        self,
        settings: Settings,
        llm_client: Any = None,
        extractor: RuleBasedExtractor | None = None,
    ):
        self.settings = settings
        self.llm_client = llm_client
        self.extractor = extractor or RuleBasedExtractor()

    def extract(
        self,
        text: str,
        segments: list[Segment] | None = None,
        record: dict[str, Any] | None = None,
        *,
        operator_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        text = text or ""
        if segments is None:
            segments = _segments_from_record(record) if record else _segments_from_text(text)
        else:
            segments = [
                seg if isinstance(seg, Segment) else Segment.from_dict(seg)
                for seg in segments
            ]
        warnings: list[str] = []

        rule_hits: dict[str, list[FieldHit]] = self.extractor.extract(text, segments, record)

        truncated = len(text) > max(self.settings.extract_max_chars, 0) and self.settings.extract_max_chars > 0
        llm_fields: dict[str, LlmField] = {}
        llm_status = "not_configured"
        llm_model = ""
        llm_app = self.settings.extract_app_name if not self.settings.mock_base_services else ""

        use_llm = False
        if self.settings.mock_base_services:
            llm_status = "mock"
            llm_app = ""
        elif self.llm_client is not None:
            use_llm = True
        elif self.settings.extract_api_key and self.settings.dify_base_url_normalized:
            use_llm = True
        else:
            llm_status = "not_configured"

        if use_llm:
            client = self.llm_client
            if client is None:
                from backend.zenan_service.services.dify_extract_client import DifyExtractClient

                client = DifyExtractClient(self.settings)
            max_chars = max(self.settings.extract_max_chars, 100)
            if len(text) > max_chars:
                warnings.append(f"文本超过 {max_chars} 字符，LLM 抽取使用截断文本")
            try:
                result = client.extract(text[:max_chars], operator_id=operator_id)
            except Exception as exc:  # noqa: BLE001
                result = None
                llm_error = "exception"
                llm_error_message = str(exc)[:300]
            else:
                llm_error = getattr(result, "error", None) if result is not None else "exception"
                llm_error_message = getattr(result, "error_message", None) if result is not None else "LLM 客户端无返回"
            if result is None or llm_error:
                llm_status = "failed"
                warnings.append(f"LLM 抽取失败（{llm_error}）：{llm_error_message}；已降级为规则结果")
            else:
                llm_status = "succeeded"
                llm_model = getattr(result, "model", "") or ""
                raw_fields = getattr(result, "fields", {}) or {}
                if not isinstance(raw_fields, dict):
                    warnings.append("LLM 抽取返回字段不是对象，已忽略")
                    raw_fields = {}
                llm_fields = self._build_llm_fields(raw_fields, segments, warnings)

        merged: dict[str, dict[str, Any]] = {}
        missing_fields: list[str] = []
        ambiguous_fields: list[str] = []
        extra_present = [f for f in ALL_FIELDS if f not in FIELD_ORDER and (f in rule_hits or f in llm_fields)]
        all_field_names = FIELD_ORDER + extra_present

        for field in all_field_names:
            rule_list = rule_hits.get(field) or []
            llm_hit = llm_fields.get(field)
            if not rule_list and llm_hit is None:
                if field in FIELD_ORDER:
                    missing_fields.append(field)
                    merged[field] = self._empty_field(field)
                continue
            field_obj = self._merge_field(field, rule_list, llm_hit, warnings)
            merged[field] = field_obj
            if field_obj["status"] == "ambiguous":
                ambiguous_fields.append(field)

        duration_ms = int((time.perf_counter() - started) * 1000)
        present_count = sum(1 for f in merged.values() if f["status"] != "missing")
        meta = {
            "llm_status": llm_status,
            "llm_app": llm_app,
            "llm_model": llm_model,
            "rule_field_count": len(rule_hits),
            "llm_field_count": len(llm_fields),
            "merged_field_count": present_count,
            "truncated": truncated,
            "duration_ms": duration_ms,
        }
        return {
            "fields": merged,
            "missing_fields": missing_fields,
            "ambiguous_fields": ambiguous_fields,
            "warnings": warnings,
            "needs_review": bool(ambiguous_fields),
            "meta": meta,
        }

    # ---------- LLM 字段构建（标准化 + evidence 校验 + 降权） ----------
    def _build_llm_fields(
        self,
        raw_fields: dict[str, Any],
        segments: list[Segment],
        warnings: list[str],
    ) -> dict[str, LlmField]:
        llm_fields: dict[str, LlmField] = {}
        for key, item in raw_fields.items():
            field = str(key)
            if field not in ALL_FIELDS:
                warnings.append(f"忽略 LLM 返回的未知字段: {field}")
                continue
            if isinstance(item, dict):
                raw_value = item.get("raw_value")
                if raw_value is None or (isinstance(raw_value, str) and not raw_value.strip()):
                    raw_value = item.get("value")
                confidence = _clamp(item.get("confidence"), 0.5)
                evidence_in = item.get("evidence")
            else:
                raw_value = item
                confidence = 0.5
                evidence_in = None
            if raw_value is None or (isinstance(raw_value, str) and not raw_value.strip()):
                continue
            normalized = normalize_field(field, raw_value)
            if normalized is None:
                warnings.append(f"LLM 字段 {field} 的值无法识别，已忽略: {str(raw_value)[:80]}")
                continue
            norm_value, status = normalized
            evidence_out: list[dict[str, Any]] = []
            quotes: list[str] = []
            if isinstance(evidence_in, list):
                for ev in evidence_in:
                    if isinstance(ev, dict):
                        quote = ev.get("quote") or ev.get("text") or ""
                    else:
                        quote = ev
                    if quote:
                        quotes.append(str(quote))
            elif isinstance(evidence_in, str) and evidence_in.strip():
                quotes.append(evidence_in)
            for quote in quotes:
                evidence_out.append(_verify_quote(quote, segments))
            verified_any = any(ev.get("verified") for ev in evidence_out)
            if not verified_any:
                confidence = round(confidence * 0.8, 4)
                warnings.append(f"LLM 字段 {field} 的 evidence 未在原文找到或缺失，已降权")
            raw_text = str(raw_value).strip()
            llm_fields[field] = LlmField(
                field=field,
                value=norm_value,
                raw_value=raw_text,
                status=status,
                confidence=confidence,
                evidence=evidence_out,
                candidates=[
                    {
                        "value": norm_value,
                        "raw_value": raw_text,
                        "source": "llm",
                        "confidence": round(confidence, 3),
                    }
                ],
                verified=verified_any,
            )
            if field == "gpa":
                parsed = normalize_gpa(raw_value)
                if parsed and parsed[1] is not None and "gpa_scale" not in llm_fields and "gpa_scale" not in raw_fields:
                    llm_fields["gpa_scale"] = LlmField(
                        field="gpa_scale",
                        value=parsed[1],
                        raw_value=raw_text,
                        status="extracted",
                        confidence=confidence,
                        evidence=evidence_out,
                        candidates=[
                            {
                                "value": parsed[1],
                                "raw_value": raw_text,
                                "source": "llm",
                                "confidence": round(confidence, 3),
                            }
                        ],
                        verified=verified_any,
                    )
        return llm_fields

    # ---------- 合并 ----------
    @staticmethod
    def _empty_field(field: str) -> dict[str, Any]:
        return {
            "field": field,
            "value": None,
            "raw_value": None,
            "status": "missing",
            "confidence": 0.0,
            "sources": [],
            "method": "none",
            "evidence": [],
            "candidates": [],
            "needs_review": False,
        }

    @staticmethod
    def _rule_evidence(rule_list: list[FieldHit]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for hit in rule_list:
            out.extend(hit.evidence)
        return out

    def _merge_field(
        self,
        field: str,
        rule_list: list[FieldHit],
        llm_hit: LlmField | None,
        warnings: list[str],
    ) -> dict[str, Any]:
        rule_primary = rule_list[0] if rule_list else None
        rule_ambiguous = len(rule_list) > 1
        if rule_primary is not None and llm_hit is not None:
            same = is_same_value(rule_primary.value, llm_hit.value)
            if same:
                confidence = min(0.98, max(rule_primary.confidence, llm_hit.confidence) + 0.05)
                status = rule_primary.status
                if llm_hit.status == "normalized" or status == "normalized":
                    status = "normalized"
                if rule_ambiguous:
                    status = "ambiguous"
                    warnings.append(f"规则通道字段 {field} 命中多个不同值，已保留全部候选")
                candidates = [hit.candidate() for hit in rule_list] + list(llm_hit.candidates)
                return {
                    "field": field,
                    "value": rule_primary.value,
                    "raw_value": rule_primary.raw_value,
                    "status": status,
                    "confidence": round(confidence, 3),
                    "sources": ["rule", "llm"],
                    "method": f"{rule_primary.method}+llm",
                    "evidence": self._rule_evidence(rule_list) + list(llm_hit.evidence),
                    "candidates": candidates,
                    "needs_review": status == "ambiguous",
                }
            # 冲突：保留双方候选，按首选策略排序
            if field in FORMAT_FIELDS:
                prefer_llm = False
            else:
                prefer_llm = llm_hit.confidence >= 0.7 and llm_hit.verified
            primary_value = llm_hit if prefer_llm else rule_primary
            primary_raw = llm_hit.raw_value if prefer_llm else rule_primary.raw_value
            primary_conf = llm_hit.confidence if prefer_llm else rule_primary.confidence
            primary_status = llm_hit.status if prefer_llm else rule_primary.status
            candidates = [hit.candidate() for hit in rule_list] + list(llm_hit.candidates)
            warnings.append(f"字段 {field} 规则与 LLM 结果不一致，已保留双方候选（首选 {'llm' if prefer_llm else 'rule'}）")
            return {
                "field": field,
                "value": primary_value.value,
                "raw_value": primary_raw,
                "status": "ambiguous",
                "confidence": round(primary_conf, 3),
                "sources": ["rule", "llm"],
                "method": f"{rule_primary.method}+llm",
                "evidence": self._rule_evidence(rule_list) + list(llm_hit.evidence),
                "candidates": candidates,
                "needs_review": True,
                "preferred_source": "llm" if prefer_llm else "rule",
                "primary_status": primary_status,
            }
        if rule_primary is not None:
            status = "ambiguous" if rule_ambiguous else rule_primary.status
            if rule_ambiguous:
                warnings.append(f"规则通道字段 {field} 命中多个不同值，已保留全部候选")
            return {
                "field": field,
                "value": rule_primary.value,
                "raw_value": rule_primary.raw_value,
                "status": status,
                "confidence": round(rule_primary.confidence, 3),
                "sources": ["rule"],
                "method": rule_primary.method,
                "evidence": self._rule_evidence(rule_list),
                "candidates": [hit.candidate() for hit in rule_list],
                "needs_review": status == "ambiguous",
            }
        assert llm_hit is not None
        return {
            "field": field,
            "value": llm_hit.value,
            "raw_value": llm_hit.raw_value,
            "status": llm_hit.status,
            "confidence": round(llm_hit.confidence, 3),
            "sources": ["llm"],
            "method": "llm",
            "evidence": list(llm_hit.evidence),
            "candidates": list(llm_hit.candidates),
            "needs_review": False,
        }
