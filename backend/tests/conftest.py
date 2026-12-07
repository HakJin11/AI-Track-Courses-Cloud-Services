"""테스트 공통 준비: 메모리 DB + AI 미사용(임베딩은 필요한 테스트에서 가짜로 바꿔 끼움)."""
import os

os.environ["DATABASE_URL"] = "sqlite://"  # 메모리 DB (app 을 불러오기 전에 정해야 한다)
os.environ["EMBED_ON_STARTUP"] = "0"
os.environ["PLAN_UPDATE_MODE"] = "off"  # 계획서 갱신은 테스트에서 직접 부른다 (백그라운드 스레드 없음)
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:9/v1"  # 닿지 않는 주소 → AI 실패 상황

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Funding, User  # noqa: E402
from app.seed.seed import init_db  # noqa: E402
from app.services import ai_client, ratelimit  # noqa: E402


VOCAB = ["llm", "챗봇", "앱", "개발", "영상", "게임", "배포", "창업", "발표", "sql", "ux", "포트폴리오", "ai", "인공지능", "모바일", "클라우드", "엔진", "밸런스", "유튜브", "마케팅", "브랜드"]


def fake_embed(texts, timeout=None):
    """단어가 들어 있는지로 만든 가짜 벡터 (실제 모델 없이 의미 검색 흐름을 검사)."""
    import hashlib

    import numpy as np

    rows = []
    for text in texts:
        low = text.lower()
        vec = np.zeros(len(VOCAB) + 256, dtype=np.float32)
        for i, word in enumerate(VOCAB):
            if word in low:
                vec[i] = 1.0
        # 문장마다 다른 자리에 작은 값 → 아는 단어가 하나도 없으면 서로 닮지 않게
        vec[len(VOCAB) + hashlib.md5(low.encode()).digest()[0]] = 0.05
        rows.append(vec / np.linalg.norm(vec))
    return np.vstack(rows)


def broken_embed(texts, timeout=None):
    raise ai_client.AIUnavailable("테스트: AI 꺼짐")


def broken_chat(*args, **kwargs):
    raise ai_client.AIUnavailable("테스트: AI 꺼짐")


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    """테스트마다 시드를 새로 넣는다. 기본은 AI가 꺼진 상황."""
    monkeypatch.setattr(ai_client, "embed", broken_embed)
    monkeypatch.setattr(ai_client, "chat_json", broken_chat)
    Base.metadata.drop_all(engine)
    init_db()
    ai_client._query_cache.clear()
    ratelimit.reset()
    yield


@pytest.fixture
def ai_on(monkeypatch, db):
    """AI가 켜진 상황: 가짜 임베딩으로 시드 벡터를 채운다."""
    from app.seed.seed import embed_missing

    monkeypatch.setattr(ai_client, "embed", fake_embed)
    assert embed_missing(db)["ok"]


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


class Visitor:
    """방문자 한 명(쿠키 하나). as_user 로 가상 계정을 바꾼다."""

    def __init__(self):
        self.client = TestClient(app)
        self.session = self.client.get("/api/demo/session").json()
        self.sid = self.client.cookies.get("demo_sid")
        self.user_id = self.session["default_user_id"]

    def as_user(self, user_id: int) -> "Visitor":
        self.user_id = user_id
        return self

    def _headers(self):
        return {"X-Demo-User": str(self.user_id)}

    def get(self, url, **kw):
        return self.client.get(url, headers=self._headers(), **kw)

    def post(self, url, **kw):
        # 신청은 화면에서 '개설되면 실제로 수강할 의사가 있습니다'를 확인해야 보낸다 → 테스트도 확인한 것으로 보낸다
        if url.endswith("/applications") and "json" not in kw:
            kw["json"] = {"intend": True}
        return self.client.post(url, headers=self._headers(), **kw)

    def delete(self, url, **kw):
        return self.client.delete(url, headers=self._headers(), **kw)

    def put(self, url, **kw):
        return self.client.put(url, headers=self._headers(), **kw)

    def admin(self) -> "Visitor":
        return self.as_user(self.account("admin"))

    def student(self) -> "Visitor":
        return self.as_user(self.session["default_user_id"])

    def funding(self, title: str) -> dict:
        items = self.get("/api/fundings").json()["items"]
        return next(f for f in items if f["title"] == title)

    def account(self, role: str = "student", note: str | None = None) -> int:
        for acc in self.session["accounts"]:
            if acc["role"] == role and (note is None or note in (acc["note"] or "")):
                return acc["id"]
        raise LookupError(role, note)


@pytest.fixture
def visitor():
    return Visitor()


@pytest.fixture
def make_visitor():
    return Visitor


def extra_students(db, session_id: str, title: str, n: int) -> list[User]:
    """그 펀딩에 아직 신청하지 않은 가상 학생 n명."""
    from app.models import Application

    funding = db.scalar(select(Funding).where(Funding.session_id == session_id, Funding.title == title))
    applied = set(db.scalars(select(Application.student_id).where(Application.funding_id == funding.id)))
    students = db.scalars(select(User).where(User.role == "student").order_by(User.id)).all()
    return [s for s in students if s.id not in applied][:n]
