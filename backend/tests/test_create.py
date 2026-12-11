"""새 펀딩 개설 · 교수 주제 등록 · AI 초안 [기획서 ③ 새 펀딩 개설] [기획서 ④ 초안 작성]"""
from datetime import date, timedelta

from sqlalchemy import select

from app.models import Funding
from app.services import ai_client, clock, drafts

BASE = {"keywords": ["데이터 시각화", "파이썬"], "form": "정규", "category": "교양", "department_id": None, "grade_min": 1, "grade_max": 2}


def draft(visitor, **over):
    return visitor.post("/api/drafts", json={**BASE, **over})


def payload(visitor, **over):
    """초안을 받아 그대로 게시할 내용."""
    base = {**BASE, **{k: v for k, v in over.items() if k in BASE}}
    d = visitor.post("/api/drafts", json=base).json()
    body = {**base, "title": d["title"], "description": d["description"], "goals": d["goals"], "plan": d["plan"],
            "plan_source": d["source"], "professor_ids": []}
    body.update({k: v for k, v in over.items() if k not in BASE})
    return body


# ---------- 초안 ----------
def test_template_draft_when_ai_is_down(visitor):
    d = draft(visitor).json()
    assert d["source"] == "template" and "기본 양식" in d["notice"]  # 대체했다고 알려 준다
    assert len(d["plan"]) == 15 and d["format"] == "정규 15주"  # 정규 15주
    assert d["title"] and d["goals"].endswith("한다.") and "데이터 시각화" in d["title"]
    extra = draft(visitor, form="비교과", category=None).json()
    assert len(extra["plan"]) == drafts.EXTRA_SESSIONS and extra["format"] == "비교과 회차형"  # 비교과 회차형


def test_ai_draft_is_used_when_valid(visitor, monkeypatch):
    def fake_chat(system, user, schema, **kw):
        assert "데이터 시각화" in user and "15개" in user
        return {"title": "데이터 시각화 실전", "description": "파이썬으로 데이터를 그려 보는 수업을 제안합니다.",
                "goals": "데이터를 그래프로 표현하고 해석한다.", "plan": [f"{i}번째 주제" for i in range(1, 16)]}

    monkeypatch.setattr(ai_client, "chat_json", fake_chat)
    d = draft(visitor).json()
    assert d["source"] == "ai" and d["notice"] is None and d["title"] == "데이터 시각화 실전"
    assert [p["no"] for p in d["plan"]] == list(range(1, 16))


def test_ai_draft_with_wrong_length_falls_back(visitor, monkeypatch):
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: {"title": "x", "description": "y", "goals": "z", "plan": ["하나"]})
    assert draft(visitor).json()["source"] == "template"


# ---------- 뜻 없는 키워드 [결정 12.11] ----------
def test_jamo_only_keyword_is_rejected(visitor):
    res = draft(visitor, keywords=["ㅁㄴㅇㄹ", "파이썬"])
    assert res.status_code == 400 and "ㅁㄴㅇㄹ" in res.json()["detail"] and "뜻이 있는 낱말" in res.json()["detail"]
    body = {**payload(visitor), "keywords": ["ㅁㄴㅇㄹ"]}
    assert visitor.post("/api/fundings", json=body).status_code == 400  # 초안을 건너뛰고 게시해도 받지 않는다
    assert draft(visitor, keywords=["ㅅㅂ"]).status_code == 422  # 초성 욕설은 그대로 금칙어로 막는다


def test_unknown_latin_keyword_is_not_explained(visitor, monkeypatch):
    seen = {}

    def fake_chat(system, user, schema, **kw):
        seen["user"] = user
        return {"title": "DAWDAD(데이터 분석와 웹 개발) 실전", "description": "dawdad （데이터 분석）을 배우는 수업을 제안합니다.",
                "goals": "DAWDAD를 이해한다.", "plan": ["수업 안내", "DAWDAD (웹 개발) 기초", *[f"{i}번째 주제" for i in range(3, 16)]]}

    monkeypatch.setattr(ai_client, "chat_json", fake_chat)
    d = draft(visitor, keywords=["DAWDAD", "파이썬"]).json()
    assert "주의: DAWDAD" in seen["user"] and "지어내지 말고" in seen["user"]  # 모르는 낱말만 짚어서 알린다
    assert d["source"] == "ai" and "'DAWDAD'" in d["notice"] and "'파이썬'" not in d["notice"]
    body = {**BASE, "keywords": ["DAWDAD"], "title": d["title"], "description": d["description"], "goals": d["goals"],
            "plan": d["plan"], "plan_source": "ai", "professor_ids": []}
    assert visitor.post("/api/fundings", json=body).status_code == 201  # 막지는 않는다
    assert "'DAWDAD'" in draft(visitor, keywords=["DAWDAD"]).json()["notice"]  # 내가 게시했다고 아는 낱말이 되지는 않는다
    assert d["title"] == "DAWDAD 실전" and d["description"].startswith("dawdad을")  # AI가 붙인 괄호 풀이는 지운다
    assert d["plan"][1]["topic"] == "DAWDAD 기초"


def test_known_keywords_keep_the_same_prompt(visitor, monkeypatch):
    seen = {}

    def fake_chat(system, user, schema, **kw):
        seen["user"] = user
        return {"title": "LLM(대규모 언어 모델) 챗봇 실습", "description": "챗봇을 만드는 수업을 제안합니다.",
                "goals": "챗봇을 만든다.", "plan": [f"{i}번째 주제" for i in range(1, 16)]}

    monkeypatch.setattr(ai_client, "chat_json", fake_chat)
    d = draft(visitor, keywords=["LLM", "챗봇", "앱 개발"]).json()  # 시드의 펀딩·과목에 나오는 낱말
    assert "주의" not in seen["user"] and d["notice"] is None
    assert d["title"] == "LLM(대규모 언어 모델) 챗봇 실습"  # 아는 낱말의 풀이는 건드리지 않는다


def test_unsure_keywords_only_latin_words_missing_from_the_site(visitor, db):
    sid = db.scalars(select(Funding.session_id)).first()
    assert drafts.unsure_keywords(db, sid, ["DAWDAD", "asdf", "llm", "챗봇", "뷁뷁", "2027"]) == ["DAWDAD", "asdf"]
    common = ["Python", "Java", "React", "Unity", "C++", "C#", "Figma", "Docker", "Git", "Excel", "TOEIC", "Web", "R", "Go",
              "UI/UX", "AI/ML", "SQL API", "llm app", "FastAPI", "Kotlin"]
    assert drafts.unsure_keywords(db, sid, common) == []  # 흔한 용어와 그 조합은 모르는 낱말이 아니다
    assert drafts.unsure_keywords(db, sid, ["XQZT python", "AI/DAWDAD"]) == ["XQZT", "DAWDAD"]  # 낱말마다 본다
    assert drafts._strip_gloss("Download(내려받기) 실습", ["AD"]) == "Download(내려받기) 실습"  # 다른 낱말 속은 건드리지 않는다
    assert drafts._strip_gloss("xqzt(가짜 풀이) 기초", ["XQZT"]) == "xqzt 기초"
    assert drafts.jamo_only(["ㅁㄴㅇㄹ", "ㅏㅏ ㅋ", "챗봇ㅋ", "LLM"]) == ["ㅁㄴㅇㄹ", "ㅏㅏ ㅋ"]


def test_admin_cannot_draft_or_create(visitor):
    assert draft(visitor.admin()).status_code == 403
    assert visitor.post("/api/fundings", json={**BASE, "title": "관리자 펀딩", "description": "설명입니다.", "goals": "목표입니다.",
                                                "plan": [{"topic": "a"}, {"topic": "b"}]}).status_code == 403


# ---------- 게시: 서버가 구분·검토 부서·목표·마감일을 정한다 ----------
def test_create_new_funding_classified_as_new(visitor, db):
    res = visitor.post("/api/fundings", json=payload(visitor))
    assert res.status_code == 201
    body = res.json()
    f = body["funding"]
    assert body["status"] == "created" and "신설" in body["message"]
    assert (f["kind"], f["form"], f["category"], f["review_department"]) == ("신설", "정규", "교양", "교양 담당 부서")
    assert (f["count"], f["goal"], f["applied"], f["is_owner"]) == (1, 20, True, True)  # 개설자도 1표 [결정]
    assert f["deadline"] == (clock.today() + timedelta(days=14)).isoformat()  # 기준 설정의 모집 마감일
    assert f["syllabus"]["format"] == "정규 15주" and len(f["syllabus"]["items"]) == 15
    assert f["title"] in [x["title"] for x in visitor.get("/api/fundings").json()["items"]]
    assert visitor.get("/api/me/fundings").json()["items"][0]["title"] == f["title"]


def test_reopen_request_is_classified_from_curriculum(visitor):
    body = payload(visitor, category="전공", department_id=1, grade_min=3, grade_max=3, title="오픈소스 소프트웨어")
    f = visitor.post("/api/fundings", json=body).json()["funding"]
    assert f["kind"] == "재개설" and f["review_department"] == "소프트웨어전공"  # 교육과정에 있고 이번 학기 미개설


def test_already_offered_course_is_redirected_to_registration(visitor):
    body = payload(visitor, category="전공", department_id=1, title="인공지능프로그래밍")
    res = visitor.post("/api/fundings", json=body)
    assert res.status_code == 409 and "이미 개설된 강의" in res.json()["detail"] and "수강신청" in res.json()["detail"]


def test_duplicate_open_funding_is_blocked(visitor):
    body = payload(visitor, category="전공", department_id=1, title="LLM 앱 개발 실습")
    res = visitor.post("/api/fundings", json=body)
    assert res.status_code == 409 and "이미 모집 중" in res.json()["detail"]


def test_extra_curricular_goes_to_operating_department(visitor):
    body = payload(visitor, form="비교과", category=None, grade_min=1, grade_max=4, title="발표 자료 디자인 특강")
    f = visitor.post("/api/fundings", json=body).json()["funding"]
    assert (f["kind"], f["review_department"], f["syllabus"]["format"]) == ("비교과", "비교과 운영 부서", "비교과 회차형")


def test_major_needs_department_and_plan_must_be_15_weeks(visitor):
    assert visitor.post("/api/fundings", json=payload(visitor, category="전공", department_id=None)).status_code == 400
    body = payload(visitor)
    body["plan"] = body["plan"][:10]
    assert visitor.post("/api/fundings", json=body).status_code == 400


def test_banned_words_in_post_are_blocked_and_counted(visitor):
    body = payload(visitor, title="시1발 같은 수업")
    res = visitor.post("/api/fundings", json=body)
    assert res.status_code == 422 and res.json()["detail"]["category"] == "금칙어"
    assert visitor.get("/api/me/moderation").json()["violations"] == 1
    assert "시1발 같은 수업" not in [x["title"] for x in visitor.get("/api/fundings").json()["items"]]


def test_ai_advice_on_post_then_confirm(visitor, monkeypatch):
    body = payload(visitor, title="교수 평가 수업")

    def fake_chat(system, user, schema, **kw):
        return {"type": "수업 무관", "reason": "수업 개설과 관계없는 내용입니다."}

    monkeypatch.setattr(ai_client, "chat_json", fake_chat)
    first = visitor.post("/api/fundings", json=body).json()
    assert first["status"] == "advisory" and first["advisory"]["reason"]
    assert visitor.post("/api/fundings", json={**body, "confirm": True}).json()["status"] == "created"


def test_post_is_embedded_and_searchable(visitor, ai_on, db):
    body = payload(visitor, keywords=["클라우드", "배포"], category="전공", department_id=2, title="클라우드 배포 워크숍")
    f = visitor.post("/api/fundings", json=body).json()["funding"]
    assert db.scalar(select(Funding.embedding).where(Funding.id == f["id"])) is not None  # 게시 시 벡터화
    hits = visitor.get("/api/search", params={"q": "클라우드 배포"}).json()
    assert f["title"] in [i.get("title") for i in hits["items"]]


def test_hoped_professors_are_optional(visitor):
    profs = visitor.get("/api/professors", params={"q": "데이터 통계"}).json()
    assert profs["mode"] == "keyword" and profs["items"][0]["recommended"] is True  # AI 꺼짐 → 전공 분야 낱말 일치
    assert "통계" in profs["items"][0]["field"]
    pid = profs["items"][0]["id"]
    with_prof = visitor.post("/api/fundings", json=payload(visitor, professor_ids=[pid])).json()["funding"]
    assert [p["name"] for p in with_prof["professors"]] == [profs["items"][0]["name"]]
    none = visitor.post("/api/fundings", json=payload(visitor, title="통계 그래프 읽기", professor_ids=[])).json()["funding"]
    assert none["professors"] == []  # 없으면 생략


# ---------- 교수 주제 등록 ----------
def test_professor_topic_is_marked_and_counts_like_a_funding(visitor):
    prof = visitor.as_user(visitor.account("professor"))
    body = payload(prof, keywords=["프롬프트", "생성형 AI"], category="교양", title="프롬프트 엔지니어링 기초")
    f = prof.post("/api/fundings", json=body).json()["funding"]
    assert f["proposer_role"] == "professor" and f["count"] == 0  # 교수는 신청자가 아니다
    assert [p["name"] for p in f["professors"]] == ["가상교수 A"]  # 본인이 희망 교수
    student = visitor.student()
    assert student.post(f"/api/fundings/{f['id']}/applications").json()["funding"]["count"] == 1  # 같은 신청·집계
    hits = student.get("/api/search", params={"q": "프롬프트"}).json()["items"]
    assert next(i for i in hits if i.get("title") == f["title"])["proposer_role"] == "professor"  # 새 펀딩 전에 먼저 보인다
    mine = visitor.as_user(visitor.account("professor")).get("/api/me/fundings").json()["items"]
    assert mine[0]["title"] == f["title"] and mine[0]["count"] == 1 and "distribution" in mine[0] and "topics" in mine[0]


def test_new_funding_follows_recruit_deadline_setting(visitor):
    admin = visitor.admin()
    s = admin.get("/api/admin/settings").json()
    new_deadline = (date.fromisoformat(s["recruit_deadline"]) + timedelta(days=7)).isoformat()
    admin.put("/api/admin/settings", json={"goal_regular": 20, "goal_extra": 20, "similarity_threshold": 0.52, "recruit_deadline": new_deadline})
    f = visitor.student().post("/api/fundings", json=payload(visitor)).json()["funding"]
    assert f["deadline"] == new_deadline and f["d_day"] == 21

def test_draft_with_mixed_script_is_retried_then_replaced(visitor, monkeypatch):
    calls = []

    def fake_chat(system, user, schema, **kw):
        calls.append(1)
        return {"title": "短视频 편집 워크숍", "description": "설명입니다.", "goals": "목표를 달성한다.", "plan": [f"{i}주" for i in range(15)]}

    monkeypatch.setattr(ai_client, "chat_json", fake_chat)
    d = draft(visitor).json()
    assert len(calls) == 2 and d["source"] == "template"  # 한자가 섞인 초안은 쓰지 않는다

def test_post_published_despite_ai_advice_is_logged_for_admin(visitor, monkeypatch):
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: {"type": "수업 무관", "reason": "물건 판매 글입니다."})
    body = payload(visitor, title="중고 교재 나눔 모임")
    visitor.post("/api/fundings", json={**body, "confirm": True})
    row = visitor.admin().get("/api/admin/moderation").json()["blocked"][0]
    assert row["category"] == "AI 권고" and row["target"] == "펀딩 게시글" and row["counted"] is False
    assert row["matched"] == ["수업 무관: 물건 판매 글입니다."] and "중고 교재 나눔 모임" in row["body"]


def test_professor_gets_topic_wording(visitor):
    prof = visitor.as_user(visitor.account("professor"))
    res = prof.post("/api/fundings", json=payload(prof, title="프롬프트 엔지니어링 기초")).json()
    assert res["message"].startswith("주제를 등록했습니다.")


def test_banned_keyword_shows_the_matched_part(visitor):
    res = draft(visitor, keywords=["ㅅㅂ", "파이썬"])
    assert res.status_code == 422 and res.json()["detail"]["findings"][0]["text"] == "ㅅㅂ"

# ---------- 요청 횟수 제한 (배포 주소가 로그인 없이 열려 있으므로) ----------
def test_draft_over_limit_falls_back_to_template_not_error(make_visitor, monkeypatch):
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: {
        "title": "데이터 시각화 실전", "description": "설명입니다.", "goals": "목표를 달성한다.", "plan": [f"{i}주" for i in range(15)]})
    a, b = make_visitor(), make_visitor()
    for _ in range(6):
        assert draft(a).json()["source"] == "ai"
    over = draft(a)
    assert over.status_code == 200  # 막지 않는다 (시연이 멈추지 않게)
    assert over.json()["source"] == "template" and "초 뒤에 AI 초안" in over.json()["notice"] and len(over.json()["plan"]) == 15
    assert draft(b).json()["source"] == "ai"  # 다른 방문자는 영향 없음


def test_search_over_limit_falls_back_to_keyword(visitor, ai_on):
    for _ in range(40):
        assert visitor.get("/api/search", params={"q": "LLM 챗봇"}).json()["mode"] == "semantic"
    over = visitor.get("/api/search", params={"q": "LLM 챗봇"})
    assert over.status_code == 200 and over.json()["mode"] == "keyword" and "몰려" in over.json()["notice"]
    assert "LLM 앱 개발 실습" in [i.get("title") for i in over.json()["items"]]


# ---------- 교수: 나를 희망 교수로 지목한 펀딩 [기획서 ③ 희망 교수 후보] [기획서 ⑥ 교수 활용] ----------
def test_professor_sees_fundings_that_nominate_them(visitor):
    prof = visitor.as_user(visitor.account("professor"))  # 가상교수 A
    body = prof.get("/api/me/nominations").json()
    llm = next(i for i in body["items"] if i["title"] == "LLM 앱 개발 실습")
    assert (llm["count"], llm["goal"]) == (19, 20)
    assert {"topic": "배포 실습", "count": 12} in llm["topics"]
    assert all(t["count"] >= 3 for i in body["items"] for t in i["topics"])  # 소수 의견은 넘기지 않는다
    assert "messages" not in llm and "body" not in str(body)  # 의견 원문은 없다
    # 지목되지 않은 펀딩은 나오지 않는다
    assert "생성형 AI 영상 제작" not in [i["title"] for i in body["items"]]


def test_nominations_are_for_professors_only(visitor):
    assert visitor.student().get("/api/me/nominations").status_code == 403
    assert visitor.admin().get("/api/me/nominations").status_code == 403
