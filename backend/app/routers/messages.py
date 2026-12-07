"""익명 의견 메시지 · 신고 · 내 제재 상태 · 내가 연 펀딩 [기획서 ③ 의견 메시지] [기획서 ④ 표현 점검]"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serializers
from ..db import get_db
from ..deps import Ctx, get_ctx
from ..models import CLOSED, Application, Funding, Message, ModerationLog, Report
from ..services import ai_client, clock, moderation, topics
from ..services import funding as fs

router = APIRouter(prefix="/api", tags=["messages"])

REPORT_REASONS = ["욕설·비하", "개인정보", "수업과 무관", "기타"]


class MessageIn(BaseModel):
    body: str = Field(min_length=20, max_length=300)  # 20자 이상: 한두 마디 장난 글을 줄인다 [결정 12.8]
    confirm: bool = False  # AI 수정 권고를 보고도 그대로 전송


class ReportIn(BaseModel):
    reason: str = Field(default="기타", max_length=50)


def _funding(db: Session, ctx: Ctx, funding_id: int) -> Funding:
    funding = db.scalar(select(Funding).where(Funding.id == funding_id, Funding.session_id == ctx.session_id))
    if funding is None:
        raise HTTPException(404, "펀딩을 찾을 수 없습니다.")
    return funding


@router.post("/fundings/{funding_id}/messages", status_code=201)
def send_message(funding_id: int, body: MessageIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """신청자가 개설자에게 보내는 익명 메시지. 서버가 최종 판정한다."""
    fs.close_expired(db, ctx.session_id)
    funding = _funding(db, ctx, funding_id)
    user = ctx.user
    if funding.status == CLOSED:
        raise HTTPException(409, "모집이 종료된 펀딩에는 메시지를 보낼 수 없습니다.")
    if funding.owner_id == user.id:
        raise HTTPException(400, "내가 연 펀딩입니다. 받은 메시지는 '의견 메시지' 탭에서 볼 수 있습니다.")
    applied = db.scalar(select(Application.id).where(Application.funding_id == funding.id, Application.student_id == user.id))
    if user.role != "student" or not applied:
        raise HTTPException(403, "이 펀딩을 신청한 학생만 개설자에게 의견을 보낼 수 있습니다.")

    state = moderation.sanction_state(moderation.get_sanction(db, ctx.session_id, user.id))
    if state["restricted"]:  # 제한 중에는 남은 시간을 알려 준다
        raise HTTPException(403, {"restricted": True, "sanction": state,
                                  "message": "메시지 기능이 잠시 제한되어 있습니다. 남은 시간이 지나면 다시 보낼 수 있습니다."})
    text = body.body.strip()
    blocked = moderation.screen(db, ctx.session_id, user, text, "message", funding.id)  # 금칙어·개인정보
    if blocked:
        raise HTTPException(422, blocked)
    spam = moderation.check_spam(db, ctx.session_id, user.id, text)  # 도배
    if spam:
        # 도배는 내용이 문제가 아니라 횟수가 문제다 → 원문은 남기지 않는다 (관리자는 신고·차단된 원문만 본다)
        db.add(ModerationLog(session_id=ctx.session_id, user_id=user.id, target="message", funding_id=funding.id, body="",
                             category=moderation.SPAM, matched=[], counted=False, created_at=clock.now()))
        db.commit()
        raise HTTPException(429, {"spam": True, "wait_seconds": spam["wait_seconds"],
                                  "message": f"{spam['reason']} 잠시 후 다시 보내주세요. ({spam['wait_seconds']}초 뒤)"})
    advice = moderation.ai_review(text, f"'{funding.title}' 개설자에게 보내는 수업 희망 의견")
    if advice and not body.confirm:  # 차단이 아니라 이유를 보여 주고 고치게 유도한다
        return {"status": "advisory", "advisory": advice}
    # 권고를 받고도 그대로 보낸 글은 그 사실과 이유를 기록해 둔다 (신고되면 관리자가 함께 본다) [결정]
    db.add(Message(session_id=ctx.session_id, funding_id=funding.id, sender_id=user.id, body=text, status="sent",
                   ai_flag=bool(advice), ai_reason=f"{advice['type']}: {advice['reason']}"[:300] if advice else None,
                   created_at=clock.now()))
    db.commit()
    return {"status": "sent", "message": "개설자에게 익명으로 전달했습니다.", "ai_checked": not ai_client.llm_paused()}


@router.get("/me/messages")
def my_messages(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """보낸 메시지(내 것)와 받은 메시지(내가 연 펀딩). 받은 메시지에는 발신자 정보가 없다."""
    user = ctx.user
    sent = db.scalars(
        select(Message).where(Message.session_id == ctx.session_id, Message.sender_id == user.id, Message.status == "sent")
        .order_by(Message.created_at.desc(), Message.id.desc())
    ).all()
    received = db.scalars(
        select(Message).join(Funding, Funding.id == Message.funding_id)
        .where(Message.session_id == ctx.session_id, Funding.owner_id == user.id, Message.status == "sent")
        .order_by(Message.created_at.desc(), Message.id.desc())
    ).all()
    reported = set(db.scalars(select(Report.message_id).where(Report.session_id == ctx.session_id)))
    return {
        "sent": [{"id": m.id, "funding_id": m.funding_id, "funding_title": m.funding.title, "body": m.body,
                  "created_at": m.created_at.isoformat(timespec="minutes")} for m in sent],
        "received": [{"id": m.id, "funding_id": m.funding_id, "funding_title": m.funding.title, "body": m.body,
                      "created_at": m.created_at.isoformat(timespec="minutes"), "reported": m.id in reported}
                     for m in received],  # sender_id 는 내보내지 않는다 (익명)
        "report_reasons": REPORT_REASONS,
        "sanction": moderation.sanction_state(moderation.get_sanction(db, ctx.session_id, user.id)),
    }


@router.post("/messages/{message_id}/report", status_code=201)
def report_message(message_id: int, body: ReportIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """개설자가 받은 메시지를 신고한다. 관리자는 신고된 메시지의 원문과 발신자만 확인한다 [결정 12.8]"""
    message = db.scalar(select(Message).where(Message.id == message_id, Message.session_id == ctx.session_id))
    if message is None or message.funding.owner_id != ctx.user.id:
        raise HTTPException(404, "받은 메시지를 찾을 수 없습니다.")
    if db.scalar(select(Report.id).where(Report.message_id == message.id)):
        raise HTTPException(409, "이미 신고한 메시지입니다.")
    db.add(Report(session_id=ctx.session_id, message_id=message.id, reporter_id=ctx.user.id, reason=body.reason,
                  status="open", created_at=clock.now()))
    db.commit()
    return {"message": "신고했습니다. 관리자가 신고된 메시지의 원문과 보낸 사람을 확인합니다."}


@router.get("/me/moderation")
def my_moderation(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    return moderation.sanction_state(moderation.get_sanction(db, ctx.session_id, ctx.user.id))


@router.post("/moderation/logs/{log_id}/false-positive")
def report_false_positive(log_id: int, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """오탐 신고: 정상 문장인데 막혔다고 알린다 → 관리자가 예외 단어를 보정한다."""
    log = db.scalar(select(ModerationLog).where(ModerationLog.id == log_id, ModerationLog.session_id == ctx.session_id,
                                                 ModerationLog.user_id == ctx.user.id))
    if log is None:
        raise HTTPException(404, "차단 기록을 찾을 수 없습니다.")
    if log.fp_status is None:
        log.fp_status = "open"
        db.commit()
    return {"message": "오탐 신고를 접수했습니다. 관리자가 확인해 예외 단어를 보정합니다."}


@router.get("/me/fundings")
def my_fundings(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """내가 연 펀딩(교수는 내 주제): 신청 인원, 학과·학년 분포, 메시지 주제 요약."""
    fs.close_expired(db, ctx.session_id)
    rows = db.scalars(
        select(Funding).where(Funding.session_id == ctx.session_id, Funding.owner_id == ctx.user.id).order_by(Funding.id.desc())
    ).all()
    counts = fs.counts_for(db, [f.id for f in rows])
    applied = serializers.applied_funding_ids(db, ctx.session_id, ctx.user)
    items = []
    for f in rows:
        messages = topics.sent_messages(db, f.id)
        topic_rows, _ = topics.build_topics(db, f, messages, use_ai=False)  # 화면용 간단 요약 (서버 계산)
        items.append({
            **serializers.funding_summary(f, counts[f.id], ctx.user, applied),
            "distribution": fs.distribution(db, f.id),
            "message_count": len(messages),
            "topics": [{"topic": t["topic"], "count": t["count"]} for t in topic_rows],
        })
    return {"total": len(items), "items": items}


@router.get("/me/nominations")
def my_nominations(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """교수: 학생들이 나를 희망 교수 후보로 지목한 펀딩 [기획서 ③ 희망 교수 후보] [기획서 ⑥ 교수 활용].

    개설자가 아니므로 의견 원문은 주지 않는다. 학교에 전달되는 것과 같은 요약(3명 이상이 언급한 주제와 인원)만 준다.
    """
    if ctx.user.role != "professor":
        raise HTTPException(403, "교수 계정만 볼 수 있습니다.")
    from ..models import FundingProfessor

    fs.close_expired(db, ctx.session_id)
    rows = db.scalars(
        select(Funding).join(FundingProfessor, FundingProfessor.funding_id == Funding.id)
        .where(Funding.session_id == ctx.session_id, FundingProfessor.professor_id == ctx.user.id)
        .order_by(Funding.id)
    ).all()
    counts = fs.counts_for(db, [f.id for f in rows])
    items = []
    for f in rows:
        messages = topics.sent_messages(db, f.id)
        topic_rows, _ = topics.build_topics(db, f, messages, use_ai=False)  # 언급 인원은 서버가 센다
        items.append({
            **serializers.funding_summary(f, counts[f.id], ctx.user, set()),
            "distribution": fs.distribution(db, f.id),
            "message_count": len(messages),
            "topics": [{"topic": t["topic"], "count": t["count"]} for t in topic_rows if t["count"] >= topics.MIN_PUBLIC_MENTIONS],
        })
    return {"total": len(items), "items": items}
