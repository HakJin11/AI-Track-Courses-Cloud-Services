# DSU 강의 펀딩 시스템

학생이 원하는 수업을 제안(펀딩)하면, AI가 표현이 달라도 같은 학습 목표를 묶어 학생 수와 희망 내용을 학교에 전달하는 반응형 웹입니다.
동서대 수강신청 사이트 안에 메뉴 하나(강의 펀딩 시스템)가 추가된 형태로 만들었습니다. (DSU AI 챌린지 2026 A트랙)

- 로그인 없이 열립니다. 화면 오른쪽 위 **가상 계정 선택**에서 학생·교수·관리자 계정을 고릅니다.
- 방문자(브라우저)마다 시연 데이터가 따로 있어 여러 명이 동시에 써도 서로 영향을 주지 않습니다. **데모 초기화**는 내 화면만 처음 상태로 되돌립니다.
- 하루 넘게 지나 다시 방문하면(시드를 복사한 날이 지났고 6시간 이상 쉬었을 때) 화면을 열 때 시연 데이터가 자동으로 처음 상태로 돌아갑니다. 시간은 `SESSION_STALE_HOURS`로 바꿉니다.
- 모든 데이터는 가상 데이터입니다. 금전 결제는 없습니다.

## 구성

| 폴더 | 내용 |
|---|---|
| `backend/` | FastAPI + SQLAlchemy. API(`/api`)와 React 빌드 결과를 한 서비스로 서빙 |
| `frontend/` | React(Vite) + Tailwind |
| `docs/` | 기획서 정리본(`SPEC.md`), 개발 단계(`STAGES.md`), 목업·예시 화면 |

## 처음 한 번 준비

```powershell
# 1) AI 모델 (내 PC의 Ollama)
ollama pull bge-m3
ollama pull qwen3:4b

# 2) 백엔드
python -m venv .venv
.venv\Scripts\python -m pip install -r backend\requirements.txt

# 3) 프론트엔드
cd frontend
npm install
npm run build
cd ..

# 4) 환경변수 (기본값 그대로면 생략 가능)
copy .env.example .env
```

## 실행

```powershell
cd backend
..\.venv\Scripts\python -m app.main
```

브라우저에서 <http://localhost:8000> 을 엽니다. 서버는 `0.0.0.0`, 포트는 `PORT` 환경변수(기본 8000)입니다.
처음 실행하면 DB를 만들고 가상 데이터를 넣은 뒤, 과목·교수·펀딩을 bge-m3로 벡터화합니다.
Ollama가 꺼져 있어도 서버는 뜨고, 검색은 키워드 검색으로 대체됩니다(화면에 표시).

화면을 고치며 개발할 때는 터미널 두 개로:

```powershell
cd backend ; ..\.venv\Scripts\python -m app.main    # API (8000)
cd frontend ; npm run dev                           # 화면 (5173, /api 는 8000으로 전달)
```

## 환경변수 (`.env`)

| 이름 | 기본값 | 설명 |
|---|---|---|
| `DATABASE_URL` | SQLite 파일 `backend/app.db` | 배포 시 PostgreSQL 주소 |
| `PORT` | `8000` | 서버 포트 |
| `LLM_BASE_URL` | `http://localhost:11434/v1` | OpenAI 호환 주소 (Ollama ↔ 학교 `ax-local`) |
| `LLM_API_KEY` | `ollama` | 학교 서버를 쓸 때 발급받은 키 |
| `LLM_MODEL` | `qwen3:4b` | 초안·표현 점검 모델 |
| `EMBED_MODEL` | `bge-m3` | 의미 검색 모델 |
| `EMBED_TIMEOUT` | `8` | 임베딩 대기 시간(초). 넘으면 키워드 검색으로 대체 |

외부 유료 AI API(OpenAI·Claude 등)는 사용하지 않습니다.

## 자주 쓰는 명령

```powershell
cd backend
..\.venv\Scripts\python -m pytest -q                 # 테스트 (인원 집계·중복 차단·목표 판정·취소·세션 분리·검색)
..\.venv\Scripts\python -m app.seed.seed --reset     # DB를 지우고 시드를 다시 넣기
..\.venv\Scripts\python -m scripts.search_table      # 의미 검색 vs 키워드 검색 결과표
```

## 시연 순서 (1단계 범위)

1. 가상 계정 `가상학생05`(기본)로 **강의 펀딩 시스템 → 펀딩 찾기**
2. 키워드에 `LLM·챗봇·앱 개발` 검색 → 개설 강의(인공지능프로그래밍)와 유사 펀딩(LLM 앱 개발 실습 19/20)이 함께 표시
3. LLM 앱 개발 실습 **신청** → 20/20, 목표 도달, 소프트웨어전공 검토 목록에 등록
4. 다시 신청하면 차단, 가상 계정을 `가상관리자`로 바꾸면 검토 목록에서 확인
5. 가상 계정 선택 → **데모 초기화**로 19/20 상태로 되돌리기
