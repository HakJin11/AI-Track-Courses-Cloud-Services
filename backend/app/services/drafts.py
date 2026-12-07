"""새 펀딩 초안 작성 (Qwen3-4B): 키워드로 제목·설명·학습 목표·계획서 초안을 만든다 [기획서 ③ ④].

개설자가 고친 뒤 게시한다. AI가 실패·지연되면 템플릿 초안으로 대체하고 그 사실을 알려 준다.
계획서 형식: 정규 15주 / 비교과 회차형 [기획서 ③]
"""
import time

from . import ai_client

REGULAR_WEEKS = 15
EXTRA_SESSIONS = 4
FALLBACK_NOTICE = "AI 초안을 지금 만들 수 없어 기본 양식으로 채웠습니다. 내용을 직접 고쳐 주세요."

_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "goals": {"type": "string"},
        "plan": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "description", "goals", "plan"],
}
_SYSTEM = "너는 대학 강의 개설 제안서를 쓰는 조교다. 한국어로만, 요청한 JSON 형식으로만 답한다."


def plan_length(form: str) -> int:
    return EXTRA_SESSIONS if form == "비교과" else REGULAR_WEEKS


def _as_items(topics: list[str]) -> list[dict]:
    return [{"no": i, "topic": t} for i, t in enumerate(topics, 1)]


def template_draft(keywords: list[str], form: str) -> dict:
    """AI 없이 만드는 기본 초안."""
    kws = [k for k in keywords if k] or ["새 주제"]
    main = kws[0]
    joined = ", ".join(kws)
    if form == "비교과":
        plan = [
            f"프로그램 안내 · {main} 살펴보기",
            f"{main} 기초 실습",
            f"{kws[1] if len(kws) > 1 else main} 활용 실습",
            "결과물 완성 · 발표",
        ]
        title = f"{' · '.join(kws[:2])} 특강"
    else:
        cycle = [kws[i % len(kws)] for i in range(4)]
        plan = [
            "수업 안내 · 학습 목표 공유",
            f"{cycle[0]} 기본 개념",
            f"{cycle[0]} 도구와 환경 준비",
            f"{cycle[1]} 기초",
            f"{cycle[1]} 실습",
            f"{cycle[2]} 기초",
            f"{cycle[2]} 실습",
            "중간 점검 · 진행 상황 발표",
            "프로젝트 주제 정하기",
            f"{cycle[3]} 응용",
            "프로젝트 구현 1",
            "프로젝트 구현 2",
            "중간 결과 점검과 개선",
            "결과물 정리",
            "최종 결과물 발표 · 돌아보기",
        ]
        title = f"{' · '.join(kws[:2])} 실습"
    return {
        "title": title[:40],
        "description": f"{joined}을(를) 직접 다뤄 보는 {'비교과 프로그램' if form == '비교과' else '수업'}을 제안합니다.",
        "goals": f"{main}의 기본 개념을 이해하고 {joined} 관련 실습으로 결과물을 완성한다.",
        "plan": _as_items(plan),
    }


def generate(keywords: list[str], form: str, category: str | None, department: str | None,
             grade_min: int, grade_max: int) -> dict:
    """초안 생성. 반환: title, description, goals, plan, source(ai/template), ms, notice"""
    started = time.perf_counter()
    n = plan_length(form)
    unit = "회차별" if form == "비교과" else "주차별"
    kind = "비교과 프로그램" if form == "비교과" else f"정규 강의({category or '전공'}{', ' + department if department else ''})"
    grades = f"{grade_min}학년" if grade_min == grade_max else f"{grade_min}~{grade_max}학년"
    user = (
        "학생이 듣고 싶은 수업의 제안서 초안을 써라.\n"
        f"- 키워드: {', '.join(keywords)}\n- 희망 형태: {kind}, 권장 학년: {grades}\n"
        "출력 JSON: title(20자 이내 수업 이름), description(개설자가 학교에 하는 제안 설명 1~2문장), "
        "goals(학습 목표 1문장, '~한다'로 끝남), "
        f"plan({unit} 계획, 정확히 {n}개의 문자열 배열. 각 항목은 주제만 25자 이내, 번호는 쓰지 않는다. "
        "첫 항목은 수업 안내, 마지막 항목은 결과물 발표)"
    )
    draft = None
    try:
        tries = 1 if ai_client.slow_model() else 2  # 생각이 긴 모델(학교 AX)은 한 번에 20~30초라 다시 하지 않는다
        for attempt in range(tries):  # 형식이 틀리거나 한자가 섞이면 한 번만 더 시도한다
            data = ai_client.chat_json(_SYSTEM, user, _SCHEMA, max_tokens=700, temperature=0.3 + 0.2 * attempt)
            title = str(data.get("title") or "").strip()
            description = str(data.get("description") or "").strip()
            goals = str(data.get("goals") or "").strip()
            plan = [str(p).strip() for p in (data.get("plan") or []) if str(p).strip()]
            ok = title and description and goals and len(plan) == n
            if ok and not ai_client.has_foreign_script(" ".join([title, description, goals, *plan])):
                draft = {"title": title[:40], "description": description[:400], "goals": goals[:300],
                         "plan": _as_items([p[:60] for p in plan])}
                break
    except ai_client.AIUnavailable:
        draft = None
    if draft is not None:
        source, notice = "ai", None
    else:
        draft = template_draft(keywords, form)
        source, notice = "template", FALLBACK_NOTICE
    return {**draft, "source": source, "notice": notice, "ms": round((time.perf_counter() - started) * 1000),
            "format": "비교과 회차형" if form == "비교과" else "정규 15주"}
