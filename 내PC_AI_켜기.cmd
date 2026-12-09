@echo off
chcp 65001 > nul
rem 배포 주소(학교 AX)가 내 PC의 Qwen3-4B를 먼저 쓰게 하는 두 프로그램을 켠다 [결정 12.8] [결정 12.10]
rem  1) 문지기: 비밀 열쇠(.env.gate)를 아는 요청만 Ollama 의 글 생성으로 넘긴다 (127.0.0.1:11500)
rem  2) 터널·주소 등록: 인터넷에서 문지기로만 들어오는 길(Cloudflare)을 켜고,
rem     켤 때마다 바뀌는 주소를 배포 주소에 스스로 알린다. 끊기면 다시 켠다 (scripts.pc_ai_link)
rem AX 화면의 환경변수는 고칠 필요가 없다. PC를 다시 켰으면 이 파일만 다시 실행한다.
rem 이 창들이 꺼져 있거나 PC가 잠들면 배포 주소는 자동으로 학교 AI로 넘어간다.
cd /d "%~dp0backend"
start "문지기 (내 PC AI)" cmd /k "..\.venv\Scripts\python -m scripts.ollama_gate"
timeout /t 3 > nul
start "터널·주소 등록 (내 PC AI)" cmd /k "..\.venv\Scripts\python -m scripts.pc_ai_link"
echo 문지기 창과 터널·주소 등록 창을 열었습니다.
echo 터널·주소 등록 창에 "배포 주소가 내 PC의 AI를 쓰고 있습니다"가 나오면 이어진 것입니다.
