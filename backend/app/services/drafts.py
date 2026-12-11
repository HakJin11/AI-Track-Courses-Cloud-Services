"""새 펀딩 초안 작성 (Qwen3-4B): 키워드로 제목·설명·학습 목표·계획서 초안을 만든다 [기획서 ③ ④].

개설자가 고친 뒤 게시한다. AI가 실패·지연되면 템플릿 초안으로 대체하고 그 사실을 알려 준다.
계획서 형식: 정규 15주 / 비교과 회차형 [기획서 ③]
"""
import re
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Course, DictionaryWord, Funding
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

# 뜻 없는 키워드 [기획서 ④ 초안 작성] [결정 12.11]
# AI는 모르는 낱말도 그럴듯하게 풀어 쓴다(실제로 'DAWDAD' → '데이터 분석와 웹 개발'). 모델에게 "모르는 낱말을 골라라"고
# 시키면 아는 낱말까지 전부 모른다고 답해서 쓸 수 없었다. 그래서 서버가 판단한다.
_JAMO_ONLY = re.compile(r"^[ㄱ-ㅎㅏ-ㅣ\s]+$")  # 'ㅁㄴㅇㄹ'처럼 자음·모음만
_LATIN_ONLY = re.compile(r"^[A-Za-z0-9 .+#/_-]+$")
JAMO_MESSAGE = "자음·모음만으로 된 키워드({})는 뜻을 알 수 없습니다. 뜻이 있는 낱말로 넣어 주세요."
UNSURE_NOTICE = ("키워드 {}은(는) 이 사이트의 개설 강의·펀딩·키워드 사전에 없고 자주 쓰는 용어도 아닌 낱말입니다. "
                 "AI가 뜻을 짐작해서 썼을 수 있으니 초안 내용을 꼭 확인하고 고쳐 주세요.")
# 시드가 한글 위주('파이썬')라, 수업 키워드로 흔히 쓰는 영문 용어는 따로 적어 둔다 (없으면 Python도 모르는 낱말이 된다)
_COMMON_TERMS = frozenset("""
python java javascript typescript kotlin swift rust php ruby scala dart matlab c c++ c# r go
react vue angular node nodejs next nextjs spring django flask fastapi flutter android ios linux windows macos
unity unreal blender maya figma photoshop illustrator premiere aftereffects autocad cad sketch canva
html css sql mysql nosql mongodb api rest db git github docker kubernetes aws azure gcp cloud devops
ai ml dl llm gpt chatgpt nlp rag agent prompt langchain tensorflow pytorch pandas numpy opencv
ui ux app web game data bigdata iot vr ar xr metaverse blockchain security network server backend frontend fullstack
excel ppt powerpoint word notion tableau powerbi spss sas erp seo sns youtube
toeic toefl opic ielts gtq adsp sqld
it sw cs pc 3d 2d design marketing startup coding programming project study english
""".split())


def jamo_only(keywords: list[str]) -> list[str]:
    """자음·모음만으로 된 키워드. 초안도 게시도 받지 않는다."""
    return [k for k in keywords if _JAMO_ONLY.match(k)]


def unsure_keywords(db: Session, session_id: str, keywords: list[str]) -> list[str]:
    """영문·숫자로만 된 키워드 가운데 과목·펀딩·사전 어디에도 나오지 않는 낱말.

    진짜 용어(FastAPI)인지 아무 글자(DAWDAD)인지는 서버가 가릴 수 없다. 그래서 막지 않고,
    AI에게 뜻을 지어내지 말라고 덧붙이고 화면에 확인하라고 알린다. 한글 낱말은 가리지 못한다.
    """
    # 'UI/UX', 'llm app'처럼 여러 낱말이면 낱말마다 본다
    words: list[str] = []
    for k in keywords:
        if _LATIN_ONLY.match(k):
            for w in re.split(r"[\s/]+", k):
                # 두 글자 이하(R, Go, C)는 가릴 근거가 없어 넘어간다
                if len(w) > 2 and re.search("[A-Za-z]", w) and w.lower() not in _COMMON_TERMS and w not in words:
                    words.append(w)
    if not words:
        return []
    parts: list[str] = []
    for row in db.execute(select(Course.name, Course.keywords, Course.goals)):
        parts.extend(x or "" for x in row)
    # 시드 펀딩만 본다: 방문자가 'DAWDAD' 펀딩을 게시했다고 그 낱말이 아는 낱말이 되면 안 된다
    for row in db.execute(select(Funding.title, Funding.keywords, Funding.goals)
                          .where(Funding.session_id == session_id, Funding.seed_key.is_not(None))):
        parts.extend(x or "" for x in row)
    for row in db.execute(select(DictionaryWord.word, DictionaryWord.extra).where(DictionaryWord.session_id == session_id)):
        parts.extend(x or "" for x in row)
    known = " ".join(parts).lower()
    return [w for w in words if w.lower() not in known]


def _strip_gloss(text: str, unsure: list[str]) -> str:
    """'DAWDAD(데이터 분석와 웹 개발)'처럼 모르는 낱말 뒤에 AI가 붙인 괄호 풀이를 지운다."""
    for k in unsure:  # 낱말 앞에 다른 영문·숫자가 붙어 있으면(Download 속의 AD) 건드리지 않는다
        text = re.sub(r"(?<![A-Za-z0-9])(" + re.escape(k) + r")\s*[(（][^()（）]{0,60}[)）]", r"\1", text, flags=re.IGNORECASE)
    return text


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
             grade_min: int, grade_max: int, unsure: list[str] | None = None) -> dict:
    """초안 생성. 반환: title, description, goals, plan, source(ai/template), ms, notice

    unsure: 뜻이 확인되지 않은 키워드(unsure_keywords). 있을 때만 지시문에 한 줄을 덧붙이므로
    평소 키워드의 초안은 그대로다.
    """
    unsure = unsure or []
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
    if unsure:
        user += (f"\n주의: {', '.join(unsure)}은(는) 뜻이 확인되지 않은 낱말이다. 이 낱말은 뜻을 짐작하거나 지어내지 말고 "
                 "낱말 그대로만 쓴다. 뒤에 괄호로 풀이를 붙이지 않는다.")
    draft = None
    try:
        tries = 1 if ai_client.slow_model() else 2  # 생각이 긴 모델(학교 AX)은 한 번에 20~30초라 다시 하지 않는다
        for attempt in range(tries):  # 형식이 틀리거나 한자가 섞이면 한 번만 더 시도한다
            data = ai_client.chat_json(_SYSTEM, user, _SCHEMA, max_tokens=700, temperature=0.3 + 0.2 * attempt)
            title = _strip_gloss(str(data.get("title") or ""), unsure).strip()
            description = _strip_gloss(str(data.get("description") or ""), unsure).strip()
            goals = _strip_gloss(str(data.get("goals") or ""), unsure).strip()
            plan = [_strip_gloss(str(p), unsure).strip() for p in (data.get("plan") or []) if str(p).strip()]
            ok = title and description and goals and len(plan) == n
            if ok and not ai_client.has_foreign_script(" ".join([title, description, goals, *plan])):
                draft = {"title": title[:40], "description": description[:400], "goals": goals[:300],
                         "plan": _as_items([p[:60] for p in plan])}
                break
    except ai_client.AIUnavailable:
        draft = None
    if draft is not None:
        source = "ai"
        notice = UNSURE_NOTICE.format(", ".join(f"'{k}'" for k in unsure)) if unsure else None
    else:
        draft = template_draft(keywords, form)
        source, notice = "template", FALLBACK_NOTICE
    return {**draft, "source": source, "notice": notice, "ms": round((time.perf_counter() - started) * 1000),
            "format": "비교과 회차형" if form == "비교과" else "정규 15주"}
