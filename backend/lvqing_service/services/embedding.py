"""本地零依赖的文本向量化（字符 n-gram 哈希向量）。

说明：M0-06 允许 Embedding 可配置更换；默认使用本模块的 hash 向量保证离线可用，
后续接入真实 Embedding API 时只需替换 KnowledgeService 的 embed 调用。
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import List

import numpy as np

DIM = 512
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+|[\u4e00-\u9fff]")


def _normalize(text: str) -> str:
    text = (text or "").lower()
    tokens = _TOKEN_RE.findall(text)
    return " ".join(tokens)


def _grams(text: str) -> List[str]:
    text = _normalize(text)
    grams: List[str] = []
    # 中文按字符 n-gram；英文/数字按整词 + 前缀 2-gram
    compact = text.replace(" ", "")
    for n in (2, 3):
        for i in range(0, max(0, len(compact) - n + 1)):
            grams.append(compact[i : i + n])
    for token in set(text.split()):
        if token:
            grams.append("w:" + token)
    return grams or [text or "empty"]


def embed_text(text: str) -> np.ndarray:
    vec = np.zeros(DIM, dtype=np.float32)
    for gram in _grams(text):
        digest = hashlib.md5(gram.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % DIM
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


def serialize_vector(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def deserialize_vector(blob: bytes | None) -> np.ndarray | None:
    if not blob:
        return None
    try:
        arr = np.frombuffer(blob, dtype=np.float32)
        if arr.shape[0] != DIM:
            return None
        norm = float(np.linalg.norm(arr))
        if norm <= 0 or not math.isfinite(norm):
            return None
        return (arr / norm).astype(np.float32)
    except Exception:
        return None


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def lexical_overlap(query: str, text: str) -> float:
    """查询字符 bigram 在文本中的覆盖率（0~1），用于弥补 hash 向量的语义不足。"""
    q = _normalize(query).replace(" ", "")
    t = _normalize(text).replace(" ", "")
    if not q or not t:
        return 0.0
    if q in t:
        return 1.0
    q_grams = [q[i : i + 2] for i in range(max(0, len(q) - 1))]
    if not q_grams:
        return 1.0 if q in t else 0.0
    hits = sum(1 for g in set(q_grams) if g in t)
    return hits / len(set(q_grams))
