"""개설자의 펀딩 수정: 받은 의견을 보고 설명·계획서를 고친다 [기획서 ③ 새 펀딩 개설: 개설자가 AI 초안 수정] [결정 12.11]

- 고칠 수 있는 것은 **설명과 계획서**뿐이다. 펀딩명·학습 목표·희망 형태·권장 학년은 신청자가 보고 신청한
  내용이고, 의미 검색과 같은 수요 묶음의 기준(벡터)이라 바꾸지 않는다.
- **모집 중**에만 고친다. 목표에 도달하면 학교 검토 목록에 올라가고 계획서 갱신이 끝난 뒤다.
- AI는 '이렇게 고치면 어떨까'를 제안만 한다. 저장은 개설자가 내용을 확인하고 누를 때만 한다
  (AI는 없는 내용을 지어낼 수 있다 — 뜻 없는 키워드에도 그럴듯한 풀이를 붙인다).
- 고친 계획서는 새 판(source='revised')으로 쌓는다. 목표 도달 시 자동 갱신은 이 판을 바탕으로 한다.
"""
import re
import time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import RECRUITING, Funding, Syllabus, User
from . import ai_client, clock
from .funding import FundingError

SOURCE = "revised"
NOTE = "개설자 수정"
AI_DOWN = "AI가 지금 응답하지 않습니다. 아래 칸에서 직접 고친 뒤 '수정 내용 반영'을 눌러 주세요."
AI_SAME = "AI가 고칠 부분을 찾지 못했습니다. 요청을 더 구체적으로 적거나 아래 칸에서 직접 고쳐 주세요."

_SCHEMA = {
    "type": "object",
    "properties": {
        "description": {"type": "string"},
        "changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"no": {"type": "integer"}, "topic": {"type": "string"}},
                "required": ["no", "topic"],
            },
        },
    },
    "required": ["description", "changes"],
}
_SYSTEM = (
    "너는 대학 강의 개설 제안서를 고쳐 주는 조교다. 개설자가 요청한 부분만 고친다. "
    "한국어로만, 요청한 JSON 형식으로만 답한다."
)


def ensure_editable(funding: Funding, user: User) -> None:
    if funding.owner_id != user.id:
        raise FundingError(403, "내가 연 펀딩만 고칠 수 있습니다.")
    if funding.status != RECRUITING:
        raise FundingError(409, "모집 중인 펀딩만 고칠 수 있습니다. 목표에 도달했거나 모집이 끝난 펀딩은 고칠 수 없습니다.")


def current_plan(db: Session, funding: Funding) -> Syllabus | None:
    """지금 계획서: 자동 갱신본이 아닌 가장 최근 판 (모집 중에는 이것이 화면에 보인다)."""
    return db.scalar(
        select(Syllabus).where(Syllabus.funding_id == funding.id, Syllabus.source != "update")
        .order_by(Syllabus.version.desc())
    )


def revised_at(db: Session, funding_id: int):
    """개설자가 마지막으로 고친 시각. 고친 적이 없으면 None."""
    return db.scalar(select(func.max(Syllabus.created_at)).where(Syllabus.funding_id == funding_id, Syllabus.source == SOURCE))


def _clean(text: str) -> str:
    return " ".join((text or "").split())


def _topics(plan: Syllabus | None) -> list[str]:
    return [str(it.get("topic", "")) for it in (plan.items if plan else [])]


# '11주를', '13~14주차', '12주도', '13, 14주는', '3회를'처럼 고칠 곳을 번호로 **분명히 짚은** 말만 읽는다.
# '2주로 늘려'·'2주 더'·'1주일'·'3주 연속'·'2주에 걸쳐' 같은 기간은 번호가 아니다: '주차/회차'이거나 뒤에 조사가 붙은 것만 받는다.
_WEEKS = re.compile(
    r"((?:\d{1,2}\s*[,·]\s*)*)(\d{1,2})\s*(?:[~∼\-–]\s*(\d{1,2})\s*)?"
    r"(?:주차|회차|(?:주|회)(?=\s*(?:를|을|는|은|의|도|와|과|부터|까지|에는|에서|[,·]|$)))"
)
_PLAN_WORDS = ("계획", "주차", "회차")


def named_weeks(instruction: str, n: int) -> list[int]:
    """요청에 번호로 짚은 주차(회차). 없으면 빈 목록."""
    found: set[int] = set()
    for m in _WEEKS.finditer(instruction):
        a, b = int(m.group(2)), int(m.group(3) or m.group(2))
        nums = [int(x) for x in re.findall(r"\d{1,2}", m.group(1))] + list(range(min(a, b), max(a, b) + 1))
        found.update(x for x in nums if 1 <= x <= n)
    return sorted(found)


def scope_changes(instruction: str, n: int, changes: list[tuple[int, str]], description: str) -> tuple[list[tuple[int, str]], str]:
    """AI 제안을 요청에 이름이 나온 곳으로 좁힌다 (작은 모델은 다른 주차를 건드리거나 번호를 틀린다 — 12.11 확인).

    - 주차를 번호로 짚었으면 그 주차만 남긴다. 하나도 안 맞는데 개수가 같으면 번호만 틀린 것으로 보고 짚은 주차에 넣는다.
    - 주차만 짚고 '설명'을 말하지 않았으면 설명은 그대로 둔다.
    - '설명'만 말했으면(주차·계획서 언급 없음) 계획서는 그대로 둔다.
    - '설명'을 말하지 않았는데 계획서와 설명을 함께 바꿔 왔으면 설명은 그대로 둔다 (요청을 설명 칸에 옮겨 적는 일이 있다).
    """
    weeks = named_weeks(instruction, n)
    says_description = "설명" in instruction
    if weeks:
        kept = [(no, t) for no, t in changes if no in weeks]
        if not kept and len(changes) == len(weeks):
            kept = [(w, t) for w, (_, t) in zip(weeks, sorted(changes))]
        if kept:
            changes = kept
        if not says_description:
            description = ""
    elif says_description and not any(w in instruction for w in _PLAN_WORDS):
        changes = []
    elif not says_description and changes:
        description = ""
    return changes, description


def propose(db: Session, funding: Funding, instruction: str) -> dict:
    """AI 수정 제안. 저장하지 않는다. 반환: description, plan[{no, topic}], changed[바뀐 곳], source(ai/none), notice, ms

    AI에게 계획서 전체를 다시 쓰게 하지 않고 **바꿀 주차만** 받는다. 전체를 다시 쓰게 하면 요청하지 않은 주차가
    조금씩 달라지고, '무엇을 고쳤다'는 AI의 말과 실제가 어긋난다(12.11 확인). 바뀐 곳은 서버가 직접 비교해 알려 준다.
    """
    started = time.perf_counter()
    base = current_plan(db, funding)
    topics = _topics(base)
    n = len(topics)
    unit = "회차" if funding.form == "비교과" else "주차"
    short = "회" if funding.form == "비교과" else "주"

    def out(description: str, plan: list[str], extra: dict) -> dict:
        return {"description": description, "plan": [{"no": i, "topic": t} for i, t in enumerate(plan, 1)],
                "changed": [], **extra, "ms": round((time.perf_counter() - started) * 1000)}

    if n < 2:
        return out(funding.description, topics, {"source": "none", "notice": AI_DOWN})
    user = (
        "개설자가 자기 강의 개설 제안글을 고치려고 한다. 요청에 맞는 부분만 고친다.\n"
        f"- 수업 이름: {funding.title} (바꾸지 않는다)\n- 학습 목표: {funding.goals} (바꾸지 않는다)\n"
        f"- 지금 설명: {funding.description}\n- 지금 계획서({unit} {n}개):\n"
        + "\n".join(f"{i}. {t}" for i, t in enumerate(topics, 1))
        + f"\n- 개설자의 요청: {instruction}\n"
        "출력 JSON: description(설명을 고쳐야 하면 지금 설명의 내용을 지우지 않고 요청한 내용만 보탠 완성된 1~2문장, "
        "고칠 필요가 없으면 빈 문자열), "
        f"changes(바꿀 {unit}만 담은 배열. 각 항목은 no(1~{n} 사이 번호)와 topic(새 주제, 25자 이내, 번호 없이). "
        f"요청과 무관한 {unit}는 넣지 않는다. 요청에 없는 내용을 지어내지 않는다)\n"
        '예: 요청이 "3주를 팀 발표로 바꿔 주세요"이면 {"description": "", "changes": [{"no": 3, "topic": "팀 발표"}]}'
    )
    try:
        tries = 1 if ai_client.slow_model() else 2
        for attempt in range(tries):  # 한자가 섞이거나 형식이 틀리면 한 번만 더 시도한다
            data = ai_client.chat_json(_SYSTEM, user, _SCHEMA, max_tokens=400, temperature=0.2 + 0.2 * attempt)
            description = " ".join(str(data.get("description") or "").split())[:400]
            changes, valid = [], True
            for ch in data.get("changes") or []:
                try:
                    no, topic = int(ch.get("no")), " ".join(str(ch.get("topic") or "").split())[:60]
                except (AttributeError, TypeError, ValueError):
                    valid = False
                    break
                if 1 <= no <= n and topic:
                    changes.append((no, topic))
            if not valid or ai_client.has_foreign_script(" ".join([description, *[t for _, t in changes]])):
                continue
            changes, description = scope_changes(instruction, n, changes, description)
            if description and (description in instruction or instruction in description):
                description = ""  # 요청 문장을 그대로 옮겨 적은 설명은 쓰지 않는다
            plan = list(topics)
            for no, topic in changes:
                plan[no - 1] = topic
            if len(description) < 5 or description == _clean(funding.description):
                description = funding.description
            changed = (["설명"] if description != funding.description else []) + [
                f"{i}{short}" for i, (new, old) in enumerate(zip(plan, topics), 1) if new != old
            ]
            if not changed:
                return out(funding.description, topics, {"source": "ai", "notice": AI_SAME})
            return out(description, plan, {"changed": changed, "source": "ai", "notice": None})
    except ai_client.AIUnavailable:
        pass
    return out(funding.description, topics, {"source": "none", "notice": AI_DOWN})


def save(db: Session, funding: Funding, description: str, plan: list[dict]) -> Syllabus | None:
    """개설자가 확인한 수정 내용을 저장한다. 계획서가 바뀌었으면 새 판을 돌려준다 (설명만 바뀌면 None).

    funding 은 잠근 행이어야 한다 (신청으로 상태가 바뀌는 것과 겹치지 않게).
    """
    base = current_plan(db, funding)
    old = _topics(base)
    description = " ".join(description.split())
    topics = [" ".join(str(p.get("topic", "")).split())[:60] for p in plan]
    topics = [t for t in topics if t]
    if funding.form != "비교과" and len(topics) != 15:
        raise FundingError(400, "정규 강의 계획서는 15주를 모두 채워 주세요.")
    if not (2 <= len(topics) <= 15):
        raise FundingError(400, "계획서는 2~15회로 채워 주세요.")
    if len(description) < 5:
        raise FundingError(400, "설명을 5자 이상 적어 주세요.")
    plan_changed, description_changed = topics != old, description != _clean(funding.description)
    if not plan_changed and not description_changed:
        raise FundingError(400, "바뀐 내용이 없습니다.")

    funding.description = description[:400]
    row = None
    if plan_changed or revised_at(db, funding.id) is None:
        # 설명만 고쳤어도 처음 한 번은 판을 남긴다: '개설자가 고쳤다'는 표시가 이 판의 시각을 본다
        details = {str(it.get("topic", "")): it.get("detail") for it in (base.items if base else []) if it.get("detail")}
        items = [{"no": i, "topic": t, **({"detail": details[t]} if t in details else {})} for i, t in enumerate(topics, 1)]
        version = (db.scalar(select(func.max(Syllabus.version)).where(Syllabus.funding_id == funding.id)) or 0) + 1
        row = Syllabus(session_id=funding.session_id, funding_id=funding.id, version=version, items=items,
                       source=SOURCE, note=NOTE, changes=None, created_at=clock.now())
        db.add(row)
    else:
        last = db.scalar(select(Syllabus).where(Syllabus.funding_id == funding.id, Syllabus.source == SOURCE)
                         .order_by(Syllabus.version.desc()))
        last.created_at = clock.now()
    db.commit()
    return row
