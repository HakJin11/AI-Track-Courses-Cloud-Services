"""조회 메뉴: 개설강좌를 학과 · 학년 · 이수구분으로 조회 [스크린샷 01] [결정]"""
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Course, CourseOffering, User
from app.seed.seed import sync_course_categories, sync_reference


def rows(visitor, **params):
    return visitor.get("/api/lookup/courses", params=params).json()


def test_lists_offered_courses_with_site_columns(visitor):
    body = rows(visitor)
    assert body["total"] == len(body["items"]) > 0
    assert body["categories"] == ["교양필수", "교양선택", "균형교양", "전공필수", "전공선택"]
    ai = next(i for i in body["items"] if i["name"] == "인공지능프로그래밍")  # 펀딩 찾기의 '개설 강의'와 같은 과목
    assert (ai["category"], ai["category_short"], ai["section"], ai["professor"]) == ("전공선택", "전선", "101", "가상교수 A")
    assert ai["theory_practice"] == "2.0 / 1.0" and ai["capacity"] > 0
    names = [i["name"] for i in body["items"]]
    assert "모바일앱프로그래밍" not in names  # 이번 학기에 열리지 않은 과목은 나오지 않는다 (그래서 재개설 펀딩이 있다)


def test_every_category_has_courses(visitor):
    for category, short in [("교양필수", "교필"), ("교양선택", "교선"), ("균형교양", "균형"), ("전공필수", "전필"), ("전공선택", "전선")]:
        body = rows(visitor, category=category)
        assert body["total"] > 0, category
        assert {i["category_short"] for i in body["items"]} == {short}


def test_department_and_grade_filters_keep_liberal_arts(visitor):
    dept = next(d for d in visitor.session["departments"] if d["name"] == "소프트웨어전공")
    body = rows(visitor, department_id=dept["id"], grade=2)
    majors = [i for i in body["items"] if i["category"].startswith("전공")]
    assert {i["department"] for i in majors} == {"소프트웨어전공"} and {i["grade"] for i in majors} == {2}
    # 교양은 학과·학년 공통: 내 학과·내 학년으로 시작한 화면에서 이수구분만 바꿔도 빈 표가 되지 않는다
    for category in ("교양필수", "교양선택", "균형교양"):
        assert rows(visitor, department_id=dept["id"], grade=2, category=category)["total"] > 0, category
    assert rows(visitor, department_id=dept["id"], grade=3, category="교양필수")["total"] == 5


def test_unknown_category_is_rejected(visitor):
    assert visitor.get("/api/lookup/courses", params={"category": "없는구분"}).status_code == 400


def test_liberal_scope_shows_only_liberal_arts(visitor):
    body = rows(visitor, scope="liberal")
    assert body["categories"] == ["교양필수", "교양선택", "균형교양"]
    assert body["total"] > 0 and all(not i["category"].startswith("전공") for i in body["items"])


def test_existing_db_gets_new_category(visitor):
    with SessionLocal() as db:
        course = db.scalar(select(Course).where(Course.code == "GE106"))
        course.category = "교양선택"  # 균형교양을 넣기 전에 만들어진 DB
        db.commit()
        assert sync_course_categories(db) == 1
        assert db.scalar(select(Course.category).where(Course.code == "GE106")) == "균형교양"
        assert sync_course_categories(db) == 0


def test_liberal_arts_seed_covers_every_category(visitor):
    body = rows(visitor, scope="liberal")
    by = {}
    for i in body["items"]:
        by.setdefault(i["category"], []).append(i["name"])
    assert {k: len(v) for k, v in by.items()} == {"교양필수": 5, "교양선택": 5, "균형교양": 5}
    assert all(i["professor"].startswith("가상교수 ") for i in body["items"])  # 전부 가상 데이터


def test_existing_db_gets_new_courses_and_professors(visitor):
    with SessionLocal() as db:  # 과목·교수를 늘리기 전에 만들어진 DB를 흉내 낸다
        old = db.scalar(select(User).where(User.name == "가상교수 L", User.role == "professor"))
        taught = [o.id for o in db.scalars(select(CourseOffering).where(CourseOffering.professor_id == old.id))]
        course = db.scalar(select(Course).where(Course.code == "GE204"))
        for o in db.scalars(select(CourseOffering).where(CourseOffering.id.in_(taught))):
            if o.course_id == course.id:
                db.delete(o)
            else:
                o.professor_id = None
        db.flush()
        db.delete(course)
        db.delete(old)
        db.commit()

        assert sync_reference(db) == {"professors": 1, "courses": 1, "categories": 0}
        again = db.scalar(select(CourseOffering).join(Course).where(Course.code == "GE204"))
        assert again.professor.name == "가상교수 L" and again.course.embedding is None  # 임베딩은 서버가 뜰 때 채운다
        assert sync_reference(db) == {"professors": 0, "courses": 0, "categories": 0}  # 두 번 돌려도 그대로
