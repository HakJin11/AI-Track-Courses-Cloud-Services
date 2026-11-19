"""검색 결과표: 표현이 다른 검색어로 의미 검색(bge-m3)과 키워드 검색을 나란히 비교한다 [STAGES 1단계 ⑤].

    cd backend
    python -m scripts.search_table                # 기본 검색어
    python -m scripts.search_table "검색어1" "검색어2"
    python -m scripts.search_table --all          # 기준값 없이 전체 순위(기준값 정할 때)
"""
import sys
import time

from sqlalchemy import select

from app.db import SessionLocal
from app.models import TEMPLATE_SESSION, CLOSED, Funding
from app.seed.seed import embed_missing, init_db
from app.services import ai_client
from app.services import funding as fs
from app.services import search as search_service

DEFAULT_QUERIES = [
    "LLM·챗봇·앱 개발",
    "AI로 서비스 만들기",
    "생성형 AI 실습",
    "대화형 인공지능 프로그램을 직접 만들어 보고 싶어요",
    "스마트폰 어플 만드는 수업",
    "유튜브 영상 편집 배우기",
    "서버에 내가 만든 걸 올리는 방법",
    "취업용 내 작품 홈페이지",
    "사람들 앞에서 말 잘하는 법",
    "양자역학과 천체물리",
    "맛있는 김치찌개 끓이는 법",
]


def label(row) -> str:
    return row.title if isinstance(row, Funding) else row.course.name


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    show_all = "--all" in sys.argv
    queries = args or DEFAULT_QUERIES
    init_db()
    with SessionLocal() as db:
        print("임베딩 준비:", embed_missing(db))
        sid = TEMPLATE_SESSION
        threshold = float(fs.get_setting(db, sid, "similarity_threshold"))
        print(f"유사도 기준값: {threshold}\n")
        for q in queries:
            started = time.perf_counter()
            try:
                sem = search_service.semantic_search(db, sid, q, -1.0 if show_all else threshold)
                ms = round((time.perf_counter() - started) * 1000)
            except ai_client.AIUnavailable as exc:
                print(f"[{q}] 의미 검색 실패: {exc}")
                continue
            kw = search_service.keyword_search(db, sid, q)
            print(f"■ {q}   ({ms}ms)")
            limit_c, limit_f = (5, 6) if show_all else (3, 5)
            if show_all:  # 순위 전체를 보려고 개수 제한을 푼다
                qvec = ai_client.embed_query(q)
                offs = search_service._offerings(db)
                funds = db.scalars(select(Funding).where(Funding.session_id == sid, Funding.status != CLOSED)).all()
                c_scores = sorted(zip(search_service.cosine(qvec, [o.course.embedding for o in offs]).tolist(), offs), key=lambda x: -x[0])
                f_scores = sorted(zip(search_service.cosine(qvec, [f.embedding for f in funds]).tolist(), funds), key=lambda x: -x[0])
                sem = {"courses": [(round(s, 2), [], r) for s, r in c_scores[:limit_c]], "fundings": [(round(s, 2), [], r) for s, r in f_scores[:limit_f]]}
            print("  의미  개설 강의:", ", ".join(f"{label(r)} {s:.2f}" for s, _, r in sem["courses"]) or "일치 후보 없음")
            print("  의미  펀딩    :", ", ".join(f"{label(r)} {s:.2f}" for s, _, r in sem["fundings"]) or "일치 후보 없음")
            print("  키워드 개설 강의:", ", ".join(f"{label(r)} {s:.2f}" for s, _, r in kw["courses"]) or "없음")
            print("  키워드 펀딩    :", ", ".join(f"{label(r)} {s:.2f}" for s, _, r in kw["fundings"]) or "없음")
            print()
        print("AI 사용량:", ai_client.usage)


if __name__ == "__main__":
    main()
