"""계획서 갱신: 목표 도달 시 메시지의 학습 주제 요약을 반영해 초안을 고친다 [기획서 ③ ④].

예) 13~14주 '배포' → '배포 실습 확대' · 근거: 배포 실습 요청 · 12명 언급 [목업]
- 어디를 어떻게 고칠지는 AI(Qwen3-4B)가 제안하고, 서버가 범위·근거를 검증한다
- AI가 실패하면 규칙(주제 키워드가 들어 있는 주차를 확대)으로 갱신한다
- 근거의 언급 인원은 항상 서버가 센 값이다. 갱신본도 초안이며 담당 교수와 학교가 확정한다
"""
import os
import threading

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


def _rule_changes(items: list[dict], top: list[dict]) -> list[dict]:
    """규칙 기반: 주제 키워드가 들어 있는 주차를 찾아 확대한다. 없으면 마지막 발표 앞 주차에 보강."""
    n = len(items)
    out, used = [], set()
    for rank, t in enumerate(top):
        label = t["topic"]
        # '실습'·'수업' 같은 흔한 말로는 주차를 고르지 않는다
        words = [k for k in t.get("keywords", []) + label.split() if len(k) >= 2 and k not in topics._GENERIC]
        hits = [i for i, it in enumerate(items) if 0 < i < n - 1 and i not in used and any(w in it["topic"].lower() for w in words)]
        if hits:
            group = [hits[0]]
            for i in hits[1:]:
                if i == group[-1] + 1 and len(group) < 2:
                    group.append(i)
            before = items[group[0]]["topic"]
            after = f"{label} 확대" if before.strip() in label else f"{before} ({label} 확대)"
        elif rank > 0:
            continue  # 관련 주차가 없는 요청은 가장 많이 언급된 주제 하나만 덧붙인다
        else:
            idx = next((i for i in range(n - 2, 0, -1) if i not in used), None)
            if idx is None:
                continue
            group = [idx]
            after = f"{items[idx]['topic']} · {label} 보강"
        used.update(group)
        out.append({"start": group[0] + 1, "end": group[-1] + 1, "after": after[:40], "topic": label})
    return out


def _ai_changes(funding: Funding, items: list[dict], top: list[dict]) -> list[dict] | None:
    unit = unit_of(funding)
    plan = "\n".join(f"{it['no']}{unit}: {it['topic']}" for it in items)
    asks = "\n".join(f"- {t['topic']} ({t['count']}명 요청)" for t in top)
    try:
        data = ai_client.chat_json(
            _SYSTEM, f"수업: {funding.title}\n현재 계획서:\n{plan}\n\n학생 요청 주제:\n{asks}", _SCHEMA,
            max_tokens=220, timeout=20, temperature=0.1,
        )
    except ai_client.AIUnavailable:
        return None
    n, labels, used, out = len(items), {t["topic"] for t in top}, set(), []
    for c in data.get("changes") or []:
        try:
            start, end = int(c["start"]), int(c["end"])
            after, topic = str(c["after"]).strip(), str(c["topic"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        span = set(range(start, end + 1))
        # 검증: 범위(첫·마지막 제외, 최대 2칸), 요청 주제 이름, 길이, 겹침, 실제로 바뀌었는지
        if not (2 <= start <= end <= n - 1 and end - start <= 1 and topic in labels and 2 <= len(after) <= 40):
            continue
        if span & used or all(items[i - 1]["topic"].strip() == after for i in span):
            continue
        used |= span
        out.append({"start": start, "end": end, "after": after, "topic": topic})
        if len(out) >= MAX_CHANGES:
            break
    return out or None


def run(db: Session, funding: Funding, use_ai: bool = True) -> Syllabus | None:
    """주제 요약을 새로 만들고 계획서 갱신본을 저장한다. 반영할 요청이 없으면 None."""
    summary = topics.summarize(db, funding, use_ai)
    base = base_syllabus(db, funding.id)
    top = [t for t in summary.topics if t["count"] >= MIN_MENTIONS][:MAX_CHANGES]
    if base is None or not top:
        funding.plan_status = "done"
        db.commit()
        return None
    items = [dict(it) for it in base.items]
    picked = (_ai_changes(funding, items, top) if use_ai else None)
    source_note = "AI 제안"
    if not picked:
        picked = _rule_changes(items, top)
        source_note = "규칙 기반"
    counts = {t["topic"]: t["count"] for t in top}
    unit, changes = unit_of(funding), []
    for c in picked:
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
        note=source_note, changes=changes, created_at=clock.now(),
    )
    db.add(updated)
    funding.plan_status = "done"
    db.commit()
    return updated


def _job(session_id: str, funding_id: int) -> None:
    with SessionLocal() as db:
        funding = db.scalar(select(Funding).where(Funding.id == funding_id, Funding.session_id == session_id))
        if funding is None:
            return
        try:
            run(db, funding)
        except Exception:  # 갱신이 실패해도 신청·집계에는 영향이 없어야 한다
            db.rollback()
            funding.plan_status = "failed"
            db.commit()


def schedule(session_id: str, funding_id: int) -> None:
    """목표 도달 직후 부른다. 신청 버튼이 느려지지 않게 뒤에서 돌린다."""
    mode = os.getenv("PLAN_UPDATE_MODE", "thread")  # thread / inline / off (테스트)
    if mode == "off":
        return
    if mode == "inline":
        _job(session_id, funding_id)
        return
    threading.Thread(target=_job, args=(session_id, funding_id), daemon=True).start()
