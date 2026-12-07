"""환경변수 설정. 로컬(Ollama·SQLite)과 학교 배포(ax-local·PostgreSQL)를 값만 바꿔 전환한다."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]  # 저장소 루트
load_dotenv(ROOT / ".env")


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return f"sqlite:///{(ROOT / 'backend' / 'app.db').as_posix()}"
    # 배포 환경이 주는 주소 형태를 SQLAlchemy + psycopg3 형태로 맞춘다
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    elif url.startswith("sqlite:///"):
        # 상대 경로는 어디서 실행하든 저장소 루트 기준으로 푼다 (backend 폴더에서 실행해도 같은 파일)
        path = url[len("sqlite:///"):]
        if path and path != ":memory:" and not Path(path).is_absolute():
            url = f"sqlite:///{(ROOT / path).resolve().as_posix()}"
    return url


DATABASE_URL = _database_url()
PORT = int(os.getenv("PORT", "8000"))

# 외부 유료 AI API는 쓰지 않는다 [기획서 ④] [신청서]. 이런 주소가 들어오면 AI를 끄고 대체 동작(키워드 검색·템플릿)으로 간다.
PAID_AI_HOSTS = ("api.openai.com", "api.anthropic.com", "generativelanguage.googleapis.com", "openrouter.ai",
                 "api.mistral.ai", "api.groq.com", "api.together.xyz", "api.cohere.com", "api.x.ai")
AI_BLOCKED = False


def _ai_endpoint() -> tuple[str, str, str, str]:
    """(주소, 키, 글 생성 모델, 임베딩 모델)

    1) LLM_BASE_URL 이 있으면 그것 (내 PC의 Ollama 등) — 기본 모델 qwen3:4b / bge-m3
    2) 없고 OPENAI_BASE_URL 이 있으면 그것 — 학교 AX 플레이그라운드가 프로젝트에 넣어 주는 이름 [대회 안내]
       기본 모델 ax-local / ax-embed (교내 GPU, 무료)
    3) 둘 다 없으면 내 PC의 Ollama
    모델 이름은 LLM_MODEL · EMBED_MODEL 로 언제든 바꾼다.
    """
    global AI_BLOCKED
    own, school = os.getenv("LLM_BASE_URL", "").strip(), os.getenv("OPENAI_BASE_URL", "").strip()
    if own:
        base, key, llm, embed = own, os.getenv("LLM_API_KEY", "").strip() or "ollama", "qwen3:4b", "bge-m3"
    elif school:
        base, key = school, os.getenv("OPENAI_API_KEY", "").strip() or "none"
        llm = os.getenv("AX_CHAT_MODEL", "").strip() or "ax-local"  # AX 가 함께 넣어 주는 모델 이름
        embed = os.getenv("AX_EMBED_MODEL", "").strip() or "ax-embed"
    else:
        base, key, llm, embed = "http://localhost:11434/v1", "ollama", "qwen3:4b", "bge-m3"
    if any(host in base.lower() for host in PAID_AI_HOSTS):
        AI_BLOCKED = True
        base, key = "http://127.0.0.1:9/v1", "blocked"  # 닿지 않는 주소 → 모든 AI 호출이 대체 동작으로 간다
    return base, key, os.getenv("LLM_MODEL", "").strip() or llm, os.getenv("EMBED_MODEL", "").strip() or embed


LLM_BASE_URL, LLM_API_KEY, LLM_MODEL, EMBED_MODEL = _ai_endpoint()


def _primary_llm() -> tuple[str, str, str]:
    """먼저 쓸 글 생성 AI (주소, 열쇠, 모델). 비어 있으면 위의 AI 하나만 쓴다 [결정 12.8].

    배포 주소(학교 AX)가 인터넷 터널을 거쳐 내 PC의 Qwen3-4B(기획서 ④ 그대로)를 먼저 쓰고,
    내 PC가 꺼져 있거나 답이 없으면 위의 AI(학교 ax-local)로 넘어간다. 주소는 내 PC의 문지기(scripts/ollama_gate.py)다.
    """
    global AI_BLOCKED
    base = os.getenv("LLM_PRIMARY_BASE_URL", "").strip()
    if base and any(host in base.lower() for host in PAID_AI_HOSTS):
        AI_BLOCKED = True
        return "", "", ""  # 외부 유료 AI 주소는 쓰지 않는다
    return base, os.getenv("LLM_PRIMARY_API_KEY", "").strip(), os.getenv("LLM_PRIMARY_MODEL", "").strip() or "qwen3:4b"


LLM_PRIMARY_BASE_URL, LLM_PRIMARY_API_KEY, LLM_PRIMARY_MODEL = _primary_llm()
LLM_PRIMARY_TIMEOUT = float(os.getenv("LLM_PRIMARY_TIMEOUT", "20"))

# 유사도 기준값은 임베딩 모델마다 다르다 (bge-m3 로 잰 값이 시드 기본값). 다른 모델로 바꾸면 측정 1을 다시 재고
# 여기 환경변수로 넣는다. 새로 만드는 DB의 기본값만 바뀌고, 관리자 기준 설정에서도 바꿀 수 있다 [기획서 ⑥ 정확도 보정]
THRESHOLD_OVERRIDES = {
    key: value
    for key, value in {
        "similarity_threshold": os.getenv("SIMILARITY_THRESHOLD", "").strip(),
        "group_threshold": os.getenv("GROUP_THRESHOLD", "").strip(),
        "same_topic_threshold": os.getenv("SAME_TOPIC_THRESHOLD", "").strip(),
    }.items()
    if value
}
EMBED_TIMEOUT = float(os.getenv("EMBED_TIMEOUT", "8"))
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30"))

FRONTEND_DIST = ROOT / "frontend" / "dist"

# 화면에 쓰는 학기 표기
SITE_TITLE = "2026학년도 동계계절학기 수강신청"  # [스크린샷] 헤더 그대로
RECRUIT_SEMESTER = "2026학년도 2학기"  # 모집 시기 = 개설 희망 학기의 직전 학기 [기획서 ②]
TARGET_SEMESTER = "2027학년도 1학기"  # 개설 희망 학기 [목업]

SESSION_COOKIE = "demo_sid"
SESSION_KEEP_DAYS = 30
# 방문자 세션 자동 초기화 [결정 12.3]: 마지막으로 쓴 뒤 이 시간 넘게 쉬었다 돌아오면
# 다음에 화면을 열 때 시연 데이터를 처음 상태로 되돌린다. 쓰는 동안에는 되돌리지 않는다
SESSION_STALE_HOURS = float(os.getenv("SESSION_STALE_HOURS", "6"))
