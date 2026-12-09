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

## 12.8 배포 결과

- 주소: https://dsu-funding.ax.dongseo.ac.kr (서비스 이름 `dsu-funding`, 브랜치 `deploy`, 공개 데이터 · 누구나)
- `ax-embed`: 정상, 1024차원, 0.04~0.08초. 측정 1 100건을 배포 주소에서 다시 재니 bge-m3와 점수가 거의 같았다 → 기준값 0.52 그대로 (`python -m scripts.live_threshold https://dsu-funding.ax.dongseo.ac.kr`)
- `ax-local`: 답하기 전에 생각하는 글을 먼저 쓰는 모델. `reasoning_effort=none`은 받지 않고 `low`는 받는다. 호출마다 생각에 600~1000토큰
  - 앱이 처리하는 방법: 처음부터 생각할 몫(900토큰)을 더해 부르고, 대기 시간을 2.5배로 늘린다. 계획서 갱신은 AI 단계를 건너뛰고 키워드 사전 + 서버 규칙으로 끝낸다(결과 같음). 초안은 한 번만 시도하고 화면에 "약 30초"를 알린다
  - `/api/health?ai=1` 에서 `llm_mode`, `llm_reasoning_extra`, `llm_slow_model`, `llm_last_issue`로 상태를 본다
- 10명 동시 시연 10/10 정상
- 표현 점검 지시문 조정(12.8): 비방 기준을 구체적으로 적었다 ("사람의 능력·수준·인격을 낮춰 말하면 비방"). AI 키 없이 배포된 앱에 메시지를 보내 쟀다 (`python -m scripts.live_moderation https://dsu-funding.ax.dongseo.ac.kr`)
  - 결과표 경고 대상 3건: 조정 전 0건 → 조정 후 2건을 잡음 / 결과표 밖 확인용 4건: 2건 → 2건 / 정상 54건 오탐 0건 그대로 / 평균 2~3초
  - 내 PC(Qwen3-4B)는 조정 뒤에도 결과표 60/60
- 남은 것: `ax-local`은 비방·수업 무관 글을 Qwen3-4B보다 덜 잡는다 (위 측정에서 7건 중 4건). 판별 지시문을 학교 모델에 맞게 조정할 때는 AX 키를 저장소 밖 파일 `.env.ax`(git이 무시함)에 넣고 `scripts.moderation_table`로 잰다

## 내 PC의 AI 먼저 쓰기 (12.8 결정)

배포 주소의 글 생성(초안·메시지 점검·계획서 갱신)은 내 PC의 Qwen3-4B(기획서 ④ 그대로)를 먼저 쓰고,
내 PC가 꺼져 있거나 답이 없으면 학교 `ax-local`로 넘어간다. 검색은 계속 학교 `ax-embed`(bge-m3와 같은 점수).

| 무엇 | 어디 |
|---|---|
| 문지기 | `backend/scripts/ollama_gate.py` — 비밀 열쇠를 아는 요청만 Ollama 글 생성으로 넘김 (127.0.0.1:11500) |
| 열쇠 | 저장소 최상위 `.env.gate` (git 무시). 처음 문지기를 켤 때 자동으로 만든다 |
| 터널 | Cloudflare `cloudflared` (계정 없이 쓰는 방식 → 켤 때마다 주소가 바뀜) |
| 한 번에 켜기 | 저장소 최상위 `내PC_AI_켜기.cmd` 더블클릭 → 문지기 창 + 터널·주소 등록 창 |
| 주소 등록 | `backend/scripts/pc_ai_link.py` — 터널을 켜고 새 주소를 배포 주소(`POST /api/ai/primary`)에 알린다. 끊기면 터널을 다시 켠다 (12.10) |

AX 프로젝트 → 팀원 · 추가 환경변수에 넣는 두 줄 (처음 한 번만. 12.10부터 첫 줄의 주소는 옛 주소여도 된다 — 내 PC가 알려 온 주소가 먼저다):

```
LLM_PRIMARY_BASE_URL=https://(터널 창에 나온 주소).trycloudflare.com/v1
LLM_PRIMARY_API_KEY=(.env.gate 의 GATE_KEY 값)
```

- 내 PC가 해야 할 것: 절전 '안 함', 윈도우 업데이트 일시 중지, 문지기·터널 창을 닫지 않기. 화면 잠금은 괜찮다
- PC를 재시작했다면: 로그인 → Ollama 실행 확인 → `내PC_AI_켜기.cmd`. 끝. 터널·주소 등록 창에 "배포 주소가 내 PC의 AI(qwen3:4b)를 쓰고 있습니다"가 나오면 이어진 것이다 (AX 화면은 고치지 않는다)
- 확인: `https://dsu-funding.ax.dongseo.ac.kr/api/health?ai=1` 의 `llm_primary.ok` 가 `true`, `calls` 가 늘고 `fallbacks` 가 늘지 않으면 내 PC가 답하고 있는 것

### 12.8 연결 결과

- AX 추가 환경변수는 '저장'만 누르면 바로 반영된다(재시작 불필요). 처음 두 번은 칸이 빈 채로 저장돼 반영되지 않았다
- 문지기 기록(`gate.log`, git 무시): 학교 서버의 요청은 `203.241.187.41`에서 터널로 들어온다. 열쇠가 비면 앱은 `none`(4글자)을 보낸다
- 연결 뒤 배포 주소: 초안 2.1초, 메시지 점검 0.5~0.9초(비방 2건·수업 무관 1건 모두 권고, 정상 1건 통과), 계획서 갱신 3.2초, 10명 동시 10/10 (전체 52.7초)

### 12.10 보완 (PC 재시작 뒤 끊김)

무슨 일이 있었나: 12.9에 PC가 재시작된 뒤 문지기와 터널이 꺼져, 배포 주소가 학교 AI로만 답했다.
그 상태로 잰 값: 초안 18.4초, 비방 2건 중 1건 통과. 화면에는 그래도 `qwen3:4b`로 나왔다.

| 고친 것 | 어떻게 |
|---|---|
| 터널 주소 | `내PC_AI_켜기.cmd`가 새 주소를 배포 주소에 스스로 알린다. 서버는 문지기 열쇠를 아는 요청만, `https://○○○.trycloudflare.com/v1` 모양만 받아 DB에 저장한다(다시 배포해도 남음). 답에는 주소를 넣지 않는다 |
| 끊김 | 주소 등록 창이 1분마다 확인한다(닿는지만 봄, 토큰 0). 배포 주소가 계속 닿지 않는다고 하면 터널을 새로 켜고 다시 알린다 |
| 화면의 모델 이름 | 마지막으로 내 PC를 불렀을 때 연결됐을 때만 `qwen3:4b`. 아니면 `ax-local`과 "약 30초" 안내 |
| 동시 접속 | 계획서 갱신의 AI 보탬(주제 보탬·주차 배치)은 내 PC가 바쁘면 줄 서지 않고 건너뛴다. 시드의 결선 시연(배포 실습 12명 → 13~14주)은 서버 규칙이 정하므로 결과가 같고, 방문자가 새로 만든 펀딩은 AI가 보태던 주제·주차 배치만 빠진다 |

- 서버가 켜질 때 내 PC를 한 번 불러 본다(`[내 PC의 AI]` 로그). 꺼져 있으면 처음부터 학교 AI 기준으로 보여 준다
- 서버는 내 PC가 답하는 것으로 적혀 있는 동안 1분마다 문지기에 닿는지 본다(토큰 0). 닿지 않으면 화면이 학교 AI 기준으로 바뀐다
- 내 PC 연결을 끄려면: AX 추가 환경변수에서 `LLM_PRIMARY_API_KEY` 줄을 지운다 (저장해 둔 주소도 쓰지 않는다)
- 열쇠가 다르면 주소 등록 창에 "LLM_PRIMARY_API_KEY 가 이 PC의 .env.gate 열쇠와 다릅니다"가 나온다
