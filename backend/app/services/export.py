"""부서별 검토 자료: 화면 미리보기와 엑셀이 같은 자료를 쓴다 [기획서 ③ 엑셀·결과 안내] [기획서 ④ 서버 계산].

엑셀은 파일로 저장하지 않고 요청할 때 만들어 바로 응답한다 (재배포해도 사라질 파일이 없다) [설계].
"""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Application, Funding, FundingProfessor, Report, ReviewItem, Sanction, User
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
           "주요 수요 근거", "언급 주제(인원)", "희망 교수", "계획서 갱신 내용", "신청자 명단"]


def _row_values(r: dict) -> list:
    topics_text = ", ".join(f"{t['topic']} {t['count']}명" for t in r["topics"]) or "-"
    changes = "; ".join(f"{c['label']} {c['before']} → {c['after']} (근거: {c['basis']})" for c in r["plan_changes"]) or "-"
    # 맨 오른쪽 칸: 엑셀에서 누르면 '신청자 명단' 시트의 그 펀딩 첫 줄로 간다 (학번·이름은 그 시트에만 있다) [결정 12.11]
    return [r["title"], r["kind_label"], r["count"], r["goal"], r["departments"], r["grades"], r["conditions"],
            r["review_department"], r["basis"], topics_text, r["professors"], changes,
            f"{r['count']}명 → '{APPLICANT_SHEET}' 시트 (학번·이름·학과·학년)"]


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
    # 엑셀은 첫 시트로 열려서 둘째 시트의 명단을 놓치기 쉽다. 펀딩마다 명단의 자기 첫 줄로 가는 링크를 단다 [결정 12.11]
    roster = [applicant_rows(db, r["funding_id"], r["title"], r["kind_label"]) for r in rows]
    first_row = 2
    for r, people_rows in zip(rows, roster):
        ws.append(_row_values(r))
        if people_rows:
            cell = ws.cell(row=ws.max_row, column=len(HEADERS))
            cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"'{APPLICANT_SHEET}'!A{first_row}", display=cell.value)
            cell.font = Font(color="0563C1", underline="single")
        first_row += len(people_rows)
    for col, width in enumerate([24, 12, 10, 10, 34, 26, 34, 18, 26, 30, 16, 48, 44], 1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for cell in ws[1]:
        cell.font, cell.fill = head_font, head_fill
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = wrap
    ws.freeze_panes = "A2"

    # 신청자 명단: 학교가 누가 신청했는지 확인하는 자료다. 의견 메시지와는 연결하지 않는다(의견은 익명) [결정 12.3]
    people = wb.create_sheet(APPLICANT_SHEET)
    people.sheet_properties.tabColor = "D62239"  # 아래쪽 시트 탭에서 눈에 띄게
    people.append(APPLICANT_HEADERS)
    for people_rows in roster:
        for row in people_rows:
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
        f"'{APPLICANT_SHEET}' 시트(아래쪽 빨간 시트 탭): 목표에 도달한 펀딩의 신청자 학번·이름·학과(전공)·학년입니다. "
        f"첫 시트 맨 오른쪽 '{APPLICANT_SHEET}' 칸을 누르면 그 펀딩의 명단으로 갑니다. 시연 자료는 모두 가상 계정이며, 운영 시에는 검토 부서만 내려받습니다.",
        "의견 메시지는 원문 대신 주제와 언급 인원만 담았고, 누가 보냈는지는 명단과 연결하지 않습니다(익명). 신고된 메시지만 신고 처리 화면에서 따로 확인합니다.",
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


# ---------- 신고 처리 내역 [기획서 ③ 신고 처리] [결정 12.8] ----------
REPORT_SHEET = "신고 처리 내역"
REPORT_HEADERS = ["신고 일시", "펀딩명", "신고 사유", "신고된 원문", "발신자 학번", "발신자 이름", "발신자 학과(전공)",
                  "발신자 학년", "받은 사람(개설자)", "AI 수정 권고", "처리 상태", "처리 일시", "발신자 현재 상태"]
REPORT_STATUS = {"open": "확인 필요", "restricted": "발신자 제한함", "dismissed": "문제없음"}


def person(user: User | None) -> dict:
    """가상 계정 한 명의 표시 정보 (학번·이름·학과·학년). 실제 인물 데이터가 아니다 [신청서 서약 2]"""
    if user is None:
        return {"student_no": None, "name": "-", "department": None, "grade": None, "role": None}
    return {
        "student_no": user.student_no, "name": user.name,
        "department": user.department.name if user.department else None,
        "grade": user.grade, "role": user.role,
    }


def person_label(p: dict) -> str:
    """'가상학생 01 (20260001)' · 교수는 '가상교수 A (교수)'"""
    if p["role"] == "professor":
        return f"{p['name']} (교수)"
    return f"{p['name']} ({p['student_no']})" if p["student_no"] else p["name"]


def state_label(state: dict) -> str:
    """화면(신고 처리 탭)과 같은 표기: '제한 중 · 약 1시간 5분 남음' / '경고 2회'"""
    if state["restricted"]:
        minutes = max(1, -(-state["remaining_seconds"] // 60))
        left = f"{minutes // 60}시간 {minutes % 60}분" if minutes >= 60 else f"{minutes}분"
        return f"제한 중 · 약 {left} 남음"
    return f"경고 {state['violations']}회" if state["violations"] else "-"


def report_rows(db: Session, session_id: str) -> list[dict]:
    """신고된 메시지: 원문 · 발신자 · 받은 개설자 · 처리 결과. 신고되지 않은 메시지는 여기에 오지 않는다.

    '문제없음'으로 닫은 신고도 발신자를 그대로 남긴다. 처리 기록을 나중에 다시 확인할 수 있어야 하기 때문이다 [결정 12.8]
    """
    from . import moderation  # 순환 참조를 피하려고 안에서 부른다

    reports = db.scalars(select(Report).where(Report.session_id == session_id).order_by(Report.created_at.desc())).all()
    sanctions = {s.user_id: s for s in db.scalars(select(Sanction).where(Sanction.session_id == session_id)).all()}
    rows = []
    for r in reports:
        m = r.message
        rows.append({
            "id": r.id, "status": r.status, "reason": r.reason, "body": m.body, "funding_title": m.funding.title,
            "sender_info": person(m.sender), "receiver_info": person(m.funding.owner),
            "ai_flag": m.ai_flag, "created_at": r.created_at, "handled_at": r.handled_at,
            "sender_state": moderation.sanction_state(sanctions.get(m.sender_id)),
        })
    return rows


def build_report_workbook(db: Session, session_id: str) -> bytes:
    """신고 처리 내역 엑셀. 검토 자료 엑셀과 따로 만든다(검토 자료의 의견은 익명 그대로)."""
    wb = Workbook()
    ws = wb.active
    ws.title = REPORT_SHEET
    ws.append(REPORT_HEADERS)
    for r in report_rows(db, session_id):
        s = r["sender_info"]
        ws.append([
            r["created_at"].isoformat(sep=" ", timespec="minutes"), r["funding_title"], r["reason"] or "-", r["body"],
            s["student_no"] or "-", s["name"], s["department"] or "-", s["grade"] or "-", person_label(r["receiver_info"]),
            "권고를 받고도 보냄" if r["ai_flag"] else "-", REPORT_STATUS.get(r["status"], r["status"]),
            r["handled_at"].isoformat(sep=" ", timespec="minutes") if r["handled_at"] else "-", state_label(r["sender_state"]),
        ])
    for col, width in enumerate([18, 26, 16, 60, 14, 14, 22, 10, 24, 18, 16, 18, 24], 1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for cell in ws[1]:
        cell.font, cell.fill = Font(bold=True), PatternFill("solid", fgColor="F2F2F2")
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"

    info = wb.create_sheet("안내")
    for line in [
        "DSU 강의 펀딩 — 신고 처리 내역 (가상 데이터)",
        f"만든 시각: {clock.now().isoformat(sep=' ', timespec='minutes')}",
        "개설자가 신고한 의견 메시지만 담았습니다. 신고되지 않은 의견은 원문도 발신자도 학교에 전달하지 않습니다.",
        "발신자·개설자는 시연용 가상 계정입니다. 운영 시에는 신고를 처리하는 담당자만 내려받습니다.",
        "처리 상태: 확인 필요(아직 처리 전) · 발신자 제한함(메시지 기능 제한) · 문제없음(조치 없이 닫음)",
        "'문제없음'으로 닫은 신고도 처리 기록으로 남깁니다.",
    ]:
        info.append([line])
    info.column_dimensions["A"].width = 90

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
