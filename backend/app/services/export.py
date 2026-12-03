"""부서별 검토 자료: 화면 미리보기와 엑셀이 같은 자료를 쓴다 [기획서 ③ 엑셀·결과 안내] [기획서 ④ 서버 계산].

엑셀은 파일로 저장하지 않고 요청할 때 만들어 바로 응답한다 (재배포해도 사라질 파일이 없다) [설계].
"""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Application, Funding, FundingProfessor, ReviewItem, User
from . import clock, groups, plan_update, topics
from . import funding as fs

RESULT_GUIDE = "서비스화 후 공식 결과가 연계되면 정규는 수강신청, 비교과는 MYDEX로 안내합니다."
PLAN_DISCLAIMER = "계획서는 AI 초안입니다. 담당 교수와 학교가 확정합니다."


def kind_label(f: Funding) -> str:
    return "비교과" if f.form == "비교과" else f"정규 {f.kind}"


def professors_label(names: list[str]) -> str:
    if not names:
        return "후보 없음"
    if all(n.startswith("가상교수 ") for n in names):  # 가상교수 A·B
        return "가상교수 " + "·".join(n.split(" ", 1)[1] for n in names)
    return " · ".join(names)


def _dist_text(rows: list[dict]) -> str:
    return ", ".join(fs.dist_label(r) for r in rows) or "-"


def demand_basis(db: Session, f: Funding, topic_rows: list[dict]) -> str:
    """주요 수요 근거: 가장 많은 학년의 비율(절반 이상일 때) + 가장 많이 언급된 주제 [목업]"""
    _, by_grade = fs._raw_distribution(db, f.id)
    total = sum(by_grade.values())
    grade_part = ""
    if total:
        grade, n = max(by_grade.items(), key=lambda kv: kv[1])
        if n * 2 >= total and n >= fs.MIN_GROUP:
            grade_part = f"{grade}학년 {round(n * 100 / total)}%"
    topic = topic_rows[0]["topic"] if topic_rows else ""
    if grade_part and topic:
        return f"{grade_part} · {topic}"
    if topic:
        return f"{topic} 요청"
    return grade_part or "-"


def review_rows(db: Session, session_id: str, department_id: int | None = None, kind: str | None = None) -> list[dict]:
    """검토 목록의 한 줄씩: 목표 도달 건 + 서버가 계산한 인원·비율·근거."""
    stmt = select(ReviewItem).where(ReviewItem.session_id == session_id)
    if department_id:
        stmt = stmt.where(ReviewItem.department_id == department_id)
    items = db.scalars(stmt.order_by(ReviewItem.funding_id)).all()  # 펀딩이 열린 순서
    out = []
    for item in items:
        f = item.funding
        if kind and f.kind != kind:
            continue
        count = fs.count_applicants(db, f.id)
        dist = fs.distribution(db, f.id)
        topic_rows = topics.public_topics(topics.get_summary(db, f.id))
        profs = db.scalars(
            select(User.name).join(FundingProfessor, FundingProfessor.professor_id == User.id)
            .where(FundingProfessor.funding_id == f.id).order_by(User.id)
        ).all()
        latest = plan_update.latest_syllabus(db, f.id)
        changes = (latest.changes or []) if latest and latest.source == "update" else []
        out.append({
            "funding_id": f.id,
            "title": f.title,
            "kind": f.kind,
            "form": f.form,
            "kind_label": kind_label(f),
            "proposer_role": f.proposer_role,
            "count": count,
            "goal": f.goal_count,
            "status_label": fs.STATUS_LABEL[f.status],
            "departments": _dist_text(dist["by_department"]),
            "grades": _dist_text(dist["by_grade"]),
            "conditions": " · ".join(
                x for x in [
                    f"권장 {f.grade_min}학년" if f.grade_min == f.grade_max else f"권장 {f.grade_min}~{f.grade_max}학년",
                    f.category or "비교과",
                    f"{f.target_semester.label} 개설 희망",
                ] if x
            ),
            "review_department": item.department.name,
            "review_department_id": item.department_id,
            "basis": demand_basis(db, f, topic_rows),
            "topics": topic_rows,
            "professors": professors_label(list(profs)),
            "plan_status": f.plan_status,
            "plan_changes": changes,
            "registered_at": item.registered_at.isoformat(timespec="minutes"),
            # 서비스화 후 지표 기록 자리 (시연에서는 빈 값) [기획서 ⑤]
            "open_result": f.open_result,
            "was_cancelled": f.was_cancelled,
            "converted_count": f.converted_count,
        })
    return out


HEADERS = ["펀딩명", "유형", "신청 인원", "목표 인원", "학과 분포", "학년 분포", "희망 조건", "검토 부서",
           "주요 수요 근거", "언급 주제(인원)", "희망 교수", "계획서 갱신 내용"]


def _row_values(r: dict) -> list:
    topics_text = ", ".join(f"{t['topic']} {t['count']}명" for t in r["topics"]) or "-"
    changes = "; ".join(f"{c['label']} {c['before']} → {c['after']} (근거: {c['basis']})" for c in r["plan_changes"]) or "-"
    return [r["title"], r["kind_label"], r["count"], r["goal"], r["departments"], r["grades"], r["conditions"],
            r["review_department"], r["basis"], topics_text, r["professors"], changes]


APPLICANT_SHEET = "신청자 명단"
APPLICANT_HEADERS = ["펀딩명", "유형", "학번", "이름", "학과(전공)", "학년", "신청 일시"]


def applicant_rows(db: Session, funding_id: int, title: str, kind: str) -> list[list]:
    """펀딩 한 건의 신청자: 학과 → 학년 → 학번 순. 전부 가상 계정이다 [신청서 서약 2]."""
    apps = db.scalars(select(Application).where(Application.funding_id == funding_id)).all()
    apps.sort(key=lambda a: (a.student.department.name if a.student.department else "", a.student.grade or 0, a.student.student_no or ""))
    return [
        [title, kind, a.student.student_no or "-", a.student.name, a.student.department.name if a.student.department else "-",
         a.student.grade or "-", a.created_at.isoformat(sep=" ", timespec="minutes")]
        for a in apps
    ]


def build_workbook(db: Session, session_id: str, department_id: int | None = None, include_groups: bool = True) -> bytes:
    rows = review_rows(db, session_id, department_id)
    wb = Workbook()
    head_font = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="F2F2F2")
    wrap = Alignment(wrap_text=True, vertical="top")

    ws = wb.active
    ws.title = "부서별 검토 자료"
    ws.append(HEADERS)
    for r in rows:
        ws.append(_row_values(r))
    for col, width in enumerate([24, 12, 10, 10, 34, 26, 34, 18, 26, 30, 16, 48], 1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for cell in ws[1]:
        cell.font, cell.fill = head_font, head_fill
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = wrap
    ws.freeze_panes = "A2"

    # 신청자 명단: 학교가 누가 신청했는지 확인하는 자료다. 의견 메시지와는 연결하지 않는다(의견은 익명) [결정 12.3]
    people = wb.create_sheet(APPLICANT_SHEET)
    people.append(APPLICANT_HEADERS)
    for r in rows:
        for row in applicant_rows(db, r["funding_id"], r["title"], r["kind_label"]):
            people.append(row)
    for col, width in enumerate([28, 12, 14, 14, 22, 8, 18], 1):
        people.column_dimensions[get_column_letter(col)].width = width
    for cell in people[1]:
        cell.font, cell.fill = head_font, head_fill
    people.freeze_panes = "A2"

    plan = wb.create_sheet("계획서")
    plan.append(["펀딩명", "형식", "주·회차", "내용", "갱신 여부", "갱신 근거"])
    for r in rows:
        funding = db.get(Funding, r["funding_id"])
        latest = plan_update.latest_syllabus(db, funding.id)
        if latest is None:
            continue
        unit = plan_update.unit_of(funding)
        changed = {}
        for c in r["plan_changes"]:
            for it in latest.items:
                if it["topic"] == c["after"]:
                    changed[it["no"]] = c["basis"]
        for it in latest.items:
            plan.append([funding.title, "비교과 회차형" if funding.form == "비교과" else "정규 15주", f"{it['no']}{unit}",
                         it["topic"], "갱신" if it["no"] in changed else "", changed.get(it["no"], "")])
    for col, width in enumerate([24, 14, 10, 44, 10, 32], 1):
        plan.column_dimensions[get_column_letter(col)].width = width
    for cell in plan[1]:
        cell.font, cell.fill = head_font, head_fill
    plan.freeze_panes = "A2"

    grouped = groups.demand_groups(db, session_id) if include_groups else None
    if grouped is not None:
        gs = wb.create_sheet("같은 수요 묶음")
        gs.append(groups.GROUP_HEADERS)
        for row in groups.group_rows(grouped):
            gs.append(row)
        if not grouped["groups"]:
            gs.append(["같은 수요로 묶이는 펀딩이 없습니다."])
        for col, width in enumerate([10, 30, 12, 10, 20, 10, 18, 10, 18], 1):
            gs.column_dimensions[get_column_letter(col)].width = width
        for cell in gs[1]:
            cell.font, cell.fill = head_font, head_fill
        gs.freeze_panes = "A2"

    info = wb.create_sheet("안내")
    for line in [
        "DSU 강의 펀딩 — 학기말 부서별 검토 자료 (가상 데이터)",
        f"만든 시각: {clock.now().isoformat(sep=' ', timespec='minutes')}",
        "신청 인원은 한 사람을 한 번만 센 값입니다. 3명 미만인 학과·학년은 '기타'로 합쳤고, 합쳐도 3명 미만이면 인원을 적지 않았습니다. 같은 수요 묶음에는 모집이 끝난 펀딩도 들어 있습니다.",
        f"'{APPLICANT_SHEET}' 시트: 목표에 도달한 펀딩의 신청자 학번·이름·학과(전공)·학년입니다. 시연 자료는 모두 가상 계정이며, 운영 시에는 검토 부서만 내려받습니다.",
        "의견 메시지는 원문 대신 주제와 언급 인원만 담았고, 누가 보냈는지는 명단과 연결하지 않습니다(익명).",
        *([f"'같은 수요 묶음' 시트(전체 부서 기준): 학습 목표 유사도가 {grouped['threshold']:.2f} 이상인 펀딩을 묶어, 두 곳에 함께 신청한 학생은 한 명으로 센 합계입니다. "
           "목표 도달 판정은 펀딩별 그대로이며 묶음은 참고 자료입니다."] if grouped is not None else []),
        PLAN_DISCLAIMER,
        "학점 인정·수강 대상·담당 교수는 학교가 정합니다.",
        RESULT_GUIDE,
    ]:
        info.append([line])
    info.column_dimensions["A"].width = 90

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
