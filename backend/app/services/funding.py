"""펀딩 서버 계산: 신설·재개설 구분, 검토 부서, 중복 제외 인원 집계, 목표 도달 판정, 신청·취소, 마감.

[기획서 ④ 서버 계산] 인원·판정은 전부 여기(서버)에서 하고 화면은 결과만 보여준다.
"""
import re
from datetime import date

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import (
    CLOSED,
    REACHED,
    RECRUITING,
    Application,
    Course,
    CourseOffering,
    DemandHistory,
    Department,
    Funding,
    ReviewItem,
    Semester,
    Setting,
    User,
)
from ..seed import data as seed_data
from . import clock

MIN_GROUP = 3  # 이보다 적은 학과·학년 칸은 '기타'로 합친다 (개인 특정 방지) [설계: 개인정보]
MIN_TOTAL = 5  # 전체 신청이 이보다 적으면 분포를 보여주지 않는다

STATUS_LABEL = {RECRUITING: "모집 중", REACHED: "목표 도달", CLOSED: "모집 종료"}


class FundingError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


# ---------- 기준 설정 ----------
def get_setting(db: Session, session_id: str, key: str) -> str:
    value = db.scalar(select(Setting.value).where(Setting.session_id == session_id, Setting.key == key))
    return value if value is not None else seed_data.DEFAULT_SETTINGS[key]


def goal_for(db: Session, session_id: str, form: str) -> int:
    return int(get_setting(db, session_id, "goal_extra" if form == "비교과" else "goal_regular"))


# ---------- 신설·재개설·비교과 구분 ----------
def norm_name(name: str) -> str:
    return re.sub(r"[\s·\-_/]+", "", name).lower()


def site_semester_id(db: Session) -> int:
    return db.scalar(select(Semester.id).where(Semester.label == seed_data.SEM_SITE))


def offered_course_ids(db: Session) -> set[int]:
    """현재 수강신청 사이트 개설 목록에 있는 과목"""
    sem = site_semester_id(db)
    return set(db.scalars(select(CourseOffering.course_id).where(CourseOffering.semester_id == sem)))


def classify(db: Session, form: str, title: str) -> tuple[str, int | None]:
    """교육과정·학기 개설 목록과 대조해 구분한다 [기획서 ④].

    비교과 → '비교과' / 교육과정에 없는 과목 → '신설' /
    교육과정에 있지만 개설 목록에 없음 → '재개설' / 이미 개설됨 → '개설 강의'(펀딩 대상 아님)
    """
    if form == "비교과":
        return "비교과", None
    target = norm_name(title)
    course = next((c for c in db.scalars(select(Course)) if norm_name(c.name) == target), None)
    if course is None:
        return "신설", None
    if course.id in offered_course_ids(db):
        return "개설 강의", course.id
    return "재개설", course.id


def review_department_id(db: Session, form: str, category: str | None, department_id: int | None) -> int:
    """검토 부서: 전공 → 학과 / 교양 → 교양 담당 부서 / 비교과 → 운영 부서 [기획서 ③]"""
    if form == "비교과":
        return db.scalar(select(Department.id).where(Department.kind == "extra"))
    if category == "교양":
        return db.scalar(select(Department.id).where(Department.kind == "liberal"))
    if department_id is None:
        raise FundingError(400, "전공 펀딩은 관련 학과가 필요합니다.")
    return department_id


# ---------- 인원 집계·목표 판정 ----------
def count_applicants(db: Session, funding_id: int) -> int:
    """신청 인원. (펀딩, 학생) 유니크 제약이 있어 한 사람은 한 번만 세어진다."""
    return db.scalar(select(func.count(Application.id)).where(Application.funding_id == funding_id)) or 0


def counts_for(db: Session, funding_ids: list[int]) -> dict[int, int]:
    if not funding_ids:
        return {}
    rows = db.execute(
        select(Application.funding_id, func.count(Application.id))
        .where(Application.funding_id.in_(funding_ids))
        .group_by(Application.funding_id)
    ).all()
    counts = {fid: 0 for fid in funding_ids}
    counts.update({fid: n for fid, n in rows})
    return counts


def refresh_status(db: Session, funding: Funding) -> int:
    """인원을 다시 세어 목표 도달 여부와 관리자 검토 목록을 맞춘다. 마감된 펀딩은 건드리지 않는다."""
    count = count_applicants(db, funding.id)
    if funding.status == CLOSED:
        return count
    item = db.scalar(select(ReviewItem).where(ReviewItem.funding_id == funding.id))
    if count >= funding.goal_count:
        if funding.status != REACHED:
            funding.status = REACHED
            funding.reached_at = clock.now()
        if item is None:  # 목표 도달 건은 검토 목록에 자동 등록 [기획서 ③]
            db.add(
                ReviewItem(
                    session_id=funding.session_id,
                    funding_id=funding.id,
                    department_id=funding.review_department_id,
                    registered_at=clock.now(),
                )
            )
    else:
        if funding.status == REACHED:  # 취소로 미달이 되면 되돌린다 [결정]
            funding.status = RECRUITING
            funding.reached_at = None
        if item is not None:
            db.delete(item)
    db.flush()
    return count


def _raw_distribution(db: Session, funding_id: int) -> tuple[dict[str, int], dict[str, int]]:
    rows = db.execute(
        select(Department.name, User.grade)
        .select_from(Application)
        .join(User, User.id == Application.student_id)
        .join(Department, Department.id == User.department_id)
        .where(Application.funding_id == funding_id)
    ).all()
    by_dept: dict[str, int] = {}
    by_grade: dict[str, int] = {}
    for dept, grade in rows:
        by_dept[dept] = by_dept.get(dept, 0) + 1
        by_grade[str(grade)] = by_grade.get(str(grade), 0) + 1
    return by_dept, by_grade


def _mask(groups: dict[str, int], total: int, suffix: str = "") -> list[dict]:
    shown = [(k, n) for k, n in groups.items() if n >= MIN_GROUP]
    etc = sum(n for n in groups.values() if n < MIN_GROUP)
    shown.sort(key=lambda kv: (-kv[1], kv[0]))
    rows = [{"label": f"{k}{suffix}", "count": n, "percent": round(n * 100 / total)} for k, n in shown]
    if etc:
        rows.append({"label": "기타", "count": etc, "percent": round(etc * 100 / total)})
    return rows


def distribution(db: Session, funding_id: int) -> dict:
    """화면에 보여줄 학과·학년 분포. 소수 집계는 개인이 특정되지 않게 가린다."""
    by_dept, by_grade = _raw_distribution(db, funding_id)
    total = sum(by_dept.values())
    if total < MIN_TOTAL:
        return {
            "hidden": True,
            "notice": f"신청 인원이 {MIN_TOTAL}명 미만이면 개인 정보 보호를 위해 분포를 표시하지 않습니다.",
            "by_department": [],
            "by_grade": [],
        }
    return {
        "hidden": False,
        "notice": f"{MIN_GROUP}명 미만인 학과·학년은 '기타'로 합쳐 표시합니다.",
        "by_department": _mask(by_dept, total),
        "by_grade": _mask(by_grade, total, "학년"),
    }


# ---------- 마감 ----------
def close_funding(db: Session, funding: Funding) -> None:
    """모집 종료. 미달이어도 학기별 신청 인원·학과를 보관한다 [기획서 ② 미달 처리]"""
    if funding.status == CLOSED:
        return
    count = count_applicants(db, funding.id)
    by_dept, by_grade = _raw_distribution(db, funding.id)
    db.add(
        DemandHistory(
            session_id=funding.session_id,
            funding_id=funding.id,
            title=funding.title,
            course_id=funding.course_id,
            semester_id=funding.recruit_semester_id,
            applicant_count=count,
            goal_count=funding.goal_count,
            reached=count >= funding.goal_count,
            dept_dist=by_dept,
            grade_dist=by_grade,
            embedding=funding.embedding,
            seed_key=funding.seed_key,
        )
    )
    funding.status = CLOSED
    funding.closed_at = clock.now()
    db.flush()


def close_expired(db: Session, session_id: str, today: date | None = None) -> int:
    """마감일이 지난 펀딩을 모집 종료로 바꾼다. 목록·상세·신청 요청 때마다 먼저 부른다."""
    today = today or clock.today()
    expired = db.scalars(
        select(Funding).where(
            Funding.session_id == session_id, Funding.status != CLOSED, Funding.deadline < today
        )
    ).all()
    for funding in expired:
        close_funding(db, funding)
    if expired:
        db.commit()  # 뒤이은 요청이 오류로 끝나도 마감 처리는 남긴다
    return len(expired)


# ---------- 신청·취소 ----------
def _locked_funding(db: Session, session_id: str, funding_id: int) -> Funding:
    funding = db.scalar(
        select(Funding).where(Funding.id == funding_id, Funding.session_id == session_id).with_for_update()
    )
    if funding is None:
        raise FundingError(404, "펀딩을 찾을 수 없습니다.")
    return funding


def apply(db: Session, session_id: str, funding_id: int, user: User) -> Funding:
    """신청: 펀딩별 1인 1표, 중복은 서버에서 차단 [기획서 ② ④]"""
    if user.role != "student":
        raise FundingError(403, "신청은 학생 계정만 할 수 있습니다.")
    close_expired(db, session_id)
    funding = _locked_funding(db, session_id, funding_id)
    if funding.status == CLOSED:
        raise FundingError(409, "모집이 종료된 펀딩입니다.")
    already = db.scalar(
        select(Application.id).where(Application.funding_id == funding.id, Application.student_id == user.id)
    )
    if already:
        raise FundingError(409, "이미 신청한 펀딩입니다. 펀딩별로 한 번만 신청할 수 있습니다.")
    db.add(Application(session_id=session_id, funding_id=funding.id, student_id=user.id, created_at=clock.now()))
    try:
        db.flush()
    except IntegrityError:  # 동시에 두 번 눌러도 DB 유니크 제약이 막는다
        db.rollback()
        raise FundingError(409, "이미 신청한 펀딩입니다. 펀딩별로 한 번만 신청할 수 있습니다.") from None
    refresh_status(db, funding)
    db.commit()
    return funding


def cancel(db: Session, session_id: str, funding_id: int, user: User) -> Funding:
    """신청 취소: 모집 중(마감 전)에만. 취소 즉시 재집계하고 미달이면 상태·검토 목록을 되돌린다 [결정]"""
    close_expired(db, session_id)
    funding = _locked_funding(db, session_id, funding_id)
    if funding.status == CLOSED:
        raise FundingError(409, "모집이 종료된 펀딩은 신청을 취소할 수 없습니다.")
    result = db.execute(
        delete(Application).where(Application.funding_id == funding.id, Application.student_id == user.id)
    )
    if result.rowcount == 0:
        raise FundingError(404, "신청한 내역이 없습니다.")
    refresh_status(db, funding)
    db.commit()
    return funding
