# DSU 강의 펀딩 — 학교 AX 플레이그라운드 배포용 [대회 안내] [설계]
# 화면(React)을 먼저 빌드하고, FastAPI 가 API(/api)와 화면을 한 서비스로 같이 내보낸다.
# AX 가 넣어 주는 환경변수: PORT, DATABASE_URL(PostgreSQL), OPENAI_BASE_URL, OPENAI_API_KEY
# → backend/app/config.py 가 그대로 읽는다 (모델 기본값 ax-local / ax-embed). 외부 유료 AI API는 쓰지 않는다.

# 1) 화면 빌드 (Vite 8 은 Node 20.19 이상 필요)
FROM node:22-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2) 서버
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY backend/ backend/
COPY --from=web /src/frontend/dist frontend/dist
EXPOSE 8000
# 0.0.0.0 과 환경변수 PORT 로 연다 [대회 안내]
CMD ["sh", "-c", "cd backend && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
