"""요청마다 '어느 방문자 세션의, 어느 가상 계정인지'를 정한다. 실제 로그인은 없다 [신청서]."""
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, Header, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .db import get_db
from .models import DemoSession, User
from .services import clock, demo, ratelimit


@dataclass
class Ctx:
    session_id: str
    user: User


def picker_accounts(db: Session) -> list[User]:
    order = {"student": 0, "professor": 1, "admin": 2}
    users = db.scalars(select(User).where(User.in_picker.is_(True))).all()
    return sorted(users, key=lambda u: (order[u.role], u.id))


def get_ctx(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    x_demo_user: int | None = Header(default=None),
) -> Ctx:
    sid = request.cookies.get(config.SESSION_COOKIE)
    session = db.get(DemoSession, sid) if sid else None
    if session is None:
        ratelimit.check("session", "*")  # 새 방문자가 한꺼번에 너무 몰리면 잠깐 기다리게 한다
        session = demo.create_session(db)  # 처음 온 방문자: 시드 복사본을 만든다
        response.set_cookie(
            config.SESSION_COOKIE,
            session.id,
            max_age=config.SESSION_KEEP_DAYS * 86400,
            httponly=True,
            samesite="lax",
        )
    else:
        idle = clock.now() - session.last_seen_at
        if demo.is_stale(session, idle):
            session.needs_reset = True  # 실제 초기화는 다음에 화면을 열 때 (쓰던 화면의 펀딩이 갑자기 사라지지 않게)
        if idle > timedelta(minutes=1):  # 마지막으로 쓴 시각 (쉰 시간을 재는 기준)
            session.last_seen_at = clock.now()
            db.commit()

    accounts = picker_accounts(db)
    user = next((u for u in accounts if u.id == x_demo_user), accounts[0])
    return Ctx(session_id=session.id, user=user)
