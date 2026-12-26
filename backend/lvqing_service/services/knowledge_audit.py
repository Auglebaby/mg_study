"""对知识库写入提交真实独立审计；配置缺失、超限或未批准时一律阻断。"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .doc_loader import collect_chunks

_MAX_AUDIT_PAYLOAD_BYTES = 60_000
_PRIMARY_MODEL = "gpt-6"


def audit_knowledge_ingest(
    external: Any,
    knowledge: Any,
    *,
    keys: Optional[List[str]] = None,
    version: Optional[str] = None,
    effective_date: Optional[str] = None,
    with_embedding: bool = True,
) -> Dict[str, Any]:
    """审核本次将写入的文档及切片内容，所有文档获批后才允许开始写入。"""
    specs = knowledge._resolve_specs(keys)
    docs = collect_chunks(
        knowledge.settings.repo_root, [spec.key for spec in specs]
    )
    manifest = knowledge.load_manifest()
    decisions: List[Dict[str, Any]] = []
    for doc in docs:
        spec = doc["spec"]
        previous = manifest.get("documents", {}).get(spec.key, {})
        content = "\n\n".join(
            f"{chunk.title}\n{chunk.content}" for chunk in doc["chunks"]
        )
        payload = {
            "action": "knowledge_ingest",
            "source_file": spec.key,
            "source_title": spec.title,
            "source_sha256_prefix": doc["hash"],
            "version": version or previous.get("version") or "v1",
            "effective_date": effective_date
            or previous.get("effective_date")
            or knowledge.settings.knowledge_default_effective_date,
            "with_embedding": with_embedding,
            "source_content": content,
        }
        if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > _MAX_AUDIT_PAYLOAD_BYTES:
            return {
                "audit_status": "pending",
                "audit_reason": f"知识源 {spec.key} 超出单次审计大小限制，未放行",
                "audits": decisions,
            }
        decision = external.audit_check(
            module_name="M2_knowledge",
            action_type="db_write",
            target_table="knowledge_base",
            payload=payload,
            primary_model=_PRIMARY_MODEL,
            require_live=True,
        )
        decisions.append(decision)
        if decision.get("audit_status") != "approved":
            return {
                "audit_status": decision.get("audit_status", "pending"),
                "audit_reason": decision.get("audit_reason", "独立审计未批准，未放行"),
                "audits": decisions,
            }
    return {"audit_status": "approved", "audits": decisions}


def audit_knowledge_reindex(external: Any, record_count: int) -> Dict[str, Any]:
    """审核知识向量重建操作。"""
    return external.audit_check(
        module_name="M2_knowledge",
        action_type="db_write",
        target_table="knowledge_base",
        payload={"action": "knowledge_reindex", "active_record_count": record_count},
        primary_model=_PRIMARY_MODEL,
        require_live=True,
    )
