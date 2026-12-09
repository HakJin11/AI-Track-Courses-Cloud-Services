"""메시지 주제 요약: 학교에는 원문 대신 '주제 + 언급 인원'만 전달한다 [기획서 ③ 의견 메시지].

- 주제 후보: AI(Qwen3-4B)가 메시지에서 학습 주제를 뽑고, 관리자의 키워드 사전 주제를 더한다 [기획서 ④]
- 언급 인원: 서버가 센다. 메시지마다 주제 키워드가 들어 있는지 보고 '사람 수'로 집계 → 숫자가 흔들리지 않는다
- AI가 꺼져 있으면 키워드 사전만으로 요약한다
"""
import re

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import Funding, Message, TopicSummary
from . import ai_client, clock
from . import moderation

MAX_TOPICS = 6
_GENERIC = {"수업", "강의", "실습", "학습", "내용", "희망", "요청", "학생", "교수", "시간", "과제", "주제", "진행"}

_TOPIC_SCHEMA = {
    "type": "object",
    "properties": {
        "topics": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"topic": {"type": "string"}, "keywords": {"type": "array", "items": {"type": "string"}}},
                "required": ["topic", "keywords"],
            },
        }
    },
    "required": ["topics"],
}
_TOPIC_SYSTEM = (
    "너는 수강 희망 학생들의 의견을 정리하는 조교다. 의견들에서 학생들이 수업에 바라는 학습 주제를 최대 5개 뽑는다. "
    "topic 은 10자 이내 명사구, keywords 는 그 주제를 말한 의견에 실제로 들어 있는 낱말 1~4개다. 한국어 JSON 으로만 답한다."
)


def _norm(text: str) -> str:
    return text.lower()


def _mentions(body: str, keywords: list[str]) -> bool:
    low = _norm(body)
    packed = re.sub(r"\s+", "", low)
    return any(k and (k in low or re.sub(r"\s+", "", k) in packed) for k in keywords)


def dictionary_topics(db: Session, session_id: str) -> list[tuple[str, list[str]]]:
    out = []
    for row in moderation.load_words(db, session_id, "topic"):
        keywords = [_norm(k.strip()) for k in (row.extra or "").split(",") if k.strip()]
        out.append((row.word, keywords or [_norm(row.word)]))
    return out


def sent_messages(db: Session, funding_id: int) -> list[Message]:
    return db.scalars(
        select(Message).where(Message.funding_id == funding_id, Message.status == "sent").order_by(Message.id)
    ).all()


def _ai_topics(messages: list[Message], funding: Funding) -> list[tuple[str, list[str]]] | None:
    """AI가 뽑은 주제 후보. 실패하면 None (키워드 사전만 쓴다).

    생각하는 글이 긴 모델(학교 ax-local — 측정: 계획서 갱신 34~110초)이면 부르지 않는다.
    언급 인원은 원래 서버가 키워드 사전으로 세므로 시연 결과(배포 실습 12명)는 같다 [설계: 시연 정상 작동]
    """
    if ai_client.slow_model():
        return None
    lines = "\n".join(f"- {m.body[:120]}" for m in messages[:40])
    try:
        data = ai_client.chat_json(
            _TOPIC_SYSTEM, f"수업: {funding.title}\n의견 목록:\n{lines}", _TOPIC_SCHEMA, max_tokens=300, timeout=20, temperature=0.1,
            optional=True,  # 내 PC가 바쁘면 기다리지 않고 키워드 사전만 쓴다 [결정 12.10]
        )
    except ai_client.AIUnavailable:
        return None
    out = []
    for item in data.get("topics") or []:
        if not isinstance(item, dict):
            continue
        label = str(item.get("topic") or "").strip()[:20]
        keywords = [_norm(str(k).strip()) for k in (item.get("keywords") or []) if str(k).strip()]
        if label and not ai_client.has_foreign_script(label):
            out.append((label, keywords))
    return out


def build_topics(db: Session, funding: Funding, messages: list[Message], use_ai: bool = True) -> tuple[list[dict], str]:
    """[{topic, count, keywords}] (언급 인원 많은 순)과 출처(ai / keyword)."""
    known = dictionary_topics(db, funding.session_id)
    candidates: dict[str, list[str]] = {label: kws for label, kws in known}
    source = "keyword"
    proposed = _ai_topics(messages, funding) if (use_ai and messages) else None
    if proposed is not None:
        source = "ai"
        for label, kws in proposed:
            text = _norm(label) + " " + " ".join(kws)
            # 사전에 이미 있는 주제면 사전 쪽 이름·키워드로 센다 (학기마다 보정한 기준을 따른다)
            if any(any(k in text for k in dict_kws) for _, dict_kws in known):
                continue
            own = [k for k in kws if len(k) >= 2 and k not in _GENERIC and any(_mentions(m.body, [k]) for m in messages)]
            if own and label not in candidates:
                candidates[label] = own

    rows = []
    for label, kws in candidates.items():
        senders = {m.sender_id for m in messages if _mentions(m.body, kws)}
        if senders:
            rows.append({"topic": label, "count": len(senders), "keywords": kws})
    rows.sort(key=lambda r: (-r["count"], r["topic"]))
    return rows[:MAX_TOPICS], source


def summarize(db: Session, funding: Funding, use_ai: bool = True) -> TopicSummary:
    """주제 요약을 다시 만들어 저장한다."""
    messages = sent_messages(db, funding.id)
    rows, source = build_topics(db, funding, messages, use_ai)
    db.execute(delete(TopicSummary).where(TopicSummary.funding_id == funding.id))
    summary = TopicSummary(
        session_id=funding.session_id, funding_id=funding.id, topics=rows,
        message_count=len(messages), sender_count=len({m.sender_id for m in messages}),
        source=source, created_at=clock.now(),
    )
    db.add(summary)
    db.flush()
    return summary


def get_summary(db: Session, funding_id: int) -> TopicSummary | None:
    return db.scalar(select(TopicSummary).where(TopicSummary.funding_id == funding_id))


MIN_PUBLIC_MENTIONS = 3  # 학교에 전달하는 요약에는 이 인원 이상이 언급한 주제만 넣는다 (소수 의견으로 개인이 드러나지 않게)


def public_topics(summary: TopicSummary | None) -> list[dict]:
    """학교(관리자 화면·엑셀)에 내보내는 형태: 주제와 언급 인원만 (키워드·원문 없음).

    한두 명만 말한 주제는 사실상 그 학생의 메시지 요약이 되므로 넣지 않는다.
    """
    if summary is None:
        return []
    return [{"topic": t["topic"], "count": t["count"]} for t in summary.topics if t["count"] >= MIN_PUBLIC_MENTIONS]


def hidden_topic_count(summary: TopicSummary | None) -> int:
    return sum(1 for t in summary.topics if t["count"] < MIN_PUBLIC_MENTIONS) if summary else 0
