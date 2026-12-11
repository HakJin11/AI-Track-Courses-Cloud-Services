"""내 PC의 AI를 배포 주소에 잇는다: 터널을 켜고, 새 주소를 배포 서버에 알리고, 끊기면 다시 켠다 [결정 12.10]

    python -m scripts.pc_ai_link          # 내PC_AI_켜기.cmd 가 문지기와 함께 켠다

터널 주소는 켤 때마다 바뀐다. 전에는 AX 화면의 환경변수를 손으로 고쳐야 했고, 12.9에 PC가 재시작된 뒤
고치지 못해 배포 주소가 학교 AI로만 답했다. 이제 이 프로그램이 새 주소를 배포 서버에 직접 알린다.

- 열쇠는 문지기와 같은 .env.gate 를 쓴다 (화면·기록에 찍지 않는다)
- 배포 서버가 "내 PC에 닿는다"고 답할 때까지 다시 알리고, 그 뒤에는 1분마다 확인한다
- 배포 서버가 계속 닿지 않는다고 하면 터널을 새로 켠다 (주소가 바뀌어도 다시 알리므로 손댈 것이 없다)
- 돌 때마다 Ollama 에 모델을 계속 올려 두라고 알린다 (5분 쉬면 내려가 첫 답이 2초쯤 늦어진다)
- 배포 주소: 환경변수 DEPLOY_URL (기본은 제출 주소)
"""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import httpx

from scripts import ollama_gate

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "tunnel.log"
SITE = os.getenv("DEPLOY_URL", "https://dsu-funding.ax.dongseo.ac.kr").rstrip("/")
GATE = f"http://127.0.0.1:{ollama_gate.PORT}"
CLOUDFLARED = os.getenv("CLOUDFLARED") or shutil.which("cloudflared") or r"C:\Program Files (x86)\cloudflared\cloudflared.exe"
ADDRESS = re.compile(r"https://[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com")
OK_EVERY, RETRY_EVERY = 60, 15  # 초: 이어진 뒤 확인 간격 / 안 이어졌을 때 다시 알리는 간격
RESTART_AFTER = 20  # 배포 서버가 이만큼 잇달아(약 5분) 답을 못 받으면 터널을 새로 켠다 (측정: 새 터널은 약 90초 뒤부터 닿는다)


def say(text: str) -> None:
    print(f"{time.strftime('%m-%d %H:%M:%S')} {text}", flush=True)


def find_url(text: str) -> str | None:
    """터널 기록에서 가장 최근 주소를 찾는다."""
    found = ADDRESS.findall(text or "")
    return found[-1] if found else None


def stop_tunnel(proc: subprocess.Popen | None) -> None:
    """터널을 끄고 완전히 끝날 때까지 기다린다 (끝나기 전에는 기록 파일을 지울 수 없다)."""
    if proc is None:
        return
    try:
        proc.kill()
        proc.wait(timeout=10)
    except Exception:
        pass


def start_tunnel() -> subprocess.Popen:
    try:
        LOG.unlink(missing_ok=True)
    except OSError:  # 다른 터널이 아직 쓰는 중이면 비우기만 시도한다 (가장 최근 주소를 읽으므로 남아도 된다)
        pass
    return subprocess.Popen(
        [CLOUDFLARED, "tunnel", "--no-autoupdate", "--logfile", str(LOG), "--url", GATE],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def wait_url(proc: subprocess.Popen, seconds: int = 60) -> str | None:
    until = time.monotonic() + seconds
    while time.monotonic() < until and proc.poll() is None:
        if LOG.exists():
            url = find_url(LOG.read_text(encoding="utf-8", errors="ignore"))
            if url:
                return url
        time.sleep(1)
    return None


def gate_alive() -> bool:
    try:
        return httpx.get(f"{GATE}/health", timeout=3).status_code == 200
    except Exception:
        return False


def ollama_alive() -> bool:
    try:
        return httpx.get(f"{ollama_gate.OLLAMA}/api/tags", timeout=3).status_code == 200
    except Exception:
        return False


def keep_warm() -> None:
    """Ollama 가 모델을 내려놓지 않게 한다 (글을 만들지 않으므로 토큰 0).

    Ollama 는 5분 동안 요청이 없으면 모델을 내려놓는다. 12.11 측정: 그 뒤 첫 초안이 4.5~4.9초
    (올라와 있을 때 2.3초). 심사위원은 드문드문 오므로 거의 매번 그 느린 첫 호출을 겪는다.
    """
    for model in ollama_gate.ALLOWED_MODELS:
        try:
            httpx.post(f"{ollama_gate.OLLAMA}/api/generate", json={"model": model, "keep_alive": "30m"}, timeout=60)
        except Exception:
            pass


def register(url: str, key: str, client: httpx.Client | None = None) -> tuple[str, str]:
    """배포 서버에 주소를 알린다. (결과, 화면에 적을 말)을 돌려준다.

    결과: ok(이어짐) · down(서버가 내 PC의 답을 받지 못함) · wait(서버가 답하지 않음·배포 중)
          · key(열쇠가 다름) · old(옛 버전)
    """
    try:
        res = (client or httpx).post(f"{SITE}/api/ai/primary", json={"base_url": f"{url}/v1"},
                                     headers={"Authorization": f"Bearer {key}"}, timeout=60)
    except Exception as exc:
        return "wait", f"배포 주소가 답하지 않습니다 ({type(exc).__name__}). 잠시 뒤 다시 알립니다."
    if res.status_code == 403:
        return "key", "배포 쪽 LLM_PRIMARY_API_KEY 가 이 PC의 .env.gate 열쇠와 다릅니다. AX 추가 환경변수를 확인하세요."
    if res.status_code in (404, 405):
        return "old", "배포 주소가 아직 옛 버전입니다 (주소 등록 기능이 없음). 배포가 끝나면 이어집니다."
    if res.status_code != 200:
        return "wait", f"배포 주소가 {res.status_code} 로 답했습니다. 잠시 뒤 다시 알립니다."
    try:
        data = res.json()
    except ValueError:
        return "wait", "배포 주소의 답을 읽지 못했습니다 (배포 중일 수 있음). 잠시 뒤 다시 알립니다."
    if data.get("ok"):
        return "ok", f"배포 주소가 내 PC의 AI({data.get('model')})를 쓰고 있습니다."
    return "down", f"배포 주소가 내 PC에 아직 닿지 못합니다 ({data.get('error') or '확인 중'}). 새 터널은 1~2분 걸립니다."


class Link:
    """한 바퀴씩 도는 상태: 터널 프로세스, 주소, 잇달아 닿지 못한 횟수, 마지막으로 적은 말."""

    def __init__(self, key: str):
        self.key, self.proc, self.url, self.misses, self.last = key, None, None, 0, ""

    def step(self) -> float:
        """한 번 확인하고, 다음 확인까지 쉴 시간(초)을 돌려준다."""
        if self.proc is None or self.proc.poll() is not None:
            say("터널을 켭니다.")
            self.proc = start_tunnel()
            self.url, self.misses = wait_url(self.proc), 0
            if not self.url:
                say("터널 주소를 받지 못했습니다. 30초 뒤 다시 켭니다.")
                stop_tunnel(self.proc)
                self.proc = None
                return 30
            say(f"터널 주소: {self.url}")
        gate = gate_alive()
        keep_warm()
        state, text = register(self.url, self.key)
        # 문지기나 Ollama 가 꺼진 것은 터널 탓이 아니므로 터널을 새로 켜지 않는다.
        # (12.10 측정: 터널이 끊겼을 때도 Ollama 가 꺼졌을 때도 서버는 같은 오류를 받는다 → 이 PC에서 가린다)
        if not gate:
            state, text = "gate", "문지기가 꺼져 있습니다. '문지기 (내 PC AI)' 창이 열려 있는지 확인하세요."
        elif state == "down" and not ollama_alive():
            state, text = "ollama", "Ollama 가 꺼져 있습니다. Ollama 를 실행하면 다시 이어집니다."
        if text != self.last:
            say(text)
            self.last = text
        self.misses = self.misses + 1 if state == "down" else 0
        if self.misses >= RESTART_AFTER:
            say("터널을 새로 켭니다.")
            stop_tunnel(self.proc)
            self.proc = None
            return 1
        return OK_EVERY if state == "ok" else 300 if state == "key" else RETRY_EVERY


def main() -> None:
    link = Link(ollama_gate.load_key())
    say(f"배포 주소: {SITE}")
    try:
        while True:
            try:
                pause = link.step()
            except Exception as exc:  # 무슨 일이 있어도 창이 꺼지지 않게 (꺼지면 배포 주소가 학교 AI로만 답한다)
                say(f"확인 중 문제가 생겼습니다 ({type(exc).__name__}). 30초 뒤 다시 합니다.")
                pause = 30
            time.sleep(pause)
    finally:
        stop_tunnel(link.proc)


if __name__ == "__main__":
    main()
