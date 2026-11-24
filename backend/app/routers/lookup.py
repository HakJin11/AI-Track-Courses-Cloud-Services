"""조회 메뉴: 수강신청 사이트의 개설강좌 조회 (학과 · 학년 · 이수구분) [스크린샷 01] [결정].

펀딩 찾기에서 '개설 강의'로 비교하는 것과 같은 가상 개설 목록을 보여 준다. 읽기 전용이다.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..deps import Ctx, get_ctx
from ..models import Course, CourseOffering, Semester
from ..seed import data as seed_data

router = APIRouter(prefix="/api/lookup", tags=["lookup"])

# 이수구분과 표에 쓰는 줄임말 (실제 사이트 표는 '교필'처럼 줄여 쓴다 [스크린샷 01])
CATEGORY_SHORT = {"교양필수": "교필", "교양선택": "교선", "균형교양": "균형", "전공필수": "전필", "전공선택": "전선"}
LIBERAL = ("교양필수", "교양선택", "균형교양")
PRACTICE = re.compile("실습|프로그래밍|캡스톤|편집|그래픽|애니메이션|엔진")


def _row(o: CourseOffering) -> dict:
    out = serializers.offering(o)
    c = o.course
    practice = 1 if c.credits >= 3 and PRACTICE.search(c.name) else 0  # 실습이 있는 과목은 1학점을 실습으로 (가상 값)
    out.update(
        {
            "offering_id": o.id,
            "category_short": CATEGORY_SHORT.get(c.category, c.category),
            "theory_practice": f"{c.credits - practice:.1f} / {practice:.1f}",
            "period": "",
            "class_type": "대면",
            "note": "",
        }
    )
    return out


@router.get("/courses")
def courses(
    department_id: int | None = None,
    grade: int | None = Query(default=None, ge=1, le=4),
    category: str | None = None,
    scope: str = Query(default="all", pattern="^(all|liberal)$"),
    ctx: Ctx = Depends(get_ctx),
    db: Session = Depends(get_db),
):
    """개설강좌 목록. 교양(교양필수·교양선택·균형교양)은 학과·학년 공통이라 학과·학년을 골라도 함께 나온다.

    (내 학과·내 학년으로 시작하는 화면에서 이수구분만 바꿔도 교양 과목이 빈 표가 되지 않게)
    """
    if category not in (None, "", *CATEGORY_SHORT):
        raise HTTPException(400, "이수구분을 다시 골라 주세요.")
    liberal = Course.category.in_(LIBERAL)
    semester = db.scalar(select(Semester).where(Semester.label == seed_data.SEM_SITE))
    stmt = select(CourseOffering).join(Course).order_by(Course.grade, Course.code, CourseOffering.section)
    if semester is not None:
        stmt = stmt.where(CourseOffering.semester_id == semester.id)
    if scope == "liberal":
        stmt = stmt.where(liberal)
    else:
        if department_id:
            stmt = stmt.where((Course.department_id == department_id) | liberal)
        if grade:
            stmt = stmt.where((Course.grade == grade) | liberal)
    if category:
        stmt = stmt.where(Course.category == category)
    items = [_row(o) for o in db.scalars(stmt).all()]
    categories = [c for c in CATEGORY_SHORT if scope == "all" or c in LIBERAL]
    return {"total": len(items), "items": items, "categories": categories, "semester": seed_data.SEM_SITE}
