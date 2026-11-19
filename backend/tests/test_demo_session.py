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


def test_unknown_cookie_gets_a_new_session(make_visitor):
    v = make_visitor()
    res = v.client.get("/api/fundings", headers={"Cookie": "demo_sid=no-such-session"})
    assert res.status_code == 200
    assert "demo_sid=" in res.headers["set-cookie"] and "no-such-session" not in res.headers["set-cookie"]
