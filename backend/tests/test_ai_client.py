"""AI가 꺼졌을 때 검색마다 기다리지 않는지 (시연이 멈추지 않게) [설계]"""
import pytest

from app.services import ai_client


class _DeadClient:
    def __init__(self):
        self.calls = 0
        self.embeddings = self

    def create(self, **_):
        self.calls += 1
        raise ConnectionError("연결 실패")


def test_failed_call_pauses_ai_for_a_while(monkeypatch):
    monkeypatch.undo()  # conftest 가 바꿔 둔 가짜 embed 를 되돌려 진짜 함수를 검사
    dead = _DeadClient()
    monkeypatch.setattr(ai_client, "get_client", lambda: dead)
    monkeypatch.setattr(ai_client, "_down_until", 0.0)
    for _ in range(3):
        with pytest.raises(ai_client.AIUnavailable):
            ai_client.embed(["검색어"])
    assert dead.calls == 1  # 첫 실패 뒤에는 AI 서버를 다시 두드리지 않는다

    monkeypatch.setattr(ai_client, "_down_until", 0.0)  # 쉬는 시간이 지나면 다시 시도
    with pytest.raises(ai_client.AIUnavailable):
        ai_client.embed(["검색어"])
    assert dead.calls == 2
