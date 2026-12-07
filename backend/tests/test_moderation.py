"""표현 점검: 금칙어 우회 표기 · 예외 단어 · 개인정보 · 도배 · 단계별 제재 · 익명성 [기획서 ③ ④]"""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Message, User
from app.seed import data, words
from app.services import ai_client, clock, export, moderation

LLM = "LLM 앱 개발 실습"
SEED_REPORTS = len(data.REPORTED_MESSAGES)  # 신고 처리 화면 예시로 처음부터 들어 있는 신고 [결정 12.8]
APPLIED = "LLM 앱 개발 실습 신청함"  # 가상 계정 설명


def banned(text):
    return [f.text for f in moderation.find_banned(text, words.BANNED, words.ALLOW)]


# ---------- 금칙어와 우회 표기 ----------
@pytest.mark.parametrize("text", [
    "이 수업 시발 왜 없어", "씨발 진짜", "시1발", "시.발", "시~~발", "시 발", "ㅅㅂ", "ㅅ ㅂ", "ㅆㅂ", "ㅋㅋㅅㅂㅋㅋ",
    "시ㅂ", "ㅂ신", "병@신 같은", "병 신", "ㅄ", "지1랄", "개 새 끼", "교수 개새끼", "존나 어렵다", "sh1t", "b1tch 같은",
    "FUCK", "ㅈㄹ하네", "닥-쳐",
])
def test_banned_words_and_evasions_are_caught(text):
    assert banned(text), text


@pytest.mark.parametrize("text", [
    "다시 발표해 주세요", "다시발표 기회를 주세요", "시 발표 수업이 있으면 좋겠습니다", "시발점이 되는 수업", "즉시 발급되면 좋겠어요",
    "수비 연습 ㅋㅋ", "class 수업도 다뤄 주세요", "등신대 제작 실습", "새끼손가락", "미친 듯이 재밌을 것 같아요",
    "배포 실습을 한 주 더 늘려 주세요", "실시 발표를 원합니다", "assignment 가 많았으면", "병원 신청 방법",
    "ㅇㅋ 좋습니다 ㅎㅎ", "개발 새로 배우고 싶어요", "서버가 꺼져 있어도 되는지 궁금합니다", "시험이 닥쳐올 때",
])
def test_normal_sentences_are_not_blocked(text):
    assert banned(text) == [], text


def test_finding_points_to_the_part_in_the_original_text():
    text = "정말 시1발 같은 수업"
    f = moderation.find_banned(text, words.BANNED, words.ALLOW)[0]
    assert text[f.start:f.end] == "시1발" and f.category == "금칙어"


def test_admin_dictionary_changes_take_effect():
    assert banned("과제폭탄 수업") == []
    assert [f.text for f in moderation.find_banned("과제폭탄 수업", words.BANNED + ["과제폭탄"], words.ALLOW)] == ["과제폭탄"]
    assert moderation.find_banned("병신 같은", [w for w in words.BANNED if w != "병신"], words.ALLOW) == []
    assert moderation.find_banned("시발 뭐야", words.BANNED, words.ALLOW + ["시발"]) == []


# ---------- 개인정보 ----------
@pytest.mark.parametrize("text", [
    "010-1234-5678 로 연락 주세요", "01012345678", "010 1234 5678", "공일공 일이삼사 오육칠팔", "메일은 abc@example.com",
    "abc @ example.com", "제 학번은 20991234 입니다", "V20250005 입니다", "카톡 아이디 hello123", "인스타 id: my_page",
    "@my_handle 로 디엠", "open.kakao.com/o/abcd 들어오세요",
])
def test_personal_info_is_caught(text):
    assert moderation.find_pii(text), text


@pytest.mark.parametrize("text", [
    "2026년 11월 24일까지 모집", "3학점이면 좋겠습니다", "카톡 챗봇을 만들어 보고 싶어요", "13~14주에 배포 실습", "20명 넘으면 좋겠다",
    "인스타 광고 분석 실습", "1학기 15주 수업",
])
def test_normal_numbers_and_words_are_not_personal_info(text):
    assert moderation.find_pii(text) == [], text


def test_seed_messages_pass_the_rules(db):
    for rows in data.MESSAGES.values():
        for *_, body in rows:
            assert moderation.check_rules(db, "template", body) == [], body


# ---------- 메시지 전송: 서버 최종 판정 ----------
def applicant(visitor):
    return visitor.as_user(visitor.account(note=APPLIED))


PAD = " (수업에 바라는 의견으로 남깁니다)"


def send(visitor, body, title=LLM, pad=True, **extra):
    """의견 메시지는 20자 이상이어야 한다 [결정 12.8] → 짧은 테스트 문장은 뒤에 같은 말을 붙여 길이만 채운다."""
    if pad and len(body) < 20:
        body = body + PAD
    return visitor.post(f"/api/fundings/{visitor.funding(title)['id']}/messages", json={"body": body, **extra})


def test_only_applicants_can_message_the_owner(visitor):
    assert send(visitor, "배포 실습을 더 해 보고 싶습니다.").status_code == 403  # 아직 신청 안 함
    visitor.post(f"/api/fundings/{visitor.funding(LLM)['id']}/applications")
    assert send(visitor, "배포 실습을 더 해 보고 싶습니다.").json()["status"] == "sent"
    owner = visitor.as_user(visitor.account(note="LLM 앱 개발 실습 개설자"))
    assert send(owner, "제가 연 펀딩에 의견을 남깁니다.").status_code == 400
    for role in ("professor", "admin"):
        assert send(visitor.as_user(visitor.account(role)), "교수·관리자는 보낼 수 없습니다.").status_code == 403


def test_banned_message_is_blocked_with_the_matched_part(visitor):
    v = applicant(visitor)
    res = send(v, "수업 시1발 왜 이렇게 안 열어요")
    assert res.status_code == 422
    detail = res.json()["detail"]
    assert detail["category"] == "금칙어" and detail["findings"][0]["text"] == "시1발"
    assert detail["sanction"]["violations"] == 1 and "경고 1회" in detail["sanction"]["notice"]
    assert v.get("/api/me/messages").json()["sent"] and all("시1발" not in m["body"] for m in v.get("/api/me/messages").json()["sent"])


def test_live_check_does_not_count_as_violation(visitor):
    v = applicant(visitor)
    res = v.post("/api/moderation/check", json={"text": "ㅅㅂ 010-1234-5678"}).json()
    assert res["ok"] is False and {f["category"] for f in res["findings"]} == {"금칙어", "개인정보"}
    assert v.get("/api/me/moderation").json()["violations"] == 0


def test_step_by_step_sanctions_and_admin_release(visitor):
    v = applicant(visitor)
    for n in (1, 2):
        s = send(v, f"병신 같은 일정 {n}").json()["detail"]["sanction"]
        assert s["violations"] == n and s["restricted"] is False  # 1~2회는 경고
    third = send(v, "연락처 010-1234-5678").json()["detail"]
    assert third["category"] == "개인정보" and third["sanction"]["restricted"] is True
    assert 0 < third["sanction"]["remaining_seconds"] <= 600  # 3회 누적 → 10분 제한
    blocked = send(v, "이제는 정상적인 의견입니다.")
    assert blocked.status_code == 403 and blocked.json()["detail"]["sanction"]["remaining_seconds"] > 0  # 남은 시간 표시

    board = visitor.admin().get("/api/admin/moderation").json()
    row = board["sanctions"][0]
    assert row["violations"] == 3 and row["sender"].startswith("익명-") and "name" not in row
    visitor.post(f"/api/admin/sanctions/{row['id']}/action", json={"action": "extend", "minutes": 30})
    assert visitor.get("/api/admin/moderation").json()["sanctions"][0]["remaining_seconds"] > 1800
    visitor.post(f"/api/admin/sanctions/{row['id']}/action", json={"action": "release"})
    assert send(applicant(visitor), "이제는 정상적인 의견입니다.").json()["status"] == "sent"


def test_five_violations_need_admin_review(visitor, db):
    v = applicant(visitor)
    for i in range(5):
        moderation.release  # 제한 중에도 위반 횟수는 직접 쌓아 확인
        state = moderation.register_violation(db, v.sid, v.user_id)
    db.commit()
    assert state["violations"] == 5 and state["needs_admin"] is True and state["remaining_seconds"] > 3000


def test_spam_repeat_and_burst(visitor, monkeypatch):
    # 실제 지금 시각에서 시작한다: 날짜를 박아 두면 시드 메시지(오늘 기준 며칠 전)가 그 시각보다 '뒤'가 되어 도배로 세어진다
    now = {"t": clock.now()}
    monkeypatch.setattr(clock, "now", lambda: now["t"])
    monkeypatch.setattr(clock, "today", lambda: now["t"].date())
    v = applicant(visitor)
    assert send(v, "배포 실습을 늘려 주세요.").json()["status"] == "sent"
    again = send(v, "배포  실습을 늘려 주세요!")  # 띄어쓰기·기호만 다른 같은 내용
    assert again.status_code == 429 and "같은 내용" in again.json()["detail"]["message"]
    now["t"] += timedelta(seconds=5)
    assert send(v, "RAG 실습도 다뤄 주세요.").json()["status"] == "sent"
    now["t"] += timedelta(seconds=5)
    assert send(v, "팀 프로젝트 인원은 3명이면 좋겠습니다.").json()["status"] == "sent"
    now["t"] += timedelta(seconds=5)
    burst = send(v, "평가는 결과물 중심이면 좋겠습니다.")
    assert burst.status_code == 429 and 0 < burst.json()["detail"]["wait_seconds"] <= 30  # 30초 안 3건
    assert v.get("/api/me/moderation").json()["violations"] == 0  # 도배는 대기만, 위반으로 세지 않는다
    now["t"] += timedelta(seconds=31)
    assert send(v, "평가는 결과물 중심이면 좋겠습니다.").json()["status"] == "sent"


# ---------- AI 문맥 점검: 차단이 아니라 이유 제시 + 수정 권고 ----------
def test_ai_advice_is_shown_and_user_may_still_send(visitor, monkeypatch):
    def fake_chat(system, user, schema, **kw):
        if "그 교수" in user:
            return {"type": "비방", "reason": "특정 교수를 깎아내리는 표현입니다."}
        return {"type": "정상", "reason": ""}

    monkeypatch.setattr(ai_client, "chat_json", fake_chat)
    v = applicant(visitor)
    first = send(v, "그 교수는 실력이 없어서 맡으면 안 됩니다.").json()
    assert first["status"] == "advisory" and first["advisory"]["type"] == "비방" and first["advisory"]["suggestion"]
    assert v.get("/api/me/moderation").json()["violations"] == 0  # 권고는 위반이 아니다
    sent = send(v, "그 교수는 실력이 없어서 맡으면 안 됩니다.", confirm=True).json()
    assert sent["status"] == "sent"
    assert send(v, "실습 시간을 늘려 주시면 좋겠습니다.").json()["status"] == "sent"


def test_message_is_sent_when_ai_is_down(visitor):
    assert send(applicant(visitor), "AI가 꺼져 있어도 의견은 전달됩니다.").json()["status"] == "sent"


# ---------- 익명성 ----------
def test_owner_sees_messages_without_sender(visitor):
    owner = visitor.as_user(visitor.account(note="LLM 앱 개발 실습 개설자"))
    received = owner.get("/api/me/messages").json()["received"]
    assert len(received) == len(data.MESSAGES["llm-app"])
    assert all(set(m) == {"id", "funding_id", "funding_title", "body", "created_at", "reported"} for m in received)


def test_admin_sees_only_reported_or_blocked_text(visitor):
    send(applicant(visitor), "ㅅㅂ 이건 차단될 글")
    text = visitor.admin().client.get("/api/admin/moderation", headers=visitor._headers()).text
    assert "이건 차단될 글" in text  # 차단된 글은 보인다
    assert "서버에 올리는 방법" not in text and "배포 자동화" not in text  # 신고 안 된 정상 메시지는 안 보인다
    llm = visitor.funding(LLM)
    detail = visitor.client.get(f"/api/admin/fundings/{llm['id']}", headers=visitor._headers()).text
    assert "배포 자동화" not in detail and "sender_id" not in detail and '"body"' not in detail  # 요약만 있다

    owner = visitor.as_user(visitor.account(note="LLM 앱 개발 실습 개설자"))
    target = next(m for m in owner.get("/api/me/messages").json()["received"] if "배포 자동화" in m["body"])
    assert owner.post(f"/api/messages/{target['id']}/report", json={"reason": "수업과 무관"}).status_code == 201
    assert owner.post(f"/api/messages/{target['id']}/report", json={"reason": "기타"}).status_code == 409
    board = visitor.admin().get("/api/admin/moderation").json()
    bodies = [r["body"] for r in board["reports"]]
    assert bodies[0] == target["body"]  # 방금 신고한 것이 맨 위
    assert set(bodies) == {target["body"], *(row[2] for row in data.REPORTED_MESSAGES)}  # 신고된 원문만 (시드 예시 포함)
    assert board["reports"][0]["sender_info"]["name"]  # 신고된 건만 발신자를 확인한다 [결정 12.8]


def test_report_can_restrict_the_sender(visitor, db):
    owner = visitor.as_user(visitor.account(note="LLM 앱 개발 실습 개설자"))
    msg = owner.get("/api/me/messages").json()["received"][0]
    owner.post(f"/api/messages/{msg['id']}/report", json={"reason": "욕설·비하"})
    report = visitor.admin().get("/api/admin/moderation").json()["reports"][0]
    res = visitor.post(f"/api/admin/reports/{report['id']}/action", json={"action": "restrict", "minutes": 120})
    assert "120분" in res.json()["message"]
    sender_id = db.scalar(select(Message.sender_id).where(Message.id == msg["id"]))
    assert moderation.sanction_state(moderation.get_sanction(db, visitor.sid, sender_id))["remaining_seconds"] > 7000
    assert visitor.get("/api/admin/moderation").json()["reports"][0]["status"] == "restricted"


def test_only_owner_can_report(visitor):
    owner = visitor.as_user(visitor.account(note="LLM 앱 개발 실습 개설자"))
    msg = owner.get("/api/me/messages").json()["received"][0]
    assert visitor.student().post(f"/api/messages/{msg['id']}/report", json={"reason": "기타"}).status_code == 404


def test_false_positive_report_and_exception_word(visitor):
    v = applicant(visitor)
    visitor.admin().post("/api/admin/dictionary", json={"kind": "banned", "word": "폭탄"})
    blocked = send(applicant(visitor), "과제 폭탄만 아니면 좋겠습니다.").json()["detail"]
    assert blocked["category"] == "금칙어"
    assert v.post(f"/api/moderation/logs/{blocked['log_id']}/false-positive").status_code == 200
    board = visitor.admin().get("/api/admin/moderation").json()
    assert board["blocked"][0]["fp_status"] == "open"
    visitor.post(f"/api/admin/moderation/logs/{blocked['log_id']}/false-positive", json={"accept": True, "word": "과제 폭탄"})
    assert applicant(visitor).get("/api/me/moderation").json()["violations"] == 0  # 오탐으로 인정 → 위반 취소
    assert send(v, "과제 폭탄만 아니면 좋겠습니다.").json()["status"] == "sent"  # 예외 단어로 통과


def test_students_cannot_open_admin_pages(visitor):
    for url in ("/api/admin/moderation", "/api/admin/settings", "/api/admin/export/preview", "/api/admin/export.xlsx"):
        assert visitor.get(url).status_code == 403

# ---------- spec-reviewer 지적 반영 ----------
def test_spam_log_keeps_no_original_text(visitor, monkeypatch):
    now = {"t": datetime(2026, 12, 1, 14, 0, 0)}
    monkeypatch.setattr(clock, "now", lambda: now["t"])
    monkeypatch.setattr(clock, "today", lambda: now["t"].date())
    v = applicant(visitor)
    send(v, "RAG 실습 시간을 조금 더 늘려 주시면 좋겠습니다.")
    assert send(v, "RAG 실습 시간을 조금 더 늘려 주시면 좋겠습니다.").status_code == 429
    board = visitor.admin().client.get("/api/admin/moderation", headers=visitor._headers())
    assert "RAG 실습 시간" not in board.text  # 도배로 막힌 정상 글의 원문은 관리자에게 가지 않는다
    spam = [b for b in board.json()["blocked"] if b["category"] == "도배"]
    assert len(spam) == 1 and spam[0]["body"] == ""


def test_ai_advice_override_is_recorded(visitor, db, monkeypatch):
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: {"type": "비방", "reason": "특정 교수를 깎아내립니다."})
    v = applicant(visitor)
    send(v, "그 교수는 실력이 없어서 맡으면 안 됩니다.", confirm=True)
    row = db.scalar(select(Message).where(Message.session_id == visitor.sid, Message.body.like("그 교수는%")))
    assert row.ai_flag is True and row.ai_reason == "비방: 특정 교수를 깎아내립니다."
    # 신고되기 전에는 관리자에게 원문이 보이지 않고, 신고되면 권고를 무시했다는 표시와 함께 보인다
    assert "그 교수는 실력이" not in visitor.admin().client.get("/api/admin/moderation", headers=visitor._headers()).text
    owner = visitor.as_user(visitor.account(note="LLM 앱 개발 실습 개설자"))
    target = next(m for m in owner.get("/api/me/messages").json()["received"] if m["body"].startswith("그 교수는"))
    owner.post(f"/api/messages/{target['id']}/report", json={"reason": "욕설·비하"})
    assert visitor.admin().get("/api/admin/moderation").json()["reports"][0]["ai_flag"] is True


@pytest.mark.parametrize("text", ["o1o-1234-5678 로 연락", "카톡 abc1234 로 연락 주세요", "디코 hello#1234"])
def test_more_contact_evasions_are_caught(text):
    assert moderation.find_pii(text), text


@pytest.mark.parametrize("text", ["교재 가격은 20231234원이라 부담됩니다", "카톡 챗봇 만들기", "인스타 릴스 편집 실습"])
def test_prices_and_plain_words_are_not_contacts(text):
    assert moderation.find_pii(text) == [], text


@pytest.mark.parametrize("text", ["병쉰 같은", "쉬벌", "좃같다", "지럴하네"])
def test_common_misspelled_variants_are_caught(text):
    assert banned(text), text


def test_blocked_message_wording(visitor):
    detail = send(applicant(visitor), "연락처는 010-1234-5678 입니다").json()["detail"]
    assert detail["message"].startswith("연락처·학번 같은 개인정보가 들어 있어")


# ---------- 규칙 보강 (11.30): 띄어 쓴 욕, 첫 글자를 영문으로 바꾼 표기 ----------
@pytest.mark.parametrize("text, part", [
    ("미친 놈이 가르치면 안 됨", "미친 놈"),
    ("진짜 미친 년이네", "미친 년"),
    ("미친  새끼들 다 나가", "미친  새끼"),
    ("X발 이게 뭐야 진짜", "X발"),
    ("si발 수업 별로네요", "si발"),
    ("c발 과제 너무 많다", "c발"),
    ("아 ssi발 또 폐강이냐", "ssi발"),
    ("시bal 이걸 수업이라고", "시bal"),
    ("sibal 진짜 별로", "sibal"),
    ("tlqkf 이게 뭐야", "tlqkf"),
    ("X발놈들 진짜", "X발"),
    ("미친 놈들이 가르치네", "미친 놈"),
    ("수업이 x발", "x발"),
])
def test_spaced_and_romanized_profanity_is_caught(text, part):
    assert banned(text) == [part]


@pytest.mark.parametrize("text", [
    "미친 듯이 재밌는 수업이 되면 좋겠어요",
    "미친 속도로 진도를 나가지 않았으면 합니다",
    "다시 발표할 기회를 주세요",
    "오늘 시 발표가 있습니다",
    "C발표 자료를 미리 올려 주세요",
    "class 발표 순서를 정해 주세요",
    "MVC 발표와 실습을 같이 해 주세요",
    "아가 리본 만들기 같은 수업은 아니죠",
    "X 발표 조와 Y 발표 조로 나눠 주세요",
    "basic 발음 교정도 다루면 좋겠습니다",
    # 기획서 대조 검사(11.30)에서 나온 오탐 예시
    "X팔로워를 늘리는 방법도 다뤄 주세요",
    "SI발주 과정을 배우고 싶습니다",
    "C발제 순서를 알려 주세요",
    "C++발제는 누가 하나요",
    "C#발제 자료를 올려 주세요",
    "C팔레트 구성 실습을 해 보고 싶어요",
    "C벌레 잡기 디버깅 실습",
    "C발주 관리 사례도 궁금합니다",
    "갤럭시S발열 분석 사례",
    "아이폰X발열 사례를 다뤄 주세요",
    "x86발열 문제를 다루나요",
    "S벌써 끝났나요",
    "x 팔 걷고 열심히 하겠습니다",
    "시balance 조정 실습",
    "미친 년도였다는 말이 있을 정도로 바빴어요",
    "미친 새끼손가락 통증 때문에 타자가 힘듭니다",
])
def test_rule_additions_do_not_block_normal_sentences(text):
    assert banned(text) == []


def test_spaced_phrase_follows_the_dictionary():
    """띄어 쓴 표현도 사전에서 빼면 잡지 않는다 (관리자가 고칠 수 있다)."""
    rest = [w for w in words.BANNED if w != "미친 놈"]
    assert moderation.find_banned("미친 놈이 가르치면", rest, words.ALLOW) == []
    assert moderation.find_banned("X발 뭐야", [w for w in words.BANNED if w != "시발"], words.ALLOW) == []


# ---------- 장난·허수 줄이기 (12.8): 수강 의사 확인, 의견 20자 이상 ----------
def test_message_needs_twenty_characters(visitor):
    v = applicant(visitor)
    assert send(v, "좋아요 열어 주세요", pad=False).status_code == 422  # 한두 마디는 받지 않는다
    assert send(v, "배포 실습 시간을 지금보다 조금 더 늘려 주세요.", pad=False).json()["status"] == "sent"


def test_apply_needs_intent_to_take_the_course(visitor):
    """신청은 '개설되면 실제로 수강할 의사가 있습니다'를 확인해야 받는다 (서버가 최종 확인)."""
    llm = visitor.funding(LLM)
    url = f"/api/fundings/{llm['id']}/applications"
    headers = {"X-Demo-User": str(visitor.session["default_user_id"])}
    assert visitor.client.post(url, headers=headers).status_code == 400  # 확인 없이
    refused = visitor.client.post(url, headers=headers, json={"intend": False})
    assert refused.status_code == 400 and "수강할 의사" in refused.json()["detail"]
    assert visitor.funding(LLM)["count"] == 19  # 인원은 그대로
    ok = visitor.client.post(url, headers=headers, json={"intend": True})
    assert ok.status_code == 201 and ok.json()["funding"]["count"] == 20


# ---------- 신고된 메시지: 발신자 확인 · 처리 내역 엑셀 [결정 12.8] ----------
OWNER_NOTE = "LLM 앱 개발 실습 개설자"


def _report_first(visitor, reason="욕설·비하"):
    """개설자 계정으로 받은 메시지 하나를 신고한다. (신고한 메시지, 신고하지 않은 나머지 원문들)"""
    owner = visitor.as_user(visitor.account(note=OWNER_NOTE))
    received = owner.get("/api/me/messages").json()["received"]
    msg = received[0]
    assert owner.post(f"/api/messages/{msg['id']}/report", json={"reason": reason}).status_code == 201
    return msg, [m["body"] for m in received[1:]]


def _workbook(visitor, url):
    from io import BytesIO

    from openpyxl import load_workbook

    res = visitor.client.get(url, headers=visitor._headers())
    assert res.status_code == 200 and "spreadsheetml" in res.headers["content-type"]
    return load_workbook(BytesIO(res.content))


def test_reported_message_shows_sender_and_receiver(visitor, db):
    msg, _ = _report_first(visitor)
    owner = db.get(User, visitor.account(note=OWNER_NOTE))
    sender = db.get(User, db.scalar(select(Message.sender_id).where(Message.id == msg["id"])))
    report = visitor.admin().get("/api/admin/moderation").json()["reports"][0]
    assert report["sender_info"] == {
        "student_no": sender.student_no, "name": sender.name, "department": sender.department.name,
        "grade": sender.grade, "role": "student",
    }
    assert report["receiver_info"]["name"] == owner.name and report["receiver_info"]["student_no"] == owner.student_no
    assert sender.id != owner.id


def test_unreported_senders_stay_anonymous(visitor):
    """신고되지 않은 메시지의 발신자는 어디에도 나오지 않는다. 차단 기록·제재 목록은 익명 표시 그대로."""
    send(applicant(visitor), "ㅅㅂ 이건 차단될 글")
    _report_first(visitor)
    board = visitor.admin().get("/api/admin/moderation").json()
    assert len(board["reports"]) == 1 + SEED_REPORTS and board["blocked"]
    assert all(not set(b) & {"sender_info", "receiver_info", "user_id"} and b["sender"].startswith("익명-") for b in board["blocked"])
    assert all(not set(x) & {"sender_info", "user_id"} and x["sender"].startswith("익명-") for x in board["sanctions"])
    # 개설자가 받는 메시지에는 여전히 발신자가 없다
    owner = visitor.as_user(visitor.account(note=OWNER_NOTE))
    assert all("sender" not in m and "sender_info" not in m for m in owner.get("/api/me/messages").json()["received"])


def test_report_excel_lists_only_reported_messages(visitor, db):
    msg, others = _report_first(visitor, reason="수업과 무관")
    owner = db.get(User, visitor.account(note=OWNER_NOTE))
    sender = db.get(User, db.scalar(select(Message.sender_id).where(Message.id == msg["id"])))
    admin = visitor.admin()
    report = admin.get("/api/admin/moderation").json()["reports"][0]
    assert admin.post(f"/api/admin/reports/{report['id']}/action", json={"action": "restrict", "minutes": 60}).status_code == 200

    wb = _workbook(admin, "/api/admin/reports.xlsx")
    assert wb.sheetnames == ["신고 처리 내역", "안내"]
    rows = list(wb["신고 처리 내역"].iter_rows(values_only=True))
    assert list(rows[0]) == export.REPORT_HEADERS
    assert len(rows) == 2 + SEED_REPORTS  # 머리글 + 방금 신고한 1건 + 시드 예시뿐
    row = dict(zip(rows[0], rows[1]))
    assert row["신고된 원문"] == msg["body"] and row["신고 사유"] == "수업과 무관"
    assert (row["발신자 학번"], row["발신자 이름"], row["발신자 학과(전공)"]) == (sender.student_no, sender.name, sender.department.name)
    assert owner.name in row["받은 사람(개설자)"]
    assert row["처리 상태"] == "발신자 제한함" and row["처리 일시"] != "-" and row["발신자 현재 상태"].startswith("제한 중")
    # 신고되지 않은 다른 메시지는 엑셀에 없다
    text = " ".join(str(c) for r in rows for c in r if c)
    assert others and all(body not in text for body in others)


def test_report_excel_starts_with_seed_examples(visitor):
    rows = list(_workbook(visitor.admin(), "/api/admin/reports.xlsx")["신고 처리 내역"].iter_rows(values_only=True))
    assert len(rows) == 1 + SEED_REPORTS
    assert sorted(dict(zip(rows[0], r))["처리 상태"] for r in rows[1:]) == sorted(["확인 필요", "발신자 제한함", "문제없음"])


# ---------- 신고 처리 화면 예시 (시드) [결정 12.8] ----------
def test_seed_moderation_examples_fill_every_list(visitor):
    board = visitor.admin().get("/api/admin/moderation").json()
    by_status = {r["status"]: r for r in board["reports"]}
    assert set(by_status) == {"open", "restricted", "dismissed"}
    assert board["reports"][0]["status"] == "open"  # 확인 필요 건이 맨 위
    assert by_status["open"]["ai_flag"] is True and by_status["open"]["handled_at"] is None
    assert all(r["sender_info"]["student_no"] and r["receiver_info"]["name"] for r in board["reports"])
    # 제한 예시는 방문자 세션을 만든 시각부터 약 45분 남아 있다
    assert by_status["restricted"]["sender_state"]["restricted"] is True
    assert 40 * 60 < by_status["restricted"]["sender_state"]["remaining_seconds"] <= data.SEED_RESTRICT_MINUTES * 60
    assert sorted(b["category"] for b in board["blocked"]) == ["개인정보", "금칙어"]
    assert all(b["matched"] for b in board["blocked"])
    assert sum(1 for x in board["sanctions"] if x["violations"] == 1 and not x["restricted"]) == 2
    assert sum(1 for x in board["sanctions"] if x["restricted"]) == 1


def test_seed_examples_do_not_touch_demo_accounts(visitor):
    """예시 발신자는 가상 계정 선택에 없는 학생이라, 시연 계정은 제한·경고 없이 시작한다."""
    for acc in visitor.session["accounts"]:
        assert visitor.as_user(acc["id"]).get("/api/me/moderation").json()["violations"] == 0
        assert visitor.as_user(acc["id"]).get("/api/me/moderation").json()["restricted"] is False


def test_seed_reported_messages_stay_delivered_to_owner(visitor, db):
    """예시 신고 메시지도 실제 신고처럼 개설자에게 전달된 상태(sent)이고, 그 펀딩 개설자가 신고한 것이다."""
    from app.models import Funding, Report

    for key, _, body, *_ in data.REPORTED_MESSAGES:
        funding = db.scalar(select(Funding).where(Funding.session_id == visitor.sid, Funding.seed_key == key))
        message = db.scalar(select(Message).where(Message.session_id == visitor.sid, Message.body == body))
        report = db.scalar(select(Report).where(Report.message_id == message.id))
        assert message.funding_id == funding.id and message.status == "sent"
        assert report.session_id == visitor.sid and report.reporter_id == funding.owner_id


def test_report_excel_is_admin_only(visitor):
    student = visitor.student()
    assert student.client.get("/api/admin/reports.xlsx", headers=student._headers()).status_code == 403


def test_review_excel_does_not_link_messages_to_people(visitor):
    """검토 자료 엑셀은 그대로다: 신고가 있어도 의견 원문과 신고 내역이 들어가지 않는다."""
    msg, _ = _report_first(visitor)
    wb = _workbook(visitor.admin(), "/api/admin/export.xlsx")
    assert "신고 처리 내역" not in wb.sheetnames
    text = " ".join(str(c) for ws in wb for r in ws.iter_rows(values_only=True) for c in r if c)
    assert msg["body"] not in text


def test_report_row_has_no_alias_that_links_to_other_lists(visitor):
    """신고 행에 익명 표시를 넣으면 제재 현황·차단 기록의 같은 표시와 이어져 누구인지 드러난다."""
    _report_first(visitor)
    admin = visitor.admin()
    report = admin.get("/api/admin/moderation").json()["reports"][0]
    assert "sender" not in report and "sender_id" not in report
    admin.post(f"/api/admin/reports/{report['id']}/action", json={"action": "restrict", "minutes": 60})
    board = admin.get("/api/admin/moderation").json()
    assert board["sanctions"] and all(x["sender"].startswith("익명-") and "sender_info" not in x for x in board["sanctions"])
    names = {board["reports"][0]["sender_info"]["name"], board["reports"][0]["sender_info"]["student_no"]}
    assert not names & {str(v) for x in board["sanctions"] for v in x.values()}


def test_dismissed_report_keeps_the_sender_as_a_record(visitor, db):
    """'문제없음'으로 닫은 신고도 처리 기록으로 발신자가 남는다 [결정 12.8]"""
    msg, _ = _report_first(visitor)
    sender = db.get(User, db.scalar(select(Message.sender_id).where(Message.id == msg["id"])))
    admin = visitor.admin()
    report = admin.get("/api/admin/moderation").json()["reports"][0]
    assert admin.post(f"/api/admin/reports/{report['id']}/action", json={"action": "dismiss"}).status_code == 200

    closed = admin.get("/api/admin/moderation").json()["reports"][0]
    assert closed["status"] == "dismissed" and closed["handled_at"] and closed["body"] == msg["body"]
    assert closed["sender_info"]["name"] == sender.name and closed["sender_info"]["student_no"] == sender.student_no

    rows = list(_workbook(admin, "/api/admin/reports.xlsx")["신고 처리 내역"].iter_rows(values_only=True))
    row = dict(zip(rows[0], rows[1]))
    assert row["처리 상태"] == "문제없음" and row["처리 일시"] != "-"
    assert (row["발신자 학번"], row["발신자 이름"]) == (sender.student_no, sender.name)


def test_sync_adds_moderation_examples_to_an_old_database_once(db):
    """배포 서버처럼 이미 시드된 DB: 예시가 없으면 한 번만 넣는다."""
    from sqlalchemy import delete, func

    from app.models import TEMPLATE_SESSION, ModerationLog, Report, Sanction
    from app.seed.seed import sync_moderation_examples

    for model in (Report, ModerationLog, Sanction):
        db.execute(delete(model).where(model.session_id == TEMPLATE_SESSION))
    db.commit()
    assert sync_moderation_examples(db) is True
    assert sync_moderation_examples(db) is False  # 두 번 돌려도 그대로
    count = db.scalar(select(func.count(Report.id)).where(Report.session_id == TEMPLATE_SESSION))
    assert count == SEED_REPORTS
