"""배포 환경 전환: 내 PC(Ollama) ↔ 학교 AX 플레이그라운드 (환경변수만 바꿔서) [대회 안내] [설계: 배포 대비]"""
import pytest
from openai import BadRequestError

from app import config
from app.services import ai_client

AI_KEYS = ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "EMBED_MODEL", "OPENAI_BASE_URL", "OPENAI_API_KEY",
           "AX_CHAT_MODEL", "AX_EMBED_MODEL")


@pytest.fixture
def clean_env(monkeypatch):
    for key in AI_KEYS:
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


def test_default_is_local_ollama(clean_env):
    assert config._ai_endpoint() == ("http://localhost:11434/v1", "ollama", "qwen3:4b", "bge-m3")


def test_ax_playground_variables_are_used(clean_env):
    """AX 는 OPENAI_BASE_URL · OPENAI_API_KEY 를 넣어 준다. 그때 모델 기본값은 ax-local / ax-embed."""
    clean_env.setenv("OPENAI_BASE_URL", "https://gateway.example.ac.kr/v1")
    clean_env.setenv("OPENAI_API_KEY", "test-key")
    assert config._ai_endpoint() == ("https://gateway.example.ac.kr/v1", "test-key", "ax-local", "ax-embed")
    clean_env.setenv("EMBED_MODEL", "other-embed")  # 모델 이름은 따로 바꿀 수 있다
    assert config._ai_endpoint()[3] == "other-embed"


def test_own_setting_wins_over_ax(clean_env):
    clean_env.setenv("OPENAI_BASE_URL", "https://gateway.example.ac.kr/v1")
    clean_env.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
    assert config._ai_endpoint()[0] == "http://localhost:11434/v1"


def test_paid_api_address_is_blocked(clean_env, monkeypatch):
    """외부 유료 AI API 주소가 들어와도 부르지 않는다 [기획서 ④] [신청서]."""
    monkeypatch.setattr(config, "AI_BLOCKED", False)
    clean_env.setenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    base, key, _, _ = config._ai_endpoint()
    assert "openai.com" not in base and key == "blocked" and config.AI_BLOCKED is True


class _PickyServer:
    """옵션을 하나씩 모르는 서버: json_schema·reasoning_effort 를 거절하고 json_object 만 받는다."""

    def __init__(self):
        self.calls = []
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.calls.append(kw)
        fmt = (kw.get("response_format") or {}).get("type")
        if "reasoning_effort" in kw or fmt == "json_schema":
            import httpx

            req = httpx.Request("POST", "http://test/v1/chat/completions")
            raise BadRequestError("모르는 옵션", response=httpx.Response(400, request=req), body=None)

        class _Msg:
            content = '설명 없이 답합니다 {"ok": true}'

        class _Choice:
            message = _Msg()

        class _Res:
            choices = [_Choice()]
            usage = None

        return _Res()


def test_llm_steps_down_options_the_server_does_not_know(monkeypatch):
    monkeypatch.undo()  # conftest 가 바꿔 둔 가짜 chat_json 을 되돌려 진짜 함수를 검사
    server = _PickyServer()
    monkeypatch.setattr(ai_client, "get_client", lambda: server)
    monkeypatch.setattr(ai_client, "_no_think_mode", "reasoning_effort")
    monkeypatch.setattr(ai_client, "_llm_down_until", 0.0)
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
    assert ai_client.chat_json("JSON 으로만 답한다.", "확인", schema) == {"ok": True}
    assert ai_client._no_think_mode == "json_object"  # 다음부터는 바로 이 방식
    assert len(server.calls) == 4  # none → low → no_think(스키마) → json_object
    server.calls.clear()
    assert ai_client.chat_json("JSON 으로만 답한다.", "확인", schema) == {"ok": True}
    assert len(server.calls) == 1


def test_long_keywords_fit_the_database_column(visitor):
    """PostgreSQL 은 열 길이(키워드 200자)를 넘으면 오류를 낸다 → 서버가 잘라서 저장한다 [설계: 배포 대비]."""
    dept = next(d for d in visitor.session["departments"] if d["name"] == "소프트웨어전공")
    res = visitor.student().post("/api/fundings", json={
        "keywords": ["가" * 60] * 6, "form": "정규", "category": "전공", "department_id": dept["id"],
        "grade_min": 2, "grade_max": 3, "title": "아주 긴 키워드 펀딩", "description": "긴 키워드를 넣어 본다.",
        "goals": "긴 키워드도 저장된다.", "plan": [{"topic": f"{i}주차 내용"} for i in range(1, 16)],
        "professor_ids": [], "plan_source": "template", "confirm": True,
    })
    assert res.status_code == 201, res.text
    assert all(len(k) <= 20 for k in res.json()["funding"]["keywords"])


def test_ax_model_names_are_read(clean_env):
    clean_env.setenv("OPENAI_BASE_URL", "https://gateway.example.ac.kr/v1")
    clean_env.setenv("AX_CHAT_MODEL", "ax-local-2")
    assert config._ai_endpoint()[2:] == ("ax-local-2", "ax-embed")


class _ThinkingServer:
    """생각하는 글을 먼저 쓰는 모델: 토큰이 적으면 <think> 안에서 잘리고, 넉넉하면 JSON 을 낸다."""

    def __init__(self):
        self.budgets = []
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.budgets.append(kw["max_tokens"])
        enough = kw["max_tokens"] >= 400
        text = '<think>먼저 생각합니다…</think>{"ok": true}' if enough else "<think>먼저 생각합니다"

        class _Msg:
            content = text
            model_extra = {}

        class _Choice:
            message = _Msg()
            finish_reason = "stop" if enough else "length"

        class _Res:
            choices = [_Choice()]
            usage = None
            model = "fake-thinker"

        return _Res()


def test_llm_raises_token_budget_when_answer_is_cut(monkeypatch):
    monkeypatch.undo()  # 진짜 chat_json 을 검사
    server = _ThinkingServer()
    monkeypatch.setattr(ai_client, "get_client", lambda: server)
    monkeypatch.setattr(ai_client, "_no_think_mode", "reasoning_effort")
    monkeypatch.setattr(ai_client, "_reasoning_extra", 0)
    monkeypatch.setattr(ai_client, "_llm_down_until", 0.0)
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
    assert ai_client.chat_json("JSON 으로만", "확인", schema, max_tokens=20) == {"ok": True}
    assert server.budgets == [20, ai_client.LLM_MAX_BUDGET]  # 잘리면 한도까지 늘려 한 번만 더
    assert ai_client.last_llm_issue["finish_reason"] == "length"  # 무엇이 문제였는지 남는다
    server.budgets.clear()
    assert ai_client.chat_json("JSON 으로만", "확인", schema, max_tokens=20) == {"ok": True}
    assert server.budgets[0] > 20 and len(server.budgets) == 1  # 다음부터는 처음부터 생각할 몫을 더해 한 번에


def test_unreadable_answer_gives_up_quickly(monkeypatch):
    """끝까지 JSON 이 아니면 정해진 횟수 안에서 포기하고 대체 동작으로 넘긴다 (시연이 멈추지 않게)."""
    monkeypatch.undo()

    class _Chatty(_ThinkingServer):
        def create(self, **kw):
            res = super().create(**kw)
            res.choices[0].message.content = "그냥 말로 답합니다"
            res.choices[0].finish_reason = "stop"
            return res

    server = _Chatty()
    monkeypatch.setattr(ai_client, "get_client", lambda: server)
    monkeypatch.setattr(ai_client, "_no_think_mode", "reasoning_effort")
    monkeypatch.setattr(ai_client, "_reasoning_extra", 0)
    monkeypatch.setattr(ai_client, "_llm_down_until", 0.0)
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
    with pytest.raises(ai_client.AIUnavailable):
        ai_client.chat_json("JSON 으로만", "확인", schema, max_tokens=200)
    assert 1 <= len(server.budgets) <= 6 and ai_client._no_think_mode in ("json_object", "plain")


def test_slow_thinking_model_gets_longer_waits(monkeypatch):
    monkeypatch.setattr(ai_client, "_reasoning_extra", 0)
    assert ai_client._scaled_timeout(8) == 8  # 내 PC(Ollama)는 그대로
    monkeypatch.setattr(ai_client, "_reasoning_extra", 700)  # 학교 모델처럼 생각에 700토큰을 쓰면
    assert ai_client._scaled_timeout(8) == 20 and ai_client._scaled_timeout(30) == 60


def test_cut_answer_at_full_budget_keeps_the_mode(monkeypatch):
    """한도까지 늘려도 잘리는 긴 답은 형식 문제가 아니다 → 호출 방식을 바꾸지 않고 대체 동작으로 (11.8 배포에서 발견)."""
    monkeypatch.undo()

    class _Endless(_ThinkingServer):
        def create(self, **kw):
            res = super().create(**kw)
            res.choices[0].message.content = "<think>아주 길게 생각합니다"
            res.choices[0].finish_reason = "length"
            return res

    server = _Endless()
    monkeypatch.setattr(ai_client, "get_client", lambda: server)
    monkeypatch.setattr(ai_client, "_no_think_mode", "reasoning_low")
    monkeypatch.setattr(ai_client, "_reasoning_extra", 0)
    monkeypatch.setattr(ai_client, "_llm_down_until", 0.0)
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
    with pytest.raises(ai_client.AIUnavailable):
        ai_client.chat_json("JSON 으로만", "확인", schema, max_tokens=700)
    assert server.budgets == [700, ai_client.LLM_MAX_BUDGET] and ai_client._no_think_mode == "reasoning_low"


def test_plan_update_skips_ai_on_slow_model(monkeypatch, visitor, db):
    """생각이 긴 모델이면 계획서 갱신은 키워드 사전 + 서버 규칙으로 바로 끝난다 (결과는 같다)."""
    from sqlalchemy import select

    from app.models import Funding
    from app.services import plan_update, topics

    called = []
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: called.append(1) or {})
    monkeypatch.setattr(ai_client, "_reasoning_extra", 1500)
    assert topics._ai_topics([], None) is None and plan_update._ai_changes(None, [], [], set()) == []
    llm = db.scalar(select(Funding).where(Funding.session_id == visitor.sid, Funding.title == "LLM 앱 개발 실습"))
    assert visitor.student().post(f"/api/fundings/{llm.id}/applications").status_code == 201
    db.expire_all()
    plan_update.run(db, db.get(Funding, llm.id))
    plan = visitor.admin().get(f"/api/admin/fundings/{llm.id}").json()["plan"]
    assert [(c["label"], c["after"], c["basis"]) for c in plan["changes"]] == [("13~14주", "배포 실습 확대", "배포 실습 요청 · 12명 언급")]
    assert called == []
