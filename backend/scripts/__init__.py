"""점검·측정용 스크립트. `python -m scripts.이름` 으로 실행한다."""
import sys

# Windows 에서 출력을 파일이나 다른 명령으로 넘기면 cp949 로 바뀌어 '—' 같은 글자에서 멈춘다 → 항상 UTF-8 로 낸다
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
