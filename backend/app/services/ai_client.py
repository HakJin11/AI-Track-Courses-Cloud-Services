"""OpenAI 호환 클라이언트 하나로 AI를 호출한다 (기본 Ollama, 배포 시 학교 ax-local).

외부 유료 AI API는 쓰지 않는다 [기획서 ④]. 주소는 LLM_BASE_URL 환경변수로만 바꾼다.
AI가 꺼져 있거나 느리면 AIUnavailable 을 던지고, 부르는 쪽이 대체 동작(키워드 검색 등)을 한다.
"""
import threading
import time
from collections import OrderedDict

import numpy as np
from openai import OpenAI

from .. import config


class AIUnavailable(Exception):
    """AI 호출 실패·지연. 화면에는 대체 동작을 했다고 표시한다."""


_client: OpenAI | None = None
_lock = threading.Lock()
_query_cache: "OrderedDict[str, np.ndarray]" = OrderedDict()
_QUERY_CACHE_MAX = 256
usage = {"embed_calls": 0, "embed_tokens": 0}  # 자원 효율성 확인용 누적 사용량
RETRY_AFTER_SECONDS = 30  # AI 호출이 실패하면 이 시간 동안은 바로 대체 동작으로 간다
_down_until = 0.0


def get_client() -> OpenAI:
    global _client
    if _client is None:
        # Windows 에서 'localhost' 는 IPv6(::1)를 먼저 시도하다 새 연결마다 약 2초를 버린다(측정값).
        # Ollama 는 127.0.0.1 에서 듣고 있으므로 주소만 바꿔 준다. 다른 주소(ax-local 등)는 그대로 쓴다.
        base_url = config.LLM_BASE_URL.replace("//localhost:", "//127.0.0.1:")
        _client = OpenAI(base_url=base_url, api_key=config.LLM_API_KEY, max_retries=0)
    return _client


def _normalize(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (mat / norms).astype(np.float32)


def embed(texts: list[str], timeout: float | None = None) -> np.ndarray:
    """문장들을 벡터(길이 1로 정규화)로 바꾼다. 실패하면 AIUnavailable."""
    global _down_until
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    if time.monotonic() < _down_until:  # 방금 실패했으면 잠시 AI를 부르지 않는다 (검색마다 기다리지 않게)
        raise AIUnavailable("AI 서버가 응답하지 않아 잠시 쉬는 중입니다")
    try:
        res = get_client().embeddings.create(
            model=config.EMBED_MODEL, input=texts, timeout=timeout or config.EMBED_TIMEOUT
        )
    except Exception as exc:  # 연결 실패·시간 초과·모델 없음 모두 같은 대체 동작으로 간다
        _down_until = time.monotonic() + RETRY_AFTER_SECONDS
        raise AIUnavailable(f"{type(exc).__name__}: {exc}") from exc
    usage["embed_calls"] += 1
    if getattr(res, "usage", None) and res.usage.total_tokens:
        usage["embed_tokens"] += res.usage.total_tokens
    vectors = [d.embedding for d in sorted(res.data, key=lambda d: d.index)]
    if len(vectors) != len(texts) or not vectors[0]:
        raise AIUnavailable("임베딩 응답 형식이 올바르지 않습니다")
    return _normalize(np.asarray(vectors, dtype=np.float32))


def embed_query(text: str) -> np.ndarray:
    """검색어 임베딩. 같은 검색어는 다시 계산하지 않는다 (시연 속도·토큰 절약)."""
    key = " ".join(text.split()).lower()
    with _lock:
        if key in _query_cache:
            _query_cache.move_to_end(key)
            return _query_cache[key]
    vec = embed([text])[0]
    with _lock:
        _query_cache[key] = vec
        while len(_query_cache) > _QUERY_CACHE_MAX:
            _query_cache.popitem(last=False)
    return vec


def to_blob(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_blob(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def check_embedding() -> dict:
    """임베딩 모델 응답 여부와 응답 시간."""
    started = time.perf_counter()
    try:
        vec = embed(["연결 확인"])
        return {
            "ok": True,
            "model": config.EMBED_MODEL,
            "dim": int(vec.shape[1]),
            "ms": round((time.perf_counter() - started) * 1000),
        }
    except AIUnavailable as exc:
        return {
            "ok": False,
            "model": config.EMBED_MODEL,
            "error": str(exc)[:200],
            "ms": round((time.perf_counter() - started) * 1000),
        }
