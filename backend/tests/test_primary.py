"""글 생성 AI: 내 PC(Qwen3-4B, 문지기·터널 경유)를 먼저 쓰고 안 되면 학교 AI로 [결정 12.8]"""
import json
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config
from app.db import SessionLocal
from app.main import app
from app.services import ai_client, primary_link
from scripts import ollama_gate, pc_ai_link

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


class _Server:
    """OpenAI 호환 서버 흉내: 부른 횟수를 세고, 정해 둔 답이나 오류를 낸다."""

    def __init__(self, answer='{"ok": true}', error: Exception | None = None):
        self.calls = []
        self.answer, self.error = answer, error
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        answer = self.answer

        class _Msg:
            content = answer
            model_extra = {}

        class _Choice:
            message = _Msg()
            finish_reason = "stop"

        class _Res:
            choices = [_Choice()]
            usage = None
            model = kw["model"]

        return _Res()


@pytest.fixture
def two_ais(monkeypatch):
    monkeypatch.undo()  # conftest 가 바꿔 둔 가짜 chat_json 을 되돌려 진짜 함수를 검사
    pc, school = _Server(), _Server()
    monkeypatch.setattr(config, "LLM_PRIMARY_BASE_URL", "https://pc-tunnel.example/v1")
    monkeypatch.setattr(config, "LLM_PRIMARY_MODEL", "qwen3:4b")
    monkeypatch.setattr(ai_client, "_get_primary_client", lambda: pc)
    monkeypatch.setattr(ai_client, "get_client", lambda: school)
    monkeypatch.setattr(ai_client, "_primary_down_until", 0.0)
    monkeypatch.setattr(ai_client, "_llm_down_until", 0.0)
    monkeypatch.setattr(ai_client, "_primary_ok", True)
    monkeypatch.setattr(ai_client, "primary_usage", {"calls": 0, "fallbacks": 0})
    monkeypatch.setattr(ai_client, "_no_think_mode", "reasoning_low")
    monkeypatch.setattr(ai_client, "_reasoning_extra", 900)  # 학교 AI는 생각이 긴 모델
    return pc, school


def test_my_pc_answers_first(two_ais):
    pc, school = two_ais
    assert ai_client.chat_json("JSON", "확인", SCHEMA) == {"ok": True}
    assert len(pc.calls) == 1 and school.calls == []
    assert pc.calls[0]["model"] == "qwen3:4b" and pc.calls[0]["reasoning_effort"] == "none"
    assert ai_client.slow_model() is False and ai_client.active_llm_model() == "qwen3:4b"


def test_school_ai_takes_over_when_my_pc_is_off(two_ais):
    pc, school = two_ais
    pc.error = ConnectionError("터널 끊김")
    assert ai_client.chat_json("JSON", "확인", SCHEMA) == {"ok": True}  # 학교 AI가 대신 답한다
    assert len(pc.calls) == 1 and len(school.calls) == 1
    assert ai_client.primary_active() is False  # 잠시 내 PC를 부르지 않는다 (요청마다 기다리지 않게)
    assert ai_client.slow_model() is True and ai_client.active_llm_model() == config.LLM_MODEL
    ai_client.chat_json("JSON", "확인", SCHEMA)
    assert len(pc.calls) == 1 and len(school.calls) == 2


def test_unreadable_answer_from_my_pc_falls_back_without_pausing(two_ais):
    pc, school = two_ais
    pc.answer = "JSON 이 아닌 답"
    assert ai_client.chat_json("JSON", "확인", SCHEMA) == {"ok": True}
    assert len(school.calls) == 1 and ai_client.primary_active() is True  # 연결은 됐으니 계속 내 PC를 먼저 쓴다


def test_without_primary_setting_nothing_changes(monkeypatch):
    monkeypatch.setattr(config, "LLM_PRIMARY_BASE_URL", "")
    assert ai_client.primary_configured() is False and ai_client.check_primary() == {"configured": False}


def test_paid_api_address_is_not_used_as_primary(monkeypatch):
    monkeypatch.setenv("LLM_PRIMARY_BASE_URL", "https://api.openai.com/v1")
    assert config._primary_llm()[0] == ""


# ---------- 문지기 ----------
def _gate():
    ollama_gate.LOG_FILE = __import__('pathlib').Path(__import__('tempfile').gettempdir()) / 'gate_test.log'
    seen = []

    def upstream(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    app = ollama_gate.create_app("gate-key-1234", upstream="http://ollama.test", transport=httpx.MockTransport(upstream))
    return TestClient(app), seen


def _ask(client, key="gate-key-1234", **body):
    payload = {"model": "qwen3:4b", "messages": [{"role": "user", "content": "확인"}], "max_tokens": 100, **body}
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    return client.post("/v1/chat/completions", json=payload, headers=headers)


def test_gate_needs_the_key():
    client, seen = _gate()
    assert _ask(client, key=None).status_code == 401
    assert _ask(client, key="wrong-key").status_code == 401
    assert seen == []
    assert _ask(client).status_code == 200 and len(seen) == 1


def test_gate_only_passes_chat_with_the_allowed_model():
    client, seen = _gate()
    assert _ask(client, model="llama3:70b").status_code == 400  # 다른 모델은 안 된다
    assert _ask(client, stream=True).status_code == 400
    headers = {"Authorization": "Bearer gate-key-1234"}
    for path in ("/api/pull", "/api/tags", "/v1/embeddings", "/v1/models"):  # 다른 Ollama 기능은 넘기지 않는다
        assert client.post(path, headers=headers, json={}).status_code == 404
    assert seen == []


def test_gate_caps_tokens_and_reports_health():
    client, seen = _gate()
    assert _ask(client, max_tokens=99999).status_code == 200
    assert seen[0]["max_tokens"] == ollama_gate.MAX_TOKENS
    assert client.get("/health").json() == {"ok": True}


# ---------- 화면에 보이는 모델은 실제로 답한 쪽 [결정 12.10] ----------
def test_screen_keeps_school_model_until_my_pc_really_answers(two_ais, monkeypatch):
    """쉬는 시간이 지났다고 내 PC가 켜진 것은 아니다. 12.10 측정: 학교 AI가 답하는데 화면은 qwen3:4b 였다."""
    pc, school = two_ais
    pc.error = ConnectionError("터널 끊김")
    ai_client.chat_json("JSON", "확인", SCHEMA)
    monkeypatch.setattr(ai_client, "_primary_down_until", 0.0)  # 30초가 지나 다시 불러 볼 차례
    assert ai_client.primary_active() is True
    assert ai_client.active_llm_model() == config.LLM_MODEL and ai_client.slow_model() is True
    pc.error = None  # 내 PC를 다시 켰다
    assert ai_client.chat_json("JSON", "확인", SCHEMA) == {"ok": True}
    assert ai_client.active_llm_model() == "qwen3:4b" and ai_client.slow_model() is False


# ---------- 없어도 되는 호출(계획서 갱신)은 줄 서지 않는다 [결정 12.10] ----------
def test_optional_call_does_not_queue_or_go_to_slow_school_ai(two_ais, monkeypatch):
    pc, school = two_ais
    monkeypatch.setattr(ai_client, "LLM_QUEUE_WAIT_SECONDS", 0.05)
    slots = threading.BoundedSemaphore(2)
    monkeypatch.setattr(ai_client, "_primary_slots", slots)
    slots.acquire(), slots.acquire()  # 내 PC가 두 건을 처리하는 중
    with pytest.raises(ai_client.AIUnavailable):
        ai_client.chat_json("JSON", "확인", SCHEMA, optional=True)
    assert pc.calls == [] and school.calls == []  # 기다리지도, 학교 AI로 넘기지도 않는다 → 서버 규칙으로 갱신
    assert ai_client.primary_usage["fallbacks"] == 0
    assert ai_client.chat_json("JSON", "확인", SCHEMA) == {"ok": True}  # 꼭 필요한 호출(초안·점검)은 전처럼 학교 AI로
    assert len(school.calls) == 1 and ai_client.active_llm_model() == "qwen3:4b"  # 바쁜 것은 꺼진 것이 아니다
    slots.release()
    assert ai_client.chat_json("JSON", "확인", SCHEMA, optional=True) == {"ok": True}
    assert len(pc.calls) == 1


def test_optional_call_uses_a_fast_default_ai(two_ais, monkeypatch):
    """내 PC 설정이 없고 기본 AI가 빠른 모델(개발 PC의 Ollama)이면 전과 같이 부른다."""
    pc, school = two_ais
    monkeypatch.setattr(config, "LLM_PRIMARY_BASE_URL", "")
    monkeypatch.setattr(ai_client, "_reasoning_extra", 0)
    assert ai_client.chat_json("JSON", "확인", SCHEMA, optional=True) == {"ok": True}
    assert pc.calls == [] and len(school.calls) == 1


def test_plan_update_asks_ai_as_optional(monkeypatch):
    """계획서 갱신의 두 호출(주제 보탬·주차 배치)은 없어도 되는 호출로 부른다."""
    from app.models import Funding, Message
    from app.services import plan_update, topics
    from sqlalchemy import select

    seen = []
    monkeypatch.setattr(ai_client, "chat_json", lambda *a, **k: seen.append(k.get("optional")) or {})
    monkeypatch.setattr(ai_client, "slow_model", lambda: False)
    with SessionLocal() as db:
        funding = db.scalar(select(Funding).where(Funding.title == "LLM 앱 개발 실습"))
        messages = db.scalars(select(Message).where(Message.funding_id == funding.id)).all()
        topics._ai_topics(messages, funding)
        plan_update._ai_changes(funding, [{"no": 1, "topic": "소개"}], [{"topic": "배포", "count": 3}], set())
    assert seen == [True, True]


# ---------- 터널 주소 자동 등록 [결정 12.10] ----------
NEW = "https://quiet-river-moon-lamp.trycloudflare.com/v1"


@pytest.fixture
def link(monkeypatch):
    monkeypatch.setattr(config, "LLM_PRIMARY_BASE_URL", "https://old-old-old-old.trycloudflare.com/v1")
    monkeypatch.setattr(config, "LLM_PRIMARY_API_KEY", "gate-key-1234")
    monkeypatch.setattr(ai_client, "_primary_client", None)
    monkeypatch.setattr(ai_client, "_primary_down_until", 0.0)
    monkeypatch.setattr(ai_client, "_primary_ok", False)  # 옛 주소라 꺼진 것으로 적혀 있다
    checks = []

    def check():
        checks.append(config.LLM_PRIMARY_BASE_URL)
        monkeypatch.setattr(ai_client, "_primary_ok", True)
        return {"configured": True, "ok": True, "model": "qwen3:4b"}

    monkeypatch.setattr(ai_client, "check_primary", check)
    monkeypatch.setattr(ai_client, "ping_primary", lambda timeout=5.0: checks.append("ping") or True)
    return TestClient(app), checks


def _tell(client, url=NEW, key="gate-key-1234"):
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    return client.post("/api/ai/primary", json={"base_url": url}, headers=headers)


def test_new_tunnel_address_is_taken_and_kept(link):
    client, checks = link
    res = _tell(client)
    assert res.status_code == 200 and res.json() == {"ok": True, "changed": True, "model": "qwen3:4b", "error": None}
    assert config.LLM_PRIMARY_BASE_URL == NEW and checks == [NEW]  # 새 주소로 실제로 한 번 물어봤다
    assert "trycloudflare" not in res.text  # 답에 주소를 넣지 않는다
    # 같은 주소를 다시 알리면 닿는지만 본다 (토큰 0)
    assert _tell(client).json()["changed"] is False and checks == [NEW, "ping"]
    # 서버가 다시 켜져도(환경변수는 옛 주소) 저장해 둔 주소를 쓴다
    config.LLM_PRIMARY_BASE_URL = "https://old-old-old-old.trycloudflare.com/v1"
    with SessionLocal() as db:
        assert primary_link.load(db) is True
    assert config.LLM_PRIMARY_BASE_URL == NEW


def test_address_needs_the_gate_key(link, monkeypatch):
    client, checks = link
    old = config.LLM_PRIMARY_BASE_URL
    assert _tell(client, key=None).status_code == 403
    assert _tell(client, key="wrong-key").status_code == 403
    monkeypatch.setattr(config, "LLM_PRIMARY_API_KEY", "")  # 열쇠가 없는 서버는 아무 요청도 받지 않는다
    assert _tell(client, key="").status_code == 403 and _tell(client).status_code == 403
    assert config.LLM_PRIMARY_BASE_URL == old and checks == []


@pytest.mark.parametrize("url", [
    "http://quiet-river-moon-lamp.trycloudflare.com/v1",  # https 아님
    "https://api.openai.com/v1",  # 외부 AI 서비스 [기획서 ④]
    "https://quiet-river.trycloudflare.com.evil.example/v1",
    "https://evil.example/quiet-river.trycloudflare.com/v1",
    "https://user@quiet-river.trycloudflare.com/v1",
    "https://quiet-river.trycloudflare.com/v1/../x",
    "https://quiet-river.trycloudflare.com",
    "https://quiet-river.trycloudflare.com/v1\nhttps://evil.example",
])
def test_only_a_tunnel_address_is_accepted(link, url):
    client, checks = link
    old = config.LLM_PRIMARY_BASE_URL
    assert _tell(client, url=url).status_code == 422
    assert config.LLM_PRIMARY_BASE_URL == old and checks == []


def test_stored_address_is_not_shown_in_settings(link):
    client, _ = link
    _tell(client)
    session = client.get("/api/demo/session").json()
    admin = next(a for a in session["accounts"] if a["role"] == "admin")
    res = client.get("/api/admin/settings", headers={"X-Demo-User": str(admin["id"])})
    assert res.status_code == 200 and "trycloudflare" not in res.text and "trycloudflare" not in str(session)


def test_unreachable_gate_switches_the_screen_to_school_ai(two_ais, monkeypatch):
    import httpx as _httpx

    def refuse(*a, **k):
        raise _httpx.ConnectError("터널 없음")

    monkeypatch.setattr(_httpx, "get", refuse)
    assert ai_client.active_llm_model() == "qwen3:4b"
    assert ai_client.ping_primary() is False
    assert ai_client.active_llm_model() == config.LLM_MODEL and ai_client.slow_model() is True


def test_link_script_reads_the_latest_address_and_reports_plainly():
    log = ('{"message":"|  https://old-one-two-three.trycloudflare.com   |"}\n'
           '{"message":"Requesting new quick Tunnel on trycloudflare.com..."}\n'
           '{"message":"|  https://new-four-five-six.trycloudflare.com   |"}\n')
    assert pc_ai_link.find_url(log) == "https://new-four-five-six.trycloudflare.com"
    assert pc_ai_link.find_url("아직 주소 없음") is None

    sent = []

    def site(request: httpx.Request) -> httpx.Response:
        sent.append((request.headers["authorization"], json.loads(request.content)))
        return httpx.Response(200, json={"ok": True, "changed": True, "model": "qwen3:4b", "error": None})

    state, text = pc_ai_link.register("https://new-four-five-six.trycloudflare.com", "gate-key-1234",
                                      httpx.Client(transport=httpx.MockTransport(site)))
    assert state == "ok" and "gate-key-1234" not in text
    assert sent == [("Bearer gate-key-1234", {"base_url": "https://new-four-five-six.trycloudflare.com/v1"})]
    for code, want in [(403, "key"), (404, "old"), (502, "wait")]:
        client = httpx.Client(transport=httpx.MockTransport(lambda r, c=code: httpx.Response(c, json={})))
        assert pc_ai_link.register("https://new-four-five-six.trycloudflare.com", "k", client)[0] == want
    down = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": False, "error": "APIConnectionError"})))
    assert pc_ai_link.register("https://new-four-five-six.trycloudflare.com", "k", down)[0] == "down"


def test_wrong_keys_do_not_block_my_pc(link):
    """남이 틀린 열쇠를 마구 보내도 내 PC의 주소 등록은 막히지 않는다."""
    client, _ = link
    codes = [_tell(client, key="wrong-key").status_code for _ in range(15)]
    assert codes[0] == 403 and codes[-1] == 429  # 틀린 요청은 곧 막힌다
    assert _tell(client).status_code == 200


def test_stored_address_is_ignored_without_the_key(link, monkeypatch):
    """AX 에서 열쇠 줄을 지우면 저장해 둔 주소도 쓰지 않는다 (내 PC 연결을 끄는 방법)."""
    client, _ = link
    _tell(client)
    monkeypatch.setattr(config, "LLM_PRIMARY_API_KEY", "")
    config.LLM_PRIMARY_BASE_URL = ""
    with SessionLocal() as db:
        assert primary_link.load(db) is False
    assert ai_client.primary_configured() is False


def test_overflow_to_school_ai_waits_long_enough(two_ais):
    """내 PC가 답하는 중이어도, 학교 AI로 넘어간 호출은 학교 AI에 맞는 시간만큼 기다린다."""
    assert ai_client.slow_model() is False
    assert ai_client._scaled_timeout(8) > 8


def test_link_script_tells_tunnel_trouble_from_ai_trouble(monkeypatch):
    def answer(payload, code=200):
        return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(code, json=payload)))

    url = "https://new-four-five-six.trycloudflare.com"
    assert pc_ai_link.register(url, "k", answer({"ok": False, "error": "내 PC의 AI: InternalServerError"}))[0] == "down"
    assert pc_ai_link.register(url, "k", answer({}, code=405))[0] == "old"  # 옛 버전은 POST 에 405 로 답한다
    html = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html>배포 중</html>")))
    assert pc_ai_link.register(url, "k", html)[0] == "wait"

    # 서버가 답을 못 받는 일이 이어지면 터널을 새로 켠다. 단, Ollama 가 꺼져 있으면 터널 탓이 아니므로 켜지 않는다
    class _Proc:
        killed = False

        def poll(self):
            return None

        def kill(self):
            self.killed = True

        def wait(self, timeout=None):
            return 0

    ollama = {"on": False}
    monkeypatch.setattr(pc_ai_link, "register", lambda u, k: ("down", "말"))
    monkeypatch.setattr(pc_ai_link, "gate_alive", lambda: True)
    monkeypatch.setattr(pc_ai_link, "ollama_alive", lambda: ollama["on"])
    warmed = []
    monkeypatch.setattr(pc_ai_link, "keep_warm", lambda: warmed.append(1))
    monkeypatch.setattr(pc_ai_link, "say", lambda text: None)
    link_, proc = pc_ai_link.Link("k"), _Proc()
    link_.proc, link_.url = proc, url
    for _ in range(10):
        link_.step()
    assert proc.killed is False and link_.proc is proc
    ollama["on"] = True
    for _ in range(pc_ai_link.RESTART_AFTER):
        link_.step()
    assert proc.killed is True and link_.proc is None  # 다음 바퀴에 새 터널을 켜고 새 주소를 알린다
    assert len(warmed) == 10 + pc_ai_link.RESTART_AFTER  # 돌 때마다 모델을 올려 두라고 알린다


def test_keep_warm_asks_ollama_to_hold_the_model_without_generating(monkeypatch):
    sent = []
    monkeypatch.setattr(pc_ai_link.httpx, "post", lambda url, json=None, timeout=None: sent.append((url, json)))
    pc_ai_link.keep_warm()
    assert sent and all(url.endswith("/api/generate") for url, _ in sent)
    assert all("prompt" not in body and body["keep_alive"] == "30m" for _, body in sent)  # 글을 만들지 않는다 → 토큰 0
    monkeypatch.setattr(pc_ai_link.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("Ollama 꺼짐")))
    pc_ai_link.keep_warm()  # Ollama 가 꺼져 있어도 창이 죽지 않는다
