"""새 펀딩 개설 · 교수 주제 등록: 초안 생성 → 희망 교수 후보 → 표현 점검 → 게시 [기획서 ③ ④]"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..deps import Ctx, get_ctx
from ..models import Department, User
from ..services import ai_client, drafts, moderation, plan_update
from ..services import funding as fs
from .fundings import _history

router = APIRouter(prefix="/api", tags=["create"])


class DraftIn(BaseModel):
    keywords: list[str] = Field(min_length=1, max_length=6)
    form: str = Field(pattern="^(정규|비교과)$")
    category: str | None = None
    department_id: int | None = None
    grade_min: int = Field(ge=1, le=4)
    grade_max: int = Field(ge=1, le=4)


class PlanItem(BaseModel):
    no: int | None = None
    topic: str = Field(max_length=80)


class FundingIn(DraftIn):
    title: str = Field(min_length=2, max_length=40)
    description: str = Field(min_length=5, max_length=400)
    goals: str = Field(min_length=5, max_length=300)
    plan: list[PlanItem] = Field(min_length=2, max_length=15)
    professor_ids: list[int] = Field(default_factory=list, max_length=3)
    plan_source: str | None = Field(default=None, pattern="^(ai|template|owner)$")
    confirm: bool = False  # AI 수정 권고를 보고도 그대로 게시


class CheckIn(BaseModel):
    text: str = Field(max_length=2000)


def _writer(ctx: Ctx) -> None:
    if ctx.user.role not in ("student", "professor"):
        raise HTTPException(403, "학생·교수 계정만 쓸 수 있습니다.")


def _clean_keywords(raw: list[str]) -> list[str]:
    out = []
    for k in raw:
        k = " ".join(str(k).split())[:20]
        if k and k not in out:
            out.append(k)
    if not out:
        raise HTTPException(400, "키워드를 하나 이상 넣어 주세요.")
    return out


@router.post("/drafts")
def make_draft(body: DraftIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """키워드로 AI 초안(제목·설명·학습 목표·계획서)을 만든다. 저장하지 않는다 — 개설자가 고친 뒤 게시."""
    _writer(ctx)
    keywords = _clean_keywords(body.keywords)
    if moderation.check_rules(db, ctx.session_id, " ".join(keywords)):
        raise HTTPException(422, "키워드에 쓸 수 없는 표현이 들어 있습니다.")
    dept = db.get(Department, body.department_id) if body.department_id else None
    return drafts.generate(keywords, body.form, body.category, dept.name if dept else None, body.grade_min, body.grade_max)


@router.get("/professors")
def professors(q: str | None = None, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """희망 교수 후보. q(키워드·학습 목표)가 있으면 전공 분야가 가까운 순으로 추천한다."""
    rows = db.scalars(select(User).where(User.role == "professor").order_by(User.id)).all()
    scores: dict[int, float] = {}
    mode = "list"
    if q and q.strip():
        try:
            with_vec = [p for p in rows if p.embedding]
            if with_vec:
                import numpy as np

                qvec = ai_client.embed_query(q.strip())
                mat = np.vstack([ai_client.from_blob(p.embedding) for p in with_vec])
                for p, s in zip(with_vec, (mat @ qvec).tolist()):
                    scores[p.id] = round(s, 2)
                mode = "semantic"
        except ai_client.AIUnavailable:
            pass
        if mode != "semantic":  # AI가 꺼져 있으면 전공 분야 낱말 일치로 대신한다
            from ..services.search import tokenize

            for p in rows:
                hit = sum(1 for t in tokenize(q) if t in (p.field or "").lower())
                if hit:
                    scores[p.id] = float(hit)
            mode = "keyword"
    ranked = sorted(rows, key=lambda p: (-scores.get(p.id, 0), p.id))
    # 추천 표시: 의미 검색이면 유사도 기준값 이상, 낱말 일치면 하나라도 겹칠 때 (최대 3명)
    cut = float(fs.get_setting(db, ctx.session_id, "similarity_threshold")) if mode == "semantic" else 1.0
    recommended = {p.id for p in ranked[:3] if scores.get(p.id, 0) >= cut}
    return {
        "mode": mode,
        "items": [
            {
                "id": p.id, "name": p.name, "department": p.department.name if p.department else None,
                "field": p.field, "score": scores.get(p.id) if mode == "semantic" else None,
                "recommended": p.id in recommended,
            }
            for p in ranked
        ],
    }


@router.post("/moderation/check")
def moderation_check(body: CheckIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """입력 중 실시간 검사: 서버 규칙만 보고 걸리는 부분을 알려 준다 (제재는 세지 않는다)."""
    findings = moderation.check_rules(db, ctx.session_id, body.text)
    return {"ok": not findings, "findings": [f.as_dict() for f in findings]}


@router.post("/fundings", status_code=201)
def create_funding(body: FundingIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """게시. 서버 규칙 차단 → (AI 문맥 권고) → 신설·재개설·비교과 구분 → 저장·임베딩."""
    _writer(ctx)
    keywords = _clean_keywords(body.keywords)
    text = "\n".join([body.title, body.description, body.goals, " ".join(keywords), *[p.topic for p in body.plan]])
    blocked = moderation.screen(db, ctx.session_id, ctx.user, text, "funding")
    if blocked:
        raise HTTPException(422, blocked)
    if not body.confirm:
        advice = moderation.ai_review(f"{body.title}\n{body.description}\n{body.goals}", "강의 개설 제안글", post=True)
        if advice:
            return {"status": "advisory", "advisory": advice}
    data = body.model_dump()
    data["keywords"] = keywords
    try:
        funding = fs.create_funding(db, ctx.session_id, ctx.user, data)
    except fs.FundingError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    if funding.status == fs.REACHED:
        plan_update.schedule(ctx.session_id, funding.id)
    kind_note = {"신설": "교육과정에 없는 과목이라 '신설'로", "재개설": "교육과정에는 있고 이번 학기에 열리지 않은 과목이라 '재개설'로",
                 "비교과": "'비교과'로"}[funding.kind]
    return {
        "status": "created",
        "message": f"펀딩을 열었습니다. {kind_note} 구분했고, 검토 부서는 {funding.review_department.name}입니다.",
        "funding": serializers.funding_detail(db, funding, ctx.user, _history(db, funding)),
    }
