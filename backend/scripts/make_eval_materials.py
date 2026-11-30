"""측정 2·3에 쓸 자료와 기록 양식을 만든다 [기획서 ⑤ 측정 2·3] [STAGES 3단계 ②].

    cd backend
    python -m scripts.make_eval_materials

docs/eval/ 에 저장:
- 측정2_기록양식.xlsx   : 재학생 8명 사용성 테스트 기록 (완료 여부·시간·막힌 곳)
- 측정3_원자료.xlsx     : 가상 제안 3건의 날것 자료 (신청 내역 + 의견 메시지 원문) — 비교 실험용
- 측정3_리포트.xlsx     : 같은 3건을 서비스가 정리한 부서별 검토 자료 (관리자 엑셀과 같음)
- 측정3_기록양식.xlsx   : 교수·조교 1~2명의 선택·이유·시간·추가 필요 자료 기록

전부 가상 데이터다. 실제 운영에서는 의견 메시지 원문이 학교에 전달되지 않는다.
원자료 파일은 '리포트가 없었다면 학교가 받았을 자료'를 흉내 낸 비교 실험용이다.
"""
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import select

from app import config
from app.db import SessionLocal
from app.models import Application, Department, Funding, Message, User
from app.seed.seed import init_db
from app.services import demo, export, plan_update
from app.services import funding as fs

OUT = config.ROOT / "docs" / "eval"
TARGETS = ["LLM 앱 개발 실습", "모바일앱프로그래밍", "생성형 AI 영상 제작"]
HEAD_FONT, HEAD_FILL = Font(bold=True), PatternFill("solid", fgColor="F2F2F2")


def style(ws, widths):
    for col, w in zip("ABCDEFGHIJ", widths):
        ws.column_dimensions[col].width = w
    for cell in ws[1]:
        cell.font, cell.fill = HEAD_FONT, HEAD_FILL
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"


def usability_form():
    wb = Workbook()
    ws = wb.active
    ws.title = "사용성 기록"
    ws.append(["참가자", "학년", "과제 (A 찾아서 신청 / B 없으면 새 펀딩)", "결과 (도움 없이 완료 / 힌트 뒤 완료 / 중단)",
               "걸린 시간 (분:초)", "막힌 곳 · 헤맨 화면", "참가자가 한 말", "진행자 메모"])
    for n in range(1, 9):
        ws.append([f"P{n}", "", "A" if n % 2 else "B", "", "", "", "", ""])
    ws.append([])
    ws.append(["집계", "", "", "도움 없이 완료한 인원:      / 8  (목표 7명 이상)", "평균 시간:", "", "", ""])
    style(ws, [8, 8, 30, 34, 16, 36, 36, 30])
    info = wb.create_sheet("진행 방법")
    for line in [
        "측정 2 학생 사용성 — 재학생 8명이 도움 없이 '찾기 → 신청 또는 새 펀딩 개설'을 끝내는지 본다 (목표: 8명 중 7명 이상)",
        "1. 참가자마다 새 시크릿 창으로 배포 주소를 열거나 '데모 초기화'를 누른다. 가상 계정은 기본값(가상학생05) 그대로.",
        "2. 과제 안내문(측정2_과제안내문.md)에서 과제 하나만 읽어 준다. 홀수 번 참가자는 A, 짝수 번은 B.",
        "   진행자가 한 말은 무엇이든(되묻는 질문 포함) 힌트로 센다.",
        "3. 시작부터 완료 화면까지 시간을 잰다. 진행자는 설명하지 않는다. 질문을 받으면 '보이는 대로 해 보세요'라고만 답한다.",
        "4. 3분 넘게 멈춰 있으면 힌트를 한 번 준다. 힌트를 줬으면 '힌트 뒤 완료'로 적는다 (도움 없이 완료에 넣지 않는다).",
        "5. 완료 기준 — A: 'LLM 앱 개발 실습'이 '신청 완료'로 바뀜 / B: 새 펀딩이 목록에 1/20으로 나타남.",
        "6. 참가자의 이름·학번·연락처는 적지 않는다. 학년만 적는다.",
    ]:
        info.append([line])
    info.column_dimensions["A"].width = 120
    wb.save(OUT / "측정2_기록양식.xlsx")


def review_form():
    wb = Workbook()
    ws = wb.active
    ws.title = "활용성 기록"
    ws.append(["참가자 (교수/조교)", "본 자료 (원자료 / 리포트)", "본 순서 (1번째 / 2번째)", "우선 검토할 1건", "고른 이유",
               "걸린 시간 (분:초)", "판단에 더 필요했던 자료", "메모"])
    for who in ("R1", "R2"):
        for material in ("원자료", "리포트"):
            ws.append([who, material, "", "", "", "", "", ""])
    style(ws, [16, 20, 18, 22, 44, 16, 40, 30])
    info = wb.create_sheet("진행 방법")
    for line in [
        "측정 3 학교 활용성 — 교육과정 담당 교수·조교 1~2명이 같은 가상 제안 3건을 원자료와 리포트로 각각 보고 우선 검토할 1건을 고른다",
        "1. 자료는 두 가지: 측정3_원자료.xlsx (신청 내역과 의견 원문 그대로) / 측정3_리포트.xlsx (서비스가 정리한 부서별 검토 자료).",
        "2. 참가자가 2명이면 한 명은 원자료 먼저, 다른 한 명은 리포트 먼저 본다 (순서 때문에 생기는 차이를 줄이려고).",
        "3. 질문은 하나: '다음 학기에 먼저 검토할 제안 1건을 고르고 이유를 말해 주세요.' 자료를 건넨 순간부터 답할 때까지 시간을 잰다.",
        "4. 답한 뒤 '판단하는 데 더 있었으면 한 자료'를 묻는다.",
        "5. 비교할 것: 선택과 이유가 달라졌는지, 걸린 시간, 추가로 필요하다고 한 자료.",
        "※ 전부 가상 데이터다. 실제 운영에서는 의견 메시지 원문이 학교에 전달되지 않고 주제 요약과 언급 인원만 전달된다.",
    ]:
        info.append([line])
    info.column_dimensions["A"].width = 130
    wb.save(OUT / "측정3_기록양식.xlsx")


def review_materials():
    """시연과 같은 상태(LLM 앱 개발 실습 20명 달성, 계획서 갱신됨)를 만들어 원자료와 리포트를 뽑는다."""
    with SessionLocal() as db:
        session = demo.create_session(db)
        sid = session.id
        try:
            llm = db.scalar(select(Funding).where(Funding.session_id == sid, Funding.title == TARGETS[0]))
            applied = set(db.scalars(select(Application.student_id).where(Application.funding_id == llm.id)))
            newcomer = next(u for u in db.scalars(select(User).where(User.role == "student", User.in_picker.is_(True)).order_by(User.id))
                            if u.id not in applied)
            fs.apply(db, sid, llm.id, newcomer)
            plan_update.run(db, llm, use_ai=False)  # 키워드 사전 + 서버 규칙 → 언제 만들어도 같은 결과

            # 측정 3은 가상 제안 3건만 비교한다 → 3건 밖의 펀딩이 들어가는 '같은 수요 묶음' 시트는 뺀다
            (OUT / "측정3_리포트.xlsx").write_bytes(export.build_workbook(db, sid, include_groups=False))

            depts = {d.id: d.name for d in db.scalars(select(Department))}
            wb = Workbook()
            wb.remove(wb.active)
            for title in TARGETS:
                f = db.scalar(select(Funding).where(Funding.session_id == sid, Funding.title == title))
                ws = wb.create_sheet(title[:28])
                ws.append(["구분", "번호", "학과", "학년", "내용"])
                grades = f"{f.grade_min}학년" if f.grade_min == f.grade_max else f"{f.grade_min}~{f.grade_max}학년"
                form = f"{f.form} {f.category}" if f.category else f.form
                ws.append(["제안", "", "", "", f"{f.title} / 희망 형태: {form} / 권장 {grades}"])
                ws.append(["제안 설명", "", "", "", f.description])
                rows = db.execute(
                    select(User.department_id, User.grade).join(Application, Application.student_id == User.id)
                    .where(Application.funding_id == f.id).order_by(Application.created_at, Application.id)
                ).all()
                for n, (dept_id, grade) in enumerate(rows, 1):
                    ws.append(["신청", n, depts[dept_id], f"{grade}학년", ""])
                for n, body in enumerate(db.scalars(select(Message.body).where(Message.funding_id == f.id, Message.status == "sent").order_by(Message.id)), 1):
                    ws.append(["의견", n, "", "", body])
                style(ws, [10, 6, 20, 8, 90])
            note = wb.create_sheet("안내")
            note.append(["가상 제안 3건의 원자료 (비교 실험용, 전부 가상 데이터). 신청 한 줄이 학생 한 명, 의견 한 줄이 메시지 하나다."])
            note.append(["실제 운영에서는 의견 메시지 원문이 학교에 전달되지 않는다. 이 파일은 '정리된 리포트가 없을 때'를 흉내 낸 것이다."])
            note.column_dimensions["A"].width = 120
            wb.save(OUT / "측정3_원자료.xlsx")
        finally:
            demo.wipe_session(db, sid)
            from app.models import DemoSession

            db.delete(db.get(DemoSession, sid))
            db.commit()


def main() -> None:
    init_db()
    OUT.mkdir(parents=True, exist_ok=True)
    usability_form()
    review_form()
    review_materials()
    for name in sorted(p.name for p in OUT.iterdir()):
        print("docs/eval/" + name)


if __name__ == "__main__":
    main()
