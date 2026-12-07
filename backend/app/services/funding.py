"""펀딩 서버 계산: 신설·재개설 구분, 검토 부서, 중복 제외 인원 집계, 목표 도달 판정, 신청·취소, 마감.

[기획서 ④ 서버 계산] 인원·판정은 전부 여기(서버)에서 하고 화면은 결과만 보여준다.
"""
import re
from datetime import date, timedelta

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
    FundingProfessor,
    ReviewItem,
    Semester,
    Setting,
    Syllabus,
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
            funding.plan_status = "pending"  # 목표 달성 → 메시지 요약을 반영한 계획서 갱신 대기 [기획서 ③]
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
    if etc >= MIN_GROUP:
        rows.append({"label": "기타", "count": etc, "percent": round(etc * 100 / total)})
    elif etc:  # 합쳐도 기준보다 적으면 숫자를 적지 않는다 (1~2명이 그대로 드러나지 않게)
        rows.append({"label": "기타", "count": None, "percent": None})
    return rows


def dist_label(row: dict) -> str:
    """분포 한 칸을 글로: '2학년 9명(47%)', 숫자를 가린 칸은 '기타 3명 미만'."""
    if row["count"] is None:
        return f"{row['label']} {MIN_GROUP}명 미만"
    return f"{row['label']} {row['count']}명({row['percent']}%)"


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
        "notice": f"{MIN_GROUP}명 미만인 학과·학년은 '기타'로 합쳐 표시하고, 합쳐도 {MIN_GROUP}명 미만이면 인원을 적지 않습니다.",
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

# ---------- 새 펀딩 개설 · 교수 주제 등록 [기획서 ③ 새 펀딩 개설] [기획서 ⑥ 교수 활용] ----------
def recruit_deadline(db: Session, session_id: str) -> date:
    """새 펀딩의 모집 마감일: 관리자 기준 설정 값 하나를 모두 따른다 (직전 학기 일괄 모집) [결정]"""
    value = db.scalar(select(Setting.value).where(Setting.session_id == session_id, Setting.key == "recruit_deadline"))
    if value:
        return date.fromisoformat(value)
    return clock.today() + timedelta(days=seed_data.RECRUIT_DAYS)


def create_funding(db: Session, session_id: str, user: User, data: dict) -> Funding:
    """게시. 서버가 신설·재개설·비교과를 구분하고 검토 부서·목표 인원·마감일을 정한다.

    data: title, description, goals, keywords(list), form, category, department_id, grade_min, grade_max,
          plan(list of {no, topic}), professor_ids(list), plan_source
    """
    from . import ai_client  # 순환 참조 피하기
    from ..seed.seed import funding_text

    if user.role not in ("student", "professor"):
        raise FundingError(403, "펀딩은 학생·교수 계정만 열 수 있습니다.")
    close_expired(db, session_id)
    form, category = data["form"], data.get("category")
    title = " ".join(data["title"].split())
    if form == "비교과":
        category, department_id = None, None
    else:
        department_id = data.get("department_id") if category == "전공" else None
        if category not in ("전공", "교양"):
            raise FundingError(400, "정규 강의는 이수구분(전공·교양)을 골라 주세요.")
        if category == "전공" and not department_id:
            raise FundingError(400, "전공 강의는 관련 학과를 골라 주세요.")
    if not (1 <= data["grade_min"] <= data["grade_max"] <= 4):
        raise FundingError(400, "권장 학년을 다시 확인해 주세요.")
    expected = 15 if form != "비교과" else None
    plan = [{"no": i, "topic": str(p["topic"]).strip()[:60]} for i, p in enumerate(data["plan"], 1) if str(p.get("topic", "")).strip()]
    if (expected and len(plan) != expected) or not (2 <= len(plan) <= 15):
        raise FundingError(400, "계획서는 정규 15주, 비교과는 2~15회로 채워 주세요.")

    kind, course_id = classify(db, form, title)
    if kind == "개설 강의":
        raise FundingError(409, f"'{title}'은(는) 이번 학기에 이미 개설된 강의입니다. 펀딩을 열지 않고 수강신청 기간에 수강신청 메뉴에서 신청할 수 있습니다.")
    same = db.scalars(select(Funding).where(Funding.session_id == session_id, Funding.status != CLOSED)).all()
    if any(norm_name(f.title) == norm_name(title) for f in same):
        raise FundingError(409, f"'{title}' 펀딩이 이미 모집 중입니다. 새로 열지 않고 그 펀딩에 신청해 주세요.")

    sems = {s.label: s.id for s in db.scalars(select(Semester))}
    funding = Funding(
        session_id=session_id, title=title, description=data["description"].strip(), goals=data["goals"].strip(),
        # 키워드 하나는 20자까지, 합쳐서 200자까지 (PostgreSQL 은 열 길이를 넘으면 오류를 낸다) [설계: 배포 대비]
        keywords=", ".join(" ".join(k.split())[:20] for k in data["keywords"] if k.strip())[:200], form=form, category=category,
        kind=kind, course_id=course_id, department_id=department_id,
        review_department_id=review_department_id(db, form, category, department_id),
        grade_min=data["grade_min"], grade_max=data["grade_max"], owner_id=user.id,
        proposer_role="professor" if user.role == "professor" else "student",
        recruit_semester_id=sems[seed_data.SEM_RECRUIT], target_semester_id=sems[seed_data.SEM_TARGET],
        goal_count=goal_for(db, session_id, form), start_date=clock.today(),
        deadline=max(recruit_deadline(db, session_id), clock.today()),
    )
    try:  # 펀딩은 게시할 때 벡터화한다 [기획서 ④]. 실패해도 게시는 되고 나중에 채운다.
        funding.embedding = ai_client.to_blob(ai_client.embed([funding_text(funding)])[0])
    except ai_client.AIUnavailable:
        funding.embedding = None
    db.add(funding)
    db.flush()

    professor_ids = list(dict.fromkeys(data.get("professor_ids") or []))
    if user.role == "professor" and user.id not in professor_ids:
        professor_ids.insert(0, user.id)  # 교수 제안은 본인이 희망 교수
    valid = set(db.scalars(select(User.id).where(User.role == "professor", User.id.in_(professor_ids)))) if professor_ids else set()
    for pid in professor_ids:
        if pid in valid:
            db.add(FundingProfessor(session_id=session_id, funding_id=funding.id, professor_id=pid))
    db.add(Syllabus(session_id=session_id, funding_id=funding.id, version=1, items=plan,
                    source=data.get("plan_source") or "owner", created_at=clock.now()))
    if user.role == "student":  # 개설자도 1표로 센다 [결정]
        db.add(Application(session_id=session_id, funding_id=funding.id, student_id=user.id, created_at=clock.now()))
    db.flush()
    refresh_status(db, funding)
    db.commit()
    return funding


def apply_goal_settings(db: Session, session_id: str) -> int:
    """관리자가 목표 인원을 바꾸면 모집 중 펀딩에 바로 적용하고 다시 판정한다 [결정]"""
    changed = 0
    for funding in db.scalars(select(Funding).where(Funding.session_id == session_id, Funding.status != CLOSED)):
        goal = goal_for(db, session_id, funding.form)
        if funding.goal_count != goal:
            funding.goal_count = goal
            changed += 1
        refresh_status(db, funding)
    db.flush()
    return changed
