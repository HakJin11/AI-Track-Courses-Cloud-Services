# AX 플레이그라운드 배포 순서

제출 주소는 AX 플레이그라운드(`이름.ax.dongseo.ac.kr`), 내 PC(Ollama)는 결선 당일 예비다 `[결정 11.27]`.
근거: challenge.ax.dongseo.ac.kr/guide/ax-playground, ax.dongseo.ac.kr/guide `[대회 안내]`

## 저장소에 준비해 둔 것

| 파일 | 하는 일 |
|---|---|
| `Dockerfile` (저장소 최상위) | 화면(React)을 빌드하고 FastAPI가 API와 화면을 한 서비스로 연다. `0.0.0.0`, 환경변수 `PORT` |
| `.dockerignore` | 빌드에 필요 없는 파일(문서·DB·실제 자료 사진 등)을 빼고 올린다 |
| `backend/app/config.py` | AX가 넣어 주는 `OPENAI_BASE_URL` · `OPENAI_API_KEY` · `DATABASE_URL` 을 그대로 읽는다. 이때 모델 기본값은 `ax-local`(글 생성) · `ax-embed`(임베딩) |
| `backend/app/services/ai_client.py` | 학교 모델이 모르는 옵션(JSON 스키마, thinking 끄기)은 하나씩 빼고 다시 부른다. 그래도 안 되면 키워드 검색·템플릿 초안으로 대체 |

배포 브랜치는 **`deploy`** 다. AX는 이 브랜치에 push 하면 2분 안팎으로 다시 배포한다. `main`은 평소처럼 커밋만 한다 `[결정]`.

## AX 화면에 넣을 값 (새 프로젝트)

| 칸 | 값 |
|---|---|
| 어떻게 시작할까요? | **내 Git 저장소** |
| Git 저장소 주소 | `https://github.com/HakJin11/AI-Track-Courses-Cloud-Services.git` |
| 브랜치 | **`deploy`** |
| 하위 폴더 | 비워 둔다 (Dockerfile이 최상위에 있음) |
| 앱 포트 | `8000` |
| 비공개 저장소 읽기 토큰 | 비워 둔다 (공개 저장소) |
| push하면 자동 재배포 | 켠다 |
| Dockerfile이 없고 자동 판별이 틀릴 때 | 건드리지 않는다 (Dockerfile이 있음) |
| 서비스 이름 | 예: `dsu-funding` → `https://dsu-funding.ax.dongseo.ac.kr` |
| 한 줄 설명 | 예: `DSU 강의 펀딩 시스템 (가상 데이터 시연)` |
| 데이터 등급 | **공개 데이터** — 전부 가상 데이터이고, '누구나'는 이 등급에서만 된다 |
| 공개 범위 | **누구나 (로그인 없이)** — 심사위원·투표자가 로그인 없이 연다 |
| 팀원 · 추가 환경변수 | 처음에는 비워 둔다. `LLM_BASE_URL` · `LLM_API_KEY` 를 넣으면 AX 모델 대신 그 주소를 쓰므로 **넣지 않는다** |

## 배포 뒤 확인 (위에서부터)

1. 빌드 로그가 `npm run build` → `pip install` → `uvicorn ... Application startup complete` 까지 가는지
2. `https://이름.ax.dongseo.ac.kr/api/health?ai=1` → `db: true`, `embedding.ok`, `llm.ok` 가 `true` 인지. `false`면 `error` 칸의 내용을 확인
3. 로그인하지 않은 창(시크릿 창)에서 주소를 열고: 검색 `LLM·챗봇·앱 개발` → LLM 앱 개발 실습 신청 19→20 → 가상관리자 → 계획서 갱신 → 엑셀 다운로드
4. 휴대폰으로도 한 번 열어 본다

## 모델이 바뀐 것에 대해 (중요)

- 측정 1·기준값(검색 0.52, 같은 수요 0.75)은 **bge-m3** 로 잰 값이다. `ax-embed`는 점수 분포가 다를 수 있다.
- 배포 주소에서 `LLM·챗봇·앱 개발` 검색 결과가 이상하면(전부 '일치 후보 없음'이거나 엉뚱한 후보가 많으면) 측정 1을 `ax-embed`로 다시 재서 기준값을 고른다.
  - AX 프로젝트 화면의 `.env` 값을 내 PC의 `.env`에 넣는다 (`OPENAI_BASE_URL`, `OPENAI_API_KEY`. `LLM_BASE_URL`은 지우거나 주석 처리). 키는 커밋하지 않는다.
  - 측정용 DB를 따로 쓴다: `DATABASE_URL=sqlite:///./backend/ax_eval.db` 로 바꾸고 `python -m app.seed.seed --reset` → `python -m scripts.accuracy_table`
  - 고른 값을 AX 프로젝트의 추가 환경변수에 `SIMILARITY_THRESHOLD=…`, `GROUP_THRESHOLD=…` 로 넣는다. **이미 만들어진 DB에는 적용되지 않으므로** 관리자 기준 설정에서도 같은 값으로 바꾸거나, AX에서 DB를 비운다.
- 결선 당일 AX 모델이 느리거나 멈추면 내 PC(Ollama) 예비 서버로 시연한다. 이때 측정 수치는 bge-m3 기준이라 문서 숫자와 그대로 맞는다.

## 심사 주간까지 유지

- AX는 **30일마다 '연장'** 을 누르지 않으면 멈춘다. 12.14(월) 전에 연장한다 `[대회 안내]`.
- 제출(12.11 23:59)에는 이 주소와 2분 영상 링크를 넣는다. 마감 전까지는 몇 번이든 고쳐서 다시 제출할 수 있다.
- 시연 데이터는 방문자마다 따로라, 심사위원이 써도 다른 사람의 19/20은 그대로다. 내 화면은 가상 계정 선택 → 데모 초기화.
