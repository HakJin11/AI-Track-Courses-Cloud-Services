"""시드 넣기.

공용 데이터(학과·계정·학기·과목·개설 강의)는 한 번, 펀딩 등 방문자별 데이터는 '템플릿 세션'에 넣는다.
방문자 세션은 services/demo.py 가 템플릿을 복사해서 만든다.

    python -m app.seed.seed          # 비어 있으면 시드
    python -m app.seed.seed --reset  # 전부 지우고 다시 시드
"""
import sys
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config
from ..db import Base, SessionLocal, engine
from ..models import (
    TEMPLATE_SESSION,
    Application,
    Course,
    CourseOffering,
    DemandHistory,
    Department,
    Funding,
    FundingProfessor,
    Message,
    Semester,
    Setting,
    Syllabus,
    User,
)
from ..services import ai_client, clock, moderation, plan_update, topics
from ..services import funding as funding_service
from . import data


def seed_reference(db: Session) -> bool:
    """학과·계정·학기·과목·개설 강의. 이미 있으면 건너뛴다."""
    if db.scalar(select(func.count(Department.id))):
        return False
    depts = {name: Department(name=name, kind=kind) for name, kind in data.DEPARTMENTS}
    db.add_all(depts.values())
    sems = {label: Semester(label=label, order=i) for i, label in enumerate(data.SEMESTERS, 1)}
    db.add_all(sems.values())
    db.flush()

    picker = dict(data.PICKER_STUDENTS)
    n = 0
    for dept, by_grade in data.STUDENT_COUNTS.items():
        for grade, size in by_grade.items():
            for idx in range(size):
                n += 1
                note = picker.get((dept, grade, idx))
                db.add(
                    User(
                        role="student",
                        name=f"가상학생{n:02d}",
                        student_no=f"V{data.ENTRY_YEAR[grade]}{n:04d}",  # 실제 학번과 겹치지 않는 형식
                        department_id=depts[dept].id,
                        grade=grade,
                        max_credits=6,
                        in_picker=note is not None,
                        picker_note=note,
                    )
                )
    profs = {}
    for name, dept, field in data.PROFESSORS:
        is_picker = name == data.PICKER_PROFESSOR[0]
        profs[name] = User(
            role="professor",
            name=name,
            department_id=depts[dept].id,
            field=field,
            in_picker=is_picker,
            picker_note=data.PICKER_PROFESSOR[1] if is_picker else None,
        )
    db.add_all(profs.values())
    db.add(User(role="admin", name=data.ADMIN[0], in_picker=True, picker_note=data.ADMIN[1]))
    db.flush()

    _add_courses(db, set())
    db.commit()
    return True


def _add_courses(db: Session, existing: set[str]) -> int:
    """시드의 과목 중 DB에 없는 것(코드 기준)과 그 개설 강의를 넣는다."""
    depts = {d.name: d.id for d in db.scalars(select(Department)).all()}
    profs = {u.name: u.id for u in db.scalars(select(User).where(User.role == "professor")).all()}
    site = db.scalar(select(Semester).where(Semester.label == data.SEM_SITE))
    added = 0
    for i, (code, name, dept, category, grade, credits, goals, keywords, offered, prof) in enumerate(data.COURSES):
        if code in existing:
            continue
        course = Course(
            code=code, name=name, department_id=depts[dept], category=category,
            grade=grade, credits=credits, goals=goals, keywords=keywords,
        )
        db.add(course)
        db.flush()
        added += 1
        if offered:
            db.add(
                CourseOffering(
                    course_id=course.id, semester_id=site.id, section="101",
                    professor_id=profs[prof] if prof else None,
                    schedule=data.OFFERING_SCHEDULES[i % len(data.OFFERING_SCHEDULES)],
                    capacity=30 + (i % 3) * 5,
                )
            )
    return added


def _student_map(db: Session) -> dict[tuple[str, int, int], User]:
    """(학과, 학년, 순번) → 학생. 시드에서 넣은 순서(id 순)가 순번이다."""
    names = {d.id: d.name for d in db.scalars(select(Department))}
    out, counter = {}, {}
    for user in db.scalars(select(User).where(User.role == "student").order_by(User.id)):
        key = (names[user.department_id], user.grade)
        idx = counter.get(key, 0)
        counter[key] = idx + 1
        out[(key[0], key[1], idx)] = user
    return out


def seed_template(db: Session) -> bool:
    """펀딩·신청·계획서·이력을 템플릿 세션에 넣는다. 이미 있으면 건너뛴다."""
    if db.scalar(select(func.count(Funding.id)).where(Funding.session_id == TEMPLATE_SESSION)):
        return False
    sid = TEMPLATE_SESSION
    depts = {d.name: d for d in db.scalars(select(Department))}
    sems = {s.label: s for s in db.scalars(select(Semester))}
    profs = {u.name: u for u in db.scalars(select(User).where(User.role == "professor"))}
    courses = {c.code: c for c in db.scalars(select(Course))}
    students = _student_map(db)
    now = clock.now()

    for key, value in {**data.DEFAULT_SETTINGS, **config.THRESHOLD_OVERRIDES}.items():  # 모델별 기준값 [설계]
        db.add(Setting(session_id=sid, key=key, value=value))
    db.flush()

    for order, spec in enumerate(data.FUNDINGS):
        kind, course_id = funding_service.classify(db, spec["form"], spec["title"])
        assert kind != "개설 강의", f"{spec['title']}: 이미 개설된 과목은 펀딩 시드로 쓸 수 없음"
        dept_id = depts[spec["department"]].id if spec["department"] else None
        funding = Funding(
            session_id=sid, seed_key=spec["key"], title=spec["title"], description=spec["description"],
            goals=spec["goals"], keywords=spec["keywords"], form=spec["form"], category=spec["category"],
            kind=kind, course_id=course_id, department_id=dept_id,
            review_department_id=funding_service.review_department_id(db, spec["form"], spec["category"], dept_id),
            grade_min=spec["grades"][0], grade_max=spec["grades"][1],
            owner_id=students[spec["owner"]].id, proposer_role="student",
            recruit_semester_id=sems[data.SEM_RECRUIT].id, target_semester_id=sems[data.SEM_TARGET].id,
            goal_count=funding_service.goal_for(db, sid, spec["form"]),
            deadline_offset=spec["deadline_offset"],
        )
        db.add(funding)
        db.flush()
        for name in spec["professors"]:
            db.add(FundingProfessor(session_id=sid, funding_id=funding.id, professor_id=profs[name].id))
        minute = 0
        for dept, grade, start, size in spec["applicants"]:
            for idx in range(start, start + size):
                minute += 37
                db.add(
                    Application(
                        session_id=sid, funding_id=funding.id, student_id=students[(dept, grade, idx)].id,
                        created_at=now - timedelta(days=3, minutes=minute + order),
                    )
                )
        db.add(Syllabus(session_id=sid, funding_id=funding.id, version=1, items=spec["plan"], source="seed", created_at=now))
        db.flush()
        funding_service.refresh_status(db, funding)  # 24/20·22/20 은 목표 도달 + 검토 목록 등록 상태로 시작

    # 표현 점검 사전 + 의견 메시지 + (이미 목표 도달한 펀딩의) 주제 요약·계획서 갱신본
    moderation.seed_dictionary(db, sid)
    db.flush()
    by_key = {f.seed_key: f for f in db.scalars(select(Funding).where(Funding.session_id == sid))}
    for key, rows in data.MESSAGES.items():
        for i, (dept, grade, idx, body) in enumerate(rows):
            db.add(
                Message(
                    session_id=sid, funding_id=by_key[key].id, sender_id=students[(dept, grade, idx)].id,
                    body=body, status="sent", created_at=now - timedelta(days=2, minutes=11 * i),
                )
            )
    db.flush()
    for key, edits in data.PLAN_UPDATES.items():
        funding = by_key[key]
        summary = topics.summarize(db, funding, use_ai=False)  # 언급 인원은 서버가 메시지에서 센다
        counts = {t["topic"]: t["count"] for t in summary.topics}
        base = plan_update.base_syllabus(db, funding.id)
        items = [dict(it) for it in base.items]
        unit, changes = plan_update.unit_of(funding), []
        for start, end, after, topic in edits:
            befores = [items[no - 1]["topic"] for no in range(start, end + 1)]
            for no in range(start, end + 1):
                items[no - 1] = {**items[no - 1], "topic": after}
            changes.append({
                "label": f"{start}{unit}" if start == end else f"{start}~{end}{unit}",
                "before": " / ".join(dict.fromkeys(befores)), "after": after,
                "basis": f"{topic} 요청 · {counts[topic]}명 언급", "topic": topic,
            })
        db.add(Syllabus(session_id=sid, funding_id=funding.id, version=2, items=items, source="update",
                        note=None, changes=changes, created_at=now))
        funding.plan_status = "done"

    for row in data.HISTORY:
        db.add(
            DemandHistory(
                session_id=sid, funding_id=None, title=row["title"],
                course_id=courses[row["course"]].id if row["course"] else None,
                semester_id=sems[row["semester"]].id, applicant_count=row["count"], goal_count=row["goal"],
                reached=row["count"] >= row["goal"], dept_dist=row["dept"], grade_dist=row["grade"],
                seed_key=row["seed_key"],
            )
        )
    db.commit()
    return True


# ---------- 임베딩 (과목·교수는 학기마다, 펀딩은 게시 시) [기획서 ④] ----------
def course_text(c: Course) -> str:
    return f"{c.name}. {c.goals} 키워드: {c.keywords}"


def funding_text(f: Funding) -> str:
    return f"{f.title}. {f.goals} 키워드: {f.keywords}"


def history_text(h: DemandHistory) -> str:
    return h.title


def professor_text(u: User) -> str:
    return u.field or u.name  # 전공 분야만 (이름을 넣으면 추천이 흐려진다 — 측정)


def embed_missing(db: Session) -> dict:
    """임베딩이 비어 있는 행을 채운다. AI가 꺼져 있으면 그대로 두고 ok=False (검색은 키워드로 대체)."""
    targets: list[tuple[object, str]] = []
    targets += [(c, course_text(c)) for c in db.scalars(select(Course).where(Course.embedding.is_(None)))]
    targets += [
        (u, professor_text(u))
        for u in db.scalars(select(User).where(User.role == "professor", User.embedding.is_(None)))
    ]
    targets += [(f, funding_text(f)) for f in db.scalars(select(Funding).where(Funding.embedding.is_(None)))]
    targets += [
        (h, history_text(h)) for h in db.scalars(select(DemandHistory).where(DemandHistory.embedding.is_(None)))
    ]
    if not targets:
        return {"ok": True, "embedded": 0}
    texts = sorted({text for _, text in targets})  # 같은 문장은 한 번만 계산 (세션 복사본들)
    vectors = {}
    try:
        for i in range(0, len(texts), 32):
            batch = texts[i : i + 32]
            for text, vec in zip(batch, ai_client.embed(batch, timeout=60)):
                vectors[text] = ai_client.to_blob(vec)
    except ai_client.AIUnavailable as exc:
        db.rollback()
        return {"ok": False, "embedded": 0, "error": str(exc)[:200]}
    for row, text in targets:
        row.embedding = vectors[text]
    db.commit()
    return {"ok": True, "embedded": len(targets)}


def sync_course_categories(db: Session) -> int:
    """이미 만들어진 DB의 이수구분을 시드와 맞춘다 (균형교양 추가처럼 구분만 바뀐 경우, DB를 지우지 않아도 되게)."""
    wanted = {row[0]: row[3] for row in data.COURSES}
    changed = 0
    for course in db.scalars(select(Course)).all():
        if course.code in wanted and course.category != wanted[course.code]:
            course.category = wanted[course.code]
            changed += 1
    if changed:
        db.commit()
    return changed


def sync_reference(db: Session) -> dict:
    """이미 만들어진 DB에 시드에 새로 생긴 가상교수·과목을 더하고 이수구분을 맞춘다.

    방문자 세션이나 기존 행은 건드리지 않는다. 새 행의 임베딩은 서버가 뜰 때 embed_missing 이 채운다.
    """
    depts = {d.name: d.id for d in db.scalars(select(Department)).all()}
    have = set(db.scalars(select(User.name).where(User.role == "professor")).all())
    professors = 0
    for name, dept, field in data.PROFESSORS:
        if name not in have:
            db.add(User(role="professor", name=name, department_id=depts[dept], field=field, in_picker=False))
            professors += 1
    db.flush()
    courses = _add_courses(db, set(db.scalars(select(Course.code)).all()))
    db.commit()
    return {"professors": professors, "courses": courses, "categories": sync_course_categories(db)}


def sync_dictionary(db: Session) -> int:
    """같은 말 묶음(synonym)이 생기기 전에 만들어진 세션에 기본값을 넣는다."""
    from ..models import DemoSession, DictionaryWord

    have = set(db.scalars(select(DictionaryWord.session_id).where(DictionaryWord.kind == "synonym").distinct()))
    seeded = set(db.scalars(select(DictionaryWord.session_id).distinct()))  # 사전이 있는 세션만 (템플릿 + 방문자)
    todo = [sid for sid in seeded if sid not in have]
    for sid in todo:
        moderation.seed_synonyms(db, sid)
    # 새로 생긴 기본 금칙어는 템플릿에만 더한다 (방문자가 자기 화면에서 지운 단어를 되살리지 않게)
    from ..models import TEMPLATE_SESSION
    from . import words as default_words

    if TEMPLATE_SESSION in seeded:
        banned = set(db.scalars(select(DictionaryWord.word).where(
            DictionaryWord.session_id == TEMPLATE_SESSION, DictionaryWord.kind == "banned")))
        new = [w for w in default_words.BANNED if w not in banned]
        for w in new:
            db.add(DictionaryWord(session_id=TEMPLATE_SESSION, kind="banned", word=w))
        todo += new
        db.flush()  # 위에서 방금 넣은 기본값을 아래 조회가 보게 한다 (같은 말을 두 번 넣지 않게)
        # 새로 생긴 기본 같은 말 묶음(오타 등)도 템플릿에만 더한다. 방문자 화면은 새로 만들어지거나 초기화될 때 받는다
        synonyms = set(db.scalars(select(DictionaryWord.word).where(
            DictionaryWord.session_id == TEMPLATE_SESSION, DictionaryWord.kind == "synonym")))
        new_synonyms = [w for w in default_words.SYNONYMS if w not in synonyms]
        for w in new_synonyms:
            db.add(DictionaryWord(session_id=TEMPLATE_SESSION, kind="synonym", word=w, extra=default_words.SYNONYMS[w]))
        todo += new_synonyms
    if todo:
        db.commit()
    return len(todo)


def init_db(reset: bool = False) -> None:
    if reset:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if not seed_reference(db):
            sync_reference(db)
        seed_template(db)
        sync_dictionary(db)


if __name__ == "__main__":
    init_db(reset="--reset" in sys.argv)
    with SessionLocal() as db:
        print("시드 완료:", {
            "학생": db.scalar(select(func.count(User.id)).where(User.role == "student")),
            "교수": db.scalar(select(func.count(User.id)).where(User.role == "professor")),
            "과목": db.scalar(select(func.count(Course.id))),
            "개설 강의": db.scalar(select(func.count(CourseOffering.id))),
            "펀딩(템플릿)": db.scalar(select(func.count(Funding.id)).where(Funding.session_id == TEMPLATE_SESSION)),
        })
        print("임베딩:", embed_missing(db))
