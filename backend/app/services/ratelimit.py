"""요청 횟수 제한 — 로그인 없이 열린 배포 주소에서 AI 호출이 몰리지 않게 한다 [대회 안내: 심사 주간 내내 서비스 유지].

방문자(세션)별 한도와 서버 전체 한도를 함께 둔다. 서버 하나에서 도는 시연용이라 메모리에만 기록한다.
한도를 넘으면 429 와 함께 몇 초 뒤에 다시 하면 되는지 알려 준다.
"""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException

# 이름: (방문자별 [횟수, 초], 서버 전체 [횟수, 초])
LIMITS = {
    "draft": ((6, 60), (40, 60)),  # AI 초안 생성 (가장 무거운 호출)
    "search": ((40, 60), (600, 60)),  # 검색 (새 검색어마다 임베딩 1회)
    "post": ((10, 600), (120, 600)),  # 펀딩 게시
    "revise": ((20, 600), (240, 600)),  # 개설자의 펀딩 수정 저장 (게시 한도와 따로 센다)
    "plan": ((6, 60), (30, 60)),  # 계획서 다시 갱신
    "session": ((1000, 60), (240, 60)),  # 새 방문자 세션 만들기 (쿠키 없는 요청이 시드 복사를 쏟아 내지 않게, 서버 전체 한도만 의미 있음)
    "health": ((1000, 60), (20, 60)),  # AI 상태 확인 (AI를 실제로 한 번 부른다)
    "primary": ((12, 60), (60, 60)),  # 터널 주소 등록에 틀린 열쇠를 보낸 요청 (마구 넣어 보지 못하게)
}

_lock = threading.Lock()
_hits: dict[tuple[str, str], deque] = defaultdict(deque)


def _wait(key: tuple[str, str], limit: int, window: int, now: float) -> int:
    q = _hits[key]
    while q and q[0] <= now - window:
        q.popleft()
    return int(q[0] + window - now) + 1 if len(q) >= limit else 0


def wait_seconds(name: str, session_id: str) -> int:
    """한도 안이면 기록하고 0, 넘으면 기다려야 하는 초. (넘쳤을 때 대체 동작으로 가려는 곳에서 쓴다)"""
    (per_limit, per_window), (all_limit, all_window) = LIMITS[name]
    now = time.monotonic()
    with _lock:
        wait = max(_wait((name, session_id), per_limit, per_window, now), _wait((name, "*"), all_limit, all_window, now))
        if wait == 0:
            _hits[(name, session_id)].append(now)
            _hits[(name, "*")].append(now)
            if len(_hits) > 5000:  # 오래된 방문자 기록 정리
                for key in [k for k, q in _hits.items() if not q or q[-1] < now - 3600]:
                    del _hits[key]
    return wait


def check(name: str, session_id: str) -> None:
    """한도 안이면 기록하고 지나간다. 넘으면 429."""
    wait = wait_seconds(name, session_id)
    if wait:
        raise HTTPException(429, {"spam": True, "wait_seconds": wait,
                                  "message": f"요청이 잠시 몰렸습니다. {wait}초 뒤에 다시 해 주세요."})


def reset() -> None:
    with _lock:
        _hits.clear()