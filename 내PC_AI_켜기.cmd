@echo off
chcp 65001 > nul
rem 배포 주소(학교 AX)가 내 PC의 Qwen3-4B를 먼저 쓰게 하는 두 프로그램을 켠다 [결정 12.8]
rem  1) 문지기: 비밀 열쇠(.env.gate)를 아는 요청만 Ollama 의 글 생성으로 넘긴다 (127.0.0.1:11500)
rem  2) 터널: 인터넷에서 문지기로만 들어오는 길 (Cloudflare). 주소는 켤 때마다 바뀐다
rem 켠 뒤 터널 창에 나온 https://○○○.trycloudflare.com 주소가 전과 다르면
rem AX 프로젝트의 추가 환경변수 LLM_PRIMARY_BASE_URL 을 "그 주소/v1" 로 고친다.
rem 이 창들이 꺼져 있거나 PC가 잠들면 배포 주소는 자동으로 학교 AI로 넘어간다.
cd /d "%~dp0backend"
start "문지기 (내 PC AI)" cmd /k "..\.venv\Scripts\python -m scripts.ollama_gate"
timeout /t 3 > nul
if exist "%~dp0tunnel.log" del "%~dp0tunnel.log"
start "터널 (주소 확인)" cmd /k ""C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --no-autoupdate --logfile "%~dp0tunnel.log" --url http://127.0.0.1:11500"
echo 문지기와 터널 창을 열었습니다. 터널 주소는 터널 창과 tunnel.log 에 나옵니다.
