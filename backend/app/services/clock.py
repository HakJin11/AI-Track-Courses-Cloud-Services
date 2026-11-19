"""서버 시간(한국 시간). 테스트에서 날짜를 바꿔 끼울 수 있게 한곳에 모은다."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


def now() -> datetime:
    return datetime.now(KST).replace(tzinfo=None)


def today() -> date:
    return now().date()
