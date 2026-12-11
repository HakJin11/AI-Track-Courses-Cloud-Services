"""관리자 화면 (학교 측 전용): 검토 목록·계획서 갱신·엑셀·신고 처리·기준 설정 [기획서 ③ 관리자 화면]

의견 메시지 원문은 신고·차단된 것만 내보낸다. 그 밖에는 주제별 요약과 언급 인원만.
발신자는 익명 표시로 다루되, 신고된 메시지에 한해 발신자(가상 계정 학번·이름·학과)와 받은 개설자를 보여 준다 [결정 12.8]
"""
import hashlib
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, serializers
from ..db import get_db
from ..deps import Ctx, get_ctx
from ..models import Department, DictionaryWord, Funding, ModerationLog, Report, Sanction, Setting
from ..seed import data as seed_data
from ..services import ai_client, clock, export, groups, moderation, plan_update, ratelimit, topics
from ..services import funding as fs
from .fundings import _history

router = APIRouter(prefix="/api/admin", tags=["admin"])


def admin_ctx(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    if ctx.user.role != "admin":
        raise HTTPException(403, "관리자 계정만 볼 수 있습니다.")
    return ctx


def _alias(session_id: str, user_id: int) -> str:
    """발신자 익명 표시. 같은 사람은 같은 표시로 보이지만 누구인지는 알 수 없다."""
    return "익명-" + hashlib.sha1(f"{session_id}:{user_id}".encode()).hexdigest()[:4].upper()


# ---------- 학기말 검토 목록 ----------
@router.get("/review-items")
def review_items(department_id: int | None = None, kind: str | None = None,
                 ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """목표 도달 건이 자동 등록된 목록. 검토 부서(전공→학과, 교양→교양 담당 부서, 비교과→운영 부서)별로 거른다."""
    fs.close_expired(db, ctx.session_id)
    rows = export.review_rows(db, ctx.session_id, department_id, kind)
    all_rows = rows if not (department_id or kind) else export.review_rows(db, ctx.session_id)
    departments: dict[int, dict] = {}
    for r in all_rows:
        d = departments.setdefault(r["review_department_id"], {"id": r["review_department_id"], "name": r["review_department"], "count": 0})
        d["count"] += 1
    return {
        "total": len(rows),
        "items": rows,
        "departments": sorted(departments.values(), key=lambda d: d["id"]),
        "review_notice": "마감 후 전공은 학과, 교양은 교양 담당 부서, 비교과는 운영 부서가 기존 수요조사 때 함께 검토합니다.",
        "result_guide": export.RESULT_GUIDE,
        "result_notice": "개설 결과·폐강 여부·수강신청/MYDEX 전환 인원은 서비스화 후 학사 시스템과 연계해 기록합니다.",
    }


@router.get("/demand-groups")
def demand_groups(ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """같은 수요 묶음: 학습 목표가 비슷한 펀딩을 묶어 중복 제외 합계를 보여 준다 [기획서 ① ②]"""
    fs.close_expired(db, ctx.session_id)
    return groups.demand_groups(db, ctx.session_id)


def _admin_funding(db: Session, ctx: Ctx, funding_id: int) -> Funding:
    funding = db.scalar(select(Funding).where(Funding.id == funding_id, Funding.session_id == ctx.session_id))
    if funding is None:
        raise HTTPException(404, "펀딩을 찾을 수 없습니다.")
    return funding


def _plan_payload(db: Session, funding: Funding) -> dict:
    base = plan_update.base_syllabus(db, funding.id)
    latest = plan_update.latest_syllabus(db, funding.id)
    updated = latest if latest is not None and latest.source == "update" else None
    summary = topics.get_summary(db, funding.id)
    return {
        "status": funding.plan_status,  # pending(갱신 중) / done / failed / None(목표 도달 전)
        "unit": plan_update.unit_of(funding),
        "format": "비교과 회차형" if funding.form == "비교과" else "정규 15주",
        "base_items": base.items if base else [],
        "items": (updated or base).items if (updated or base) else [],
        "changes": updated.changes if updated else [],
        "method": updated.note if updated else None,  # AI 제안 / 규칙 기반 / 시드
        "updated_at": updated.created_at.isoformat(timespec="minutes") if updated else None,
        "topics": topics.public_topics(summary),
        "hidden_topics": topics.hidden_topic_count(summary),  # 3명 미만이 언급해 표시하지 않은 주제 수
        "topic_source": summary.source if summary else None,
        "message_count": summary.message_count if summary else 0,
        "sender_count": summary.sender_count if summary else 0,
        "disclaimer": export.PLAN_DISCLAIMER,
    }


@router.get("/fundings/{funding_id}")
def admin_funding(funding_id: int, ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """검토 자료 상세: 분포·이전 학기 이력·메시지 주제 요약·계획서(기존/갱신/근거). 메시지 원문은 없다."""
    funding = _admin_funding(db, ctx, funding_id)
    plan_update.run_now_if_waiting(db, funding)  # 대기열에 밀려 있으면 여기서 바로 갱신한다
    detail = serializers.funding_detail(db, funding, ctx.user, _history(db, funding))
    detail["plan"] = _plan_payload(db, funding)
    detail["result"] = {"open_result": funding.open_result, "was_cancelled": funding.was_cancelled,
                        "converted_count": funding.converted_count}
    return detail


@router.post("/fundings/{funding_id}/plan-update")
def rerun_plan_update(funding_id: int, ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """계획서 다시 갱신: 지금까지의 메시지로 주제 요약과 갱신본을 새로 만든다."""
    funding = _admin_funding(db, ctx, funding_id)
    if funding.status == fs.RECRUITING:
        raise HTTPException(409, "목표 인원에 도달한 펀딩만 계획서를 갱신합니다.")
    ratelimit.check("plan", ctx.session_id)
    plan_update.run(db, funding)
    return _plan_payload(db, funding)


# ---------- 엑셀 ----------
@router.get("/export/preview")
def export_preview(department_id: int | None = None, ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    rows = export.review_rows(db, ctx.session_id, department_id)
    grouped = groups.demand_groups(db, ctx.session_id)
    # 엑셀의 '신청자 명단' 시트에 몇 명이 들어가는지 (명단 자체는 엑셀에만 둔다 [결정 12.3])
    applicant_total = sum(len(export.applicant_rows(db, r["funding_id"], r["title"], r["kind_label"])) for r in rows)
    return {"headers": export.HEADERS, "rows": [export._row_values(r) for r in rows], "total": len(rows),
            "applicant_total": applicant_total, "applicant_headers": export.APPLICANT_HEADERS,
            "group_headers": groups.GROUP_HEADERS, "group_rows": groups.group_rows(grouped)}


@router.get("/export.xlsx")
def export_xlsx(department_id: int | None = None, ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """엑셀은 저장하지 않고 요청할 때 만들어 바로 응답한다."""
    content = export.build_workbook(db, ctx.session_id, department_id)
    name = f"강의펀딩_검토자료_{config.TARGET_SEMESTER.replace(' ', '')}_{clock.today().isoformat()}.xlsx"
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=review.xlsx; filename*=UTF-8''{quote(name)}"},
    )


# ---------- 신고 처리 · 제재 ----------
class ReportAction(BaseModel):
    action: str = Field(pattern="^(restrict|dismiss)$")
    minutes: int = Field(default=60, ge=1, le=7 * 24 * 60)


class SanctionAction(BaseModel):
    action: str = Field(pattern="^(release|extend)$")
    minutes: int = Field(default=60, ge=1, le=7 * 24 * 60)


class FalsePositiveAction(BaseModel):
    accept: bool
    word: str | None = Field(default=None, max_length=40)  # 예외 단어로 추가할 표현


@router.get("/moderation")
def moderation_board(ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """신고·자동 제재 목록. 원문은 신고된 메시지와 서버가 차단한 글만 보인다.

    신고된 메시지는 누가 누구에게 보냈는지(발신자 → 개설자)를 함께 준다. 차단 기록·제재 목록은 익명 표시 그대로이고,
    신고 행에는 익명 표시를 넣지 않는다(넣으면 두 목록에서 누구인지 이어진다). '문제없음'으로 닫은 신고도 발신자를 그대로 둔다.
    """
    sid = ctx.session_id
    logs = db.scalars(
        select(ModerationLog).where(ModerationLog.session_id == sid).order_by(ModerationLog.created_at.desc()).limit(100)
    ).all()
    sanctions = db.scalars(select(Sanction).where(Sanction.session_id == sid).order_by(Sanction.updated_at.desc())).all()
    states = {s.user_id: moderation.sanction_state(s) for s in sanctions}
    return {
        "reports": [
            {
                "id": r["id"], "status": r["status"], "reason": r["reason"], "body": r["body"],  # 신고된 원문
                "funding_title": r["funding_title"],
                "sender_info": r["sender_info"], "receiver_info": r["receiver_info"],
                "ai_flag": r["ai_flag"], "created_at": r["created_at"].isoformat(timespec="minutes"),
                "handled_at": r["handled_at"].isoformat(timespec="minutes") if r["handled_at"] else None,
                "sender_state": r["sender_state"],
            }
            for r in export.report_rows(db, sid)
        ],
        "blocked": [
            {
                "id": g.id, "category": g.category, "target": "의견 메시지" if g.target == "message" else "펀딩 게시글",
                "body": g.body, "matched": [m["text"] for m in g.matched], "sender": _alias(sid, g.user_id),
                "counted": g.counted, "fp_status": g.fp_status, "created_at": g.created_at.isoformat(timespec="minutes"),
            }
            for g in logs
        ],
        "sanctions": [
            {"id": s.id, "sender": _alias(sid, s.user_id), **states[s.user_id]}
            for s in sanctions if s.violations or states[s.user_id]["restricted"]
        ],
        "rules": {
            "warn_limit": moderation.WARN_LIMIT, "admin_limit": moderation.ADMIN_LIMIT,
            "short_minutes": moderation.SHORT_RESTRICT_MINUTES, "long_minutes": moderation.LONG_RESTRICT_MINUTES,
        },
    }


@router.get("/reports.xlsx")
def reports_xlsx(ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """신고 처리 내역 엑셀: 신고된 원문 · 발신자 · 받은 개설자 · 처리 결과. 요청할 때 만들어 바로 응답한다."""
    content = export.build_report_workbook(db, ctx.session_id)
    name = f"강의펀딩_신고처리내역_{clock.today().isoformat()}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=reports.xlsx; filename*=UTF-8''{quote(name)}"},
    )


@router.post("/reports/{report_id}/action")
def handle_report(report_id: int, body: ReportAction, ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """신고 처리: 발신자의 메시지 기능을 제한하거나, 문제없음으로 닫는다."""
    report = db.scalar(select(Report).where(Report.id == report_id, Report.session_id == ctx.session_id))
    if report is None:
        raise HTTPException(404, "신고를 찾을 수 없습니다.")
    if body.action == "restrict":
        moderation.restrict(db, ctx.session_id, report.message.sender_id, body.minutes)
        report.status = "restricted"
        message = f"발신자의 메시지 기능을 {body.minutes}분 제한했습니다."
    else:
        report.status = "dismissed"
        message = "문제없음으로 처리했습니다."
    report.handled_at = clock.now()
    db.commit()
    return {"message": message}


@router.post("/sanctions/{sanction_id}/action")
def handle_sanction(sanction_id: int, body: SanctionAction, ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """제한 해제 · 연장."""
    sanction = db.scalar(select(Sanction).where(Sanction.id == sanction_id, Sanction.session_id == ctx.session_id))
    if sanction is None:
        raise HTTPException(404, "제재 기록을 찾을 수 없습니다.")
    if body.action == "release":
        moderation.release(db, ctx.session_id, sanction.user_id)
        message = "제한을 해제했습니다."
    else:
        moderation.restrict(db, ctx.session_id, sanction.user_id, body.minutes)
        message = f"제한을 {body.minutes}분 연장했습니다."
    db.commit()
    return {"message": message}


@router.post("/moderation/logs/{log_id}/false-positive")
def handle_false_positive(log_id: int, body: FalsePositiveAction, ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """오탐 신고 처리: 받아들이면 예외 단어를 추가하고 그 위반을 세지 않은 것으로 되돌린다."""
    log = db.scalar(select(ModerationLog).where(ModerationLog.id == log_id, ModerationLog.session_id == ctx.session_id))
    if log is None:
        raise HTTPException(404, "차단 기록을 찾을 수 없습니다.")
    if body.accept:
        word = (body.word or "").strip()
        if word and not db.scalar(select(DictionaryWord.id).where(
                DictionaryWord.session_id == ctx.session_id, DictionaryWord.kind == "allow", DictionaryWord.word == word)):
            db.add(DictionaryWord(session_id=ctx.session_id, kind="allow", word=word))
        if log.counted:
            sanction = moderation.get_sanction(db, ctx.session_id, log.user_id)
            if sanction and sanction.violations > 0:
                sanction.violations -= 1
                if sanction.violations < moderation.WARN_LIMIT:
                    sanction.restricted_until = None
                    sanction.needs_admin = False
            log.counted = False
        log.fp_status = "accepted"
        message = "오탐으로 처리했습니다." + (f" 예외 단어 '{word}'을(를) 추가했습니다." if word else "")
    else:
        log.fp_status = "rejected"
        message = "차단을 유지합니다."
    db.commit()
    return {"message": message}


# ---------- 기준 설정 ----------
class SettingsIn(BaseModel):
    goal_regular: int = Field(ge=2, le=500)
    goal_extra: int = Field(ge=2, le=500)
    similarity_threshold: float = Field(ge=0.1, le=0.95)
    group_threshold: float | None = Field(default=None, ge=0.3, le=0.99)  # 보내지 않으면 그대로 둔다
    recruit_deadline: date


class WordIn(BaseModel):
    kind: str = Field(pattern="^(banned|allow|topic|synonym)$")
    word: str = Field(min_length=1, max_length=40)
    extra: str | None = Field(default=None, max_length=300)


def _set(db: Session, session_id: str, key: str, value: str) -> None:
    row = db.scalar(select(Setting).where(Setting.session_id == session_id, Setting.key == key))
    if row is None:
        db.add(Setting(session_id=session_id, key=key, value=value))
    else:
        row.value = value


def _settings_payload(db: Session, ctx: Ctx) -> dict:
    sid = ctx.session_id
    words = db.scalars(select(DictionaryWord).where(DictionaryWord.session_id == sid).order_by(DictionaryWord.id)).all()
    kinds = {"major": "전공 학과", "liberal": "교양 담당 부서", "extra": "비교과 운영 부서"}
    return {
        "goal_regular": int(fs.get_setting(db, sid, "goal_regular")),
        "goal_extra": int(fs.get_setting(db, sid, "goal_extra")),
        "similarity_threshold": float(fs.get_setting(db, sid, "similarity_threshold")),
        "group_threshold": float(fs.get_setting(db, sid, "group_threshold")),
        "recruit_deadline": fs.recruit_deadline(db, sid).isoformat(),
        "defaults": {"goal": int(seed_data.DEFAULT_SETTINGS["goal_regular"])},
        "dictionary": {
            kind: [{"id": w.id, "word": w.word, "extra": w.extra} for w in words if w.kind == kind]
            for kind in ("banned", "allow", "topic", "synonym")
        },
        "departments": [
            {"id": d.id, "name": d.name, "kind": kinds[d.kind]} for d in db.scalars(select(Department).order_by(Department.id))
        ],
        "ai_usage": ai_client.usage,
        "notes": {
            "goal": "20명은 시연용 검토 기준입니다. 운영 시 학교가 정규·비교과별 기준을 정합니다. 바꾸면 모집 중 펀딩에 바로 적용됩니다.",
            "similarity": "AI가 두 글의 뜻이 얼마나 비슷한지 0~1로 매긴 점수입니다. 1에 가까울수록 같은 뜻이고, 글자가 달라도 뜻이 같으면 높게 나옵니다.\n"
                          "(글을 숫자 1,024개로 바꾼 뒤, 두 묶음이 같은 방향을 가리키는 정도를 잽니다)",
            "threshold": "이 값보다 낮은 후보는 보여 주지 않고 '일치 후보 없음'으로 표시합니다.\n"
                         "예) 'LLM·챗봇·앱 개발' → LLM 앱 개발 실습 0.82 · 인공지능프로그래밍 0.59는 표시, 한국사의이해 0.29는 숨김\n"
                         "예) '요리 실습' → 가장 비슷한 것도 0.51이라 '일치 후보 없음'\n"
                         "0.52는 가상 제안 100건에서 정답을 놓치지 않으면서 엉뚱한 후보가 가장 적었던 값입니다.",
            "group": "펀딩과 펀딩 사이도 같은 방법으로 잽니다. 이 값 이상이면 같은 수요로 묶고, 두 곳에 모두 신청한 학생은 한 명으로 센 합계를 냅니다.\n"
                     "목표 도달은 펀딩별 그대로이고, 모집이 끝난 펀딩도 묶음에 넣습니다.\n"
                     "0.75는 측정에서 정했습니다: 서로 다른 수업끼리는 가장 높아도 0.68, 같은 수업을 다른 말로 쓴 펀딩은 0.72~0.90",
            "deadline": "새로 여는 펀딩의 모집 마감일입니다. 개설 희망 학기의 직전 학기에 한꺼번에 모집합니다.",
            "departments": "학과·운영 부서 목록은 서비스화 시 학사 정보와 연계합니다. 시연에서는 조회만 됩니다.",
        },
    }


@router.get("/settings")
def get_settings(ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    return _settings_payload(db, ctx)


@router.put("/settings")
def put_settings(body: SettingsIn, ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    """기준 저장. 목표 인원은 모집 중 펀딩에 바로 적용하고 다시 판정한다 [결정]"""
    sid = ctx.session_id
    if body.recruit_deadline < clock.today():
        raise HTTPException(400, "모집 마감일은 오늘 이후로 정해 주세요.")
    before = {f.id: f.status for f in db.scalars(select(Funding).where(Funding.session_id == sid))}
    _set(db, sid, "goal_regular", str(body.goal_regular))
    _set(db, sid, "goal_extra", str(body.goal_extra))
    _set(db, sid, "similarity_threshold", f"{body.similarity_threshold:.2f}")
    if body.group_threshold is not None:
        _set(db, sid, "group_threshold", f"{body.group_threshold:.2f}")
    _set(db, sid, "recruit_deadline", body.recruit_deadline.isoformat())
    db.flush()
    fs.apply_goal_settings(db, sid)
    db.commit()
    newly = [f for f in db.scalars(select(Funding).where(Funding.session_id == sid))
             if f.status == fs.REACHED and before.get(f.id) != fs.REACHED]
    for f in newly:  # 기준이 낮아져 새로 목표에 도달한 펀딩은 계획서도 갱신한다
        plan_update.schedule(sid, f.id)
    return {**_settings_payload(db, ctx), "message": "기준을 저장했습니다. 모집 중 펀딩의 목표 도달 여부를 다시 판정했습니다."}


@router.post("/dictionary", status_code=201)
def add_word(body: WordIn, ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    word = " ".join(body.word.split())
    if db.scalar(select(DictionaryWord.id).where(
            DictionaryWord.session_id == ctx.session_id, DictionaryWord.kind == body.kind, DictionaryWord.word == word)):
        raise HTTPException(409, "이미 사전에 있는 단어입니다.")
    if body.kind == "topic" and not (body.extra or "").strip():
        raise HTTPException(400, "주제에는 그 주제로 셀 표현을 쉼표로 나누어 넣어 주세요.")
    if body.kind == "synonym" and not (body.extra or "").strip():
        raise HTTPException(400, "같은 뜻으로 함께 찾을 말을 쉼표로 나누어 넣어 주세요.")
    db.add(DictionaryWord(session_id=ctx.session_id, kind=body.kind, word=word, extra=(body.extra or "").strip() or None))
    db.commit()
    return {**_settings_payload(db, ctx), "message": "사전에 추가했습니다."}


@router.delete("/dictionary/{word_id}")
def delete_word(word_id: int, ctx: Ctx = Depends(admin_ctx), db: Session = Depends(get_db)):
    row = db.scalar(select(DictionaryWord).where(DictionaryWord.id == word_id, DictionaryWord.session_id == ctx.session_id))
    if row is None:
        raise HTTPException(404, "사전에서 찾을 수 없습니다.")
    db.delete(row)
    db.commit()
    return {**_settings_payload(db, ctx), "message": "사전에서 지웠습니다."}
