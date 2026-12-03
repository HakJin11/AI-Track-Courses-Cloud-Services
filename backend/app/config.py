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

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "ollama")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen3:4b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")
EMBED_TIMEOUT = float(os.getenv("EMBED_TIMEOUT", "8"))
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30"))

FRONTEND_DIST = ROOT / "frontend" / "dist"

# 화면에 쓰는 학기 표기
SITE_TITLE = "2026학년도 동계계절학기 수강신청"  # [스크린샷] 헤더 그대로
RECRUIT_SEMESTER = "2026학년도 2학기"  # 모집 시기 = 개설 희망 학기의 직전 학기 [기획서 ②]
TARGET_SEMESTER = "2027학년도 1학기"  # 개설 희망 학기 [목업]

SESSION_COOKIE = "demo_sid"
SESSION_KEEP_DAYS = 30
# 오래된 방문자 세션 자동 초기화 [결정 12.3]: 이 시간 넘게 쉬었다 돌아왔고 그사이 마감일이 지난 펀딩이 생겼으면
# 다음에 화면을 열 때 시연 데이터를 처음 상태로 되돌린다 (마감일이 지나 시연이 막히는 것 방지).
# 날짜만 바뀐 경우에는 방문자가 신청·개설해 둔 것을 그대로 둔다
SESSION_STALE_HOURS = float(os.getenv("SESSION_STALE_HOURS", "6"))
