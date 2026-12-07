"""글 생성 AI: 내 PC(Qwen3-4B, 문지기·터널 경유)를 먼저 쓰고 안 되면 학교 AI로 [결정 12.8]"""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config
from app.services import ai_client
from scripts import ollama_gate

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
