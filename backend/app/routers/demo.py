from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, serializers
from ..db import get_db
from ..deps import Ctx, get_ctx, picker_accounts
from ..models import Department, DemoSession
from ..services import ai_client, clock, demo, primary_link, ratelimit

router = APIRouter(prefix="/api", tags=["demo"])


def _payload(db: Session, ctx: Ctx) -> dict:
    session = db.get(DemoSession, ctx.session_id)
    accounts = picker_accounts(db)
    return {
        "site_title": config.SITE_TITLE,
        "recruit_semester": config.RECRUIT_SEMESTER,
        "target_semester": config.TARGET_SEMESTER,
        "today": clock.today().isoformat(),
        "seeded_on": session.seeded_on.isoformat() if session and session.seeded_on else None,
        "accounts": [serializers.account(u) for u in accounts],
        "default_user_id": accounts[0].id,
        "departments": [
            {"id": d.id, "name": d.name, "kind": d.kind}
            for d in db.scalars(select(Department).order_by(Department.id))
        ],
        "notices": serializers.NOTICES,
        # 표현 검토·초안에 쓰는 모델 이름 (화면의 "검토 중" 문구에 그대로 보여 준다)
        "ai_models": {"llm": ai_client.active_llm_model(), "embed": config.EMBED_MODEL, "slow": ai_client.slow_model()},
    }


@router.get("/demo/session")
def get_session(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """방문자 세션 확인(없으면 생성) + 가상 계정 목록. 화면이 가장 먼저 부른다.

    오래 쉬었다 돌아온 세션은 여기서 시드 상태로 되돌린다 (마감일이 지나 시연이 막히지 않게).
    """
    auto_reset = demo.reset_if_needed(db, ctx.session_id)
    out = _payload(db, ctx)
    out["auto_reset"] = auto_reset
    if auto_reset:
        out["message"] = "오랜만에 오셔서 시연 데이터를 처음 상태로 되돌렸습니다."
    return out


@router.post("/demo/reset")
def reset(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """데모 초기화: 이 방문자의 데이터만 시드 상태로 되돌린다."""
    demo.reset_session(db, ctx.session_id)
    return {**_payload(db, ctx), "message": "시연 데이터를 처음 상태로 되돌렸습니다."}


@router.get("/health")
def health(ai: bool = False, db: Session = Depends(get_db)):
    out = {"ok": True, "db": bool(db.scalar(select(Department.id).limit(1)))}
    if ai:  # 실제로 임베딩을 한 번 불러 본다 (/demo-check 용)
        ratelimit.check("health", "*")
        out["embedding"] = ai_client.check_embedding()
        primary_link.load(db)  # 내 PC가 알려 온 새 터널 주소가 있으면 그 주소로 확인
        out["llm_primary"] = ai_client.check_primary()  # 먼저 쓰는 내 PC의 AI (설정돼 있을 때)
        out["llm"] = ai_client.check_llm()
        out["llm_mode"] = ai_client._no_think_mode  # 서버가 받아 준 호출 방식
        out["llm_reasoning_extra"] = ai_client._reasoning_extra  # 생각하는 모델에 미리 더해 주는 토큰
        out["llm_slow_model"] = ai_client.slow_model()  # 그렇다면 AI 대기 시간을 늘려 쓴다
        if ai_client.last_llm_issue:
            out["llm_last_issue"] = ai_client.last_llm_issue  # 마지막으로 읽지 못한 응답의 모양 (비밀값 없음)
        out["usage"] = ai_client.usage
    return out


class PrimaryIn(BaseModel):
    base_url: str = Field(max_length=primary_link.MAX_LENGTH)


@router.post("/ai/primary")
def register_primary(body: PrimaryIn, request: Request, db: Session = Depends(get_db)):
    """내 PC를 켠 쪽(scripts.pc_ai_link)이 새 터널 주소를 알린다 [결정 12.10]

    문지기 열쇠를 아는 요청만 받고, 주소는 trycloudflare.com 터널 모양만 받는다. 답에는 주소를 넣지 않는다.
    주소가 바뀌었거나 꺼진 것으로 적혀 있으면 실제로 한 번 물어보고, 아니면 닿는지만 본다 (토큰 0).
    """
    given = request.headers.get("authorization", "")
    if not primary_link.key_ok(given[7:] if given.startswith("Bearer ") else ""):
        ratelimit.check("primary", "wrong-key")  # 틀린 요청만 센다 (남이 막 보내도 내 PC의 등록은 막히지 않게)
        raise HTTPException(403, "허용되지 않은 요청입니다.")
    if not primary_link.valid(body.base_url):
        raise HTTPException(422, "터널 주소 모양이 아닙니다.")
    changed = primary_link.register(db, body.base_url)
    if changed or not ai_client.primary_serving():
        state = ai_client.check_primary()
        ok, error = bool(state.get("ok")), state.get("error")
    else:
        ok = ai_client.ping_primary()
        error = None if ok else "내 PC의 문지기에 닿지 않습니다"
    return {"ok": ok, "changed": changed, "model": ai_client.active_llm_model(), "error": error}
