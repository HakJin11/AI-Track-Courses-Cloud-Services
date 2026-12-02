"""같은 수요 묶음: 표현이 달라도 학습 목표가 같은 펀딩을 묶어 학생 수를 합쳐 센다 [기획서 ① ②].

- 묶는 기준: 같은 교육과정 과목이거나, 펀딩끼리의 학습 목표 유사도(bge-m3)가 기준값 이상 [기획서 ④ 의미 검색]
- 합계는 '중복 제외': 한 학생이 묶음 안의 두 펀딩에 신청했으면 한 명으로 센다 [기획서 ④ 서버 계산]
- 목표 도달 판정과 검토 목록 등록은 펀딩별 그대로다. 묶음은 학교가 검토할 때 보는 참고 숫자다 [결정]

기준값(기본 0.75)은 측정으로 정했다: 시드의 서로 다른 펀딩끼리는 최고 0.68,
같은 목표를 다른 말로 쓴 펀딩끼리는 0.72~0.90 (0.75 미만은 묶이지 않는다). 관리자가 기준 설정에서 바꾼다 [기획서 ⑥ 정확도 보정].
"""
import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import CLOSED, Application, Funding
from . import ai_client
from . import funding as fs


def _kind_label(f: Funding) -> str:
    return "비교과" if f.form == "비교과" else f"정규 {f.kind}"


def demand_groups(db: Session, session_id: str) -> dict:
    """이번 모집 학기의 펀딩을 같은 수요끼리 묶는다. 둘 이상 묶인 것만 돌려준다.

    모집이 끝난 펀딩도 넣는다: 검토는 모집 종료 뒤(학기말)에 하므로, 그때 묶음이 사라지면 안 된다 [기획서 ③ 검토 시점] [결정 12.3].
    """
    threshold = float(fs.get_setting(db, session_id, "group_threshold"))
    fundings = db.scalars(select(Funding).where(Funding.session_id == session_id).order_by(Funding.id)).all()
    n = len(fundings)
    vecs = [ai_client.from_blob(f.embedding) if f.embedding else None for f in fundings]
    dim = next((len(v) for v in vecs if v is not None), 0)
    vecs = [v if v is not None and len(v) == dim else None for v in vecs]  # 길이가 다른 벡터(모델 교체 흔적)는 비교하지 않는다

    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    links: dict[tuple[int, int], tuple[float | None, bool]] = {}  # (i, j) → (유사도, 같은 과목인가)
    for i in range(n):
        for j in range(i + 1, n):
            same_course = fundings[i].course_id is not None and fundings[i].course_id == fundings[j].course_id
            sim = float(np.dot(vecs[i], vecs[j])) if vecs[i] is not None and vecs[j] is not None else None
            if same_course or (sim is not None and sim >= threshold):
                links[(i, j)] = (sim, same_course)
                parent[find(j)] = find(i)

    members: dict[int, list[int]] = {}
    for i in range(n):
        members.setdefault(find(i), []).append(i)

    counts = fs.counts_for(db, [f.id for f in fundings])
    groups = []
    for idxs in members.values():
        if len(idxs) < 2:
            continue
        ids = [fundings[i].id for i in idxs]
        total = db.scalar(
            select(func.count(func.distinct(Application.student_id))).where(Application.funding_id.in_(ids))
        ) or 0
        summed = sum(counts[i] for i in ids)
        inside = [v for (a, b), v in links.items() if a in idxs and b in idxs]
        sims = [s for s, _ in inside if s is not None and s >= threshold]
        goal = max(fundings[i].goal_count for i in idxs)
        groups.append({
            "members": [
                {
                    "funding_id": fundings[i].id,
                    "title": fundings[i].title,
                    "kind_label": _kind_label(fundings[i]),
                    "proposer_role": fundings[i].proposer_role,
                    "count": counts[fundings[i].id],
                    "goal": fundings[i].goal_count,
                    "status_label": fs.STATUS_LABEL[fundings[i].status] + (
                        "" if fundings[i].status != CLOSED else (" (목표 도달)" if fundings[i].reached_at else " (미달)")
                    ),
                    "review_department": fundings[i].review_department.name,
                }
                for i in idxs
            ],
            "total": total,  # 중복 제외 합계
            "summed": summed,  # 단순 합
            "overlap": summed - total,  # 두 곳 이상에 신청한 학생 수만큼 줄어든 값
            "goal": goal,
            "reached": total >= goal,
            "any_member_reached": any(counts[fundings[i].id] >= fundings[i].goal_count for i in idxs),
            "similarity": round(max(sims), 2) if sims else None,
            "same_course": any(same for _, same in inside),  # 같은 교육과정 과목이라 묶인 쌍이 있다
        })
    groups.sort(key=lambda g: (-g["total"], g["members"][0]["funding_id"]))
    for no, g in enumerate(groups, 1):
        g["no"] = no
    return {
        "threshold": threshold,
        "groups": groups,
        "total": len(groups),
        "not_compared": sum(1 for v in vecs if v is None),  # 임베딩이 없어 비교하지 못한 펀딩 수 (AI 꺼짐)
        "notice": "학습 목표가 비슷한 펀딩을 묶어, 두 곳에 함께 신청한 학생은 한 명으로 센 합계입니다. "
                  "목표 도달 판정과 검토 목록 등록은 펀딩별 그대로이며, 묶음은 검토할 때 보는 참고 자료입니다.",
    }


GROUP_HEADERS = ["묶음", "펀딩명", "유형", "신청 인원", "묶음 합계(중복 제외)", "목표 인원", "합계 기준", "유사도", "검토 부서"]


def group_rows(result: dict) -> list[list]:
    """엑셀·미리보기용: 묶음의 펀딩마다 한 줄."""
    rows = []
    for g in result["groups"]:
        verdict = ("목표 도달" if g["any_member_reached"] else "합치면 목표 도달") if g["reached"] else "합쳐도 목표 미달"
        sim = "같은 과목" if g["similarity"] is None else f"{g['similarity']:.2f}" + (" · 같은 과목" if g["same_course"] else "")
        for m in g["members"]:
            rows.append([f"묶음 {g['no']}", m["title"], m["kind_label"], m["count"], g["total"], g["goal"], verdict, sim,
                         m["review_department"]])
    return rows
