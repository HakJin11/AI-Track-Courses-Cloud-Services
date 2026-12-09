"""계획서 갱신: 목표 도달 시 메시지의 학습 주제 요약을 반영해 초안을 고친다 [기획서 ③ ④].

예) 13~14주 '배포' → '배포 실습 확대' · 근거: 배포 실습 요청 · 12명 언급 [목업]
- 어디를 어떻게 고칠지는 AI(Qwen3-4B)가 제안하고, 서버가 범위·근거를 검증한다
- AI가 실패하면 규칙(주제 키워드가 들어 있는 주차를 확대)으로 갱신한다
- 근거의 언급 인원은 항상 서버가 센 값이다. 갱신본도 초안이며 담당 교수와 학교가 확정한다
"""
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Funding, Syllabus
from . import ai_client, clock, topics

MIN_MENTIONS = 3  # 이 인원 이상 언급한 주제만 계획서에 반영한다
MAX_CHANGES = 2

_SCHEMA = {
    "type": "object",
    "properties": {
        "changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "integer"},
                    "end": {"type": "integer"},
                    "after": {"type": "string"},
                    "topic": {"type": "string"},
                },
                "required": ["start", "end", "after", "topic"],
            },
        }
    },
    "required": ["changes"],
}
_SYSTEM = (
    "너는 강의 계획서 초안을 다듬는 조교다. 학생들이 많이 요청한 주제를 계획서에 반영한다. "
    "요청 주제와 가장 관련 있는 연속된 1~2개 번호(start~end)를 골라, 그 칸의 새 내용(after)을 20자 이내로 쓴다. "
    "첫 번째와 마지막 번호는 바꾸지 않는다. topic 에는 반영한 요청 주제 이름을 그대로 적는다. 한국어 JSON 으로만 답한다."
)


def unit_of(funding: Funding) -> str:
    return "회" if funding.form == "비교과" else "주"


def _label(start: int, end: int, unit: str) -> str:
    return f"{start}{unit}" if start == end else f"{start}~{end}{unit}"


def base_syllabus(db: Session, funding_id: int) -> Syllabus | None:
    """갱신의 바탕: 갱신본이 아닌 가장 최근 계획서 (다시 갱신해도 덧칠되지 않게)."""
    return db.scalar(
        select(Syllabus).where(Syllabus.funding_id == funding_id, Syllabus.source != "update")
        .order_by(Syllabus.version.desc())
    )


def latest_syllabus(db: Session, funding_id: int) -> Syllabus | None:
    return db.scalar(select(Syllabus).where(Syllabus.funding_id == funding_id).order_by(Syllabus.version.desc()))


RULE, AI, APPEND = "관련 주차 확대", "AI 제안", "마지막 주차 보강"


def _matching_weeks(items: list[dict], topic: dict, used: set[int]) -> list[int]:
    """주제 키워드가 들어 있는 주차(0부터 센 위치). 첫·마지막 칸은 건드리지 않고 연속 2칸까지."""
    n, label = len(items), topic["topic"]
    # '실습'·'수업' 같은 흔한 말로는 주차를 고르지 않는다
    words = [k for k in topic.get("keywords", []) + label.split() if len(k) >= 2 and k not in topics._GENERIC]
    hits = [i for i, it in enumerate(items) if 0 < i < n - 1 and i not in used and any(w in it["topic"].lower() for w in words)]
    if not hits:
        return []
    group = [hits[0]]
    for i in hits[1:]:
        if i == group[-1] + 1 and len(group) < 2:
            group.append(i)
    return group


def _ai_changes(funding: Funding, items: list[dict], asks: list[dict], used: set[int]) -> list[dict]:
    """관련 주차가 분명하지 않은 요청은 어디에 넣을지 AI에게 묻고, 서버가 범위·근거를 검증한다.

    생각하는 글이 긴 모델이면 묻지 않고 서버 규칙(마지막 주 앞에 보탬)으로 둔다 (갱신이 1~2분 걸리지 않게) [설계]
    """
    if ai_client.slow_model():
        return []
    unit = unit_of(funding)
    plan = "\n".join(f"{it['no']}{unit}: {it['topic']}" for it in items)
    lines = "\n".join(f"- {t['topic']} ({t['count']}명 요청)" for t in asks)
    try:
        data = ai_client.chat_json(
            _SYSTEM, f"수업: {funding.title}\n현재 계획서:\n{plan}\n\n학생 요청 주제:\n{lines}", _SCHEMA,
            max_tokens=220, timeout=20, temperature=0.1,
            optional=True,  # 내 PC가 바쁘면 기다리지 않고 서버 규칙으로 둔다 [결정 12.10]
        )
    except ai_client.AIUnavailable:
        return []
    n, labels, taken, out = len(items), {t["topic"] for t in asks}, set(used), []
    for c in data.get("changes") or []:
        try:
            start, end = int(c["start"]), int(c["end"])
            after, topic = str(c["after"]).strip(), str(c["topic"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        span = set(range(start - 1, end))
        # 검증: 범위(첫·마지막 제외, 최대 2칸), 요청 주제 이름, 길이, 겹침, 한글, 실제로 바뀌었는지
        if not (2 <= start <= end <= n - 1 and end - start <= 1 and topic in labels and 2 <= len(after) <= 40):
            continue
        if span & taken or ai_client.has_foreign_script(after) or all(items[i]["topic"].strip() == after for i in span):
            continue
        taken |= span
        labels.discard(topic)
        out.append({"start": start, "end": end, "after": after, "topic": topic, "how": AI})
    return out


def run(db: Session, funding: Funding, use_ai: bool = True) -> Syllabus | None:
    """주제 요약을 새로 만들고 계획서 갱신본을 저장한다. 반영할 요청이 없으면 None.

    1) 요청 주제의 키워드가 계획서에 이미 있으면 그 주차를 확대한다 (서버 규칙 — 결과가 흔들리지 않는다)
    2) 관련 주차가 분명하지 않으면 AI가 넣을 자리를 제안하고 서버가 검증한다
    3) 그래도 못 정했으면 가장 많이 언급된 주제 하나만 마지막 발표 앞 주차에 덧붙인다
    """
    summary = topics.summarize(db, funding, use_ai)
    base = base_syllabus(db, funding.id)
    top = [t for t in summary.topics if t["count"] >= MIN_MENTIONS][:MAX_CHANGES]
    if base is None or not top:
        funding.plan_status = "done"
        db.commit()
        return None
    items = [dict(it) for it in base.items]
    n, used, picked, open_asks = len(items), set(), [], []
    for t in top:
        group = _matching_weeks(items, t, used)
        if not group:
            open_asks.append(t)
            continue
        before, label = items[group[0]]["topic"], t["topic"]
        after = f"{label} 확대" if before.strip() in label else f"{before} ({label} 확대)"
        used.update(group)
        picked.append({"start": group[0] + 1, "end": group[-1] + 1, "after": after[:40], "topic": label, "how": RULE})
    if open_asks and use_ai:
        for c in _ai_changes(funding, items, open_asks, used):
            used.update(range(c["start"] - 1, c["end"]))
            picked.append(c)
            open_asks = [t for t in open_asks if t["topic"] != c["topic"]]
    if open_asks and open_asks[0] is top[0]:
        idx = next((i for i in range(n - 2, 0, -1) if i not in used), None)
        if idx is not None:
            label = top[0]["topic"]
            picked.append({"start": idx + 1, "end": idx + 1, "after": f"{items[idx]['topic']} · {label} 보강"[:40],
                           "topic": label, "how": APPEND})
    if not picked:
        funding.plan_status = "done"
        db.commit()
        return None

    counts = {t["topic"]: t["count"] for t in top}
    unit, changes = unit_of(funding), []
    for c in sorted(picked, key=lambda c: c["start"]):
        befores = []
        for no in range(c["start"], c["end"] + 1):
            befores.append(items[no - 1]["topic"])
            items[no - 1] = {**items[no - 1], "topic": c["after"]}
        changes.append({
            "label": _label(c["start"], c["end"], unit),
            "before": " / ".join(dict.fromkeys(befores)),
            "after": c["after"],
            "basis": f"{c['topic']} 요청 · {counts[c['topic']]}명 언급",  # 인원은 서버가 센 값
            "topic": c["topic"],
        })
    version = (db.scalar(select(func.max(Syllabus.version)).where(Syllabus.funding_id == funding.id)) or 0) + 1
    updated = Syllabus(
        session_id=funding.session_id, funding_id=funding.id, version=version, items=items, source="update",
        note=" · ".join(dict.fromkeys(c["how"] for c in picked)), changes=changes, created_at=clock.now(),
    )
    db.add(updated)
    funding.plan_status = "done"
    db.commit()
    return updated

# 지금 갱신 중인 펀딩 (같은 펀딩을 두 군데서 동시에 갱신하지 않게)
_running: set[int] = set()
_running_lock = threading.Lock()


def _claim(funding_id: int) -> bool:
    with _running_lock:
        if funding_id in _running:
            return False
        _running.add(funding_id)
        return True


def _release(funding_id: int) -> None:
    with _running_lock:
        _running.discard(funding_id)


def _safe_run(db: Session, funding: Funding) -> None:
    try:
        run(db, funding)
    except Exception:  # 갱신이 실패해도 신청·집계에는 영향이 없어야 한다
        db.rollback()
        funding.plan_status = "failed"
        db.commit()


def _job(session_id: str, funding_id: int) -> None:
    if not _claim(funding_id):
        return
    try:
        with SessionLocal() as db:
            funding = db.scalar(select(Funding).where(Funding.id == funding_id, Funding.session_id == session_id))
            if funding is None or funding.plan_status != "pending":
                return  # 이미 다른 곳(관리자 화면)에서 갱신했다
            _safe_run(db, funding)
    finally:
        _release(funding_id)


def run_now_if_waiting(db: Session, funding: Funding) -> bool:
    """관리자가 상세를 열었는데 아직 대기 중이면 그 자리에서 갱신한다.

    방문자가 몰려 대기열이 길어져도 결선 시나리오 ③(계획서 갱신)이 기다리지 않게 하려는 것이다.
    (30명 부하 직후에는 대기열 때문에 갱신 완료까지 29초가 걸렸다 — 측정)
    """
    if funding.plan_status != "pending" or not _claim(funding.id):
        return False
    try:
        _safe_run(db, funding)
    finally:
        _release(funding.id)
    return True

# 여러 방문자가 동시에 목표에 도달해도 갱신은 한 건씩 차례로 한다.
# (동시 접속 30명 점검에서 갱신 30건이 한꺼번에 AI·DB 연결을 잡아 다른 요청이 최대 19초 밀렸다 — 측정)
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="plan-update")


def schedule(session_id: str, funding_id: int) -> None:
    """목표 도달 직후 부른다. 신청 버튼이 느려지지 않게 뒤에서 돌린다."""
    mode = os.getenv("PLAN_UPDATE_MODE", "thread")  # thread / inline / off (테스트)
    if mode == "off":
        return
    if mode == "inline":
        _job(session_id, funding_id)
        return
    _worker.submit(_job, session_id, funding_id)
