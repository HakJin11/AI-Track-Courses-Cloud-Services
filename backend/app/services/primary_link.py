"""내 PC의 AI로 가는 주소(터널)를 배포 서버가 받아 적는다 [결정 12.10]

터널 주소는 PC를 다시 켤 때마다 바뀐다. 12.9에 PC가 재시작된 뒤 배포 주소가 옛 주소를 계속 불러
학교 AI로만 답했다. 그래서 PC 쪽(scripts.pc_ai_link)이 새 주소를 알려 오면 여기서 확인하고 저장한다.

- 문지기 열쇠(LLM_PRIMARY_API_KEY)를 아는 요청만 받는다. 열쇠가 없는 서버에서는 꺼져 있다
- 주소는 https://○○○.trycloudflare.com/v1 모양만 받는다 (열쇠를 가진 내 PC만 알릴 수 있고,
  외부 AI 서비스 주소는 넣을 수 없다) [기획서 ④]
- DB에 저장하므로 다시 배포해도 남는다. 방문자 세션이 아닌 자리에 두어 기준 설정 화면에는 나오지 않는다
"""
import hmac
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..models import Setting
from . import ai_client

SYSTEM_SESSION = "__system__"  # 방문자 세션·템플릿과 겹치지 않는 자리
KEY = "llm_primary_base_url"
ADDRESS = re.compile(r"https://[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com/v1")
MAX_LENGTH = 100  # settings.value 길이


def valid(url: str) -> bool:
    return len(url) <= MAX_LENGTH and ADDRESS.fullmatch(url) is not None


def key_ok(given: str) -> bool:
    """문지기 열쇠와 같은가. 서버에 열쇠가 없으면 언제나 거절."""
    key = config.LLM_PRIMARY_API_KEY
    return bool(key) and bool(given) and hmac.compare_digest(given.encode(), key.encode())


def _row(db: Session) -> Setting | None:
    return db.scalar(select(Setting).where(Setting.session_id == SYSTEM_SESSION, Setting.key == KEY))


def load(db: Session) -> bool:
    """저장해 둔 주소가 있으면 그 주소를 쓴다 (서버가 켜질 때, AI 상태를 확인할 때). 바뀌었으면 True.

    열쇠(LLM_PRIMARY_API_KEY)가 없는 서버에서는 쓰지 않는다 → AX 에서 열쇠 줄을 지우면 내 PC 연결이 꺼진다.
    """
    if not config.LLM_PRIMARY_API_KEY:
        return False
    row = _row(db)
    if row is None or not valid(row.value):
        return False
    return ai_client.set_primary_base_url(row.value)


def register(db: Session, url: str) -> bool:
    """새 주소를 저장하고 바로 쓴다. 전과 같으면 False."""
    row = _row(db)
    if row is None:
        db.add(Setting(session_id=SYSTEM_SESSION, key=KEY, value=url))
    elif row.value != url:
        row.value = url
    db.commit()
    return ai_client.set_primary_base_url(url)
