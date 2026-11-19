from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..deps import Ctx, get_ctx
from ..models import CLOSED, Application, Funding, ReviewItem, Semester
from ..services import funding as fs
from ..services import search as search_service

router = APIRouter(prefix="/api", tags=["fundings"])


def _history(db: Session, funding: Funding) -> list[dict]:
    rows = search_service.history_for(db, funding)
    labels = {s.id: s.label for s in db.scalars(select(Semester))}
    out = []
    for h in rows:
        total = h.applicant_count
        depts = [k for k, n in sorted(h.dept_dist.items(), key=lambda kv: -kv[1]) if n >= fs.MIN_GROUP]
        out.append(
            {
                "semester": labels[h.semester_id],
                "title": h.title,
                "count": total,
                "goal": h.goal_count,
                "reached": h.reached,
                "result": "목표 도달" if h.reached else "미달",
                "departments": depts,  # 3명 이상인 학과만 이름으로
            }
        )
    return out


def _get(db: Session, ctx: Ctx, funding_id: int) -> Funding:
    funding = db.scalar(select(Funding).where(Funding.id == funding_id, Funding.session_id == ctx.session_id))
    if funding is None:
        raise HTTPException(404, "펀딩을 찾을 수 없습니다.")
    return funding


@router.get("/fundings")
def list_fundings(
    department_id: int | None = None,
    grade: int | None = Query(default=None, ge=1, le=4),
    kind: str | None = None,
    ctx: Ctx = Depends(get_ctx),
    db: Session = Depends(get_db),
):
    """모집 중 펀딩 목록 (목표 도달 후에도 마감 전이면 계속 보인다)."""
    fs.close_expired(db, ctx.session_id)
    stmt = select(Funding).where(Funding.session_id == ctx.session_id, Funding.status != CLOSED)
    if department_id:
        stmt = stmt.where(Funding.department_id == department_id)
    if grade:
        stmt = stmt.where(Funding.grade_min <= grade, Funding.grade_max >= grade)
    if kind:
        stmt = stmt.where(Funding.kind == kind)
    rows = db.scalars(stmt.order_by(Funding.id)).all()
    counts = fs.counts_for(db, [f.id for f in rows])
    applied = serializers.applied_funding_ids(db, ctx.session_id, ctx.user)
    return {
        "total": len(rows),
        "items": [serializers.funding_summary(f, counts[f.id], ctx.user, applied) for f in rows],
    }


@router.get("/fundings/{funding_id}")
def funding_detail(funding_id: int, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    fs.close_expired(db, ctx.session_id)
    funding = _get(db, ctx, funding_id)
    return serializers.funding_detail(db, funding, ctx.user, _history(db, funding))


@router.post("/fundings/{funding_id}/applications", status_code=201)
def apply(funding_id: int, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """신청 (펀딩별 1인 1표). 중복·마감은 서버가 막는다."""
    before = _get(db, ctx, funding_id).status
    try:
        funding = fs.apply(db, ctx.session_id, funding_id, ctx.user)
    except fs.FundingError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    detail = serializers.funding_detail(db, funding, ctx.user, _history(db, funding))
    reached_now = before != fs.REACHED and funding.status == fs.REACHED
    message = "신청했습니다."
    if reached_now:
        message = f"신청했습니다. 목표 인원 {funding.goal_count}명에 도달해 {detail['review_department']} 검토 목록에 등록되었습니다."
    return {"message": message, "reached_now": reached_now, "funding": detail}


@router.delete("/fundings/{funding_id}/applications/me")
def cancel(funding_id: int, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """신청 취소 (마감 전까지). 즉시 재집계한다."""
    before = _get(db, ctx, funding_id).status
    try:
        funding = fs.cancel(db, ctx.session_id, funding_id, ctx.user)
    except fs.FundingError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    detail = serializers.funding_detail(db, funding, ctx.user, _history(db, funding))
    reverted = before == fs.REACHED and funding.status == fs.RECRUITING
    message = "신청을 취소했습니다."
    if reverted:
        message = "신청을 취소했습니다. 목표 인원에 못 미치게 되어 검토 목록에서 빠졌습니다."
    return {"message": message, "reverted": reverted, "funding": detail}


@router.get("/me/applications")
def my_applications(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """내 신청 내역 (마감된 것 포함)."""
    fs.close_expired(db, ctx.session_id)
    rows = db.execute(
        select(Funding, Application.created_at)
        .join(Application, Application.funding_id == Funding.id)
        .where(Application.session_id == ctx.session_id, Application.student_id == ctx.user.id)
        .order_by(Application.created_at.desc())
    ).all()
    counts = fs.counts_for(db, [f.id for f, _ in rows])
    applied = {f.id for f, _ in rows}
    return {
        "total": len(rows),
        "items": [
            {**serializers.funding_summary(f, counts[f.id], ctx.user, applied), "applied_at": at.isoformat(timespec="minutes")}
            for f, at in rows
        ],
    }


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=100), ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """검색어로 개설 강의와 유사 펀딩을 함께 찾는다 → 학생이 학습 목표를 비교."""
    fs.close_expired(db, ctx.session_id)
    result = search_service.search(db, ctx.session_id, q.strip())
    fundings = result["fundings"]
    counts = fs.counts_for(db, [f.id for _, _, f in fundings])
    applied = serializers.applied_funding_ids(db, ctx.session_id, ctx.user)
    items = [
        {"type": "course", "score": score, "matched": matched, **serializers.offering(o)}
        for score, matched, o in result["courses"]
    ] + [
        {"type": "funding", "score": score, "matched": matched, **serializers.funding_summary(f, counts[f.id], ctx.user, applied)}
        for score, matched, f in fundings
    ]
    return {
        "query": q.strip(),
        "mode": result["mode"],  # semantic(의미 검색) / keyword(키워드 검색)
        "notice": result["notice"],
        "threshold": result["threshold"],
        "ms": result["ms"],
        "total": len(items),
        "no_match": not items,  # 일치 후보 없음 → 새 펀딩 개설 안내
        "items": items,
    }


@router.get("/admin/review-items")
def review_items(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """관리자 검토 목록 (목표 도달 건 자동 등록). 화면은 2단계, 1단계는 데이터 확인용."""
    if ctx.user.role != "admin":
        raise HTTPException(403, "관리자 계정만 볼 수 있습니다.")
    rows = db.scalars(
        select(ReviewItem).where(ReviewItem.session_id == ctx.session_id).order_by(ReviewItem.registered_at)
    ).all()
    counts = fs.counts_for(db, [r.funding_id for r in rows])
    return {
        "total": len(rows),
        "items": [
            {
                "funding_id": r.funding_id,
                "title": r.funding.title,
                "kind": r.funding.kind,
                "form": r.funding.form,
                "count": counts[r.funding_id],
                "goal": r.funding.goal_count,
                "review_department": r.department.name,
                "registered_at": r.registered_at.isoformat(timespec="minutes"),
            }
            for r in rows
        ],
    }
