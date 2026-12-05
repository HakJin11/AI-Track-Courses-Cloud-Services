"""같은 말 묶음: 관리자 키워드 사전으로 검색어를 넓힌다 (ChatGPT → LLM, 챗봇) [기획서 ⑥ 정확도 보정]"""
from sqlalchemy import delete, select

from app.models import TEMPLATE_SESSION, DictionaryWord
from app.seed.seed import sync_dictionary
from app.seed.words import SYNONYMS
from app.services import search as search_service

LLM = "LLM 앱 개발 실습"


def titles(body):
    return [i.get("title") or i.get("name") for i in body["items"]]


def test_product_name_is_expanded_and_shown(visitor):
    body = visitor.get("/api/search", params={"q": "ChatGPT"}).json()
    assert body["expanded"] == [{"word": "ChatGPT", "adds": "LLM, 챗봇"}]  # 무엇을 덧붙였는지 화면에 보여 준다
    assert LLM in titles(body) and body["no_match"] is False
    assert body["query"] == "ChatGPT"  # 학생이 넣은 검색어는 그대로 보여 준다


def test_expansion_rules(visitor, db):
    sid = visitor.sid
    assert search_service.expand_query(db, sid, "ChatGPT같은 수업")[0] == "ChatGPT같은 수업 LLM 챗봇"  # 조사가 붙어도 된다
    assert search_service.expand_query(db, sid, "챗지피티를 만들어 보기")[1] == [{"word": "챗지피티", "adds": "LLM, 챗봇"}]
    assert search_service.expand_query(db, sid, "GPT4 모델 구조") == ("GPT4 모델 구조", [])  # 다른 낱말의 일부는 넓히지 않는다
    assert search_service.expand_query(db, sid, "영상 편집 실습") == ("영상 편집 실습", [])
    # 이미 검색어에 있는 말은 다시 붙이지 않고, 두 낱말이 같은 말을 가리켜도 한 번만 붙인다
    assert search_service.expand_query(db, sid, "ChatGPT 챗봇")[0] == "ChatGPT 챗봇 LLM"
    assert search_service.expand_query(db, sid, "ChatGPT GPT")[0] == "ChatGPT GPT LLM 챗봇"


def test_without_the_word_search_is_unchanged(visitor):
    body = visitor.get("/api/search", params={"q": "LLM 챗봇"}).json()
    assert body["expanded"] == [] and LLM in titles(body)


def test_admin_can_edit_synonyms(visitor):
    admin = visitor.admin()
    words = admin.get("/api/admin/settings").json()["dictionary"]["synonym"]
    assert {w["word"] for w in words} >= {"ChatGPT", "GPT", "챗GPT", "챗지피티"}
    assert admin.post("/api/admin/dictionary", json={"kind": "synonym", "word": "제미나이"}).status_code == 400  # 함께 찾을 말이 필요
    res = admin.post("/api/admin/dictionary", json={"kind": "synonym", "word": "제미나이", "extra": "LLM, 챗봇"})
    assert res.status_code == 201
    body = visitor.student().get("/api/search", params={"q": "제미나이"}).json()
    assert body["expanded"] == [{"word": "제미나이", "adds": "LLM, 챗봇"}] and LLM in titles(body)
    # 지우면 넓히지 않는다
    word_id = next(w["id"] for w in res.json()["dictionary"]["synonym"] if w["word"] == "제미나이")
    visitor.admin().delete(f"/api/admin/dictionary/{word_id}")
    assert visitor.student().get("/api/search", params={"q": "제미나이"}).json()["expanded"] == []


def test_synonyms_are_per_visitor(make_visitor):
    a, b = make_visitor(), make_visitor()
    a.admin().post("/api/admin/dictionary", json={"kind": "synonym", "word": "제미나이", "extra": "LLM, 챗봇"})
    assert b.student().get("/api/search", params={"q": "제미나이"}).json()["expanded"] == []


def test_existing_sessions_get_default_synonyms(visitor, db):
    """같은 말 묶음이 생기기 전에 만들어진 DB: 서버가 뜰 때 템플릿과 방문자 세션에 기본값을 넣는다."""
    for sid in (TEMPLATE_SESSION, visitor.sid):
        db.execute(delete(DictionaryWord).where(DictionaryWord.session_id == sid, DictionaryWord.kind == "synonym"))
    db.commit()
    assert visitor.get("/api/search", params={"q": "ChatGPT"}).json()["expanded"] == []
    assert sync_dictionary(db) >= 2
    assert visitor.get("/api/search", params={"q": "ChatGPT"}).json()["expanded"] != []
    count = len(db.scalars(select(DictionaryWord.id).where(DictionaryWord.session_id == visitor.sid, DictionaryWord.kind == "synonym")).all())
    assert sync_dictionary(db) == 0 and count == len(SYNONYMS)  # 두 번 돌려도 그대로


def test_common_typos_are_default_synonyms(visitor):
    """흔한 오타는 바른 표기를 덧붙여 찾는다 ('쳇봇' → '챗봇'). 화면에 무엇을 덧붙였는지 그대로 알려 준다."""
    body = visitor.get("/api/search", params={"q": "쳇봇 만들기"}).json()
    assert body["expanded"] == [{"word": "쳇봇", "adds": "챗봇"}]
    assert "LLM 앱 개발 실습" in [i.get("title") for i in body["items"]]


def test_typo_word_does_not_block_word_match(visitor, db):
    """오타를 바른 표기로 넓힌 뒤의 단어 일치 판정은 바른 표기만 본다 ('쳇봇'까지 이름에 있어야 한다고 하지 않는다)."""
    query, added = search_service.expand_query(db, visitor.sid, "쳇봇")
    tokens = search_service.match_tokens(query, added)
    assert tokens == ["챗봇"]
    assert search_service.name_match(tokens, "챗봇 서비스 만들기", "챗봇") == ["챗봇"]
