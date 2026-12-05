"""펀딩 찾기: 키워드 검색 · 의미 검색 · AI 실패 시 대체 · 반복 수요 이력 [기획서 ③ ④]"""
from app.services import ai_client
from app.services import search as search_service

LLM = "LLM 앱 개발 실습"


def names(body, kind=None):
    return [i.get("name") or i.get("title") for i in body["items"] if kind is None or i["type"] == kind]


# ---------- 키워드 검색 (AI 꺼짐 = 기본 상태) ----------
def test_keyword_search_shows_course_and_funding_together(visitor):
    body = visitor.get("/api/search", params={"q": "LLM 챗봇"}).json()
    assert body["mode"] == "keyword"
    assert "인공지능프로그래밍" in names(body, "course")  # 개설 강의
    assert LLM in names(body, "funding")  # 유사 펀딩
    assert body["no_match"] is False
    llm = next(i for i in body["items"] if i.get("title") == LLM)
    assert (llm["count"], llm["goal"]) == (19, 20)


def test_ai_failure_falls_back_to_keyword_with_notice(visitor):
    body = visitor.get("/api/search", params={"q": "LLM·챗봇·앱 개발"}).json()
    assert body["mode"] == "keyword"
    assert "키워드 검색" in body["notice"]  # 화면에 대체했다고 표시
    assert LLM in names(body, "funding")


def test_keyword_no_match(visitor):
    body = visitor.get("/api/search", params={"q": "양자역학 천체물리"}).json()
    assert body["no_match"] is True and body["items"] == []


def test_keyword_handles_particles_and_spacing():
    assert search_service.tokenize("챗봇을 만드는 수업") == ["챗봇을", "만드는"]
    score, matched = search_service.keyword_score(["챗봇을"], "LLM 앱 개발 실습", "LLM, 챗봇, 앱 개발", "")
    assert score > 0 and matched == ["챗봇을"]
    assert search_service.keyword_score(["앱개발"], "", "LLM, 챗봇, 앱 개발", "")[0] > 0
    # 한 글자 단어는 낱말로 떨어져 있을 때만 일치
    assert search_service.keyword_score(["앱"], "", "LLM, 챗봇, 앱 개발", "")[0] > 0
    assert search_service.keyword_score(["법"], "알고리즘", "동적 계획법", "대응 방법을 이해한다")[0] == 0


def test_keyword_unrelated_query_has_no_match(visitor):
    body = visitor.get("/api/search", params={"q": "맛있는 김치찌개 끓이는 법"}).json()
    assert body["mode"] == "keyword" and body["no_match"] is True


def test_closed_funding_is_not_searchable(visitor, monkeypatch):
    from datetime import timedelta

    from app.services import clock

    real_today = clock.today()
    monkeypatch.setattr(clock, "today", lambda: real_today + timedelta(days=60))
    body = visitor.get("/api/search", params={"q": "LLM 챗봇"}).json()
    assert names(body, "funding") == []
    assert "인공지능프로그래밍" in names(body, "course")  # 개설 강의는 그대로


# ---------- 의미 검색 (가짜 임베딩) ----------
def test_semantic_search_returns_scores_above_threshold(visitor, ai_on):
    body = visitor.get("/api/search", params={"q": "LLM 챗봇 앱 개발"}).json()
    assert body["mode"] == "semantic" and body["notice"] is None
    assert names(body, "funding")[0] == LLM  # 가장 비슷한 펀딩이 맨 위
    assert all(i["score"] >= body["threshold"] for i in body["items"])
    scores = [i["score"] for i in body["items"] if i["type"] == "funding"]
    assert scores == sorted(scores, reverse=True)


def test_semantic_below_threshold_is_no_match(visitor, ai_on):
    body = visitor.get("/api/search", params={"q": "양자역학 천체물리"}).json()
    assert body["mode"] == "semantic"
    assert body["no_match"] is True  # 유사도가 낮으면 '일치 후보 없음'


def test_semantic_falls_back_when_ai_dies_midway(visitor, ai_on, monkeypatch):
    from .conftest import broken_embed

    monkeypatch.setattr(ai_client, "embed", broken_embed)
    body = visitor.get("/api/search", params={"q": "챗봇 서비스"}).json()
    assert body["mode"] == "keyword" and body["notice"]


def test_query_embedding_is_cached(visitor, ai_on, monkeypatch):
    calls = []
    real = ai_client.embed

    def counting(texts, timeout=None):
        calls.append(texts)
        return real(texts, timeout)

    monkeypatch.setattr(ai_client, "embed", counting)
    for _ in range(3):
        visitor.get("/api/search", params={"q": "챗봇 만들기"})
    assert len(calls) == 1  # 같은 검색어는 한 번만 임베딩


# ---------- 반복 수요 ----------
def test_history_of_same_topic_is_shown(visitor):
    mobile = visitor.get(f"/api/fundings/{visitor.funding('모바일앱프로그래밍')['id']}").json()
    assert [(h["semester"], h["count"], h["result"]) for h in mobile["history"]] == [
        ("2025학년도 2학기", 12, "미달"),
        ("2026학년도 1학기", 17, "미달"),
    ]
    llm = visitor.get(f"/api/fundings/{visitor.funding(LLM)['id']}").json()
    assert [(h["title"], h["count"], h["goal"]) for h in llm["history"]] == [("챗봇 서비스 만들기", 14, 20)]
    sql = visitor.get(f"/api/fundings/{visitor.funding('데이터 분석을 위한 SQL 실습')['id']}").json()
    assert sql["history"] == []


# ---------- 이름·키워드 단어 일치 보탬 (짧은 검색어) [기획서 ⑥ 정확도 보정] ----------
def test_name_match_needs_every_word():
    tok = search_service.tokenize
    assert search_service.name_match(tok("AI"), "생성형 AI 영상 제작", "생성형 AI, 영상") == ["ai"]
    assert search_service.name_match(tok("AI 영상"), "생성형 AI 영상 제작", "") == ["ai", "영상"]
    # 낱말 하나라도 이름·키워드에 없으면 붙이지 않는다 (낱말 하나만 겹치는 오추천을 늘리지 않게)
    assert search_service.name_match(tok("코딩 테스트 준비"), "게임 테스트와 밸런스 조정 실습", "게임 테스트, 밸런스") == []
    # 영문은 낱말로 떨어져 있을 때만
    assert search_service.name_match(tok("ai"), "Main 화면 설계", "maintain") == []
    assert search_service.name_match([], "아무 이름", "") == []


def test_short_query_adds_title_matches_below_threshold(visitor, ai_on, monkeypatch):
    """의미 유사도가 기준에 못 미쳐도 이름에 검색어가 그대로 있으면 '단어 일치'(matched)로 뒤에 붙는다."""
    import numpy as np

    monkeypatch.setattr(search_service, "cosine", lambda q, blobs: np.zeros(len(blobs)))  # 전부 기준값 미만으로
    body = visitor.get("/api/search", params={"q": "AI"}).json()
    assert body["mode"] == "semantic"
    hit = next(i for i in body["items"] if i.get("title") == "생성형 AI 영상 제작")
    assert hit["matched"] == ["ai"]
    # 이름·키워드에 낱말이 다 들어 있지 않은 문장은 그대로 '일치 후보 없음'
    body = visitor.get("/api/search", params={"q": "우주 탐사 로켓 만드는 수업"}).json()
    assert body["no_match"] is True
