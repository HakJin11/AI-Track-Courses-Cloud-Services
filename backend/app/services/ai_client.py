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
_embed_lock = threading.Lock()
_query_cache: "OrderedDict[str, np.ndarray]" = OrderedDict()
_QUERY_CACHE_MAX = 256
# 자원 효율성 확인용 누적 사용량 (서버를 켠 뒤부터)
usage = {"embed_calls": 0, "embed_tokens": 0, "llm_calls": 0, "llm_prompt_tokens": 0, "llm_completion_tokens": 0}
RETRY_AFTER_SECONDS = 30  # AI 호출이 실패하면 이 시간 동안은 바로 대체 동작으로 간다
_down_until = 0.0
_llm_down_until = 0.0
_llm_slots = threading.BoundedSemaphore(2)
LLM_QUEUE_WAIT_SECONDS = 3
# 서버마다 아는 옵션이 다르다. 앞에서부터 쓰고, 서버가 '모르는 옵션'(400)이라고 하면 다음 방식으로 바꿔 기억한다.
#   reasoning_effort : Ollama. qwen3 의 thinking 을 끄고 JSON 스키마로 받는다 (측정: 초안 2초) [설계: 시연 속도]
#   reasoning_low    : 생각을 끌 수 없는 모델이면 짧게만 하라고 한다 (학교 ax-local 은 생각하는 글을 먼저 쓴다 — 측정)
#   no_think         : 요청 끝에 /no_think 를 붙이고 JSON 스키마로 받는다
#   json_object      : JSON 스키마는 모르지만 JSON 모드는 아는 서버 (학교 ax-local 이 어느 쪽인지 몰라 둘 다 둔다)
#   plain            : 옵션 없이 받고, 응답 글에서 { … } 부분만 읽는다
_MODES = ("reasoning_effort", "reasoning_low", "no_think", "json_object", "plain")
_no_think_mode = "reasoning_effort"
# 생각하는 글을 먼저 쓰는 모델은 토큰이 모자라 답이 잘린다 → 한 번 늘려 보고, 생각에 쓰인 몫을 기억해 다음부터 더한다
# 학교 AX 모델(ax-local)은 생각하는 글을 먼저 쓴다 (측정: 호출마다 600~1000토큰) → 처음부터 그 몫을 잡아 둔다
_reasoning_extra = 900 if config.LLM_MODEL.startswith("ax-") else 0
LLM_MAX_BUDGET = 2000
last_llm_issue: dict = {}  # 마지막으로 읽지 못한 응답의 모양 (진단용)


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
    with _embed_lock:  # 같은 검색어가 동시에 몰려도 한 번만 계산한다
        with _lock:
            if key in _query_cache:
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

# ---------- 글 생성 (초안 작성·표현 점검·주제 추출·계획서 갱신: Qwen3-4B) [기획서 ④] ----------
def _strip_think(text: str) -> str:
    """thinking 이 켜진 채 온 응답이면 생각 부분을 떼어 낸다 (닫히지 않은 <think> 는 뒤를 전부 버린다)."""
    import re

    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return re.sub(r"<think>.*\Z", "", text, flags=re.S).strip()


# ---------- 먼저 쓸 글 생성 AI (내 PC의 Qwen3-4B, 문지기·터널 경유) [결정 12.8] ----------
_primary_client: OpenAI | None = None
_primary_down_until = 0.0
_primary_ok = True  # 마지막으로 내 PC를 불렀을 때 연결됐는가 (화면의 모델 이름·속도 안내는 이것을 따른다)
_primary_slots = threading.BoundedSemaphore(2)
primary_usage = {"calls": 0, "fallbacks": 0}  # 내 PC로 답한 수 / 내 PC가 안 돼 학교 AI로 넘어간 수


def primary_configured() -> bool:
    return bool(config.LLM_PRIMARY_BASE_URL)


def primary_active() -> bool:
    """지금 내 PC의 AI를 먼저 불러 볼 차례인가 (설정돼 있고, 방금 실패해 쉬는 중이 아님)."""
    return primary_configured() and time.monotonic() >= _primary_down_until


def primary_serving() -> bool:
    """지금 내 PC의 AI가 답하고 있는가 (설정돼 있고, 마지막으로 불렀을 때 연결됐다).

    쉬는 시간이 지나 다시 불러 볼 차례가 됐다고 해서 켜진 것은 아니다. 화면의 모델 이름과
    "약 30초" 안내는 실제로 답한 쪽을 따라야 한다 [결정 12.10]
    """
    return primary_configured() and _primary_ok


def active_llm_model() -> str:
    return config.LLM_PRIMARY_MODEL if primary_serving() else config.LLM_MODEL


def set_primary_base_url(url: str) -> bool:
    """내 PC로 가는 주소를 바꿔 끼운다 (터널 주소는 켤 때마다 바뀐다). 바뀌었으면 True."""
    global _primary_client, _primary_down_until
    url = (url or "").strip()
    if not url or url == config.LLM_PRIMARY_BASE_URL:
        return False
    config.LLM_PRIMARY_BASE_URL = url
    _primary_client = None
    _primary_down_until = 0.0
    return True


def watch_primary(every: float = 60.0) -> None:
    """내 PC가 답하는 것으로 적혀 있는 동안 1분마다 닿는지 본다 (토큰 0). 서버가 켜질 때 따로 돌린다.

    방문자가 없는 사이 PC가 꺼져도 다음 방문자가 처음부터 학교 AI 기준 화면을 보게 한다.
    다시 켜졌는지는 내 PC가 알려 오는 주소 등록과 다음 글 생성 호출이 확인한다.
    """
    while True:
        time.sleep(every)
        try:
            if primary_serving():
                ping_primary()
        except Exception:
            pass


def ping_primary(timeout: float = 5.0) -> bool:
    """터널을 지나 내 PC의 문지기까지 닿는지 본다 (글을 만들지 않으므로 토큰을 쓰지 않는다).

    닿지 않으면 꺼진 것으로 적어, 화면이 학교 AI 기준(모델 이름·약 30초 안내)으로 바뀐다.
    """
    global _primary_down_until, _primary_ok
    if not primary_configured():
        return False
    import httpx

    base = config.LLM_PRIMARY_BASE_URL.rstrip("/").removesuffix("/v1")
    try:
        ok = httpx.get(f"{base}/health", timeout=timeout).status_code == 200
    except Exception:
        ok = False
    if not ok:
        _primary_ok = False
        _primary_down_until = time.monotonic() + RETRY_AFTER_SECONDS
    return ok


def _get_primary_client() -> OpenAI:
    global _primary_client
    if _primary_client is None:
        base_url = config.LLM_PRIMARY_BASE_URL.replace("//localhost:", "//127.0.0.1:")
        _primary_client = OpenAI(base_url=base_url, api_key=config.LLM_PRIMARY_API_KEY or "none", max_retries=0)
    return _primary_client


def _primary_json(system: str, user: str, schema: dict, max_tokens: int, timeout: float | None, temperature: float,
                  queue_wait: float = LLM_QUEUE_WAIT_SECONDS) -> dict:
    """내 PC의 Qwen3-4B(Ollama)에 묻는다. 연결이 안 되면 잠시 쉬고 AIUnavailable (부르는 쪽이 학교 AI로 넘어간다)."""
    global _primary_down_until, _primary_ok
    got = _primary_slots.acquire(timeout=queue_wait) if queue_wait > 0 else _primary_slots.acquire(blocking=False)
    if not got:
        raise AIUnavailable("내 PC의 AI 요청이 몰려 있습니다")
    try:
        try:
            res = _get_primary_client().chat.completions.create(
                model=config.LLM_PRIMARY_MODEL,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=min(timeout or config.LLM_PRIMARY_TIMEOUT, config.LLM_PRIMARY_TIMEOUT),
                reasoning_effort="none",  # Ollama: qwen3 thinking 끄기 (측정: 초안 2초)
                response_format={"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}},
            )
        except Exception as exc:  # PC 꺼짐·터널 끊김·문지기 거절·시간 초과
            _primary_down_until = time.monotonic() + RETRY_AFTER_SECONDS
            _primary_ok = False
            raise AIUnavailable(f"내 PC의 AI: {type(exc).__name__}") from exc
    finally:
        _primary_slots.release()
    _primary_ok = True
    _count_usage(res)
    data = _read_json(res)
    if data is None:
        raise AIUnavailable("내 PC의 AI 응답을 읽을 수 없습니다")
    primary_usage["calls"] += 1
    return data


def chat_json(system: str, user: str, schema: dict, max_tokens: int = 700, timeout: float | None = None,
              temperature: float = 0.3, optional: bool = False) -> dict:
    """LLM 에 물어 JSON(dict)으로 받는다. 실패·지연·형식 오류는 모두 AIUnavailable → 부르는 쪽이 대체 동작.

    먼저 쓸 AI(내 PC)가 설정돼 있으면 그쪽에 먼저 묻고, 안 되면 기본 AI(학교 ax-local)로 넘어간다.

    optional=True 는 없어도 결과가 같은 호출이다 (계획서 갱신의 주제 보탬·주차 배치: 언급 인원과 주차는
    서버가 키워드 사전과 규칙으로 정한다). 내 PC가 바쁘면 줄 서지 않고, 생각이 긴 학교 AI로도 넘기지 않는다.
    측정(12.8): 10명이 동시에 목표를 채우면 내 PC에 줄을 서다 학교 AI로 넘어가 52.7초가 걸렸다 [결정 12.10]
    """
    if primary_active():
        try:
            return _primary_json(system, user, schema, max_tokens, timeout, temperature,
                                 queue_wait=0 if optional else LLM_QUEUE_WAIT_SECONDS)
        except AIUnavailable:
            if not optional:
                primary_usage["fallbacks"] += 1
    if optional and default_is_slow():
        raise AIUnavailable("없어도 되는 호출은 생각이 긴 AI에 맡기지 않습니다")
    return _default_json(system, user, schema, max_tokens, timeout, temperature)


def _default_json(system: str, user: str, schema: dict, max_tokens: int = 700, timeout: float | None = None,
                  temperature: float = 0.3) -> dict:
    """기본 글 생성 AI (LLM_BASE_URL 또는 학교 AX)."""
    import json

    from openai import BadRequestError

    global _llm_down_until, _no_think_mode
    if time.monotonic() < _llm_down_until:
        raise AIUnavailable("AI 서버가 응답하지 않아 잠시 쉬는 중입니다")

    def call(mode: str, budget: int):
        kwargs: dict = {}
        content = user if mode in ("reasoning_effort", "reasoning_low") else f"{user} /no_think"
        if mode == "reasoning_effort":
            kwargs["reasoning_effort"] = "none"
        elif mode == "reasoning_low":
            kwargs["reasoning_effort"] = "low"
        if mode in ("reasoning_effort", "reasoning_low", "no_think"):
            kwargs["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
        elif mode == "json_object":
            kwargs["response_format"] = {"type": "json_object"}
        sys_text = system if mode in ("reasoning_effort", "reasoning_low", "no_think") else (
            f"{system}\n반드시 JSON 객체 하나로만 답한다. 형식: {json.dumps(schema, ensure_ascii=False)}"
        )
        return get_client().chat.completions.create(
            model=config.LLM_MODEL,
            messages=[{"role": "system", "content": sys_text}, {"role": "user", "content": content}],
            temperature=temperature,
            max_tokens=budget,
            timeout=_scaled_timeout(timeout),
            **kwargs,
        )

    # 글 생성은 동시에 두 건까지만. 자리가 3초 안에 안 나면 기다리지 않고 대체 동작으로 넘긴다.
    # (30명이 한꺼번에 목표에 도달하자 주제 추출 30건이 줄을 서서 계획서 갱신이 최대 20초 걸렸다 — 측정)
    if not _llm_slots.acquire(timeout=LLM_QUEUE_WAIT_SECONDS):
        raise AIUnavailable("AI 요청이 몰려 있습니다")
    global _reasoning_extra
    budget = min(max_tokens + _reasoning_extra, max(max_tokens, LLM_MAX_BUDGET))
    raised = False
    try:
        for _ in range(6):  # 옵션 빼기 · 토큰 늘리기를 합쳐 여섯 번까지만 (시연이 멈추지 않게)
            try:
                res = call(_no_think_mode, budget)
            except BadRequestError:
                if not _step_mode():
                    raise
                continue  # 이 서버가 모르는 옵션을 빼고 다시 (다음부터 이 방식)
            _count_usage(res)
            data = _read_json(res)
            if data is not None:
                if raised:  # 늘려서 읽혔다 → 이번에 쓴 토큰에서 답의 몫을 뺀 만큼을 다음부터 미리 더한다
                    used = getattr(getattr(res, "usage", None), "completion_tokens", None) or budget
                    _reasoning_extra = max(_reasoning_extra, min(LLM_MAX_BUDGET, max(0, used - max_tokens) + 100))
                return data
            _note_issue(res, budget)
            finish = getattr(res.choices[0], "finish_reason", None) if res.choices else None
            if finish == "length":
                if not raised and budget < LLM_MAX_BUDGET:
                    # 답을 다 쓰기 전에 토큰이 떨어졌다 (생각하는 글을 먼저 쓰는 모델) → 한도까지 늘려 한 번 더
                    budget, raised = LLM_MAX_BUDGET, True
                    continue
                break  # 한도까지 늘려도 잘린다 = 형식 문제가 아니라 길이 문제 → 방식은 그대로 두고 대체 동작으로
            if not _step_mode():  # 다 쓴 답인데 JSON 이 아니다 → JSON 을 더 강하게 요구하는 방식으로
                break
        raise AIUnavailable("AI 응답을 읽을 수 없습니다")
    except AIUnavailable:
        raise
    except Exception as exc:
        _llm_down_until = time.monotonic() + RETRY_AFTER_SECONDS
        raise AIUnavailable(f"{type(exc).__name__}: {exc}") from exc
    finally:
        _llm_slots.release()


# 생각하는 글을 먼저 쓰는 모델(학교 ax-local — 측정: 호출마다 600~1000토큰을 생각에 쓰고 초당 80토큰 안팎)은
# Ollama 기준으로 정한 대기 시간(메시지 점검 8초 등) 안에 답하지 못한다 → 그런 모델로 확인되면 대기 시간을 늘린다
SLOW_MODEL_EXTRA = 300
SLOW_TIMEOUT_FACTOR = 2.5
SLOW_TIMEOUT_MAX = 60.0


def default_is_slow() -> bool:
    """기본 글 생성 AI(학교 ax-local)가 생각이 긴 모델인가."""
    return _reasoning_extra >= SLOW_MODEL_EXTRA


def slow_model() -> bool:
    """지금 답할 글 생성 AI가 생각이 긴 모델인가 (내 PC의 Qwen3-4B가 실제로 답하고 있으면 아니다)."""
    if primary_serving():
        return False
    return default_is_slow()


def _scaled_timeout(timeout: float | None) -> float:
    base = timeout or config.LLM_TIMEOUT
    # 기본 AI를 부를 때의 대기 시간이므로 기본 AI가 느린지만 본다 (내 PC가 바빠 넘어온 호출도 충분히 기다리게)
    return min(max(base, SLOW_TIMEOUT_MAX), base * SLOW_TIMEOUT_FACTOR) if default_is_slow() else base


def _step_mode() -> bool:
    """다음 호출 방식으로 바꾼다. 더 바꿀 방식이 없으면 False."""
    global _no_think_mode
    i = _MODES.index(_no_think_mode) if _no_think_mode in _MODES else len(_MODES) - 1
    if i + 1 >= len(_MODES):
        return False
    _no_think_mode = _MODES[i + 1]
    return True


def _count_usage(res) -> None:
    usage["llm_calls"] += 1
    if getattr(res, "usage", None):
        usage["llm_prompt_tokens"] += res.usage.prompt_tokens or 0
        usage["llm_completion_tokens"] += res.usage.completion_tokens or 0


def _read_json(res) -> dict | None:
    """응답 글에서 JSON 객체를 읽는다. 생각하는 글(<think>…)이나 앞뒤 설명은 떼어 낸다. 못 읽으면 None."""
    import json

    if not res.choices:
        return None
    text = _strip_think(res.choices[0].message.content or "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _note_issue(res, budget: int) -> None:
    """못 읽은 응답의 모양을 남긴다 (/api/health?ai=1 에서 본다). 비밀값은 없다."""
    choice = res.choices[0] if res.choices else None
    msg = getattr(choice, "message", None)
    content = (getattr(msg, "content", None) or "") if msg else ""
    extra = getattr(msg, "model_extra", None) or {}
    last_llm_issue.clear()
    last_llm_issue.update({
        "mode": _no_think_mode,
        "max_tokens": budget,
        "finish_reason": getattr(choice, "finish_reason", None),
        "content_chars": len(content),
        "content_head": " ".join(content.split())[:80],
        "reasoning_field": any(k in extra for k in ("reasoning_content", "reasoning")),
        "response_model": getattr(res, "model", None),
    })


def check_primary() -> dict:
    """먼저 쓸 글 생성 AI(내 PC)의 응답 여부와 응답 시간. 쉬는 중이어도 한 번 불러 본다."""
    global _primary_down_until
    if not primary_configured():
        return {"configured": False}
    started = time.perf_counter()
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
    _primary_down_until = 0.0
    try:
        _primary_json("JSON 으로만 답한다.", '{"ok": true} 를 그대로 답해라.', schema, 20, 30, 0.0)
        ok, error = True, None
    except AIUnavailable as exc:
        # 줄이 차서 못 물어본 것이면 내 PC는 일하는 중이다 (꺼진 것으로 적지 않는다)
        ok, error = _primary_ok, (None if _primary_ok else str(exc)[:120])
    out = {"configured": True, "ok": ok, "model": config.LLM_PRIMARY_MODEL,
           "ms": round((time.perf_counter() - started) * 1000), **primary_usage}
    if error:
        out["error"] = error
    return out


def check_llm() -> dict:
    """글 생성 모델 응답 여부와 응답 시간."""
    started = time.perf_counter()
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
    try:
        _default_json("JSON 으로만 답한다.", '{"ok": true} 를 그대로 답해라.', schema, max_tokens=20, timeout=60)
        return {"ok": True, "model": config.LLM_MODEL, "ms": round((time.perf_counter() - started) * 1000)}
    except AIUnavailable as exc:
        return {"ok": False, "model": config.LLM_MODEL, "error": str(exc)[:200],
                "ms": round((time.perf_counter() - started) * 1000)}

def has_foreign_script(text: str) -> bool:
    """한자·일본어 글자가 섞였는가. 작은 모델이 가끔 섞어 쓰므로 그런 응답은 쓰지 않는다."""
    return any("一" <= ch <= "鿿" or "぀" <= ch <= "ヿ" for ch in text or "")


def llm_paused() -> bool:
    """글 생성 모델 호출이 방금 실패해 잠시 쉬는 중인가 (그동안은 AI 점검·초안을 건너뛴다)."""
    return not primary_serving() and time.monotonic() < _llm_down_until
