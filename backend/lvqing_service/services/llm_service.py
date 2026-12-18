"""M0-06 大模型配置与调用：密钥脱敏、按场景选模型/参数、限流、熔断、降级、成本统计。

数据库表 llm_model_config 只存 model_code/provider/role_type/priority/endpoint_url/fail_count/status，
其余元数据（密钥环境变量名、成本、类型等）由 MODEL_CATALOG 按模型编码推导。
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import LlmModelConfig
from ..utils import mask_key, now_shanghai

logger = logging.getLogger("lvqing.llm")

SCENES: Dict[str, str] = {
    "chat": "在线咨询主对话",
    "intent": "意图识别",
    "recommend": "个性化推荐",
    "faq": "FAQ 生成",
    "summary": "会话摘要",
    "handoff": "转人工摘要",
}

DEFAULT_MODELS = [
    {
        "model_code": "deepseek-v3",
        "provider": "deepseek",
        "role_type": "primary",
        "priority": 10,
        "endpoint_url": "https://api.deepseek.com/v1/chat/completions",
    },
    {
        "model_code": "qwen-plus",
        "provider": "aliyun",
        "role_type": "fallback",
        "priority": 20,
        "endpoint_url": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
    },
    {
        "model_code": "text-embedding-v3",
        "provider": "aliyun",
        "role_type": "fallback",
        "priority": 30,
        "endpoint_url": "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings",
    },
]

MODEL_CATALOG: Dict[str, Dict[str, Any]] = {
    "deepseek-v3": {
        "model_name": "DeepSeek-V3（主力）",
        "model_type": "chat",
        "api_key_env": "DEEPSEEK_API_KEY",
        "cost_per_1k_tokens": 0.002,
        "max_tokens": 2048,
        "temperature": 0.7,
        "timeout_seconds": 15,
    },
    "qwen-plus": {
        "model_name": "通义千问-Plus（备用）",
        "model_type": "chat",
        "api_key_env": "DASHSCOPE_API_KEY",
        "cost_per_1k_tokens": 0.004,
        "max_tokens": 2048,
        "temperature": 0.7,
        "timeout_seconds": 15,
    },
    "text-embedding-v3": {
        "model_name": "text-embedding-v3（向量）",
        "model_type": "embedding",
        "api_key_env": "DASHSCOPE_API_KEY",
        "cost_per_1k_tokens": 0.0005,
        "max_tokens": 512,
        "temperature": 0.0,
        "timeout_seconds": 15,
    },
}

PROVIDER_KEY_ENV = {
    "deepseek": "DEEPSEEK_API_KEY",
    "aliyun": "DASHSCOPE_API_KEY",
    "dashscope": "DASHSCOPE_API_KEY",
    "openai": "OPENAI_API_KEY",
    "dify": "DIFY_API_KEY",
    "qwen": "DASHSCOPE_API_KEY",
}


class LlmService:
    def __init__(self, settings: Settings, monitor=None):
        self.settings = settings
        self.monitor = monitor
        self._lock = threading.RLock()
        self._runtime: Dict[str, Dict[str, Any]] = {}
        self._scene_config = self._load_scene_config()
        self._rate_window: List[float] = []

    # ---------------- 配置 ----------------
    def _scene_file(self) -> Path:
        return Path(self.settings.data_dir) / "scene_config.json"

    def _load_scene_config(self) -> Dict[str, Any]:
        default = {
            "scenes": {
                name: {"model_code": "deepseek-v3", "temperature": 0.7, "max_tokens": 1024}
                for name in SCENES
            }
        }
        path = self._scene_file()
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("scenes"), dict):
                    merged = default["scenes"].copy()
                    for k, v in data["scenes"].items():
                        if isinstance(v, dict):
                            merged[k] = {**merged.get(k, {}), **v}
                    return {"scenes": merged}
            except Exception:  # noqa: BLE001
                logger.warning("读取 scene_config.json 失败，使用默认场景配置")
        return default

    def _save_scene_config(self):
        path = self._scene_file()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(self._scene_config, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:  # noqa: BLE001
            logger.warning("保存 scene_config.json 失败")

    def seed_default_models(self, db: Session):
        existing = {m.model_code for m in db.query(LlmModelConfig).all()}
        added = False
        for cfg in DEFAULT_MODELS:
            if cfg["model_code"] in existing:
                continue
            db.add(LlmModelConfig(**cfg))
            added = True
        if added:
            db.commit()

    def _meta(self, row: LlmModelConfig) -> Dict[str, Any]:
        base = MODEL_CATALOG.get(row.model_code)
        if base is None:
            base = {
                "model_name": row.model_code,
                "model_type": "embedding" if "embedding" in row.model_code.lower() else "chat",
                "api_key_env": PROVIDER_KEY_ENV.get((row.provider or "").lower(), ""),
                "cost_per_1k_tokens": 0.001,
                "max_tokens": 1024,
                "temperature": 0.7,
                "timeout_seconds": 15,
            }
        return base

    def _key_env(self, row: LlmModelConfig) -> str:
        override = f"LLM_KEY_{row.model_code.upper().replace('-', '_')}"
        if os.environ.get(override):
            return override
        return self._meta(row).get("api_key_env") or PROVIDER_KEY_ENV.get(
            (row.provider or "").lower(), ""
        )

    def _api_key(self, row: LlmModelConfig) -> str:
        env_name = self._key_env(row)
        return os.environ.get(env_name, "") if env_name else ""

    def _mask_row(self, row: LlmModelConfig) -> Dict[str, Any]:
        meta = self._meta(row)
        api_key = self._api_key(row)
        return {
            "id": row.id,
            "model_code": row.model_code,
            "model_name": meta.get("model_name", row.model_code),
            "provider": row.provider,
            "role_type": row.role_type,
            "model_type": meta.get("model_type", "chat"),
            "priority": row.priority,
            "endpoint_url": row.endpoint_url,
            "api_endpoint": row.endpoint_url,
            "api_key_env": self._key_env(row),
            "api_key_configured": bool(api_key),
            "api_key_masked": mask_key(api_key) if api_key else "未配置",
            "max_tokens": meta.get("max_tokens", 1024),
            "temperature": meta.get("temperature", 0.7),
            "timeout_seconds": meta.get("timeout_seconds", 15),
            "cost_per_1k_tokens": meta.get("cost_per_1k_tokens", 0.0),
            "fail_count": row.fail_count or 0,
            "status": row.status,
            "enabled": bool(row.status),
            "is_default": row.role_type == "primary",
            "created_at": row.create_time.isoformat() if row.create_time else None,
            "updated_at": row.update_time.isoformat() if row.update_time else None,
        }

    def list_models(self, db: Session) -> List[Dict[str, Any]]:
        self.seed_default_models(db)
        rows = (
            db.query(LlmModelConfig)
            .order_by(LlmModelConfig.priority.asc(), LlmModelConfig.id.asc())
            .all()
        )
        return [self._mask_row(r) for r in rows]

    def get_model(self, db: Session, model_code: str) -> Optional[LlmModelConfig]:
        self.seed_default_models(db)
        return (
            db.query(LlmModelConfig)
            .filter(LlmModelConfig.model_code == model_code)
            .first()
        )

    def update_model(
        self, db: Session, model_code: str, payload: Dict[str, Any]
    ) -> Optional[LlmModelConfig]:
        row = self.get_model(db, model_code)
        if not row:
            return None
        if "endpoint_url" in payload and payload["endpoint_url"] is not None:
            row.endpoint_url = payload["endpoint_url"]
        if "provider" in payload and payload["provider"] is not None:
            row.provider = payload["provider"]
        if "priority" in payload and payload["priority"] is not None:
            row.priority = int(payload["priority"])
        if "role_type" in payload and payload["role_type"] is not None:
            row.role_type = payload["role_type"]
        if "status" in payload and payload["status"] is not None:
            row.status = int(payload["status"])
        if "fail_count" in payload and payload["fail_count"] is not None:
            row.fail_count = int(payload["fail_count"])
        db.commit()
        db.refresh(row)
        return row

    # ---------------- 场景配置 ----------------
    def scene_config(self) -> Dict[str, Any]:
        return {
            "scenes": {
                name: {**cfg, "description": SCENES.get(name, "")}
                for name, cfg in self._scene_config["scenes"].items()
            }
        }

    def update_scene(self, scene: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if scene not in self._scene_config["scenes"]:
            return None
        cfg = self._scene_config["scenes"][scene]
        for k in ("model_code", "temperature", "max_tokens"):
            if k in payload and payload[k] is not None:
                cfg[k] = payload[k]
        self._save_scene_config()
        return {**cfg, "description": SCENES.get(scene, "")}

    # ---------------- 运行状态/健康 ----------------
    def _get_runtime(self, code: str) -> Dict[str, Any]:
        with self._lock:
            rt = self._runtime.setdefault(
                code, {"fail_count": 0, "status": "ok", "last_error": "", "last_ok_at": None}
            )
            if (
                rt["status"] == "circuit_open"
                and time.time() - rt.get("open_at", 0)
                >= self.settings.llm_circuit_cooldown_seconds
            ):
                rt["status"] = "half_open"
            return rt

    def health(self, db: Session) -> List[Dict[str, Any]]:
        self.seed_default_models(db)
        out = []
        for row in db.query(LlmModelConfig).order_by(LlmModelConfig.priority.asc()).all():
            meta = self._meta(row)
            configured = bool(self._api_key(row) and row.endpoint_url)
            rt = self._runtime.get(row.model_code, {})
            status = rt.get("status", "ok" if configured else "unconfigured")
            out.append(
                {
                    "model_code": row.model_code,
                    "model_name": meta.get("model_name", row.model_code),
                    "model_type": meta.get("model_type", "chat"),
                    "enabled": bool(row.status),
                    "is_default": row.role_type == "primary",
                    "configured": configured,
                    "status": status if configured else "unconfigured",
                    "fail_count": rt.get("fail_count", row.fail_count or 0),
                    "last_error": rt.get("last_error", ""),
                    "last_ok_at": rt.get("last_ok_at"),
                }
            )
        return out

    def is_available(self, db: Session) -> bool:
        """是否存在一个调用真实模型且未熔断的可用配置。"""
        if self.settings.mock_llm:
            return False
        rows = (
            db.query(LlmModelConfig)
            .filter(LlmModelConfig.status == 1)
            .all()
        )
        for row in rows:
            if self._meta(row).get("model_type") != "chat":
                continue
            if not (row.endpoint_url and self._api_key(row)):
                continue
            rt = self._get_runtime(row.model_code)
            if rt["status"] != "circuit_open":
                return True
        return False

    # ---------------- 调用 ----------------
    def _check_rate_limit(self) -> bool:
        now = time.time()
        with self._lock:
            self._rate_window = [t for t in self._rate_window if now - t < 60]
            if len(self._rate_window) >= self.settings.llm_rate_limit_per_minute:
                return False
            self._rate_window.append(now)
            return True

    def _model_cost(self, row: LlmModelConfig, prompt_tokens: int, completion_tokens: int) -> float:
        price = float(self._meta(row).get("cost_per_1k_tokens", 0.0))
        return round((prompt_tokens + completion_tokens) / 1000.0 * price, 6)

    def _mock_reply(self, scene: str, messages: List[Dict[str, str]]) -> str:
        last = ""
        for m in reversed(messages or []):
            if m.get("role") == "user":
                last = (m.get("content") or "").strip()
                break
        if scene == "intent":
            return json.dumps({"intents": ["咨询"], "confidence": 0.6}, ensure_ascii=False)
        if scene == "summary":
            return f"用户咨询：{last[:80]}" if last else "用户未描述具体问题"
        if scene == "recommend":
            return "根据您的情况，建议优先了解新加坡与德国两个方向，具体方案请咨询顾问。"
        return (
            "您好，我是吕青。已收到您的问题"
            + (f"：{last[:40]}" if last else "")
            + "。当前为本地演示模式，更多细节可查看知识库文档或转接人工顾问。"
        )

    def _record(self, scene: str, model: str, success: bool, **kw):
        event = {"type": "call", "scene": scene, "model": model, "success": success, **kw}
        if self.monitor:
            self.monitor.record_llm_event(event)

    def _call_real(
        self,
        row: LlmModelConfig,
        messages: List[Dict[str, str]],
        temperature: float,
        max_tokens: int,
    ) -> Dict[str, Any]:
        api_key = self._api_key(row)
        payload = {
            "model": row.model_code,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        timeout = min(
            self.settings.llm_timeout_seconds,
            float(self._meta(row).get("timeout_seconds") or self.settings.llm_timeout_seconds),
        )
        resp = httpx.post(
            row.endpoint_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        resp.raise_for_status()
        body = resp.json()
        content = ""
        choices = body.get("choices") or []
        if choices:
            content = ((choices[0] or {}).get("message") or {}).get("content") or ""
        usage = body.get("usage") or {}
        return {
            "content": content,
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
            "raw_model": body.get("model", row.model_code),
        }

    def _ordered_chat_rows(
        self, db: Session, primary_code: str, allow_fallback: bool
    ) -> List[LlmModelConfig]:
        rows = (
            db.query(LlmModelConfig)
            .filter(LlmModelConfig.status == 1)
            .order_by(LlmModelConfig.priority.asc(), LlmModelConfig.id.asc())
            .all()
        )
        rows = [r for r in rows if self._meta(r).get("model_type") == "chat"]
        primary = next((r for r in rows if r.model_code == primary_code), None)
        ordered: List[LlmModelConfig] = []
        if primary:
            ordered.append(primary)
        for r in rows:
            if primary and r.id == primary.id:
                continue
            if allow_fallback:
                ordered.append(r)
        return ordered

    def invoke(
        self,
        db: Session,
        scene: str,
        messages: List[Dict[str, str]],
        allow_fallback: bool = True,
    ) -> Dict[str, Any]:
        """返回 {content, model_used, is_fallback, degraded, tokens, cost, success, error}。"""
        sc = self._scene_config["scenes"].get(scene) or self._scene_config["scenes"]["chat"]
        primary_code = sc.get("model_code", "deepseek-v3")
        ordered = self._ordered_chat_rows(db, primary_code, allow_fallback)

        last_error = ""
        for idx, row in enumerate(ordered):
            rt = self._get_runtime(row.model_code)
            if rt["status"] == "circuit_open":
                last_error = "熔断中"
                continue
            configured = bool(self._api_key(row) and row.endpoint_url)
            if self.settings.mock_llm or not configured:
                content = self._mock_reply(scene, messages)
                self._record(
                    scene,
                    row.model_code,
                    True,
                    fallback=idx > 0,
                    degraded=not configured or self.settings.mock_llm,
                    timeout=False,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost=0.0,
                )
                with self._lock:
                    rt["status"] = "ok" if configured and not self.settings.mock_llm else "unconfigured"
                    rt["last_ok_at"] = now_shanghai().isoformat(timespec="seconds")
                return {
                    "content": content,
                    "model_used": row.model_code,
                    "is_fallback": idx > 0,
                    "degraded": not configured or self.settings.mock_llm,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "cost": 0.0,
                    "success": True,
                    "error": "",
                }

            if not self._check_rate_limit():
                if self.monitor:
                    self.monitor.record_llm_event(
                        {"type": "rate_limited", "scene": scene, "model": row.model_code}
                    )
                self._record(
                    scene,
                    row.model_code,
                    False,
                    fallback=idx > 0,
                    degraded=False,
                    timeout=False,
                    rate_limited=True,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost=0.0,
                )
                last_error = "触发调用限流"
                continue

            temperature = float(sc.get("temperature", self._meta(row).get("temperature", 0.7)))
            max_tokens = int(sc.get("max_tokens", self._meta(row).get("max_tokens", 1024)))
            try:
                res = self._call_real(row, messages, temperature, max_tokens)
                cost = self._model_cost(
                    row, res["prompt_tokens"], res["completion_tokens"]
                )
                with self._lock:
                    rt["fail_count"] = 0
                    rt["status"] = "ok"
                    rt["last_error"] = ""
                    rt["last_ok_at"] = now_shanghai().isoformat(timespec="seconds")
                row.fail_count = 0
                db.commit()
                self._record(
                    scene,
                    row.model_code,
                    True,
                    fallback=idx > 0,
                    degraded=False,
                    timeout=False,
                    prompt_tokens=res["prompt_tokens"],
                    completion_tokens=res["completion_tokens"],
                    cost=cost,
                )
                return {
                    "content": res["content"],
                    "model_used": res["raw_model"] or row.model_code,
                    "is_fallback": idx > 0,
                    "degraded": False,
                    "prompt_tokens": res["prompt_tokens"],
                    "completion_tokens": res["completion_tokens"],
                    "cost": cost,
                    "success": True,
                    "error": "",
                }
            except Exception as exc:  # noqa: BLE001
                timeout = isinstance(exc, httpx.TimeoutException)
                with self._lock:
                    rt["fail_count"] += 1
                    rt["last_error"] = f"超时: {exc}" if timeout else str(exc)[:200]
                    if rt["fail_count"] >= self.settings.llm_circuit_failure_threshold:
                        rt["status"] = "circuit_open"
                        rt["open_at"] = time.time()
                row.fail_count = rt["fail_count"]
                if rt["status"] == "circuit_open":
                    row.status = 0
                db.commit()
                last_error = rt["last_error"]
                logger.warning("模型 %s 调用失败（%s）：%s", row.model_code, scene, last_error)
                self._record(
                    scene,
                    row.model_code,
                    False,
                    fallback=idx > 0,
                    degraded=False,
                    timeout=timeout,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost=0.0,
                )

        # 全部失败：降级到 mock 兜底
        content = self._mock_reply(scene, messages)
        self._record(
            scene,
            "mock",
            True,
            fallback=True,
            degraded=True,
            timeout=False,
            prompt_tokens=0,
            completion_tokens=0,
            cost=0.0,
        )
        return {
            "content": content,
            "model_used": "mock",
            "is_fallback": True,
            "degraded": True,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost": 0.0,
            "success": True,
            "error": last_error,
        }
