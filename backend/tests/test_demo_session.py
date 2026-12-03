"""로그인 없는 데모: 방문자별 분리와 데모 초기화 [대회 안내] [설계]"""
LLM = "LLM 앱 개발 실습"


def test_first_visit_creates_session_with_accounts(visitor):
    roles = [a["role"] for a in visitor.session["accounts"]]
    assert roles.count("student") == 5 and "professor" in roles and "admin" in roles
    default = next(a for a in visitor.session["accounts"] if a["id"] == visitor.session["default_user_id"])
    assert default["role"] == "student" and default["grade"] == 2
    assert default["student_no"].startswith("V")  # 실제 학번 형식이 아님
    assert visitor.sid


def test_visitors_do_not_affect_each_other(make_visitor):
    a, b = make_visitor(), make_visitor()
    assert a.sid != b.sid
    a.post(f"/api/fundings/{a.funding(LLM)['id']}/applications")
    assert a.funding(LLM)["count"] == 20
    assert b.funding(LLM)["count"] == 19  # 다른 방문자는 그대로 19/20
    assert b.post(f"/api/fundings/{b.funding(LLM)['id']}/applications").json()["reached_now"] is True


def test_other_visitors_funding_is_not_reachable(make_visitor):
    a, b = make_visitor(), make_visitor()
    a_id = a.funding(LLM)["id"]
    assert b.get(f"/api/fundings/{a_id}").status_code == 404
    assert b.post(f"/api/fundings/{a_id}/applications").status_code == 404
    assert a.funding(LLM)["count"] == 19


def test_reset_restores_seed_only_for_that_visitor(make_visitor):
    a, b = make_visitor(), make_visitor()
    a.post(f"/api/fundings/{a.funding(LLM)['id']}/applications")
    b.post(f"/api/fundings/{b.funding(LLM)['id']}/applications")
    assert a.post("/api/demo/reset").status_code == 200
    llm = a.funding(LLM)
    assert (llm["count"], llm["status_label"], llm["applied"]) == (19, "모집 중", False)
    assert a.get("/api/me/applications").json()["total"] == 0
    assert b.funding(LLM)["count"] == 20  # 남의 초기화에 영향받지 않음
    assert a.post(f"/api/fundings/{llm['id']}/applications").json()["funding"]["count"] == 20  # 다시 시연 가능


def test_switching_accounts_in_one_browser_shares_the_same_data(visitor):
    llm = visitor.funding(LLM)
    visitor.post(f"/api/fundings/{llm['id']}/applications")
    visitor.as_user(visitor.account(note="아직 신청한 펀딩 없음"))
    seen = visitor.funding(LLM)
    assert seen["count"] == 20 and seen["applied"] is False  # 인원은 보이고, 이 계정은 미신청
    assert visitor.post(f"/api/fundings/{llm['id']}/applications").json()["funding"]["count"] == 21


# ---------- 오래된 세션 자동 초기화 [결정] ----------
class FakeClock:
    """테스트용 시계: 시간을 원하는 만큼 넘긴다."""

    def __init__(self, monkeypatch):
        from datetime import datetime

        from app.services import clock

        self.now = datetime(2026, 12, 1, 14, 0)
        monkeypatch.setattr(clock, "now", lambda: self.now)
        monkeypatch.setattr(clock, "today", lambda: self.now.date())

    def forward(self, **kw):
        from datetime import timedelta

        self.now += timedelta(**kw)


def test_returning_after_days_resets_demo_data(make_visitor, monkeypatch):
    time = FakeClock(monkeypatch)
    v = make_visitor()
    v.post(f"/api/fundings/{v.funding(LLM)['id']}/applications")
    assert v.funding(LLM)["count"] == 20

    time.forward(days=13)  # 그대로 두면 LLM 앱 개발 실습(D-12)이 마감되어 시연이 막힌다
    info = v.get("/api/demo/session").json()  # 화면을 다시 열면
    assert info["auto_reset"] is True and "처음 상태" in info["message"]
    llm = v.funding(LLM)
    assert (llm["count"], llm["status_label"], llm["d_day"], llm["applied"]) == (19, "모집 중", 12, False)
    assert v.get("/api/demo/session").json()["auto_reset"] is False  # 한 번만 초기화


def test_short_breaks_keep_my_data(make_visitor, monkeypatch):
    time = FakeClock(monkeypatch)  # 14:00
    v = make_visitor()
    v.post(f"/api/fundings/{v.funding(LLM)['id']}/applications")
    time.forward(hours=5, minutes=50)  # 6시간이 안 되게 쉬었다
    assert v.get("/api/demo/session").json()["auto_reset"] is False
    time.forward(hours=5, minutes=50)  # 다음 날 01:40 — 날짜가 바뀌었어도 쉰 시간이 짧으면 그대로
    assert v.get("/api/demo/session").json()["auto_reset"] is False
    assert v.funding(LLM)["count"] == 20


def test_using_it_all_day_never_resets(make_visitor, monkeypatch):
    """쓰는 동안에는 되돌리지 않는다: 30분마다 누르며 이틀을 써도 신청해 둔 것이 그대로다 [결정 12.3]."""
    time = FakeClock(monkeypatch)
    v = make_visitor()
    llm_id = v.funding(LLM)["id"]
    v.post(f"/api/fundings/{llm_id}/applications")
    for i in range(96):
        time.forward(minutes=30)
        if i % 4 == 0:
            assert v.get("/api/demo/session").json()["auto_reset"] is False  # 새로 고침
        assert v.get(f"/api/fundings/{llm_id}").json()["count"] == 20


def test_six_hours_away_resets_even_on_the_same_day(make_visitor, monkeypatch):
    time = FakeClock(monkeypatch)  # 14:00
    v = make_visitor()
    v.post(f"/api/fundings/{v.funding(LLM)['id']}/applications")
    time.forward(hours=6, minutes=1)  # 같은 날 20:01
    assert v.get("/api/demo/session").json()["auto_reset"] is True
    assert v.funding(LLM)["count"] == 19


def test_reset_waits_until_the_page_is_opened_again(make_visitor, monkeypatch):
    time = FakeClock(monkeypatch)
    v = make_visitor()
    llm_id = v.funding(LLM)["id"]
    v.post(f"/api/fundings/{llm_id}/applications")
    time.forward(days=6)  # 가장 빠른 마감(D-5)이 지났다
    # 며칠째 열어 둔 화면에서 계속 누르는 동안에는 쓰던 데이터가 그대로다 (펀딩이 갑자기 사라지지 않음)
    assert v.get(f"/api/fundings/{llm_id}").json()["count"] == 20
    time.forward(minutes=5)
    assert v.get("/api/demo/session").json()["auto_reset"] is True  # 새로 열면 그때 초기화
    llm = v.funding(LLM)
    assert (llm["count"], llm["applied"], llm["d_day"]) == (19, False, 12)


def test_auto_reset_does_not_touch_other_visitors(make_visitor, monkeypatch):
    time = FakeClock(monkeypatch)
    old = make_visitor()
    time.forward(days=6)
    new = make_visitor()
    new.post(f"/api/fundings/{new.funding(LLM)['id']}/applications")
    assert old.get("/api/demo/session").json()["auto_reset"] is True
    assert new.funding(LLM)["count"] == 20
    assert new.get("/api/demo/session").json()["auto_reset"] is False


def test_unknown_cookie_gets_a_new_session(make_visitor):
    v = make_visitor()
    res = v.client.get("/api/fundings", headers={"Cookie": "demo_sid=no-such-session"})
    assert res.status_code == 200
    assert "demo_sid=" in res.headers["set-cookie"] and "no-such-session" not in res.headers["set-cookie"]
