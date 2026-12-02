"""같은 수요 묶음: 표현이 달라도 학습 목표가 같은 펀딩을 묶어 중복 제외 인원을 센다 [기획서 ① ② ④]"""
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import select

from app.models import Application, Funding

LLM = "LLM 앱 개발 실습"
DUP = "대화형 AI 챗봇 앱 만들기"


def open_duplicate(visitor) -> int:
    """LLM 앱 개발 실습과 학습 목표가 같은 펀딩을 다른 말로 하나 더 연다."""
    owner = visitor.account("student", "아직 신청한 펀딩 없음")
    dept = next(d for d in visitor.session["departments"] if d["name"] == "소프트웨어전공")
    res = visitor.as_user(owner).post("/api/fundings", json={
        "keywords": ["LLM", "챗봇", "앱 개발"], "form": "정규", "category": "전공", "department_id": dept["id"],
        "grade_min": 2, "grade_max": 3, "title": DUP, "description": "대화형 AI 챗봇을 앱으로 개발해 본다.",
        "goals": "LLM으로 챗봇 앱을 개발하고 배포한다.", "plan": [{"topic": f"{i}주차 내용"} for i in range(1, 16)],
        "professor_ids": [], "plan_source": "template", "confirm": True,
    })
    assert res.status_code == 201, res.text
    return res.json()["funding"]["id"]


def applicants(db, sid, title) -> set[int]:
    fid = db.scalar(select(Funding.id).where(Funding.session_id == sid, Funding.title == title))
    return set(db.scalars(select(Application.student_id).where(Application.funding_id == fid)))


def groups(visitor):
    return visitor.admin().get("/api/admin/demand-groups").json()


def group_with(visitor, title):
    """그 펀딩이 들어 있는 묶음 (없으면 None)."""
    return next((g for g in groups(visitor)["groups"] if any(m["title"] == title for m in g["members"])), None)


def test_seed_has_one_same_demand_pair(visitor, ai_on):
    """시드: '포트폴리오 웹 제작 특강'(17명)과 같은 목표를 다른 말로 연 펀딩(6명) → 중복 2명을 빼고 21명."""
    body = groups(visitor)
    assert body["total"] == 1  # 나머지 펀딩은 서로 다른 수요다
    g = body["groups"][0]
    assert {m["title"]: m["count"] for m in g["members"]} == {"포트폴리오 웹 제작 특강": 17, "취업용 포트폴리오 사이트 만들기": 6}
    assert (g["summed"], g["overlap"], g["total"], g["goal"]) == (23, 2, 21, 20)
    assert g["reached"] is True and g["any_member_reached"] is False  # 따로는 미달, 합치면 목표 도달


def test_similar_fundings_are_grouped_and_counted_once(visitor, ai_on, db):
    dup_id = open_duplicate(visitor)
    overlap_user = visitor.account("student", "LLM 앱 개발 실습 신청함")  # LLM 쪽에도 이미 신청한 학생
    fresh_user = visitor.account("student", "생성형 AI 영상 제작 신청함")  # LLM 쪽에는 없는 학생
    for uid in (overlap_user, fresh_user):
        assert visitor.as_user(uid).post(f"/api/fundings/{dup_id}/applications").status_code == 201

    g = group_with(visitor, LLM)
    assert {m["title"] for m in g["members"]} == {LLM, DUP}
    a, b = applicants(db, visitor.sid, LLM), applicants(db, visitor.sid, DUP)
    assert (len(a), len(b)) == (19, 3)
    assert g["summed"] == 22 and g["overlap"] == len(a & b) == 1
    assert g["total"] == len(a | b) == 21  # 두 곳에 신청한 학생은 한 명으로 센다
    # 따로 보면 둘 다 목표 미달이지만, 합치면 목표(20명)를 넘는다
    assert all(m["count"] < m["goal"] for m in g["members"])
    assert g["goal"] == 20 and g["reached"] is True and g["any_member_reached"] is False
    # 묶음은 참고 자료다: 펀딩별 판정과 검토 목록은 그대로
    titles = [i["title"] for i in visitor.admin().get("/api/admin/review-items").json()["items"]]
    assert LLM not in titles and DUP not in titles


def test_group_threshold_is_an_admin_setting(visitor, ai_on):
    open_duplicate(visitor)
    assert group_with(visitor, LLM) is not None
    s = visitor.admin().get("/api/admin/settings").json()
    assert s["group_threshold"] == 0.75
    body = {"goal_regular": s["goal_regular"], "goal_extra": s["goal_extra"], "similarity_threshold": s["similarity_threshold"],
            "recruit_deadline": s["recruit_deadline"], "group_threshold": 0.99}
    assert visitor.admin().put("/api/admin/settings", json=body).json()["group_threshold"] == 0.99
    assert group_with(visitor, LLM) is None  # 기준을 올리면 묶이지 않는다 (가짜 임베딩에서는 낱말이 완전히 같은 시드 쌍만 남는다)
    # 기준을 보내지 않는 저장(예전 화면)은 값을 그대로 둔다
    del body["group_threshold"]
    assert visitor.admin().put("/api/admin/settings", json=body).json()["group_threshold"] == 0.99


def test_groups_are_per_visitor_and_admin_only(make_visitor, ai_on):
    a, b = make_visitor(), make_visitor()
    open_duplicate(a)
    assert group_with(a, LLM) is not None and group_with(b, LLM) is None
    assert a.student().get("/api/admin/demand-groups").status_code == 403


def test_closed_funding_stays_in_the_group(visitor, ai_on, db):
    """검토는 모집 종료 뒤에 하므로, 모집이 끝나도 묶음과 합계는 그대로 남는다 [결정 12.3]."""
    dup_id = open_duplicate(visitor)
    before = group_with(visitor, LLM)
    assert before is not None
    funding = db.get(Funding, dup_id)
    funding.status = "closed"
    db.commit()
    after = group_with(visitor, LLM)
    assert after is not None and after["total"] == before["total"]
    assert {m["title"]: m["status_label"] for m in after["members"]} == {LLM: "모집 중", DUP: "모집 종료 (미달)"}


def test_without_embeddings_nothing_is_guessed(visitor, db):
    """AI가 꺼져 임베딩이 없으면 유사도로는 묶지 않고, 비교하지 못한 수를 알려 준다."""
    open_duplicate(visitor)
    body = groups(visitor)
    assert body["groups"] == [] and body["not_compared"] >= 1


def test_excel_has_group_sheet(visitor, ai_on):
    open_duplicate(visitor)
    wb = load_workbook(BytesIO(visitor.admin().get("/api/admin/export.xlsx").content))
    ws = wb["같은 수요 묶음"]
    rows = [[c.value for c in r] for r in ws.iter_rows()]
    assert rows[0][:5] == ["묶음", "펀딩명", "유형", "신청 인원", "묶음 합계(중복 제외)"]
    mine = [r for r in rows[1:] if r[1] in (LLM, DUP)]
    assert {r[1] for r in mine} == {LLM, DUP} and len({r[0] for r in mine}) == 1  # 같은 묶음 번호
    assert {r[4] for r in mine} == {20} and {r[6] for r in mine} == {"합치면 목표 도달"}
    assert {r[1] for r in rows[1:]} == {LLM, DUP, "포트폴리오 웹 제작 특강", "취업용 포트폴리오 사이트 만들기"}
    preview = visitor.admin().get("/api/admin/export/preview").json()
    assert len(preview["group_rows"]) == 4
