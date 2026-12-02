"""인원 집계 · 중복 차단 · 목표 도달 판정 · 취소 후 재집계 · 마감 [기획서 ② ④] — 필수 테스트"""
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import CLOSED, REACHED, RECRUITING, Application, DemandHistory, Funding, ReviewItem
from app.services import clock
from app.services import funding as fs

from .conftest import extra_students

LLM = "LLM 앱 개발 실습"
MOBILE = "모바일앱프로그래밍"
VIDEO = "생성형 AI 영상 제작"


def review_titles(visitor) -> dict[str, dict]:
    student = visitor.user_id
    items = visitor.as_user(visitor.account("admin")).get("/api/admin/review-items").json()["items"]
    visitor.as_user(student)
    return {i["title"]: i for i in items}


# ---------- 시드 숫자 ----------
def test_seed_numbers_match_spec(visitor):
    llm, mobile, video = visitor.funding(LLM), visitor.funding(MOBILE), visitor.funding(VIDEO)
    assert (llm["count"], llm["goal"], llm["kind"], llm["status_label"]) == (19, 20, "신설", "모집 중")
    assert (mobile["count"], mobile["goal"], mobile["kind"], mobile["status_label"]) == (24, 20, "재개설", "목표 도달")
    assert (video["count"], video["goal"], video["kind"], video["status_label"]) == (22, 20, "비교과", "목표 도달")
    assert llm["grades"] == "2~3학년" and llm["d_day"] == 12
    detail = visitor.get(f"/api/fundings/{llm['id']}").json()
    assert [p["name"] for p in detail["professors"]] == ["가상교수 A", "가상교수 B"]
    assert visitor.get(f"/api/fundings/{video['id']}").json()["professors"] == []


def test_goal_reached_seed_is_on_review_list(visitor):
    items = review_titles(visitor)
    assert set(items) == {MOBILE, VIDEO}  # 19/20 인 LLM 은 아직 없음
    assert items[MOBILE]["review_department"] == "소프트웨어전공"  # 전공 → 학과
    assert items[VIDEO]["review_department"] == "비교과 운영 부서"  # 비교과 → 운영 부서


# ---------- 목표 도달 판정 ----------
def test_apply_19_to_20_reaches_goal_and_registers_review(visitor):
    llm = visitor.funding(LLM)
    res = visitor.post(f"/api/fundings/{llm['id']}/applications")
    assert res.status_code == 201
    body = res.json()
    assert body["reached_now"] is True
    assert body["funding"]["count"] == 20
    assert body["funding"]["status"] == REACHED
    assert body["funding"]["applied"] is True
    items = review_titles(visitor)
    assert items[LLM]["count"] == 20 and items[LLM]["review_department"] == "소프트웨어전공"


def test_reaching_goal_twice_keeps_single_review_item(visitor, db):
    mobile = visitor.funding(MOBILE)
    res = visitor.post(f"/api/fundings/{mobile['id']}/applications")
    assert res.json()["funding"]["count"] == 25
    assert res.json()["reached_now"] is False  # 이미 목표 도달 상태
    assert len(db.scalars(select(ReviewItem).where(ReviewItem.funding_id == mobile["id"])).all()) == 1


# ---------- 1인 1표 · 중복 차단 ----------
def test_duplicate_application_is_blocked_by_server(visitor):
    llm = visitor.funding(LLM)
    assert visitor.post(f"/api/fundings/{llm['id']}/applications").status_code == 201
    again = visitor.post(f"/api/fundings/{llm['id']}/applications")
    assert again.status_code == 409
    assert "이미 신청" in again.json()["detail"]
    assert visitor.funding(LLM)["count"] == 20  # 인원은 그대로


def test_already_applied_account_cannot_vote_again(visitor):
    visitor.as_user(visitor.account(note="LLM 앱 개발 실습 신청함"))
    llm = visitor.funding(LLM)
    assert llm["applied"] is True and llm["can_apply"] is False
    assert visitor.post(f"/api/fundings/{llm['id']}/applications").status_code == 409
    assert visitor.funding(LLM)["count"] == 19


def test_unique_constraint_blocks_duplicate_rows_in_db(visitor, db):
    llm = visitor.funding(LLM)
    first = db.scalar(select(Application).where(Application.funding_id == llm["id"]))
    db.add(Application(session_id=visitor.sid, funding_id=llm["id"], student_id=first.student_id, created_at=clock.now()))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_one_student_can_apply_to_several_fundings(visitor):
    for title in (LLM, MOBILE, VIDEO):
        funding = visitor.funding(title)
        assert visitor.post(f"/api/fundings/{funding['id']}/applications").status_code == 201
    mine = visitor.get("/api/me/applications").json()
    assert mine["total"] == 3
    assert {i["title"] for i in mine["items"]} == {LLM, MOBILE, VIDEO}


def test_professor_and_admin_cannot_apply(visitor):
    llm = visitor.funding(LLM)
    for role in ("professor", "admin"):
        visitor.as_user(visitor.account(role))
        assert visitor.post(f"/api/fundings/{llm['id']}/applications").status_code == 403
    assert visitor.funding(LLM)["count"] == 19


# ---------- 취소 후 재집계 ----------
def test_cancel_after_goal_reverts_status_and_review_list(visitor):
    llm = visitor.funding(LLM)
    visitor.post(f"/api/fundings/{llm['id']}/applications")
    assert LLM in review_titles(visitor)
    res = visitor.delete(f"/api/fundings/{llm['id']}/applications/me")
    assert res.status_code == 200
    body = res.json()
    assert body["reverted"] is True
    assert body["funding"]["count"] == 19
    assert body["funding"]["status"] == RECRUITING
    assert LLM not in review_titles(visitor)
    # 취소한 뒤에는 다시 신청할 수 있다
    assert visitor.post(f"/api/fundings/{llm['id']}/applications").json()["funding"]["count"] == 20


def test_cancel_above_goal_keeps_reached(visitor):
    visitor.as_user(visitor.account(note="LLM 앱 개발 실습 개설자"))  # 모바일앱프로그래밍 신청자이기도 함
    mobile = visitor.funding(MOBILE)
    assert mobile["applied"] is True
    body = visitor.delete(f"/api/fundings/{mobile['id']}/applications/me").json()
    assert body["funding"]["count"] == 23 and body["funding"]["status"] == REACHED and body["reverted"] is False
    assert MOBILE in review_titles(visitor)


def test_cancel_without_application_is_404(visitor):
    llm = visitor.funding(LLM)
    assert visitor.delete(f"/api/fundings/{llm['id']}/applications/me").status_code == 404
    assert visitor.funding(LLM)["count"] == 19


def test_count_follows_each_apply_and_cancel(visitor, db):
    """서비스 함수로 여러 학생을 넣고 빼며 집계를 확인."""
    funding = db.scalar(select(Funding).where(Funding.session_id == visitor.sid, Funding.title == "클라우드컴퓨팅"))
    start = fs.count_applicants(db, funding.id)
    assert start == 8
    students = extra_students(db, visitor.sid, "클라우드컴퓨팅", 12)
    for i, student in enumerate(students, 1):
        fs.apply(db, visitor.sid, funding.id, student)
        assert fs.count_applicants(db, funding.id) == start + i
    db.refresh(funding)
    assert funding.status == REACHED and fs.count_applicants(db, funding.id) == 20
    fs.cancel(db, visitor.sid, funding.id, students[0])
    db.refresh(funding)
    assert funding.status == RECRUITING and fs.count_applicants(db, funding.id) == 19
    assert db.scalar(select(ReviewItem).where(ReviewItem.funding_id == funding.id)) is None


# ---------- 분포 (소수 집계 보호) ----------
def test_distribution_merges_small_groups(visitor):
    llm = visitor.funding(LLM)
    dist = visitor.admin().get(f"/api/fundings/{llm['id']}").json()["distribution"]  # 분포는 학교(관리자)가 본다
    grades = {g["label"]: g["count"] for g in dist["by_grade"]}
    assert grades == {"2학년": 9, "3학년": 8, "기타": None}  # 4학년 2명은 '기타', 3명 미만이라 인원을 적지 않는다
    assert fs.dist_label(dist["by_grade"][-1]) == "기타 3명 미만" and fs.dist_label(dist["by_grade"][0]) == "2학년 9명(47%)"
    assert visitor.student().post(f"/api/fundings/{llm['id']}/applications").status_code == 201
    after = visitor.admin().get(f"/api/fundings/{llm['id']}").json()["distribution"]
    second = next(g for g in after["by_grade"] if g["label"] == "2학년")
    assert (second["count"], second["percent"]) == (10, 50)  # 목업: 2학년 50%


def test_distribution_hidden_when_too_few(visitor):
    startup = visitor.funding("스타트업 창업 실습")
    dist = visitor.admin().get(f"/api/fundings/{startup['id']}").json()["distribution"]
    assert startup["count"] == 4
    assert dist["hidden"] is True and dist["by_department"] == [] and dist["by_grade"] == []


def test_distribution_is_not_sent_to_other_students(visitor):
    """학과·학년 분포는 개설자·교수·관리자만 본다. 다른 학생에게는 인원만 간다 [결정 11.30]."""
    llm = visitor.funding(LLM)
    url = f"/api/fundings/{llm['id']}"
    other = visitor.student().get(url).json()
    assert other["count"] == 19 and other["distribution"]["hidden"] is True and other["distribution"]["by_department"] == []
    owner = visitor.as_user(visitor.account("student", "LLM 앱 개발 실습 개설자")).get(url).json()
    assert owner["distribution"]["hidden"] is False and owner["distribution"]["by_department"]
    prof = visitor.as_user(visitor.account("professor")).get(url).json()
    assert prof["distribution"]["hidden"] is False
    applied = visitor.student().post(f"{url}/applications").json()["funding"]
    assert applied["count"] == 20 and applied["distribution"]["hidden"] is True


def test_history_departments_are_not_sent_to_other_students(visitor):
    """이전 학기 '주요 학과'도 분포다. 다른 학생에게는 인원·결과만 간다."""
    seen = 0
    for f in visitor.get("/api/fundings").json()["items"]:
        url = f"/api/fundings/{f['id']}"
        admin = visitor.admin().get(url).json()["history"]
        student = visitor.student().get(url).json()
        if not any(h["departments"] for h in admin) or student.get("is_owner"):
            continue
        seen += 1
        assert [h["count"] for h in student["history"]] == [h["count"] for h in admin]
        assert all(h["departments"] == [] for h in student["history"])
    assert seen >= 1  # 시드에 이전 학기 이력이 있는 펀딩이 있다


# ---------- 마감 ----------
def test_deadline_closes_recruiting_and_keeps_history(visitor, db, monkeypatch):
    llm = visitor.funding(LLM)
    visitor.as_user(visitor.account(note="LLM 앱 개발 실습 신청함"))
    real_today = clock.today()
    monkeypatch.setattr(clock, "today", lambda: real_today + timedelta(days=13))  # D-12 다음 날

    titles = {f["title"] for f in visitor.get("/api/fundings").json()["items"]}
    assert LLM not in titles  # 모집 목록에서 빠짐
    detail = visitor.get(f"/api/fundings/{llm['id']}").json()
    assert detail["status"] == CLOSED and detail["status_label"] == "모집 종료 (미달)"
    assert detail["can_apply"] is False and detail["can_cancel"] is False
    assert visitor.delete(f"/api/fundings/{llm['id']}/applications/me").status_code == 409  # 마감 후 취소 불가

    visitor.as_user(visitor.session["default_user_id"])
    assert visitor.post(f"/api/fundings/{llm['id']}/applications").status_code == 409  # 마감 후 신청 불가

    record = db.scalar(select(DemandHistory).where(DemandHistory.funding_id == llm["id"]))
    assert record.applicant_count == 19 and record.reached is False  # 미달도 학기별 인원·학과 보관
    assert record.dept_dist == {"소프트웨어전공": 12, "컴퓨터공학전공": 7}
    assert sum(record.grade_dist.values()) == 19


def test_last_day_is_still_open(visitor, monkeypatch):
    llm = visitor.funding(LLM)
    real_today = clock.today()
    monkeypatch.setattr(clock, "today", lambda: real_today + timedelta(days=12))  # 마감 당일
    assert visitor.funding(LLM)["d_day"] == 0
    assert visitor.post(f"/api/fundings/{llm['id']}/applications").status_code == 201


def test_closed_reached_funding_stays_on_review_list(visitor, monkeypatch):
    real_today = clock.today()
    monkeypatch.setattr(clock, "today", lambda: real_today + timedelta(days=60))
    visitor.get("/api/fundings")
    assert set(review_titles(visitor)) == {MOBILE, VIDEO}


# ---------- 신설·재개설·비교과 구분, 검토 부서 ----------
def test_classify_against_curriculum_and_offerings(db):
    assert fs.classify(db, "정규", "LLM 앱 개발 실습") == ("신설", None)  # 교육과정에 없음
    kind, course_id = fs.classify(db, "정규", "모바일앱 프로그래밍")  # 띄어쓰기 달라도 같은 과목
    assert kind == "재개설" and course_id is not None  # 교육과정에 있고 이번 개설 목록에 없음
    assert fs.classify(db, "정규", "인공지능프로그래밍")[0] == "개설 강의"  # 이미 개설됨
    assert fs.classify(db, "비교과", "생성형 AI 영상 제작") == ("비교과", None)


def test_review_department_by_type(visitor):
    speech = visitor.get(f"/api/fundings/{visitor.funding('발표와토론')['id']}").json()
    assert speech["kind"] == "재개설" and speech["review_department"] == "교양 담당 부서"  # 교양 → 교양 담당 부서
    video = visitor.get(f"/api/fundings/{visitor.funding(VIDEO)['id']}").json()
    assert video["review_department"] == "비교과 운영 부서"
