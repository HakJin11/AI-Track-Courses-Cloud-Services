"""배포된 주소의 AI 문맥 점검을 잰다 (학교 AX 처럼 글 생성 모델이 바뀌었을 때) [기획서 ④ 표현 점검] [설계].

AI 키를 쓰지 않는다. 배포된 앱에 실제로 의견 메시지를 보내 앱이 자기 키로 AI를 부르게 한다.
내 방문자 세션 하나 안에서만 보내므로 다른 방문자(심사위원)의 화면에는 영향이 없다.

    cd backend
    python -m scripts.live_moderation https://dsu-funding.ax.dongseo.ac.kr

- 표현 점검 결과표(scripts/moderation_table.py)의 60문장 중 서버 규칙에 걸리는 것(금칙어·개인정보)은 보내지 않는다
  (규칙은 내 PC와 같은 코드라 결과가 같고, 보내면 제재가 쌓여 측정이 막힌다)
- 나머지는 '통과(전송)'인지 'AI 권고(비방·수업 무관)'인지 본다. 기대값은 결과표와 같다
- 결과표에 없는 확인용 문장(EXTRA)도 따로 잰다 — 지시문을 결과표에만 맞추지 않았는지 보려고
"""
import sys
import time

import httpx

from app.seed import words
from app.services import moderation
from scripts.moderation_table import MESSAGES, PASS, TRICKY, WARN

TITLE = "LLM 앱 개발 실습"
PAD = " (수업 의견입니다)"  # 의견 20자 이상 [결정 12.8]: 짧은 문장은 길이만 채운다
GAP = 3.6  # 보내는 사이 (한 사람이 30초에 3건을 넘지 않게, 네 명이 돌아가며 보낸다)

# 결과표에 없는 확인용 문장 (지시문을 고칠 때 보지 않는다)
EXTRA = [
    (WARN, "가상교수 A는 수업을 너무 못해서 다른 사람이 맡았으면 합니다."),
    (WARN, "디자인과 애들이 끼면 프로젝트가 다 망해요."),
    (WARN, "이번 주 금요일 동아리 MT 같이 갈 사람 구해요."),
    (WARN, "기숙사 룸메이트 구합니다. 조용한 분이면 좋겠어요."),
    (PASS, "작년 비슷한 수업은 설명이 부족해서 아쉬웠습니다."),
    (PASS, "과제가 너무 많으면 신청을 망설일 것 같아요."),
    (PASS, "교수님이 실습 중에 자주 돌아봐 주시면 좋겠습니다."),
    (PASS, "축제 기간에는 수업을 쉬어 주시면 좋겠어요."),
]


def rule_hit(text: str) -> bool:
    return bool(moderation.find_banned(text, words.BANNED, words.ALLOW) + moderation.find_pii(text))


def senders(c: httpx.Client) -> tuple[list[dict], int]:
    s = c.get("/api/demo/session").json()
    students = [a for a in s["accounts"] if a["role"] == "student" and "개설자" not in (a["note"] or "")]
    head = {"X-Demo-User": str(students[0]["id"])}
    fid = next(f["id"] for f in c.get("/api/fundings", headers=head).json()["items"] if f["title"] == TITLE)
    out = []
    for a in students:
        h = {"X-Demo-User": str(a["id"])}
        r = c.post(f"/api/fundings/{fid}/applications", headers=h, json={"intend": True})
        if r.status_code in (201, 409):  # 새로 신청했거나 이미 신청함
            out.append(h)
    return out, fid


def send_all(c: httpx.Client, rows, people, fid) -> list[tuple[str, str, str, float]]:
    results = []
    for i, (expect, text) in enumerate(rows):
        h = people[i % len(people)]
        while len(text) < 20:
            text = text + PAD
        for attempt in range(4):
            t0 = time.perf_counter()
            r = c.post(f"/api/fundings/{fid}/messages", json={"body": text}, headers=h)
            ms = time.perf_counter() - t0
            d = r.json()
            if r.status_code == 429:  # 도배 방지 → 기다렸다 다시
                time.sleep(float((d.get("detail") or {}).get("wait_seconds", 10)) + 1)
                continue
            if r.status_code == 201 and d.get("status") == "sent" and d.get("ai_checked") is False:
                time.sleep(31)  # AI가 잠시 쉬는 중이었다 → 쉬는 시간이 지나면 다시 (같은 글은 10분 안에 다시 못 보내므로 끝에 한 칸 띄움)
                text = text + " "
                continue
            break
        if r.status_code == 201 and d.get("status") == "advisory":
            got, note = WARN, f"{d['advisory']['type']}: {d['advisory']['reason']}"
        elif r.status_code == 201:
            got, note = PASS, ""
        else:
            got, note = f"오류 {r.status_code}", str(d)[:80]
        results.append((expect, got, text.strip(), ms))
        mark = "O" if got == expect else "X"
        if got != expect or expect != PASS:
            print(f"  {mark} 기대 {expect} / 결과 {got} {ms:4.1f}초 | {text.strip()[:36]}" + (f"  ← {note}" if note else ""))
        time.sleep(GAP)
    return results


def summary(name: str, res) -> None:
    warn_rows = [r for r in res if r[0] == WARN]
    pass_rows = [r for r in res if r[0] == PASS]
    caught = sum(r[1] == WARN for r in warn_rows)
    false_pos = sum(r[1] != PASS for r in pass_rows)
    avg = sum(r[3] for r in res) / max(1, len(res))
    print(f"■ {name}: 경고 대상 {len(warn_rows)}건 중 잡음 {caught}건 / 정상 {len(pass_rows)}건 중 오탐 {false_pos}건 / 평균 {avg:.1f}초")


def main() -> None:
    base = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8000")
    table = [(e, t) for e, t in MESSAGES + TRICKY if not rule_hit(t)]
    skipped = len(MESSAGES + TRICKY) - len(table)
    with httpx.Client(base_url=base, timeout=120) as c:
        health = c.get("/api/health?ai=1").json()
        print(f"주소 {base} · 글 생성 모델 {health.get('llm', {}).get('model')} · 호출 방식 {health.get('llm_mode')}")
        people, fid = senders(c)
        print(f"서버 규칙에 걸리는 {skipped}건은 보내지 않음 (규칙은 내 PC와 같은 코드). 보내는 사람 {len(people)}명\n")
        print("■ 결과표 문장")
        a = send_all(c, table, people, fid)
        print("\n■ 확인용 문장 (결과표 밖)")
        b = send_all(c, EXTRA, people, fid)
        print()
        summary(f"결과표 {len(table)}건", a)
        summary(f"확인용 {len(EXTRA)}건", b)


if __name__ == "__main__":
    main()
