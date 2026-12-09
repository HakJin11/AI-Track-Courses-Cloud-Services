"""DSU 강의 펀딩 서버. API(/api)와 React 빌드 결과를 한 서비스로 같이 내보낸다 [설계].

    cd backend
    python -m app.main        # 0.0.0.0:PORT (기본 8000)
"""
import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .db import SessionLocal
from .routers import admin, create, demo, fundings, lookup, messages
from .seed.seed import embed_missing, init_db
from .services import primary_link


def _prepare_embeddings() -> None:
    """과목·교수·펀딩 임베딩을 채우고 모델을 미리 띄워 둔다. 실패해도 서버는 뜬다 (키워드 검색으로 대체)."""
    with SessionLocal() as db:
        result = embed_missing(db)
    print(f"[임베딩] {result}", flush=True)
    # 글 생성 모델도 미리 띄워 둔다 (첫 초안이 모델을 읽느라 늦지 않게)
    from .services import ai_client

    # 내 PC의 AI가 실제로 답하는지 먼저 확인해 둔다 (꺼져 있는데 화면에 내 PC 모델 이름이 나오지 않게)
    print(f"[내 PC의 AI] {ai_client.check_primary()}", flush=True)
    print(f"[글 생성 모델] {ai_client.check_llm()}", flush=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with SessionLocal() as db:  # 내 PC가 알려 둔 터널 주소가 있으면 그 주소를 쓴다 [결정 12.10]
        primary_link.load(db)
    if os.getenv("EMBED_ON_STARTUP", "1") == "1":
        threading.Thread(target=_prepare_embeddings, daemon=True).start()
        if config.LLM_PRIMARY_API_KEY:  # 내 PC를 쓰는 배포 주소에서만
            from .services import ai_client

            threading.Thread(target=ai_client.watch_primary, daemon=True).start()
    yield


app = FastAPI(title="DSU 강의 펀딩 시스템", lifespan=lifespan)
app.include_router(demo.router)
app.include_router(fundings.router)
app.include_router(lookup.router)
app.include_router(create.router)
app.include_router(messages.router)
app.include_router(admin.router)


@app.get("/api/{rest:path}", include_in_schema=False)
def api_not_found(rest: str):
    raise HTTPException(404, "없는 API입니다.")


if (config.FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    """React 화면. 빌드 결과에 있는 파일이면 그 파일을, 아니면 index.html 을 준다."""
    dist = config.FRONTEND_DIST.resolve()
    target = (dist / path).resolve()
    if path and target.is_file() and dist in target.parents:
        return FileResponse(target)
    index = dist / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    raise HTTPException(503, "화면이 아직 빌드되지 않았습니다. frontend 폴더에서 npm run build 를 실행하세요.")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=config.PORT)
