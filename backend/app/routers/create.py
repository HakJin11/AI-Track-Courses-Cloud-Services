"""새 펀딩 개설 · 교수 주제 등록: 초안 생성 → 희망 교수 후보 → 표현 점검 → 게시 [기획서 ③ ④]"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..deps import Ctx, get_ctx
from ..models import Department, ModerationLog, User
from ..services import ai_client, clock, drafts, moderation, plan_update, ratelimit, revision
from ..services import funding as fs
from .fundings import _history

router = APIRouter(prefix="/api", tags=["create"])

# 희망 교수 '추천' 표시 기준: 전공 분야와의 유사도 (측정: 맞는 교수 0.51~0.65, 무관한 교수 0.47 이하)
PROFESSOR_RECOMMEND_MIN = 0.5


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


class ReviseAskIn(BaseModel):
    instruction: str = Field(min_length=5, max_length=200)  # 어떻게 고칠지 한두 줄


class RevisionIn(BaseModel):
    description: str = Field(min_length=5, max_length=400)
    plan: list[PlanItem] = Field(min_length=2, max_length=15)
    confirm: bool = False  # AI 수정 권고를 보고도 그대로 반영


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


def _reject_jamo(keywords: list[str]) -> None:
    """'ㅁㄴㅇㄹ'처럼 자음·모음만으로 된 키워드는 받지 않는다. 금칙어 검사(초성 욕설) 뒤에 부른다 [결정 12.11]"""
    bad = drafts.jamo_only(keywords)
    if bad:
        raise HTTPException(400, drafts.JAMO_MESSAGE.format(", ".join(f"'{k}'" for k in bad)))


@router.post("/drafts")
def make_draft(body: DraftIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """키워드로 AI 초안(제목·설명·학습 목표·계획서)을 만든다. 저장하지 않는다 — 개설자가 고친 뒤 게시."""
    _writer(ctx)
    wait = ratelimit.wait_seconds("draft", ctx.session_id)
    keywords = _clean_keywords(body.keywords)
    found = moderation.check_rules(db, ctx.session_id, " ".join(keywords))
    if found:  # 어느 부분 때문인지 함께 알려 준다 (초안 단계라 위반으로 세지는 않는다)
        raise HTTPException(422, {"message": "키워드에 쓸 수 없는 표현이 들어 있습니다: " + ", ".join(f"'{f.text}'" for f in found),
                                  "findings": [f.as_dict() for f in found]})
    _reject_jamo(keywords)
    dept = db.get(Department, body.department_id) if body.department_id else None
    if wait:  # 요청이 몰렸을 때: 막지 않고 기본 양식으로 채워 준다 (시연이 멈추지 않게)
        return {**drafts.template_draft(keywords, body.form), "source": "template", "ms": 0,
                "format": "비교과 회차형" if body.form == "비교과" else "정규 15주",
                "notice": f"요청이 잠시 몰려 기본 양식으로 채웠습니다. {wait}초 뒤에 AI 초안을 다시 만들 수 있습니다."}
    return drafts.generate(keywords, body.form, body.category, dept.name if dept else None, body.grade_min, body.grade_max,
                           unsure=drafts.unsure_keywords(db, ctx.session_id, keywords))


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
    cut = PROFESSOR_RECOMMEND_MIN if mode == "semantic" else 1.0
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
    ratelimit.check("post", ctx.session_id)
    keywords = _clean_keywords(body.keywords)
    text = "\n".join([body.title, body.description, body.goals, " ".join(keywords), *[p.topic for p in body.plan]])
    blocked = moderation.screen(db, ctx.session_id, ctx.user, text, "funding")
    if blocked:
        raise HTTPException(422, blocked)
    _reject_jamo(keywords)
    advice = moderation.ai_review(f"{body.title}\n{body.description}\n{body.goals}", "강의 개설 제안글", post=True)
    if advice and not body.confirm:
        return {"status": "advisory", "advisory": advice}
    data = body.model_dump()
    data["keywords"] = keywords
    try:
        funding = fs.create_funding(db, ctx.session_id, ctx.user, data)
    except fs.FundingError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    if advice:  # 권고를 받고도 그대로 게시한 글은 관리자가 확인할 수 있게 기록한다 (위반으로 세지는 않는다) [결정]
        db.add(ModerationLog(
            session_id=ctx.session_id, user_id=ctx.user.id, target="funding", funding_id=funding.id,
            body=f"{funding.title} — {funding.description}"[:400], category="AI 권고",
            matched=[{"category": "AI 권고", "start": 0, "end": 0, "text": f"{advice['type']}: {advice['reason']}"}],
            counted=False, created_at=clock.now(),
        ))
        db.commit()
    if funding.status == fs.REACHED:
        plan_update.schedule(ctx.session_id, funding.id)
    kind_note = {"신설": "교육과정에 없는 과목이라 '신설'로", "재개설": "교육과정에는 있고 이번 학기에 열리지 않은 과목이라 '재개설'로",
                 "비교과": "'비교과'로"}[funding.kind]
    return {
        "status": "created",
        "ai_checked": not ai_client.llm_paused(),  # False 면 AI 문맥 점검 없이 서버 규칙만 확인한 것
        "message": f"{'주제를 등록했습니다' if ctx.user.role == 'professor' else '펀딩을 열었습니다'}. "
                   f"{kind_note} 구분했고, 검토 부서는 {funding.review_department.name}입니다.",
        "funding": serializers.funding_detail(db, funding, ctx.user, _history(db, funding)),
    }


# ---------- 개설자의 펀딩 수정 [기획서 ③] [결정 12.11] ----------
def _own_funding(db: Session, ctx: Ctx, funding_id: int, lock: bool = False):
    try:
        funding = fs._locked_funding(db, ctx.session_id, funding_id) if lock else None
    except fs.FundingError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    if funding is None:
        from .fundings import _get

        funding = _get(db, ctx, funding_id)
    try:
        revision.ensure_editable(funding, ctx.user)
    except fs.FundingError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return funding


@router.post("/fundings/{funding_id}/revision-draft")
def revision_draft(funding_id: int, body: ReviseAskIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """개설자가 적은 요청대로 AI가 설명·계획서를 고쳐 본다. 저장하지 않는다 — 개설자가 확인한 뒤 반영한다."""
    fs.close_expired(db, ctx.session_id)  # 마감일이 지난 펀딩은 먼저 닫는다 (모집 중에만 고친다)
    funding = _own_funding(db, ctx, funding_id)
    instruction = " ".join(body.instruction.split())
    found = moderation.check_rules(db, ctx.session_id, instruction)
    if found:  # 어느 부분 때문인지 함께 알려 준다 (제안 단계라 위반으로 세지는 않는다)
        raise HTTPException(422, {"message": "요청에 쓸 수 없는 표현이 들어 있습니다: " + ", ".join(f"'{f.text}'" for f in found),
                                  "findings": [f.as_dict() for f in found]})
    wait = ratelimit.wait_seconds("draft", ctx.session_id)
    if wait:  # 요청이 몰렸을 때: 막지 않고 직접 고치게 한다
        base = revision.current_plan(db, funding)
        return {"description": funding.description, "plan": [{"no": it["no"], "topic": it["topic"]} for it in (base.items if base else [])],
                "changed": [], "source": "none", "ms": 0,
                "notice": f"요청이 잠시 몰렸습니다. {wait}초 뒤에 다시 하거나 아래 칸에서 직접 고쳐 주세요."}
    return revision.propose(db, funding, instruction)


@router.patch("/fundings/{funding_id}")
def revise_funding(funding_id: int, body: RevisionIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """개설자가 확인한 수정 내용 반영. 서버 규칙 차단 → (AI 문맥 권고) → 설명 저장·계획서 새 판."""
    ratelimit.check("revise", ctx.session_id)
    fs.close_expired(db, ctx.session_id)
    funding = _own_funding(db, ctx, funding_id, lock=True)
    text = "\n".join([body.description, *[p.topic for p in body.plan]])
    blocked = moderation.screen(db, ctx.session_id, ctx.user, text, "funding", funding.id)
    if blocked:
        raise HTTPException(422, blocked)
    advice = None
    if " ".join(body.description.split()) != " ".join(funding.description.split()):  # 설명을 고쳤을 때만 AI 문맥 점검 (게시할 때와 같은 기준)
        db.commit()  # AI를 기다리는 동안 행을 잠가 두지 않는다
        advice = moderation.ai_review(f"{funding.title}\n{body.description}\n{funding.goals}", "강의 개설 제안글", post=True)
        if advice and not body.confirm:
            return {"status": "advisory", "advisory": advice}
        funding = _own_funding(db, ctx, funding_id, lock=True)
    try:
        revision.save(db, funding, body.description, [p.model_dump() for p in body.plan])
    except fs.FundingError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, exc.message) from None
    if advice:  # 권고를 받고도 그대로 반영한 글은 관리자가 확인할 수 있게 기록한다 (위반으로 세지는 않는다)
        db.add(ModerationLog(
            session_id=ctx.session_id, user_id=ctx.user.id, target="funding", funding_id=funding.id,
            body=f"{funding.title} — {funding.description}"[:400], category="AI 권고",
            matched=[{"category": "AI 권고", "start": 0, "end": 0, "text": f"{advice['type']}: {advice['reason']}"}],
            counted=False, created_at=clock.now(),
        ))
        db.commit()
    return {
        "status": "saved",
        "message": "수정 내용을 반영했습니다. 신청자가 보는 펀딩 상세에 '개설자가 수정함'으로 표시됩니다.",
        "funding": serializers.funding_detail(db, funding, ctx.user, _history(db, funding)),
    }
