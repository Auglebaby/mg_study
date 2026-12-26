"""M1-10 批量任务与失败处理。

- 大批量 Excel/PDF 等异步处理：建任务后由后台线程逐条执行，前端轮询进度。
- 单条失败隔离：每条独立 try/except + 独立事务，失败只记在该条，不影响整批。
- 重试：只重跑失败条目，attempts 留痕。
- 失败清单下载：导出失败条目的 Excel（输入摘要已脱敏）。

支持 job_type：
- extract_source：text / record / 文件（PDF、docx、txt、xlsx、csv）/ source_id → 入库并抽取；
- evaluate_subject：subject_type + subject_id → 证据推演并写快照；
- generate_report：生成单客户研判报告。
"""
from __future__ import annotations

import base64
import io
import json
import threading
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func, select

from backend.zenan_service.config import Settings
from backend.zenan_service.db import Database
from backend.zenan_service.errors import (
    ConflictError,
    NotFoundError,
    ValidationFailed,
    WriteOpsError,
)
from backend.zenan_service.models import BatchJob, BatchJobItem
from backend.zenan_service.schemas.write_ops import ConfirmWriteRequest, ProposeWriteRequest
from backend.zenan_service.services.pii_mask import mask_text
from backend.zenan_service.services.profile_fields import (
    EDUCATION_LABELS,
    FIELD_ORDER,
    RECORD_KEY_TO_FIELD,
    TEMPLATE_REQUIRED_HINT,
)
from backend.zenan_service.services.write_actions import VALID_ROLES

JOB_TYPES = ("extract_source", "evaluate_subject", "generate_report")
TERMINAL_STATUSES = ("completed", "partial_success", "failed", "cancelled")
MAX_BATCH_ITEMS = 1000

_EXCEL_EXTS = {".xlsx", ".csv"}
_DOC_EXTS = {".pdf", ".docx", ".txt", ".md"}

_LEAD_BACKGROUND_FIELDS = (
    "school",
    "major",
    "gpa",
    "ielts",
    "toefl",
    "german_level",
    "language_scores",
    "intended_degree",
    "budget",
    "timeline",
    "location",
    "core_demand",
)


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, dict):
        value = value.get("value")
        if value is None:
            return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    return str(value).strip() or None


def _fallback_lead_params(fields: dict[str, Any]) -> dict[str, Any]:
    """未注入 LeadService 时，按与 LeadService._map_extraction_to_lead 相同口径映射线索参数。"""
    values: dict[str, Any] = {}
    for key in FIELD_ORDER:
        value = fields.get(key)
        if isinstance(value, dict):
            value = value.get("value")
        if isinstance(value, str):
            value = value.strip()
        if value not in (None, "", [], {}):
            values[key] = value
    name = _clean_text(values.get("name"))
    contact = _clean_text(values.get("phone")) or _clean_text(values.get("email"))
    gender_raw = _clean_text(values.get("gender"))
    gender = "U"
    if gender_raw:
        upper = gender_raw.upper()
        if upper in ("M", "MALE", "男"):
            gender = "M"
        elif upper in ("F", "FEMALE", "女"):
            gender = "F"
    age: int | None = None
    if values.get("age") not in (None, ""):
        try:
            age = int(values["age"])
        except (TypeError, ValueError):
            age = None
    raw_edu = _clean_text(values.get("education"))
    education_level = EDUCATION_LABELS.get(raw_edu, raw_edu) if raw_edu else None
    background: dict[str, Any] = {}
    for key in _LEAD_BACKGROUND_FIELDS:
        value = values.get(key)
        if value not in (None, "", [], {}):
            background[key] = value
    return {
        "customer_name": name,
        "contact_info": contact,
        "gender": gender,
        "age": age,
        "education_level": education_level,
        "intended_country": _clean_text(values.get("intended_country")),
        "intended_major": _clean_text(values.get("intended_major")),
        "source_channel": _clean_text(values.get("source_channel")),
        "background_info": (
            json.dumps(background, ensure_ascii=False, default=str) if background else None
        ),
        "remark": None,
    }


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    return str(value)


def _now() -> datetime:
    return datetime.now()


def _validate_import_record(record: dict[str, Any]) -> None:
    """导入行必填校验：姓名必填，手机号/邮箱至少填一个（按标准字段口径映射列名）。"""
    fields: dict[str, str] = {}
    for col, val in record.items():
        if val is None or not str(val).strip():
            continue
        key = RECORD_KEY_TO_FIELD.get(str(col).strip().lower())
        if key:
            fields.setdefault(key, str(val).strip())
    has_name = bool(fields.get("name"))
    has_contact = bool(fields.get("phone") or fields.get("email"))
    if not has_name or not has_contact:
        raise ValidationFailed(f"缺少必填字段：{TEMPLATE_REQUIRED_HINT}")


class BatchService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        source_service: Any,
        extraction_service: Any,
        evidence_service: Any,
        report_service: Any,
        write_ops_service: Any = None,
        lead_service: Any = None,
    ):
        self.settings = settings
        self.db = db
        self.source_service = source_service
        self.extraction_service = extraction_service
        self.evidence_service = evidence_service
        self.report_service = report_service
        self.write_ops_service = write_ops_service
        self.lead_service = lead_service
        self._lock = threading.Lock()
        self._running: set[int] = set()

    # ------------------------------------------------------------------
    # 建任务
    # ------------------------------------------------------------------
    def create_job(
        self,
        job_type: str,
        items: list[dict[str, Any]],
        *,
        created_by: int | None = None,
        created_role: str | None = None,
        params: dict[str, Any] | None = None,
        run_async: bool = True,
    ) -> dict[str, Any]:
        if job_type not in JOB_TYPES:
            raise ValidationFailed(f"未知任务类型：{job_type}（支持 {'/'.join(JOB_TYPES)}）")
        if not isinstance(items, list) or not items:
            raise ValidationFailed("items 不能为空")
        if len(items) > MAX_BATCH_ITEMS:
            raise ValidationFailed(f"单批条目数超过上限（{MAX_BATCH_ITEMS} 条），请拆分为多个任务")
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                raise ValidationFailed(f"第 {idx + 1} 条 items 必须是对象")
        session = self.db.session()
        try:
            job = BatchJob(
                job_type=job_type,
                status="pending",
                total=len(items),
                processed=0,
                succeeded=0,
                failed=0,
                params_json=dict(params or {}),
                created_by=created_by,
                created_role=created_role,
            )
            session.add(job)
            session.flush()
            for idx, item in enumerate(items):
                session.add(
                    BatchJobItem(
                        job_id=job.id,
                        item_index=idx,
                        item_data_json=dict(item),
                        status="pending",
                        attempts=0,
                    )
                )
            session.commit()
            job_id = int(job.id)
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
        if run_async:
            self._start_async(job_id)
        else:
            self.process_job(job_id)
        return self.get_job(job_id)

    def create_extract_job_from_excel(
        self,
        content: bytes,
        filename: str | None,
        *,
        created_by: int | None = None,
        created_role: str | None = None,
        run_async: bool = True,
        link_lead: bool = False,
        owner_employee_id: int | None = None,
        allow_duplicate: bool = False,
    ) -> dict[str, Any]:
        """把 Excel/CSV 的每一行作为一条抽取任务（大批量 Excel 异步处理）。"""
        from backend.zenan_service.services.parsers import ParseError, parse_spreadsheet, row_to_document

        if not content:
            raise ValidationFailed("表格文件内容为空")
        if len(content) > max(self.settings.max_upload_bytes, 1):
            raise ValidationFailed(
                f"文件超过大小上限（{self.settings.max_upload_bytes // (1024 * 1024)}MB）"
            )
        name = str(filename or "batch.xlsx")
        try:
            data = parse_spreadsheet(content, name)
        except ParseError as exc:
            raise ValidationFailed(str(exc)) from exc
        if not data.rows:
            raise ValidationFailed("表格没有可导入的数据行")
        items: list[dict[str, Any]] = []
        for row in data.rows:
            try:
                parsed = row_to_document(row)
                record = parsed.record or {}
            except ParseError:
                record = {}
            items.append(
                {
                    "record": record,
                    "row_number": row.row_number,
                    "file_name": PurePosixPath(name).name,
                }
            )
        return self.create_job(
            "extract_source",
            items,
            created_by=created_by,
            created_role=created_role,
            params=self._link_params(
                {"file_name": PurePosixPath(name).name, "source": "excel"},
                link_lead=link_lead,
                owner_employee_id=owner_employee_id,
                allow_duplicate=allow_duplicate,
            ),
            run_async=run_async,
        )

    def create_extract_job_from_files(
        self,
        files: list[tuple[str, bytes]],
        *,
        created_by: int | None = None,
        created_role: str | None = None,
        run_async: bool = True,
        link_lead: bool = False,
        owner_employee_id: int | None = None,
        allow_duplicate: bool = False,
    ) -> dict[str, Any]:
        """把多个 PDF/文档文件作为逐条抽取任务（大批量 PDF 异步处理）。"""
        if not files:
            raise ValidationFailed("未上传任何文件")
        if len(files) > MAX_BATCH_ITEMS:
            raise ValidationFailed(f"单批文件数超过上限（{MAX_BATCH_ITEMS} 个）")
        max_bytes = max(self.settings.max_upload_bytes, 1)
        items: list[dict[str, Any]] = []
        for name, content in files:
            safe_name = PurePosixPath(str(name or "file")).name
            ext = PurePosixPath(safe_name).suffix.lower()
            if ext not in _DOC_EXTS and ext not in _EXCEL_EXTS:
                raise ValidationFailed(f"不支持的批量文件格式: {safe_name}（{ext or '无扩展名'}）")
            if not content:
                raise ValidationFailed(f"文件内容为空: {safe_name}")
            if len(content) > max_bytes:
                raise ValidationFailed(
                    f"文件 {safe_name} 超过大小上限（{max_bytes // (1024 * 1024)}MB）"
                )
            items.append(
                {
                    "file_name": safe_name,
                    "file_base64": base64.b64encode(content).decode("ascii"),
                }
            )
        return self.create_job(
            "extract_source",
            items,
            created_by=created_by,
            created_role=created_role,
            params=self._link_params(
                {"source": "files", "file_count": len(items)},
                link_lead=link_lead,
                owner_employee_id=owner_employee_id,
                allow_duplicate=allow_duplicate,
            ),
            run_async=run_async,
        )

    @staticmethod
    def _link_params(
        base: dict[str, Any],
        *,
        link_lead: bool,
        owner_employee_id: int | None,
        allow_duplicate: bool,
    ) -> dict[str, Any]:
        params = dict(base)
        params["link_lead"] = bool(link_lead)
        if owner_employee_id is not None:
            params["owner_employee_id"] = owner_employee_id
        params["allow_duplicate"] = bool(allow_duplicate)
        return params

    # ------------------------------------------------------------------
    # 执行
    # ------------------------------------------------------------------
    def _start_async(self, job_id: int) -> None:
        thread = threading.Thread(
            target=self.process_job,
            args=(job_id,),
            name=f"zenan-batch-{job_id}",
            daemon=True,
        )
        thread.start()

    def process_job(self, job_id: int) -> dict[str, Any]:
        """执行任务（同步调用；API 默认放后台线程）。可安全重复调用。"""
        with self._lock:
            if job_id in self._running:
                return self.get_job(job_id)
            self._running.add(job_id)
        try:
            self._process(job_id)
        finally:
            with self._lock:
                self._running.discard(job_id)
        return self.get_job(job_id)

    def _process(self, job_id: int) -> None:
        session = self.db.session()
        try:
            job = session.get(BatchJob, int(job_id))
            if job is None:
                raise NotFoundError(f"批量任务不存在：{job_id}")
            if job.status == "cancelled":
                return
            job.status = "running"
            if job.started_at is None:
                job.started_at = _now()
            job.error_message = None
            session.commit()
            job_type = job.job_type
            operator_id = str(job.created_by) if job.created_by is not None else None
            job_params = dict(job.params_json or {})
            created_by = job.created_by
            created_role = job.created_role
            item_ids = [
                int(row.id)
                for row in session.execute(
                    select(BatchJobItem)
                    .where(BatchJobItem.job_id == int(job_id))
                    .where(BatchJobItem.status == "pending")
                    .order_by(BatchJobItem.item_index.asc())
                )
                .scalars()
                .all()
            ]
        except Exception:
            session.rollback()
            self._mark_job_failed(job_id, "批量任务启动失败")
            raise
        finally:
            session.close()

        for item_id in item_ids:
            # 取消检查：每条开始前重读任务状态
            session = self.db.session()
            try:
                job = session.get(BatchJob, int(job_id))
                if job is None or job.status == "cancelled":
                    return
                item = session.get(BatchJobItem, item_id)
                if item is None or item.status != "pending":
                    continue
                item.started_at = _now()
                item.attempts = int(item.attempts or 0) + 1
                session.commit()
                data = dict(item.item_data_json or {})
            finally:
                session.close()

            error_message: str | None = None
            result: dict[str, Any] | None = None
            try:
                result = self._process_item(
                    job_type,
                    data,
                    operator_id=operator_id,
                    job_id=job_id,
                    item_id=item_id,
                    job_params=job_params,
                    created_by=created_by,
                    created_role=created_role,
                )
            except Exception as exc:  # noqa: BLE001 — 单条失败隔离
                error_message = f"{type(exc).__name__}: {exc}"[:500]

            session = self.db.session()
            try:
                item = session.get(BatchJobItem, item_id)
                if item is None:
                    continue
                item.finished_at = _now()
                if error_message is None:
                    item.status = "success"
                    item.result_json = result
                    item.error_message = None
                else:
                    item.status = "failed"
                    item.result_json = None
                    item.error_message = error_message
                session.commit()
                self._recount(session, job_id)
                session.commit()
            except Exception:
                session.rollback()
            finally:
                session.close()

        # 汇总任务状态
        session = self.db.session()
        try:
            job = session.get(BatchJob, int(job_id))
            if job is None:
                return
            if job.status == "cancelled":
                return
            processed, succeeded, failed = self._counts(session, job_id)
            job.processed = processed
            job.succeeded = succeeded
            job.failed = failed
            if failed == 0:
                job.status = "completed"
            elif succeeded > 0:
                job.status = "partial_success"
            else:
                job.status = "failed"
                job.error_message = "所有条目处理失败，可查看失败清单或重试"
            job.finished_at = _now()
            session.commit()
        except Exception:
            session.rollback()
        finally:
            session.close()

    def _process_item(
        self,
        job_type: str,
        data: dict[str, Any],
        *,
        operator_id: str | None,
        job_id: int,
        item_id: int | None = None,
        job_params: dict[str, Any] | None = None,
        created_by: int | None = None,
        created_role: str | None = None,
    ) -> dict[str, Any]:
        if job_type == "extract_source":
            return self._process_extract(
                data,
                operator_id=operator_id,
                job_id=job_id,
                item_id=item_id,
                job_params=job_params or {},
                created_by=created_by,
                created_role=created_role,
            )
        if job_type == "evaluate_subject":
            subject_type = str(data.get("subject_type") or "formal")
            if subject_type not in ("formal", "potential"):
                raise ValidationFailed("subject_type 只能是 formal 或 potential")
            subject_id = data.get("subject_id")
            if subject_id is None:
                raise ValidationFailed("缺少 subject_id")
            try:
                subject_id = int(subject_id)
            except (TypeError, ValueError) as exc:
                raise ValidationFailed("subject_id 必须为数字") from exc
            evaluation = self.evidence_service.evaluate_subject(
                subject_type,
                subject_id,
                stage=data.get("stage"),
                product_lines=data.get("product_lines"),
                record_snapshot=True,
            )
            products = []
            for product in evaluation.get("products") or []:
                products.append(
                    {
                        "product_line": product.get("product_line"),
                        "rule_id": product.get("rule_id"),
                        "rule_name": product.get("rule_name"),
                        "eligibility": product.get("eligibility"),
                        "fit_score": product.get("fit_score"),
                        "tier": product.get("tier"),
                        "missing_fields": product.get("missing_fields"),
                    }
                )
            return {
                "subject_type": subject_type,
                "subject_id": subject_id,
                "product_count": len(products),
                "products": products,
            }
        if job_type == "generate_report":
            subject_type = str(data.get("subject_type") or "formal")
            if subject_type not in ("formal", "potential"):
                raise ValidationFailed("subject_type 只能是 formal 或 potential")
            if data.get("subject_id") is None:
                raise ValidationFailed("缺少 subject_id")
            try:
                subject_id = int(data["subject_id"])
            except (TypeError, ValueError) as exc:
                raise ValidationFailed("subject_id 必须为数字") from exc
            report = self.report_service.generate_report(
                subject_type=subject_type,
                subject_id=subject_id,
                product_line=data.get("product_line"),
                polish=bool(data.get("polish", True)),
                operator_id=int(operator_id) if operator_id and operator_id.isdigit() else None,
            )
            return {
                "report_id": report.get("report_id"),
                "subject_type": subject_type,
                "subject_id": subject_id,
                "product_line": report.get("product_line"),
                "llm_mode": report.get("llm_mode"),
            }
        raise ValidationFailed(f"未知任务类型：{job_type}")

    def _process_extract(
        self,
        data: dict[str, Any],
        *,
        operator_id: str | None,
        job_id: int,
        item_id: int | None = None,
        job_params: dict[str, Any] | None = None,
        created_by: int | None = None,
        created_role: str | None = None,
    ) -> dict[str, Any]:
        job_params = job_params or {}
        extra_meta = {"batch_job_id": job_id}
        if data.get("row_number") is not None:
            extra_meta["row_number"] = data.get("row_number")
        if data.get("source_id") is not None:
            source_id = str(data["source_id"])
            _, text, segments, record = self.source_service.get_source_row_data(source_id)
        elif isinstance(data.get("record"), dict) and data["record"]:
            record = dict(data["record"])
            _validate_import_record(record)
            created = self.source_service.ingest_import_row(
                record, operator_id=operator_id, extra_meta=extra_meta
            )
            source_id = str(created["id"])
            _, text, segments, record = self.source_service.get_source_row_data(source_id)
        elif data.get("file_name") and data.get("file_base64"):
            name = PurePosixPath(str(data["file_name"])).name
            ext = PurePosixPath(name).suffix.lower()
            try:
                content = base64.b64decode(str(data["file_base64"]))
            except Exception as exc:  # noqa: BLE001
                raise ValidationFailed(f"文件内容解码失败: {name}") from exc
            if ext in _EXCEL_EXTS:
                created = self.source_service.ingest_spreadsheet(
                    content, name, operator_id=operator_id, extra_meta=extra_meta
                )
                return {
                    "source_type": "excel",
                    "total": created.get("total"),
                    "items": created.get("items"),
                    "extraction_saved": False,
                }
            created = self.source_service.ingest_document(
                content, name, operator_id=operator_id, extra_meta=extra_meta
            )
            source_id = str(created["id"])
            _, text, segments, record = self.source_service.get_source_row_data(source_id)
        elif data.get("text") is not None:
            created = self.source_service.ingest_text(
                str(data.get("text") or ""), operator_id=operator_id, extra_meta=extra_meta
            )
            source_id = str(created["id"])
            _, text, segments, record = self.source_service.get_source_row_data(source_id)
        else:
            raise ValidationFailed("条目缺少可处理的输入（text / record / 文件 / source_id）")

        extraction = self.extraction_service.extract(
            text, segments=segments, record=record, operator_id=operator_id
        )
        self.source_service.save_extraction(source_id, extraction)
        meta = extraction.get("meta") if isinstance(extraction.get("meta"), dict) else {}
        result: dict[str, Any] = {
            "source_id": source_id,
            "fields": extraction.get("fields", {}),
            "llm_status": meta.get("llm_status"),
            "missing_fields": extraction.get("missing_fields", []),
            "extraction_saved": True,
        }
        if job_params.get("link_lead"):
            result["lead"] = self._link_item_to_lead(
                extraction.get("fields", {}),
                job_id=job_id,
                item_id=item_id,
                created_by=created_by,
                created_role=created_role,
                owner_employee_id=job_params.get("owner_employee_id"),
                allow_duplicate=bool(job_params.get("allow_duplicate", False)),
                reason="批量导入转线索（用户上传表格并勾选创建线索）",
                user_message="批量导入并创建意向客户线索",
            )
        return result

    # ------------------------------------------------------------------
    # 批量导入 → 意向客户线索（走 M3-12 写操作网关：预案 → 自动确认 → 独立审计 → 写库）
    # ------------------------------------------------------------------
    def _link_item_to_lead(
        self,
        fields: dict[str, Any],
        *,
        job_id: int,
        item_id: int | None,
        created_by: int | None,
        created_role: str | None,
        owner_employee_id: int | None,
        allow_duplicate: bool,
        reason: str,
        user_message: str,
    ) -> dict[str, Any]:
        """把一条已抽取成功的条目转成意向客户线索；失败只影响本条，不抛出。"""
        if self.write_ops_service is None:
            return {"created": False, "status": "failed", "message": "写操作服务未配置，无法创建线索"}
        if created_by is None:
            return {"created": False, "status": "failed", "message": "缺少操作人 created_by，无法创建线索"}
        role = created_role or "employee"
        if role not in VALID_ROLES:
            return {"created": False, "status": "failed", "message": f"操作人角色非法：{role}"}
        params = self._lead_params_from_fields(fields)
        params["allow_duplicate"] = bool(allow_duplicate)
        if owner_employee_id is not None:
            params["owner_employee_id"] = int(owner_employee_id)
        turn_id = f"batch-{job_id}-item-{item_id if item_id is not None else 'x'}"
        conversation_id = f"batch-{job_id}"
        try:
            proposed = self.write_ops_service.propose(
                ProposeWriteRequest(
                    action_id="crm.lead.create",
                    params=params,
                    conversation_id=conversation_id,
                    turn_id=turn_id,
                    operator_id=int(created_by),
                    operator_role=role,
                    reason=reason,
                    user_message=user_message,
                    primary_model="batch-import",
                )
            )
            if proposed.code != 0:
                return {
                    "created": False,
                    "status": "failed",
                    "message": proposed.message or "写操作预案生成失败",
                }
            request_id = proposed.data.get("request_id")
            confirm_token = proposed.data.get("confirm_token")
            if not request_id or not confirm_token:
                return {"created": False, "status": "failed", "message": "写操作预案缺少确认信息"}
            confirmed = self.write_ops_service.confirm(
                ConfirmWriteRequest(
                    request_id=request_id,
                    confirm_token=confirm_token,
                    confirm_turn_id=turn_id,
                    conversation_id=conversation_id,
                    operator_id=int(created_by),
                    operator_role=role,
                    user_confirmation=user_message,
                )
            )
        except WriteOpsError as exc:
            return {"created": False, "status": "failed", "message": exc.message}
        except Exception as exc:  # noqa: BLE001 — 单条失败隔离
            return {"created": False, "status": "failed", "message": f"{type(exc).__name__}: {exc}"[:500]}

        data = confirmed.data or {}
        audit_status = data.get("audit_status")
        if confirmed.code == 0 and data.get("status") == "executed":
            result = data.get("result") if isinstance(data.get("result"), dict) else {}
            lead_id = result.get("lead_id") or data.get("target_id")
            return {
                "created": True,
                "status": "created",
                "lead_id": int(lead_id) if lead_id is not None else None,
                "request_id": request_id,
                "audit_status": audit_status,
                "audit_log_id": data.get("audit_log_id"),
            }
        if confirmed.code == 4003 or audit_status == "rejected":
            return {
                "created": False,
                "status": "rejected",
                "request_id": request_id,
                "audit_status": audit_status,
                "message": confirmed.message or "审计模型驳回",
            }
        if data.get("status") == "pending_audit" or audit_status == "pending":
            return {
                "created": False,
                "status": "pending_audit",
                "request_id": request_id,
                "audit_status": audit_status,
                "message": confirmed.message or "审计结果待人工复核，未创建线索",
            }
        return {
            "created": False,
            "status": "failed",
            "request_id": request_id,
            "audit_status": audit_status,
            "message": confirmed.message or "创建线索失败",
        }

    def _lead_params_from_fields(self, fields: dict[str, Any]) -> dict[str, Any]:
        """把抽取后的标准字段映射成 crm.lead.create 的 params。"""
        if self.lead_service is not None:
            return self.lead_service._map_extraction_to_lead(
                fields or {}, text=None, explicit_fields=None
            )
        return _fallback_lead_params(fields or {})

    def link_job_to_leads(
        self,
        job_id: int,
        *,
        allow_duplicate: bool = False,
        owner_employee_id: int | None = None,
        operator_id: int | None = None,
        operator_role: str | None = None,
    ) -> dict[str, Any]:
        """把已成功抽取的批量任务条目逐条转成意向客户线索（幂等：已创建的跳过）。"""
        session = self.db.session()
        try:
            job = session.get(BatchJob, int(job_id))
            if job is None:
                raise NotFoundError(f"批量任务不存在：{job_id}")
            if job.job_type != "extract_source":
                raise ValidationFailed("只有信息抽取类批量任务可以转成线索")
            if job.status in ("pending", "running"):
                raise ConflictError("任务尚未结束，请等待抽取完成后再转线索")
            created_by = operator_id if operator_id is not None else job.created_by
            role = operator_role if operator_role is not None else (job.created_role or "employee")
            rows = (
                session.execute(
                    select(BatchJobItem)
                    .where(BatchJobItem.job_id == int(job_id))
                    .order_by(BatchJobItem.item_index.asc())
                )
                .scalars()
                .all()
            )
            candidates = [(int(row.id), row.status, dict(row.result_json or {})) for row in rows]
        finally:
            session.close()

        linked = 0
        skipped = 0
        failed = 0
        items: list[dict[str, Any]] = []
        for item_id, status, result in candidates:
            if status != "success" or not result.get("fields"):
                skipped += 1
                continue
            existing = result.get("lead") if isinstance(result.get("lead"), dict) else None
            if existing is not None and existing.get("created") is True:
                skipped += 1
                items.append({"item_id": item_id, "lead": existing, "skipped": True})
                continue
            lead_result = self._link_item_to_lead(
                result.get("fields", {}),
                job_id=int(job_id),
                item_id=item_id,
                created_by=created_by,
                created_role=role,
                owner_employee_id=owner_employee_id,
                allow_duplicate=allow_duplicate,
                reason="批量任务转线索（用户确认将已抽取条目创建为线索）",
                user_message="把批量导入的已抽取条目转为意向客户线索",
            )
            if lead_result.get("created"):
                linked += 1
            elif lead_result.get("status") == "pending_audit":
                skipped += 1
            else:
                failed += 1
            result["lead"] = lead_result
            session = self.db.session()
            try:
                item = session.get(BatchJobItem, item_id)
                if item is not None:
                    item.result_json = result
                    session.commit()
            except Exception:
                session.rollback()
            finally:
                session.close()
            items.append({"item_id": item_id, "lead": lead_result, "skipped": False})
        return {
            "job_id": int(job_id),
            "total": len(candidates),
            "linked": linked,
            "skipped": skipped,
            "failed": failed,
            "items": items,
        }

    # ------------------------------------------------------------------
    # 重试 / 取消
    # ------------------------------------------------------------------
    def retry_job(
        self,
        job_id: int,
        *,
        item_ids: list[int] | None = None,
        run_async: bool = True,
    ) -> dict[str, Any]:
        session = self.db.session()
        try:
            job = session.get(BatchJob, int(job_id))
            if job is None:
                raise NotFoundError(f"批量任务不存在：{job_id}")
            if job.status == "running":
                raise ConflictError("任务正在运行，无法重试")
            query = (
                select(BatchJobItem)
                .where(BatchJobItem.job_id == int(job_id))
                .where(BatchJobItem.status == "failed")
            )
            if item_ids:
                wanted = {int(i) for i in item_ids}
                query = query.where(BatchJobItem.id.in_(wanted))
            failed_items = list(session.execute(query).scalars().all())
            if not failed_items:
                raise ValidationFailed("没有可重试的失败条目")
            for item in failed_items:
                item.status = "pending"
                item.error_message = None
                item.result_json = None
                item.finished_at = None
            job.status = "pending"
            job.error_message = None
            job.started_at = None
            job.finished_at = None
            session.flush()
            processed, succeeded, failed = self._counts(session, job_id)
            job.processed = processed
            job.succeeded = succeeded
            job.failed = failed
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
        if run_async:
            self._start_async(job_id)
        else:
            self.process_job(job_id)
        return self.get_job(job_id)

    def cancel_job(self, job_id: int) -> dict[str, Any]:
        session = self.db.session()
        try:
            job = session.get(BatchJob, int(job_id))
            if job is None:
                raise NotFoundError(f"批量任务不存在：{job_id}")
            if job.status in TERMINAL_STATUSES:
                raise ValidationFailed("任务已结束，无法取消")
            job.status = "cancelled"
            job.error_message = "用户已取消"
            job.finished_at = _now()
            session.flush()
            processed, succeeded, failed = self._counts(session, job_id)
            job.processed = processed
            job.succeeded = succeeded
            job.failed = failed
            session.commit()
            return self._job_view(job)
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    # ------------------------------------------------------------------
    # 查询 / 失败清单
    # ------------------------------------------------------------------
    @staticmethod
    def _counts(session, job_id: int) -> tuple[int, int, int]:
        rows = session.execute(
            select(BatchJobItem.status, func.count())
            .where(BatchJobItem.job_id == int(job_id))
            .group_by(BatchJobItem.status)
        ).all()
        by_status = {str(status): int(count) for status, count in rows}
        succeeded = by_status.get("success", 0)
        failed = by_status.get("failed", 0)
        pending = by_status.get("pending", 0)
        total = sum(by_status.values())
        processed = total - pending
        return processed, succeeded, failed

    def _recount(self, session, job_id: int) -> None:
        job = session.get(BatchJob, int(job_id))
        if job is None:
            return
        processed, succeeded, failed = self._counts(session, job_id)
        job.processed = processed
        job.succeeded = succeeded
        job.failed = failed

    @staticmethod
    def _job_view(job: BatchJob) -> dict[str, Any]:
        total = int(job.total or 0)
        processed = int(job.processed or 0)
        return {
            "job_id": int(job.id),
            "job_type": job.job_type,
            "status": job.status,
            "total": total,
            "processed": processed,
            "succeeded": int(job.succeeded or 0),
            "failed": int(job.failed or 0),
            "pending": max(total - processed, 0),
            "progress_percent": round(processed * 100.0 / total, 2) if total else 0.0,
            "params": job.params_json,
            "created_by": job.created_by,
            "created_role": job.created_role,
            "error_message": job.error_message,
            "started_at": _iso(job.started_at),
            "finished_at": _iso(job.finished_at),
            "create_time": _iso(job.create_time),
            "update_time": _iso(job.update_time),
        }

    @staticmethod
    def _item_view(item: BatchJobItem) -> dict[str, Any]:
        return {
            "item_id": int(item.id),
            "item_index": int(item.item_index or 0),
            "status": item.status,
            "attempts": int(item.attempts or 0),
            "result": item.result_json,
            "error_message": item.error_message,
            "started_at": _iso(item.started_at),
            "finished_at": _iso(item.finished_at),
        }

    @staticmethod
    def _input_summary(data: dict[str, Any]) -> str:
        if data.get("source_id") is not None:
            summary = f"来源 #{data.get('source_id')}"
        elif data.get("file_name"):
            summary = f"文件 {data.get('file_name')}"
        elif data.get("record"):
            summary = f"记录 {json.dumps(data.get('record'), ensure_ascii=False)}"
        elif data.get("subject_id") is not None:
            summary = f"{data.get('subject_type', 'formal')} #{data.get('subject_id')}"
            if data.get("product_line"):
                summary += f"（{data.get('product_line')}）"
        elif data.get("text") is not None:
            summary = str(data.get("text"))
        else:
            summary = json.dumps(data, ensure_ascii=False)
        return mask_text(summary[:300])

    def get_job(self, job_id: int, *, include_items: bool = True) -> dict[str, Any]:
        session = self.db.session()
        try:
            job = session.get(BatchJob, int(job_id))
            if job is None:
                raise NotFoundError(f"批量任务不存在：{job_id}")
            data = self._job_view(job)
            if include_items:
                items = (
                    session.execute(
                        select(BatchJobItem)
                        .where(BatchJobItem.job_id == int(job_id))
                        .order_by(BatchJobItem.item_index.asc(), BatchJobItem.id.asc())
                    )
                    .scalars()
                    .all()
                )
                data["items"] = [self._item_view(item) for item in items]
            return data
        finally:
            session.close()

    def list_jobs(
        self,
        *,
        status: str | None = None,
        job_type: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        session = self.db.session()
        try:
            stmt = select(BatchJob)
            if status:
                stmt = stmt.where(BatchJob.status == status)
            if job_type:
                stmt = stmt.where(BatchJob.job_type == job_type)
            total = int(
                session.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
            )
            rows = (
                session.execute(
                    stmt.order_by(BatchJob.id.desc()).offset(offset).limit(limit)
                )
                .scalars()
                .all()
            )
            return {
                "total": total,
                "limit": limit,
                "offset": offset,
                "items": [self._job_view(row) for row in rows],
            }
        finally:
            session.close()

    def failed_items(self, job_id: int) -> dict[str, Any]:
        session = self.db.session()
        try:
            job = session.get(BatchJob, int(job_id))
            if job is None:
                raise NotFoundError(f"批量任务不存在：{job_id}")
            rows = (
                session.execute(
                    select(BatchJobItem)
                    .where(BatchJobItem.job_id == int(job_id))
                    .where(BatchJobItem.status == "failed")
                    .order_by(BatchJobItem.item_index.asc())
                )
                .scalars()
                .all()
            )
            items = []
            for row in rows:
                data = dict(row.item_data_json or {})
                view = self._item_view(row)
                view["item_index"] = int(row.item_index or 0) + 1
                view["input_summary"] = self._input_summary(data)
                items.append(view)
            return {"job_id": int(job_id), "total": len(items), "items": items}
        finally:
            session.close()

    def export_failed_excel(self, job_id: int) -> tuple[bytes, str, int]:
        data = self.failed_items(job_id)
        items = data["items"]
        if not items:
            raise ValidationFailed("该任务没有失败条目")
        wb = Workbook()
        ws = wb.active
        ws.title = "失败清单"
        headers = ["序号", "条目", "错误原因", "尝试次数", "完成时间"]
        ws.append(headers)
        header_fill = PatternFill("solid", fgColor="1F4E79")
        for col in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")
        for item in items:
            ws.append(
                [
                    item.get("item_index"),
                    item.get("input_summary"),
                    item.get("error_message"),
                    item.get("attempts"),
                    item.get("finished_at"),
                ]
            )
        widths = [8, 40, 60, 10, 20]
        for idx, width in enumerate(widths, start=1):
            ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = width
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue(), f"batch_{int(job_id)}_failures.xlsx", len(items)

    def _mark_job_failed(self, job_id: int, message: str) -> None:
        session = self.db.session()
        try:
            job = session.get(BatchJob, int(job_id))
            if job is not None and job.status not in TERMINAL_STATUSES:
                job.status = "failed"
                job.error_message = message
                job.finished_at = _now()
                session.commit()
        except Exception:
            session.rollback()
        finally:
            session.close()
