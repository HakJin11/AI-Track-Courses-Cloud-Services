"""내 PC의 Ollama 앞에 두는 문지기: 비밀 열쇠를 아는 요청만 글 생성(chat/completions)으로 넘긴다 [결정 12.8] [설계].

배포 주소(학교 AX)가 인터넷 터널을 거쳐 내 PC의 Qwen3-4B를 쓰게 할 때, Ollama 에는 비밀번호가 없어서
터널 주소가 알려지면 누구나 GPU를 쓸 수 있다. 그래서 터널은 Ollama 가 아니라 이 문지기에 연결한다.

    cd backend
    python -m scripts.ollama_gate              # 127.0.0.1:11500 에서 듣는다 (열쇠는 저장소 최상위 .env.gate)

- 열쇠: 처음 실행할 때 .env.gate 에 무작위로 만들어 둔다 (git 이 무시하는 파일). 배포 쪽 LLM_PRIMARY_API_KEY 와 같아야 한다
- 넘기는 것: POST /v1/chat/completions 하나, 모델은 qwen3:4b 만, max_tokens 2000 까지, 요청 본문 64KB 까지
- 한도: 1분에 120건 (넘으면 429). 임베딩·모델 목록·모델 내려받기 같은 다른 Ollama 기능은 넘기지 않는다
- GET /health: 문지기가 살아 있는지만 알려 준다 (열쇠 불필요, 내용 없음)
"""
import hmac
import os
import secrets
import threading
import time
from collections import deque
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parents[2]
KEY_FILE = ROOT / ".env.gate"
OLLAMA = os.getenv("GATE_UPSTREAM", "http://127.0.0.1:11434")
ALLOWED_MODELS = {m.strip() for m in os.getenv("GATE_MODELS", "qwen3:4b").split(",") if m.strip()}
MAX_TOKENS = 2000
MAX_BODY = 64 * 1024
PER_MINUTE = 120
PORT = int(os.getenv("GATE_PORT", "11500"))


def load_key() -> str:
    """열쇠를 .env.gate 에서 읽는다. 없으면 만들어 둔다 (화면에 찍지 않는다)."""
    key = os.getenv("GATE_KEY", "").strip()
    if key:
        return key
    if KEY_FILE.exists():
        for line in KEY_FILE.read_text(encoding="utf-8").splitlines():
            if line.startswith("GATE_KEY="):
                return line.split("=", 1)[1].strip()
    key = secrets.token_urlsafe(32)
    KEY_FILE.write_text(
        "# 내 PC의 AI 문지기 열쇠. 배포 쪽 LLM_PRIMARY_API_KEY 에 같은 값을 넣는다. 커밋 금지 (git 이 무시함)\n"
        f"GATE_KEY={key}\n",
        encoding="utf-8",
    )
    return key


LOG_FILE = ROOT / "gate.log"


def _log(line: str) -> None:
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(time.strftime("%m-%d %H:%M:%S ") + line + chr(10))


def create_app(key: str, upstream: str = OLLAMA, transport: httpx.BaseTransport | None = None) -> FastAPI:
    app = FastAPI(title="ollama-gate", docs_url=None, redoc_url=None, openapi_url=None)
    client = httpx.Client(base_url=upstream, timeout=120, transport=transport)
    hits: deque[float] = deque()
    lock = threading.Lock()

    def check_rate() -> None:
        now = time.monotonic()
        with lock:
            while hits and now - hits[0] > 60:
                hits.popleft()
            if len(hits) >= PER_MINUTE:
                raise HTTPException(429, "too many requests")
            hits.append(now)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        given = request.headers.get("authorization", "")
        if not given.startswith("Bearer ") or not hmac.compare_digest(given[7:].encode(), key.encode()):
            # 진단용: 열쇠 값은 남기지 않고, 받은 열쇠의 길이와 보낸 곳(Cloudflare 가 붙여 주는 주소)만 남긴다
            _log(f"거절 · 받은 열쇠 {len(given[7:]) if given.startswith('Bearer ') else 0}자 · 보낸 곳 {request.headers.get('cf-connecting-ip', '-')}")
            raise HTTPException(401, "unauthorized")
        raw = await request.body()
        if len(raw) > MAX_BODY:
            raise HTTPException(413, "too large")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "bad json") from None
        if not isinstance(body, dict) or body.get("model") not in ALLOWED_MODELS:
            raise HTTPException(400, "model not allowed")
        if body.get("stream"):
            raise HTTPException(400, "stream not allowed")
        body["max_tokens"] = min(int(body.get("max_tokens") or MAX_TOKENS), MAX_TOKENS)
        check_rate()
        try:
            res = client.post("/v1/chat/completions", json=body)
        except httpx.HTTPError:
            raise HTTPException(502, "upstream unavailable") from None
        return JSONResponse(res.json() if res.headers.get("content-type", "").startswith("application/json") else {},
                            status_code=res.status_code)

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
    def everything_else(path: str):  # 그 밖의 Ollama 기능은 넘기지 않는다
        raise HTTPException(404, "not found")

    return app


def main() -> None:
    import uvicorn

    key = load_key()
    print(f"문지기: http://127.0.0.1:{PORT} → {OLLAMA} (모델 {', '.join(sorted(ALLOWED_MODELS))}, 열쇠는 {KEY_FILE.name})", flush=True)
    uvicorn.run(create_app(key), host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
