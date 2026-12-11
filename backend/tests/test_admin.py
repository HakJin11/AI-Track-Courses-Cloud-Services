"""관리자 화면: 검토 목록 · 메시지 주제 요약 · 계획서 갱신 · 엑셀 · 기준 설정 [기획서 ③ ④] [목업]"""
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import select

from app.models import Funding, Syllabus
from app.services import ai_client, plan_update, topics

LLM = "LLM 앱 개발 실습"
MOBILE = "모바일앱프로그래밍"
VIDEO = "생성형 AI 영상 제작"


def reach_llm(visitor, db):
    """시연: LLM 앱 개발 실습 19 → 20, 그리고 계획서 갱신(테스트에서는 직접 부른다)."""
    llm = visitor.student().funding(LLM)
    visitor.post(f"/api/fundings/{llm['id']}/applications")
    funding = db.scalar(select(Funding).where(Funding.id == llm["id"]))
    return funding


def rows(visitor, **params):
    return {r["title"]: r for r in visitor.admin().get("/api/admin/review-items", params=params).json()["items"]}


# ---------- 메시지 주제 요약: 원문 대신 주제 + 언급 인원 ----------
def test_topic_summary_counts_people_not_messages(visitor, db):
    funding = db.scalar(select(Funding).where(Funding.session_id == visitor.sid, Funding.title == LLM))
    summary = topics.summarize(db, funding, use_ai=False)
    top = summary.topics[0]
    assert (top["topic"], top["count"]) == ("배포 실습", 12)  # 표현이 달라도 12명 [목업]
    assert summary.source == "keyword" and summary.message_count == 16 and summary.sender_count == 16
    assert topics.public_topics(summary)[0] == {"topic": "배포 실습", "count": 12}  # 화면에는 키워드·원문이 없다


def test_ai_topics_are_counted_by_the_server(visitor, db, monkeypatch):
    def fake_chat(system, user, schema, **kw):
        # AI가 인원을 지어내도 쓰지 않는다. 주제 후보와 낱말만 받는다.
        return {"topics": [{"topic": "배포 실습 확대", "keywords": ["배포"], "count": 99},
                           {"topic": "프롬프트 기초", "keywords": ["프롬프트", "수업"]}]}

    monkeypatch.setattr(ai_client, "chat_json", fake_chat)
    funding = db.scalar(select(Funding).where(Funding.session_id == visitor.sid, Funding.title == LLM))
    summary = topics.summarize(db, funding)
    counts = {t["topic"]: t["count"] for t in summary.topics}
    assert summary.source == "ai" and counts["배포 실습"] == 12  # 사전에 있는 주제는 사전 기준으로 센다
    assert counts["프롬프트 기초"] == 1 and "배포 실습 확대" not in counts


# ---------- 계획서 갱신 ----------
def test_plan_update_on_goal_reached_rule_based(visitor, db):
    funding = reach_llm(visitor, db)
    db.refresh(funding)
    assert funding.plan_status == "pending"  # 목표 달성 → 갱신 대기
    updated = plan_update.run(db, funding)  # AI 꺼짐 → 규칙 기반
    change = updated.changes[0]
    assert (change["label"], change["before"], change["after"]) == ("13~14주", "배포", "배포 실습 확대")  # [목업]
    assert change["basis"] == "배포 실습 요청 · 12명 언급"
    assert updated.note == "관련 주차 확대" and funding.plan_status == "done"  # 관련 주차가 분명하면 서버 규칙
    assert [it["topic"] for it in updated.items[12:14]] == ["배포 실습 확대"] * 2 and len(updated.items) == 15

    plan = visitor.admin().get(f"/api/admin/fundings/{funding.id}").json()["plan"]
    assert plan["status"] == "done" and plan["changes"][0]["basis"] == "배포 실습 요청 · 12명 언급"
    assert plan["base_items"][12]["topic"] == "배포" and plan["items"][12]["topic"] == "배포 실습 확대"
    assert plan["topics"][0] == {"topic": "배포 실습", "count": 12} and "확정" in plan["disclaimer"]


def mobile_base(visitor, db):
    """모바일앱프로그래밍: 요청 주제(전공 심화)와 낱말이 겹치는 주차가 없다 → AI에게 자리를 묻는 경우."""
    funding = db.scalar(select(Funding).where(Funding.session_id == visitor.sid, Funding.title == MOBILE))
    return funding


def test_plan_update_asks_ai_when_no_week_matches(visitor, db, monkeypatch):
    funding = mobile_base(visitor, db)

    def fake_chat(system, user, schema, **kw):
        if "changes" in schema["properties"]:
            assert "전공 심화 (5명 요청)" in user
            return {"changes": [{"start": 9, "end": 10, "after": "서버 통신 심화", "topic": "전공 심화"}]}
        return {"topics": []}

    monkeypatch.setattr(ai_client, "chat_json", fake_chat)
    updated = plan_update.run(db, funding)
    assert updated.note == "AI 제안" and updated.changes[0]["label"] == "9~10주" and updated.changes[0]["after"] == "서버 통신 심화"
    assert updated.changes[0]["basis"] == "전공 심화 요청 · 5명 언급"  # 근거 인원은 서버가 센 값


def test_invalid_ai_proposal_falls_back_to_rule(visitor, db, monkeypatch):
    funding = mobile_base(visitor, db)

    def fake_chat(system, user, schema, **kw):
        if "changes" in schema["properties"]:  # 첫 주를 바꾸려 하고, 없는 주제를 근거로 대고, 한자를 섞는다 → 모두 버린다
            return {"changes": [{"start": 1, "end": 1, "after": "심화부터 시작", "topic": "전공 심화"},
                                {"start": 5, "end": 6, "after": "아무 내용", "topic": "없는 주제"},
                                {"start": 7, "end": 7, "after": "深化 학습", "topic": "전공 심화"}]}
        return {"topics": []}

    monkeypatch.setattr(ai_client, "chat_json", fake_chat)
    updated = plan_update.run(db, funding)
    assert updated.note == "마지막 주차 보강" and updated.changes[0]["label"] == "14주"
    assert updated.changes[0]["after"] == "스토어 배포 준비 · 전공 심화 보강"


def test_llm_update_is_the_same_with_or_without_ai(visitor, db, monkeypatch):
    funding = reach_llm(visitor, db)
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: {"topics": [], "changes": [{"start": 5, "end": 5, "after": "엉뚱한 변경", "topic": "배포 실습"}]})
    updated = plan_update.run(db, funding)  # 관련 주차(13~14주 배포)가 분명하므로 AI 제안과 상관없이 같은 결과
    assert [(c["label"], c["after"]) for c in updated.changes] == [("13~14주", "배포 실습 확대")]

def test_rerun_does_not_stack_changes(visitor, db):
    funding = reach_llm(visitor, db)
    plan_update.run(db, funding)
    visitor.admin().post(f"/api/admin/fundings/{funding.id}/plan-update")
    latest = plan_update.latest_syllabus(db, funding.id)
    db.refresh(latest)
    assert latest.version == 3 and latest.changes[0]["before"] == "배포" and latest.changes[0]["after"] == "배포 실습 확대"
    assert db.scalar(select(Syllabus).where(Syllabus.funding_id == funding.id, Syllabus.version == 1)).items[12]["topic"] == "배포"


def test_plan_update_only_after_goal(visitor):
    llm = visitor.funding(LLM)
    assert visitor.admin().post(f"/api/admin/fundings/{llm['id']}/plan-update").status_code == 409


def test_seeded_reached_fundings_already_have_updates(visitor):
    r = rows(visitor)
    assert r[MOBILE]["plan_changes"][0]["basis"] == "전공 심화 요청 · 5명 언급"
    assert r[VIDEO]["plan_changes"][0] == {"label": "3회", "before": "음성·자막 생성과 영상 편집 실습", "after": "영상 편집 실습 확대",
                                           "basis": "영상 편집 실습 요청 · 4명 언급", "topic": "영상 편집 실습"}


# ---------- 검토 목록 · 엑셀 ----------
def test_review_rows_match_the_mockup(visitor, db):
    funding = reach_llm(visitor, db)
    plan_update.run(db, funding)
    r = rows(visitor)
    assert (r[LLM]["kind_label"], r[LLM]["count"], r[LLM]["review_department"]) == ("정규 신설", 20, "소프트웨어전공")
    assert r[LLM]["basis"] == "2학년 50% · 배포 실습" and r[LLM]["professors"] == "가상교수 A·B"
    assert (r[MOBILE]["kind_label"], r[MOBILE]["count"]) == ("정규 재개설", 24)
    assert r[MOBILE]["basis"] == "3학년 75% · 전공 심화" and r[MOBILE]["professors"] == "가상교수 B"
    assert (r[VIDEO]["kind_label"], r[VIDEO]["count"], r[VIDEO]["review_department"]) == ("비교과", 22, "비교과 운영 부서")
    assert r[VIDEO]["basis"] == "영상 편집 실습 요청" and r[VIDEO]["professors"] == "후보 없음"
    assert r[LLM]["open_result"] is None and r[LLM]["converted_count"] is None  # 서비스화 후 기록 자리


def test_review_list_filters_by_department_and_kind(visitor):
    board = visitor.admin().get("/api/admin/review-items").json()
    by_name = {d["name"]: d for d in board["departments"]}
    assert by_name["소프트웨어전공"]["count"] == 1 and by_name["비교과 운영 부서"]["count"] == 1
    assert "MYDEX" in board["result_guide"] and "수강신청" in board["result_guide"]
    assert list(rows(visitor, department_id=by_name["비교과 운영 부서"]["id"])) == [VIDEO]
    assert list(rows(visitor, kind="재개설")) == [MOBILE]


def test_excel_download_has_required_columns(visitor, db):
    funding = reach_llm(visitor, db)
    plan_update.run(db, funding)
    res = visitor.admin().get("/api/admin/export.xlsx")
    assert res.status_code == 200 and "spreadsheetml" in res.headers["content-type"]
    assert "attachment" in res.headers["content-disposition"]
    wb = load_workbook(BytesIO(res.content))
    assert wb.sheetnames == ["부서별 검토 자료", "신청자 명단", "계획서", "같은 수요 묶음", "안내"]
    sheet = wb["부서별 검토 자료"]
    header = [c.value for c in sheet[1]]
    for col in ["펀딩명", "유형", "신청 인원", "학과 분포", "학년 분포", "희망 조건", "검토 부서", "주요 수요 근거", "희망 교수", "계획서 갱신 내용"]:
        assert col in header  # 기획서 ③: 유형·인원·학과·학년·희망 조건·계획서 (+ 검토 부서·수요 근거·희망 교수)
    data = {row[0]: dict(zip(header, row)) for row in sheet.iter_rows(min_row=2, values_only=True)}
    assert data[LLM]["신청 인원"] == 20 and data[LLM]["주요 수요 근거"] == "2학년 50% · 배포 실습"
    assert "13~14주 배포 → 배포 실습 확대" in data[LLM]["계획서 갱신 내용"] and "12명 언급" in data[LLM]["계획서 갱신 내용"]
    assert data[VIDEO]["희망 교수"] == "후보 없음" and "2~3학년" in data[LLM]["희망 조건"]
    plan = [r for r in wb["계획서"].iter_rows(min_row=2, values_only=True) if r[0] == LLM]
    assert len(plan) == 15 and plan[12][3] == "배포 실습 확대" and plan[12][4] == "갱신"
    text = " ".join(str(c) for row in wb.worksheets for r in row.iter_rows(values_only=True) for c in r if c)
    assert "서버에 올리는 방법" not in text  # 메시지 원문 없음 (의견은 익명)
    # 신청자 명단: 학번·이름·학과(전공)·학년 [결정 12.3]. 이름은 이 시트에만 있다
    people = list(wb["신청자 명단"].iter_rows(values_only=True))
    assert list(people[0]) == ["펀딩명", "유형", "학번", "이름", "학과(전공)", "학년", "신청 일시"]
    mine = [r for r in people[1:] if r[0] == LLM]
    assert len(mine) == 20 and len({r[2] for r in mine}) == 20  # 신청 인원과 같고, 한 사람이 한 줄
    # 첫 시트 맨 오른쪽 칸: 누르면 명단 시트의 그 펀딩 첫 줄로 간다 [결정 12.11]
    assert header[-1] == "신청자 명단" and wb["신청자 명단"].sheet_properties.tabColor is not None
    for row in sheet.iter_rows(min_row=2):
        link = row[-1].hyperlink.location  # 예: '신청자 명단'!A2
        assert link.startswith("'신청자 명단'!A") and row[-1].value.startswith(f"{row[2].value}명")
        assert wb["신청자 명단"][link.split("!")[1]].value == row[0].value  # 그 줄이 같은 펀딩의 첫 신청자
        assert wb["신청자 명단"].cell(row=int(link.split("!A")[1]) - 1, column=1).value != row[0].value
    assert all(r[2] and r[3] and r[4] and r[5] for r in mine)
    assert {r[0] for r in people[1:]} == set(data)  # 검토 목록에 오른 펀딩만
    others = " ".join(str(c) for ws in wb.worksheets if ws.title != "신청자 명단" for r in ws.iter_rows(values_only=True) for c in r if c)
    assert not any(str(r[3]) in others for r in mine)

    preview = visitor.get("/api/admin/export/preview").json()
    assert preview["headers"] == header and preview["total"] == 3
    assert preview["applicant_total"] == len(people) - 1 and preview["applicant_headers"] == list(people[0])  # 명단 시트와 같은 인원
    shown = " ".join(str(c) for row in preview["rows"] for c in row)
    assert not any(str(r[2]) in shown or str(r[3]) in shown for r in people[1:])  # 학번·이름은 화면에 내려 주지 않는다 (엑셀에만)
    only = load_workbook(BytesIO(visitor.get("/api/admin/export.xlsx", params={"department_id": funding.review_department_id}).content))
    assert only["부서별 검토 자료"].max_row == 3  # 소프트웨어전공 2건 + 머리글


# ---------- 기준 설정 ----------
def settings_body(visitor, **over):
    s = visitor.admin().get("/api/admin/settings").json()
    return {"goal_regular": s["goal_regular"], "goal_extra": s["goal_extra"], "similarity_threshold": s["similarity_threshold"],
            "recruit_deadline": s["recruit_deadline"], **over}


def test_goal_change_reevaluates_open_fundings(visitor):
    assert "게임엔진프로그래밍" not in rows(visitor)  # 15/20
    res = visitor.admin().put("/api/admin/settings", json=settings_body(visitor, goal_regular=15))
    assert res.status_code == 200 and "다시 판정" in res.json()["message"]
    r = rows(visitor)
    assert r["게임엔진프로그래밍"]["goal"] == 15 and r["게임엔진프로그래밍"]["count"] == 15  # 기준이 낮아져 검토 목록에
    assert LLM in r and VIDEO in r
    assert visitor.student().funding(LLM)["status_label"] == "목표 도달"
    visitor.admin().put("/api/admin/settings", json=settings_body(visitor, goal_regular=20))
    assert "게임엔진프로그래밍" not in rows(visitor) and visitor.student().funding(LLM)["goal"] == 20  # 되돌리면 다시 빠진다


def test_extra_goal_is_separate_from_regular(visitor):
    visitor.admin().put("/api/admin/settings", json=settings_body(visitor, goal_extra=25))
    r = rows(visitor)
    assert VIDEO not in r and MOBILE in r  # 비교과 22/25 는 빠지고 정규는 그대로


def test_similarity_threshold_setting_is_used_by_search(visitor, ai_on):
    assert visitor.student().get("/api/search", params={"q": "LLM 챗봇 앱 개발"}).json()["threshold"] == 0.52
    visitor.admin().put("/api/admin/settings", json=settings_body(visitor, similarity_threshold=0.95))
    body = visitor.student().get("/api/search", params={"q": "챗봇"}).json()
    # 기준을 넘는 후보는 없다. 남는 것은 이름·키워드에 '챗봇'이 그대로 있는 '단어 일치' 후보뿐이다 [결정 12.6]
    assert body["items"], "이름·키워드에 '챗봇'이 있는 후보는 남아야 한다"
    assert body["threshold"] == 0.95 and all(i["matched"] == ["챗봇"] and i["score"] < 0.95 for i in body["items"])
    body = visitor.student().get("/api/search", params={"q": "대화하는 프로그램 만들기"}).json()
    assert body["no_match"] is True  # 이름·키워드에 낱말이 다 들어 있지 않으면 그대로 '일치 후보 없음'


def test_dictionary_can_be_edited(visitor, db):
    admin = visitor.admin()
    s = admin.get("/api/admin/settings").json()
    assert {"banned", "allow", "topic", "synonym"} == set(s["dictionary"]) and len(s["departments"]) == 8
    added = admin.post("/api/admin/dictionary", json={"kind": "topic", "word": "RAG 실습", "extra": "RAG, 문서 검색"})
    assert added.status_code == 201
    assert admin.post("/api/admin/dictionary", json={"kind": "topic", "word": "RAG 실습", "extra": "RAG"}).status_code == 409
    assert admin.post("/api/admin/dictionary", json={"kind": "topic", "word": "빈 주제"}).status_code == 400
    word = next(w for w in added.json()["dictionary"]["topic"] if w["word"] == "RAG 실습")
    funding = db.scalar(select(Funding).where(Funding.session_id == visitor.sid, Funding.title == LLM))
    assert "RAG 실습" not in [t["topic"] for t in topics.summarize(db, funding, use_ai=False).topics]  # 언급한 사람이 없으면 안 나온다
    removed = admin.delete(f"/api/admin/dictionary/{word['id']}").json()
    assert "RAG 실습" not in [w["word"] for w in removed["dictionary"]["topic"]]


def test_settings_are_per_visitor(make_visitor):
    a, b = make_visitor(), make_visitor()
    a.admin().put("/api/admin/settings", json=settings_body(a, goal_regular=15))
    assert b.admin().get("/api/admin/settings").json()["goal_regular"] == 20
    assert b.student().funding(LLM)["goal"] == 20

# ---------- spec-reviewer 지적 반영 ----------
def test_school_summary_hides_topics_mentioned_by_one_or_two(visitor, db):
    funding = reach_llm(visitor, db)
    plan_update.run(db, funding)
    plan = visitor.admin().get(f"/api/admin/fundings/{funding.id}").json()["plan"]
    assert plan["topics"] == [{"topic": "배포 실습", "count": 12}]  # 1~2명만 말한 주제는 학교에 전달하지 않는다
    assert plan["hidden_topics"] >= 3
    wb = load_workbook(BytesIO(visitor.get("/api/admin/export.xlsx").content))
    header = [c.value for c in wb["부서별 검토 자료"][1]]
    row = next(r for r in wb["부서별 검토 자료"].iter_rows(min_row=2, values_only=True) if r[0] == LLM)
    assert dict(zip(header, row))["언급 주제(인원)"] == "배포 실습 12명"
    owner = visitor.as_user(visitor.account(note="LLM 앱 개발 실습 개설자"))
    mine = next(f for f in owner.get("/api/me/fundings").json()["items"] if f["title"] == LLM)
    assert len(mine["topics"]) > 1  # 개설자는 원문을 받는 사람이라 그대로 본다


def test_updated_plan_is_hidden_again_when_goal_is_missed(visitor, db):
    funding = reach_llm(visitor, db)
    plan_update.run(db, funding)
    student = visitor.student()
    assert student.get(f"/api/fundings/{funding.id}").json()["syllabus"]["changes"]  # 목표 달성 → 갱신본
    student.delete(f"/api/fundings/{funding.id}/applications/me")  # 19/20 으로 되돌아감
    plan = student.get(f"/api/fundings/{funding.id}").json()["syllabus"]
    assert plan["changes"] == [] and plan["items"][12]["topic"] == "배포"  # 갱신 전 초안으로


def test_past_recruit_deadline_is_rejected(visitor):
    res = visitor.admin().put("/api/admin/settings", json=settings_body(visitor, recruit_deadline="2026-01-01"))
    assert res.status_code == 400 and "오늘 이후" in res.json()["detail"]
