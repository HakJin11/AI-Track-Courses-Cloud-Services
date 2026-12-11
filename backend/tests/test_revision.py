"""개설자의 펀딩 수정: 설명·계획서만, 모집 중에만, 개설자가 확인한 내용만 저장 [기획서 ③] [결정 12.11]"""
from sqlalchemy import select

from app.models import REACHED, Funding, ModerationLog, Syllabus
from app.services import ai_client, moderation, plan_update, revision

from .test_create import payload


def open_funding(visitor) -> dict:
    res = visitor.post("/api/fundings", json=payload(visitor))
    assert res.status_code == 201, res.text
    return res.json()["funding"]


def body_of(detail: dict, **over) -> dict:
    return {"description": detail["description"], "plan": [{"topic": it["topic"]} for it in detail["syllabus"]["items"]], **over}


def changed(detail: dict, week: int = 3, topic: str = "배포 실습 (의견 반영)") -> dict:
    body = body_of(detail, description="받은 의견대로 배포 실습을 늘려 달라고 제안합니다.")
    body["plan"][week - 1] = {"topic": topic}
    return body


# ---------- 저장 ----------
def test_owner_revises_description_and_plan(visitor):
    f = open_funding(visitor)
    assert f["can_revise"] and f["revised_at"] is None
    res = visitor.client.patch(f"/api/fundings/{f['id']}", json=changed(f), headers=visitor._headers())
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["status"] == "saved" and "반영" in out["message"]
    d = visitor.get(f"/api/fundings/{f['id']}").json()
    assert d["description"].startswith("받은 의견대로") and d["syllabus"]["items"][2]["topic"] == "배포 실습 (의견 반영)"
    assert d["syllabus"]["source"] == "revised" and d["syllabus"]["version"] == 2 and d["revised_at"]
    # 신청자가 보고 신청한 내용과 인원은 그대로다
    assert (d["title"], d["goals"], d["keywords"], d["count"], d["status"]) == (f["title"], f["goals"], f["keywords"], f["count"], f["status"])
    assert len(d["syllabus"]["items"]) == 15


def test_only_owner_can_revise(visitor):
    f = open_funding(visitor)
    other = next(a["id"] for a in visitor.session["accounts"] if a["role"] == "student" and a["id"] != visitor.user_id)
    for uid in (other, visitor.account("admin")):
        visitor.as_user(uid)
        assert visitor.client.patch(f"/api/fundings/{f['id']}", json=changed(f), headers=visitor._headers()).status_code == 403
        assert visitor.post(f"/api/fundings/{f['id']}/revision-draft", json={"instruction": "배포 실습을 늘려 주세요"}).status_code == 403
        assert visitor.get(f"/api/fundings/{f['id']}").json()["can_revise"] is False
    visitor.student()
    assert visitor.get(f"/api/fundings/{f['id']}").json()["description"] == f["description"]


def test_cannot_revise_after_goal_or_close(visitor, db):
    f = open_funding(visitor)
    row = db.get(Funding, f["id"])
    row.status = REACHED
    db.commit()
    res = visitor.client.patch(f"/api/fundings/{f['id']}", json=changed(f), headers=visitor._headers())
    assert res.status_code == 409 and "모집 중" in res.json()["detail"]
    assert visitor.post(f"/api/fundings/{f['id']}/revision-draft", json={"instruction": "배포 실습을 늘려 주세요"}).status_code == 409
    mine = visitor.get("/api/me/fundings").json()["items"]
    assert next(m for m in mine if m["id"] == f["id"])["can_revise"] is False


def test_plan_shape_and_no_change_are_rejected(visitor):
    f = open_funding(visitor)
    url = f"/api/fundings/{f['id']}"
    same = visitor.client.patch(url, json=body_of(f), headers=visitor._headers())
    assert same.status_code == 400 and "바뀐 내용이 없습니다" in same.json()["detail"]
    short = changed(f)
    short["plan"] = short["plan"][:14]  # 정규 강의는 15주
    assert visitor.client.patch(url, json=short, headers=visitor._headers()).status_code == 400
    assert visitor.get(url).json()["syllabus"]["version"] == 1


def test_description_only_change_marks_revised_once(visitor, db):
    f = open_funding(visitor)
    url = f"/api/fundings/{f['id']}"
    assert visitor.client.patch(url, json=body_of(f, description="설명만 조금 더 자세히 고쳤습니다."), headers=visitor._headers()).status_code == 200
    assert visitor.client.patch(url, json=body_of(f, description="설명을 한 번 더 고쳤습니다."), headers=visitor._headers()).status_code == 200
    rows = db.scalars(select(Syllabus).where(Syllabus.funding_id == f["id"])).all()
    assert [r.source for r in rows] == ["template", "revised"]  # 설명만 고칠 때 판이 계속 늘지 않는다
    assert visitor.get(url).json()["revised_at"]


def test_blocked_words_and_contacts_are_not_saved(visitor):
    f = open_funding(visitor)
    url = f"/api/fundings/{f['id']}"
    bad = body_of(f, description="궁금하면 010-1234-5678로 연락 주세요. 같이 준비해요.")
    res = visitor.client.patch(url, json=bad, headers=visitor._headers())
    assert res.status_code == 422
    assert visitor.get(url).json()["description"] == f["description"]
    ask = visitor.post(f"{url}/revision-draft", json={"instruction": "010-1234-5678로 연락하라고 써 주세요"})
    assert ask.status_code == 422 and ask.json()["detail"]["findings"]


def test_ai_advice_needs_owner_confirmation(visitor, db, monkeypatch):
    f = open_funding(visitor)
    url = f"/api/fundings/{f['id']}"
    advice = {"type": "수업 무관", "reason": "수업과 관계없는 내용입니다.", "suggestion": "수업 내용 중심으로 고쳐 주세요."}
    monkeypatch.setattr(moderation, "ai_review", lambda *a, **k: advice)
    first = visitor.client.patch(url, json=changed(f), headers=visitor._headers())
    assert first.status_code == 200 and first.json()["status"] == "advisory"
    assert visitor.get(url).json()["description"] == f["description"]  # 권고만 하고 저장하지 않는다
    second = visitor.client.patch(url, json=changed(f, **{}) | {"confirm": True}, headers=visitor._headers())
    assert second.json()["status"] == "saved"
    logs = db.scalars(select(ModerationLog).where(ModerationLog.funding_id == f["id"], ModerationLog.category == "AI 권고")).all()
    assert len(logs) == 1 and logs[0].counted is False


def test_expired_funding_is_closed_before_revise(visitor, db):
    from datetime import timedelta

    from app.services import clock

    f = open_funding(visitor)
    row = db.get(Funding, f["id"])
    row.deadline = clock.today() - timedelta(days=1)  # 마감일이 지났지만 아직 닫히지 않은 펀딩
    db.commit()
    res = visitor.client.patch(f"/api/fundings/{f['id']}", json=changed(f), headers=visitor._headers())
    assert res.status_code == 409


def test_same_text_with_different_spacing_is_not_a_change(visitor, db):
    f = open_funding(visitor)
    row = db.get(Funding, f["id"])
    row.description = "줄바꿈이 든\n설명입니다."
    db.commit()
    body = body_of(f, description="줄바꿈이 든 설명입니다.")
    res = visitor.client.patch(f"/api/fundings/{f['id']}", json=body, headers=visitor._headers())
    assert res.status_code == 400 and "바뀐 내용이 없습니다" in res.json()["detail"]


def test_revise_does_not_use_up_the_posting_limit(visitor):
    from app.services import ratelimit

    f = open_funding(visitor)
    for i in range(12):
        body = body_of(f, description=f"설명을 {i}번째로 고쳐 봅니다.")
        assert visitor.client.patch(f"/api/fundings/{f['id']}", json=body, headers=visitor._headers()).status_code == 200
    assert ratelimit.wait_seconds("post", visitor.sid) == 0  # 새 펀딩 게시는 막히지 않는다


# ---------- AI 수정 제안 (저장하지 않는다) ----------
def test_ai_down_returns_current_text_for_manual_edit(visitor):
    f = open_funding(visitor)
    res = visitor.post(f"/api/fundings/{f['id']}/revision-draft", json={"instruction": "배포 실습을 2주로 늘려 주세요"})
    assert res.status_code == 200
    d = res.json()
    assert d["source"] == "none" and "직접 고친" in d["notice"]
    assert d["description"] == f["description"] and [p["topic"] for p in d["plan"]] == [it["topic"] for it in f["syllabus"]["items"]]


def test_ai_proposal_is_not_saved_until_owner_confirms(visitor, monkeypatch):
    f = open_funding(visitor)
    topics = [it["topic"] for it in f["syllabus"]["items"]]

    def fake_chat(system, user, schema, **kw):
        assert "배포 실습을 2주로" in user and f["title"] in user and "1~15" in user
        return {"description": "배포 실습을 2주로 늘린 수업을 제안합니다.",
                "changes": [{"no": 13, "topic": "배포 실습 1"}, {"no": 14, "topic": "배포 실습 2"}]}

    monkeypatch.setattr(ai_client, "chat_json", fake_chat)
    d = visitor.post(f"/api/fundings/{f['id']}/revision-draft", json={"instruction": "배포 실습을 2주로 늘려 주세요"}).json()
    assert d["source"] == "ai" and d["notice"] is None
    assert d["changed"] == ["13주", "14주"]  # 바뀐 곳은 서버가 직접 비교해 알려 준다. '설명'을 말하지 않아 설명은 그대로
    assert d["description"] == f["description"]
    got = [p["topic"] for p in d["plan"]]
    assert got[12:14] == ["배포 실습 1", "배포 실습 2"] and got[:12] == topics[:12] and got[14] == topics[14]  # 나머지는 그대로
    after = visitor.get(f"/api/fundings/{f['id']}").json()
    assert after["description"] == f["description"] and after["syllabus"]["version"] == 1 and after["revised_at"] is None


def test_ai_proposal_keeps_description_when_empty_and_ignores_bad_weeks(visitor, monkeypatch):
    f = open_funding(visitor)
    topics = [it["topic"] for it in f["syllabus"]["items"]]
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: {"description": "", "changes": [
        {"no": 11, "topic": "팀 프로젝트 중간 발표"}, {"no": 99, "topic": "없는 주차"}, {"no": 3, "topic": "  "}]})
    d = visitor.post(f"/api/fundings/{f['id']}/revision-draft", json={"instruction": "11주를 중간 발표로 바꿔 주세요"}).json()
    assert d["changed"] == ["11주"] and d["description"] == f["description"] and len(d["plan"]) == 15
    assert d["plan"][10]["topic"] == "팀 프로젝트 중간 발표" and d["plan"][2]["topic"] == topics[2]


def test_ai_proposal_that_echoes_the_request_is_dropped(visitor, monkeypatch):
    f = open_funding(visitor)
    ask = "수업을 더 재미있게 바꿔 주세요"
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: {"description": ask, "changes": []})
    d = visitor.post(f"/api/fundings/{f['id']}/revision-draft", json={"instruction": ask}).json()
    assert d["changed"] == [] and d["description"] == f["description"] and "찾지 못했습니다" in d["notice"]


def test_ai_proposal_with_wrong_shape_falls_back(visitor, monkeypatch):
    f = open_funding(visitor)
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: {"description": "고친 설명입니다.", "changes": ["하나", {"no": "둘"}]})
    d = visitor.post(f"/api/fundings/{f['id']}/revision-draft", json={"instruction": "배포 실습을 2주로 늘려 주세요"}).json()
    assert d["source"] == "none" and len(d["plan"]) == 15 and d["description"] == f["description"]  # 형식이 틀린 제안은 쓰지 않는다


def test_ai_proposal_without_change_says_so(visitor, monkeypatch):
    f = open_funding(visitor)
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: {"description": f["description"], "changes": []})
    d = visitor.post(f"/api/fundings/{f['id']}/revision-draft", json={"instruction": "지금 그대로 좋은지 봐 주세요"}).json()
    assert d["source"] == "ai" and "찾지 못했습니다" in d["notice"] and d["changed"] == []


# ---------- 요청에 이름이 나온 곳만 고친다 (작은 모델이 다른 주차를 건드리는 것 막기) ----------
def test_named_weeks_are_read_from_instruction():
    assert revision.named_weeks("11주를 중간 발표로 바꿔 주세요", 15) == [11]
    assert revision.named_weeks("13~14주차를 배포 실습으로, 3주는 빼 주세요", 15) == [3, 13, 14]
    assert revision.named_weeks("13, 14주는 배포 실습으로 해 주세요", 15) == [13, 14]
    assert revision.named_weeks("12주도 배포 실습으로 바꿔 주세요", 15) == [12]
    assert revision.named_weeks("2회를 실습으로 바꿔 주세요", 4) == [2]
    assert revision.named_weeks("99주차는 없음", 15) == []
    # 기간은 주차 번호가 아니다
    for text in ("배포 실습을 2주로 늘려 주세요", "배포 실습을 2주 더 늘려 주세요", "실습을 3주간 해 주세요", "1주일 더 해 주세요",
                 "실습을 2주에 걸쳐 해 주세요", "발표를 3주 연속으로 해 주세요", "실습을 2회 더 넣어 주세요", "바꿔 주세요"):
        assert revision.named_weeks(text, 15) == [], text


def test_scope_keeps_only_named_weeks():
    changes = [(12, "배포 실습"), (13, "배포 실습"), (14, "배포 실습"), (15, "배포 실습")]
    assert revision.scope_changes("12주도 배포 실습으로 바꿔 주세요", 15, changes, "새 설명입니다") == ([(12, "배포 실습")], "")
    # 번호만 틀리게 답한 경우: 짚은 주차에 넣는다
    assert revision.scope_changes("11주를 중간 발표로 바꿔 주세요", 15, [(8, "중간 발표")], "") == ([(11, "중간 발표")], "")
    # 설명만 말했으면 계획서는 그대로
    assert revision.scope_changes("설명에 초보자도 가능하다고 넣어 주세요", 15, [(1, "초보자용 소개")], "고친 설명") == ([], "고친 설명")
    # 기간을 말한 요청은 번호로 좁히지 않는다 (AI가 고른 12주를 2주로 옮기면 안 된다)
    assert revision.scope_changes("배포 실습을 2주 더 늘려 주세요", 15, [(12, "배포 실습")], "") == ([(12, "배포 실습")], "")
    # 짚은 곳이 없으면 AI 제안 그대로 (개설자가 확인한다)
    assert revision.scope_changes("배포 실습을 2주로 늘려 주세요", 15, [(13, "배포 1"), (14, "배포 2")], "고친 설명") == (
        [(13, "배포 1"), (14, "배포 2")], "")  # '설명'을 말하지 않았으면 설명은 그대로
    assert revision.scope_changes("초보자도 들을 수 있다고 써 주세요", 15, [], "고친 설명") == ([], "고친 설명")


def test_proposal_is_scoped_to_named_week(visitor, monkeypatch):
    f = open_funding(visitor)
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: {"description": "지어낸 새 설명입니다.", "changes": [
        {"no": 11, "topic": "중간 발표"}, {"no": 12, "topic": "중간 발표 2"}]})
    d = visitor.post(f"/api/fundings/{f['id']}/revision-draft", json={"instruction": "11주를 중간 발표로 바꿔 주세요"}).json()
    assert d["changed"] == ["11주"] and d["description"] == f["description"]


# ---------- 목표 도달 시 자동 갱신과의 관계 ----------
def test_goal_update_builds_on_revised_plan(visitor, db):
    """개설자가 고친 계획서가 바탕이 되고, 결선 시나리오의 갱신(13~14주 배포 실습 확대 · 12명)은 그대로다."""
    llm = visitor.funding("LLM 앱 개발 실습")
    row = db.get(Funding, llm["id"])
    visitor.as_user(row.owner_id)
    detail = visitor.get(f"/api/fundings/{llm['id']}").json()
    body = body_of(detail)
    body["plan"][0] = {"topic": "수업 안내 · 개설자가 고친 첫 주"}
    assert visitor.client.patch(f"/api/fundings/{llm['id']}", json=body, headers=visitor._headers()).status_code == 200
    visitor.student()
    assert visitor.post(f"/api/fundings/{llm['id']}/applications").json()["funding"]["count"] == 20
    db.expire_all()
    plan_update.run(db, db.get(Funding, llm["id"]), use_ai=False)
    latest = plan_update.latest_syllabus(db, llm["id"])
    assert latest.source == "update" and latest.items[0]["topic"] == "수업 안내 · 개설자가 고친 첫 주"
    assert any(c["label"] == "13~14주" and "12명" in c["basis"] for c in latest.changes)
    assert revision.revised_at(db, llm["id"]) is not None
