"""강의·펀딩 검색 [기획서 ③ 펀딩 찾기] [기획서 ④ 의미 검색].

검색어 하나로 '개설 강의'와 '유사 펀딩'을 함께 찾아 학생이 학습 목표를 비교하게 한다.
- 의미 검색(bge-m3): 검색어와 학습 목표 벡터의 코사인 유사도. 기준값 미만이면 후보에서 뺀다.
- 키워드 검색: 단어 포함 여부. 의미 검색의 비교 기준이자, AI가 꺼졌을 때의 대체 수단.
"""
import re
import threading
import time

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CLOSED, Course, CourseOffering, DemandHistory, DictionaryWord, Funding
from . import ai_client
from . import funding as fs

MAX_COURSES = 3
MAX_FUNDINGS = 5
FALLBACK_NOTICE = "AI 의미 검색을 지금 사용할 수 없어 키워드 검색 결과를 표시합니다."
BUSY_NOTICE = "요청이 잠시 몰려 키워드 검색 결과를 표시합니다. 조금 뒤에 다시 검색하면 AI 의미 검색으로 찾습니다."

_TOKEN_RE = re.compile(r"[0-9a-z가-힣+#]+")
_PARTICLES = ("으로", "에서", "이랑", "하고", "을", "를", "이", "가", "은", "는", "의", "에", "로", "와", "과", "도", "만", "랑")
_STOPWORDS = {"수업", "강의", "과목", "관련", "배우고", "싶어요", "싶다", "싶은", "듣고", "하는", "있는", "대한", "위한", "및", "좀", "것"}


# ---------- 같은 말 묶음 (관리자 키워드 사전) ----------
def expand_query(db: Session, session_id: str, query: str) -> tuple[str, list[dict]]:
    """검색어에 사전의 말이 있으면 같은 뜻의 말을 덧붙인다 (ChatGPT → LLM, 챗봇) [기획서 ⑥ 정확도 보정].

    (넓힌 검색어, [{"word": 사전의 말, "adds": 덧붙인 말}]) 을 돌려준다. 화면에 무엇을 덧붙였는지 그대로 보여 준다.
    """
    rows = db.execute(
        select(DictionaryWord.word, DictionaryWord.extra)
        .where(DictionaryWord.session_id == session_id, DictionaryWord.kind == "synonym")
        .order_by(DictionaryWord.id)
    ).all()
    if not rows:
        return query, []
    low = query.lower()
    tokens = _TOKEN_RE.findall(low)
    extras: list[str] = []
    added: list[dict] = []
    for word, extra in rows:
        key = word.lower().replace(" ", "")
        if not key or not extra:
            continue
        # 낱말 그대로이거나 뒤에 한글(조사 등)만 붙은 경우: 'ChatGPT같은' 은 되고 'GPT4' 는 안 된다
        if not any(t == key or (t.startswith(key) and re.fullmatch(r"[가-힣]+", t[len(key):])) for t in tokens):
            continue
        adds = [a.strip() for a in extra.split(",")]
        adds = [a for a in adds if a and a.lower() not in low and a not in extras]
        if adds:
            extras += adds
            added.append({"word": word, "adds": ", ".join(adds)})
    return (f"{query} {' '.join(extras)}" if extras else query), added


# ---------- 키워드 검색 ----------
def tokenize(query: str) -> list[str]:
    out = []
    for tok in _TOKEN_RE.findall(query.lower()):
        if tok in _STOPWORDS:
            continue
        if re.fullmatch(r"[a-z0-9+#]", tok):  # 영문·숫자 한 글자는 뜻이 없어 제외
            continue
        if tok not in out:
            out.append(tok)
    return out


def _variants(tok: str) -> list[str]:
    """조사를 뗀 형태도 같이 본다 (챗봇을 → 챗봇)."""
    forms = [tok]
    if re.fullmatch(r"[가-힣]+", tok):
        for p in _PARTICLES:
            if tok.endswith(p) and len(tok) - len(p) >= 2:
                forms.append(tok[: -len(p)])
    return forms


def _contains(tok: str, text: str) -> bool:
    low = text.lower()
    if len(tok) == 1:  # 한 글자(앱, 웹 …)는 낱말로 떨어져 있을 때만 일치 ('법'이 '방법'에 걸리지 않게)
        return re.search(rf"(?<![가-힣]){re.escape(tok)}(?![가-힣])", low) is not None
    packed = low.replace(" ", "")
    return any(v in low or v in packed for v in _variants(tok))


def keyword_score(tokens: list[str], title: str, keywords: str, body: str) -> tuple[float, list[str]]:
    """단어 일치 점수(0~1)와 일치한 단어. 제목 1.0 / 키워드 0.8 / 학습 목표·설명 0.5"""
    if not tokens:
        return 0.0, []
    total, matched = 0.0, []
    for tok in tokens:
        if _contains(tok, title):
            total += 1.0
        elif _contains(tok, keywords):
            total += 0.8
        elif _contains(tok, body):
            total += 0.5
        else:
            continue
        matched.append(tok)
    return round(total / len(tokens), 2), matched


# ---------- 후보 ----------
def _offerings(db: Session) -> list[CourseOffering]:
    return db.scalars(
        select(CourseOffering).where(CourseOffering.semester_id == fs.site_semester_id(db)).order_by(CourseOffering.id)
    ).all()


def _open_fundings(db: Session, session_id: str) -> list[Funding]:
    return db.scalars(
        select(Funding).where(Funding.session_id == session_id, Funding.status != CLOSED).order_by(Funding.id)
    ).all()


def keyword_search(db: Session, session_id: str, query: str) -> dict:
    tokens = tokenize(query)
    courses, fundings = [], []
    for o in _offerings(db):
        c = o.course
        score, matched = keyword_score(tokens, c.name, c.keywords, c.goals)
        if score > 0:
            courses.append((score, matched, o))
    for f in _open_fundings(db, session_id):
        score, matched = keyword_score(tokens, f.title, f.keywords, f"{f.goals} {f.description}")
        if score > 0:
            fundings.append((score, matched, f))
    courses.sort(key=lambda x: -x[0])
    fundings.sort(key=lambda x: -x[0])
    return {"mode": "keyword", "courses": courses[:MAX_COURSES], "fundings": fundings[:MAX_FUNDINGS]}


# ---------- 의미 검색 ----------
_backfill_lock = threading.Lock()
_last_backfill = 0.0


def _try_backfill(db: Session) -> None:
    """임베딩이 비어 있으면 채워 본다 (1분에 한 번만 시도)."""
    global _last_backfill
    with _backfill_lock:
        if time.monotonic() - _last_backfill < 60:
            return
        _last_backfill = time.monotonic()
    from ..seed.seed import embed_missing

    embed_missing(db)


def cosine(query_vec: np.ndarray, blobs: list[bytes]) -> np.ndarray:
    """코사인 유사도는 서버에서 계산한다 (벡터는 저장할 때 길이 1로 맞춰 둠) [설계]"""
    mat = np.vstack([ai_client.from_blob(b) for b in blobs])
    return mat @ query_vec


def semantic_search(db: Session, session_id: str, query: str, threshold: float) -> dict:
    offerings = _offerings(db)
    fundings = _open_fundings(db, session_id)
    if any(o.course.embedding is None for o in offerings) or any(f.embedding is None for f in fundings):
        _try_backfill(db)
        offerings = [o for o in offerings if o.course.embedding is not None]
        fundings = [f for f in fundings if f.embedding is not None]
    if not offerings and not fundings:
        raise ai_client.AIUnavailable("임베딩이 아직 준비되지 않았습니다")
    qvec = ai_client.embed_query(query)

    def ranked(rows, blobs, limit):
        if not rows:
            return []
        scores = cosine(qvec, blobs)
        pairs = sorted(zip(scores.tolist(), rows), key=lambda x: -x[0])
        return [(round(s, 2), [], row) for s, row in pairs if s >= threshold][:limit]

    return {
        "mode": "semantic",
        "courses": ranked(offerings, [o.course.embedding for o in offerings], MAX_COURSES),
        "fundings": ranked(fundings, [f.embedding for f in fundings], MAX_FUNDINGS),
    }


def search(db: Session, session_id: str, query: str, keyword_only: bool = False) -> dict:
    """의미 검색을 먼저 하고, AI가 실패·지연되면 키워드 검색으로 대체한다 (시연이 멈추지 않게)."""
    threshold = float(fs.get_setting(db, session_id, "similarity_threshold"))
    started = time.perf_counter()
    notice = None
    query, expanded = expand_query(db, session_id, query)
    try:
        if keyword_only:  # 요청이 몰렸을 때: AI를 부르지 않고 키워드 검색으로 답한다
            raise ai_client.AIUnavailable("요청 한도")
        result = semantic_search(db, session_id, query, threshold)
    except ai_client.AIUnavailable:
        result = keyword_search(db, session_id, query)
        notice = BUSY_NOTICE if keyword_only else FALLBACK_NOTICE
    result["threshold"] = threshold
    result["notice"] = notice
    result["expanded"] = expanded  # 같은 말 묶음으로 덧붙인 말 (화면에 표시)
    result["ms"] = round((time.perf_counter() - started) * 1000)
    return result


# ---------- 반복 수요: 같은 주제의 이전 학기 기록 ----------
def history_for(db: Session, funding: Funding) -> list[DemandHistory]:
    """같은 주제 판정: 같은 교육과정 과목 / 같은 시드 주제 / 유사도 기준값 이상 [기획서 ② 미달 처리]"""
    rows = db.scalars(
        select(DemandHistory).where(DemandHistory.session_id == funding.session_id).order_by(DemandHistory.semester_id)
    ).all()
    threshold = float(fs.get_setting(db, funding.session_id, "same_topic_threshold"))
    fvec = ai_client.from_blob(funding.embedding) if funding.embedding else None
    out = []
    for h in rows:
        if h.funding_id == funding.id:
            continue
        same = (h.course_id is not None and h.course_id == funding.course_id) or (
            h.seed_key is not None and h.seed_key == funding.seed_key
        )
        if not same and fvec is not None and h.embedding:
            same = float(ai_client.from_blob(h.embedding) @ fvec) >= threshold
        if same:
            out.append(h)
    return out
