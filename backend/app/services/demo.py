"""로그인 없는 데모: 방문자(브라우저 쿠키)마다 시드 복사본을 따로 준다.

여러 심사위원·투표자가 동시에 써도 서로의 화면(19/20 등)을 건드리지 않고,
'데모 초기화'는 자기 세션만 시드 상태로 되돌린다. [대회 안내: 로그인 없이] [설계]
"""
import threading
import uuid
from datetime import timedelta

from sqlalchemy import delete, inspect, select
from sqlalchemy.orm import Session

from .. import config
from ..models import (
    SESSION_MODELS,
    TEMPLATE_SESSION,
    Application,
    DemandHistory,
    DemoSession,
    DictionaryWord,
    Funding,
    FundingProfessor,
    Message,
    ModerationLog,
    Report,
    ReviewItem,
    Sanction,
    Setting,
    Syllabus,
    TopicSummary,
)
from ..seed import data as seed_data
from . import clock

SEED_START_DAYS_AGO = 14  # 시드 펀딩은 복사한 날 2주 전부터 모집한 것으로 표시


def _columns(obj) -> dict:
    return {a.key: getattr(obj, a.key) for a in inspect(obj).mapper.column_attrs if a.key != "id"}


def clone_template(db: Session, session_id: str) -> None:
    """템플릿 세션의 펀딩·신청·계획서·검토 목록·이력을 이 세션으로 복사한다."""
    today = clock.today()

    def template(model):
        return db.scalars(select(model).where(model.session_id == TEMPLATE_SESSION).order_by(model.id)).all()

    for row in template(Setting):
        db.add(Setting(**{**_columns(row), "session_id": session_id}))
    # 새 펀딩의 모집 마감일(학기 일괄 마감). 관리자가 기준 설정에서 바꾼다 [결정]
    deadline = today + timedelta(days=seed_data.RECRUIT_DAYS)
    db.add(Setting(session_id=session_id, key="recruit_deadline", value=deadline.isoformat()))
    for row in template(DictionaryWord):
        db.add(DictionaryWord(**{**_columns(row), "session_id": session_id}))

    id_map: dict[int, int] = {}
    for row in template(Funding):
        cols = {**_columns(row), "session_id": session_id}
        if row.deadline_offset is not None:  # 마감일은 복사한 날 기준 (LLM 앱 개발 실습 = D-12) [목업]
            cols["deadline"] = today + timedelta(days=row.deadline_offset)
            cols["start_date"] = today - timedelta(days=SEED_START_DAYS_AGO)
        copy = Funding(**cols)
        db.add(copy)
        db.flush()
        id_map[row.id] = copy.id

    for model in (FundingProfessor, Application, Syllabus, ReviewItem, TopicSummary):
        db.add_all(
            model(**{**_columns(row), "session_id": session_id, "funding_id": id_map[row.funding_id]})
            for row in template(model)
        )
    rows = template(Message)
    copies = [Message(**{**_columns(row), "session_id": session_id, "funding_id": id_map[row.funding_id]}) for row in rows]
    db.add_all(copies)
    db.flush()  # 한 번에 저장한 뒤 새 번호를 짝지어 신고 예시가 가리킬 메시지를 찾는다
    message_map = {row.id: copy.id for row, copy in zip(rows, copies)}
    # 신고 처리 화면 예시: 신고 · 서버 차단 기록 · 경고/제한 상태 [결정 12.8]
    for row in template(Report):
        db.add(Report(**{**_columns(row), "session_id": session_id, "message_id": message_map[row.message_id]}))
    for row in template(ModerationLog):
        db.add(ModerationLog(**{**_columns(row), "session_id": session_id,
                                "funding_id": id_map.get(row.funding_id) if row.funding_id else None}))
    for row in template(Sanction):
        cols = {**_columns(row), "session_id": session_id}
        if row.restricted_until is not None:  # 남은 제한 시간은 세션을 만든 시각부터 센다
            cols["restricted_until"] = clock.now() + timedelta(minutes=seed_data.SEED_RESTRICT_MINUTES)
        db.add(Sanction(**cols))
    for row in template(DemandHistory):
        db.add(DemandHistory(**{**_columns(row), "session_id": session_id}))
    db.flush()


def wipe_session(db: Session, session_id: str) -> None:
    for model in SESSION_MODELS:
        db.execute(delete(model).where(model.session_id == session_id))


# 시드 복사는 수백 줄을 한 번에 쓰는 큰 작업이다. 방문자가 한꺼번에 몰리면 SQLite 가 '잠김' 오류를 내므로
# (동시 접속 80명 점검에서 4명이 실패 — 측정) 복사는 서버 안에서 한 명씩 차례로 한다.
_clone_lock = threading.Lock()


def create_session(db: Session) -> DemoSession:
    with _clone_lock:
        cleanup_old(db)
        now = clock.now()
        session = DemoSession(id=uuid.uuid4().hex, created_at=now, last_seen_at=now, seeded_on=clock.today())
        db.add(session)
        clone_template(db, session.id)
        db.commit()
    return session


def reset_session(db: Session, session_id: str) -> None:
    """데모 초기화: 이 방문자의 데이터만 시드 상태로 되돌린다."""
    with _clone_lock:
        wipe_session(db, session_id)
        clone_template(db, session_id)
        session = db.get(DemoSession, session_id)
        if session:
            session.seeded_on = clock.today()
            session.needs_reset = False
        db.commit()


def is_stale(session: DemoSession, idle: timedelta) -> bool:
    """오래 쉬었다 돌아온 세션인가: 마지막으로 쓴 뒤 정해진 시간(기본 6시간)이 지났다. [결정 12.3]

    쓰는 동안에는 절대 되돌리지 않는다: 계속 쓰고 있으면(요청 사이가 6시간 미만) 날짜가 바뀌어도 그대로다.
    """
    return idle >= timedelta(hours=config.SESSION_STALE_HOURS)


def reset_if_needed(db: Session, session_id: str) -> bool:
    """화면을 새로 열 때 부른다. 오래된 세션이면 시드 상태로 되돌리고 True."""
    session = db.get(DemoSession, session_id)
    if session is None or not session.needs_reset:
        return False
    reset_session(db, session_id)
    return True


def cleanup_old(db: Session) -> int:
    """오래 안 쓴 방문자 세션 정리."""
    limit = clock.now() - timedelta(days=config.SESSION_KEEP_DAYS)
    old = db.scalars(select(DemoSession.id).where(DemoSession.last_seen_at < limit)).all()
    for sid in old:
        wipe_session(db, sid)
        db.execute(delete(DemoSession).where(DemoSession.id == sid))
    return len(old)
