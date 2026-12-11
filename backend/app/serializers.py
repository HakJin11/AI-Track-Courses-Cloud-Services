"""DB 행 → 화면용 JSON. 용어는 CLAUDE.md 용어표를 따른다."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CLOSED, RECRUITING, Application, Course, CourseOffering, Funding, FundingProfessor, Syllabus, User
from .services import clock, revision
from .services import funding as fs

# 유의 사항 [기획서 ③]
NOTICES = [
    "학점 인정·수강 대상·담당 교수는 학교가 정합니다.",
    "신청은 참여 의향을 알리는 것이며, 수강신청이 자동으로 되지 않습니다. 개설되면 실제로 수강할 의사가 있을 때만 신청해 주세요.",
    "서비스화 시에는 학교 계정으로 인증한 재학생만 신청·새 펀딩·의견 작성을 할 수 있습니다. 시연의 가상 계정은 인증을 마친 학생으로 봅니다.",
    "목표 인원에 도달하면 학기말에 담당 부서가 개설 여부를 검토합니다. 목표 도달이 개설 확정을 뜻하지는 않습니다.",
    "금전 결제는 없으며, 펀딩마다 한 번만 신청할 수 있습니다. 여러 펀딩에 신청할 수 있습니다.",
]


def account(user: User) -> dict:
    return {
        "id": user.id,
        "role": user.role,
        "name": user.name,
        "student_no": user.student_no,
        "department": user.department.name if user.department else None,
        "grade": user.grade,
        "max_credits": user.max_credits,
        "note": user.picker_note,
    }


def grade_label(lo: int, hi: int) -> str:
    if lo == 1 and hi == 4:
        return "전 학년"
    return f"{lo}학년" if lo == hi else f"{lo}~{hi}학년"


def funding_summary(f: Funding, count: int, user: User, applied_ids: set[int]) -> dict:
    d_day = (f.deadline - clock.today()).days if f.deadline else None
    return {
        "id": f.id,
        "title": f.title,
        "kind": f.kind,  # 신설 / 재개설 / 비교과
        "form": f.form,  # 정규 / 비교과
        "category": f.category,
        "department": f.department.name if f.department else None,
        "grades": grade_label(f.grade_min, f.grade_max),
        "grade_min": f.grade_min,
        "grade_max": f.grade_max,
        "goals": f.goals,
        "keywords": [k.strip() for k in f.keywords.split(",") if k.strip()],
        "count": count,
        "goal": f.goal_count,
        "deadline": f.deadline.isoformat() if f.deadline else None,
        "d_day": d_day,
        "status": f.status,
        "status_label": fs.STATUS_LABEL[f.status] + ("" if f.status != CLOSED else (" (목표 도달)" if f.reached_at else " (미달)")),
        "proposer_role": f.proposer_role,
        "applied": f.id in applied_ids,
        "is_owner": f.owner_id == user.id,
        "can_apply": user.role == "student" and f.status != CLOSED and f.id not in applied_ids,
        "can_cancel": f.status != CLOSED and f.id in applied_ids,
        "can_revise": f.owner_id == user.id and f.status == RECRUITING,  # 개설자는 모집 중에 설명·계획서를 고칠 수 있다 [결정 12.11]
    }


def applied_funding_ids(db: Session, session_id: str, user: User) -> set[int]:
    return set(
        db.scalars(
            select(Application.funding_id).where(
                Application.session_id == session_id, Application.student_id == user.id
            )
        )
    )


def syllabus(db: Session, f: Funding) -> dict | None:
    stmt = select(Syllabus).where(Syllabus.funding_id == f.id)
    if f.reached_at is None:  # 갱신본은 목표 달성 뒤의 것이다. 취소·기준 변경으로 미달이 되면 갱신 전 초안을 보여 준다
        stmt = stmt.where(Syllabus.source != "update")
    row = db.scalar(stmt.order_by(Syllabus.version.desc()))
    if row is None:
        return None
    return {
        "version": row.version,
        "format": "비교과 회차형" if f.form == "비교과" else "정규 15주",
        "unit": "회차" if f.form == "비교과" else "주",
        "items": row.items,
        "source": row.source,
        "note": row.note,
        "changes": row.changes or [],  # 목표 도달 뒤 갱신된 부분과 근거
        "disclaimer": "계획서는 초안입니다. 담당 교수와 학교가 확정합니다.",
    }


def _sees_distribution(f: Funding, user: User) -> bool:
    return user.role in ("admin", "professor") or f.owner_id == user.id


def _distribution_for(db: Session, f: Funding, user: User) -> dict:
    """학과·학년 분포는 개설자·교수·관리자에게만 준다. 다른 학생에게는 인원만 보인다 [결정 11.30] [설계: 개인정보]."""
    if _sees_distribution(f, user):
        return fs.distribution(db, f.id)
    return {"hidden": True, "by_department": [], "by_grade": [],
            "notice": "학과·학년 분포는 개설자·희망 교수 후보·학교(검토 부서)에만 전달됩니다."}


def funding_detail(db: Session, f: Funding, user: User, history: list[dict]) -> dict:
    applied = applied_funding_ids(db, f.session_id, user)
    count = fs.count_applicants(db, f.id)
    profs = db.scalars(
        select(User).join(FundingProfessor, FundingProfessor.professor_id == User.id)
        .where(FundingProfessor.funding_id == f.id).order_by(User.id)
    ).all()
    out = funding_summary(f, count, user, applied)
    out.update(
        {
            "description": f.description,
            "professors": [{"name": p.name, "field": p.field} for p in profs],
            "review_department": f.review_department.name,
            "recruit_semester": f.recruit_semester.label,
            "target_semester": f.target_semester.label,
            "start_date": f.start_date.isoformat() if f.start_date else None,
            "distribution": _distribution_for(db, f, user),
            "syllabus": syllabus(db, f),
            # 개설자가 설명·계획서를 고친 시각 (신청자가 바뀐 것을 알 수 있게) [결정 12.11]
            "revised_at": (lambda t: t.isoformat(timespec="minutes") if t else None)(revision.revised_at(db, f.id)),
            # 이전 학기의 학과 이름도 분포다: 개설자·교수·관리자에게만 준다 [결정 11.30] [설계: 개인정보]
            "history": history if _sees_distribution(f, user) else [{**h, "departments": []} for h in history],
            "notices": NOTICES,
        }
    )
    return out


def offering(o: CourseOffering) -> dict:
    c: Course = o.course
    return {
        "course_id": c.id,
        "code": c.code,
        "name": c.name,
        "department": c.department.name,
        "category": c.category,
        "grade": c.grade,
        "credits": c.credits,
        "goals": c.goals,
        "keywords": [k.strip() for k in c.keywords.split(",") if k.strip()],
        "section": o.section,
        "professor": o.professor.name if o.professor else None,
        "schedule": o.schedule,
        "capacity": o.capacity,
    }
