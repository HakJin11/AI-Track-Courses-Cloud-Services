"""배포된 주소의 검색으로 측정 1을 다시 잰다 (학교 AX 의 ax-embed 처럼 임베딩 모델이 바뀌었을 때) [기획서 ⑤ 측정 1] [설계].

AI 키를 쓰지 않는다. 배포된 앱의 검색 API만 부른다. 내 방문자 세션 하나에서만 기준값을 바꾸므로
다른 방문자(심사위원)의 화면에는 영향이 없다.

    cd backend
    python -m scripts.live_threshold https://dsu-funding.ax.dongseo.ac.kr            # 기준값별 표
    python -m scripts.live_threshold https://dsu-funding.ax.dongseo.ac.kr 0.60       # 그 기준값으로 '화면의 검색'까지

1) 내 세션의 검색 기준값을 0.10 으로 낮춰 100건을 검색 → 후보와 유사도를 모은다 (개설 강의 3개 + 펀딩 5개까지)
2) 기준값마다 accuracy_table 과 같은 규칙으로 상위 3개 적중률 · 오추천 비율을 계산한다 (짝수 번 = 고르는 쪽, 홀수 번 = 확인하는 쪽)
3) 기준값을 주면, 내 세션을 그 값으로 바꿔 화면과 똑같은 검색(같은 말 묶음·단어 일치 보탬 포함)으로 한 번 더 잰다
"""
import sys
import time

import httpx

from app.seed import data
from eval.proposals import PROPOSALS

TITLE_OF = {f["key"]: f["title"] for f in data.FUNDINGS}
TOP = 3
PACE = 1.6  # 검색 한도(방문자 한 명당 1분 40회)를 넘지 않게


def key_of(item: dict) -> str:
    if item["type"] == "course":
        return item["code"]
    return next((k for k, t in TITLE_OF.items() if t == item["title"]), item["title"])


def session(c: httpx.Client) -> tuple[dict, dict]:
    s = c.get("/api/demo/session").json()
    student = {"X-Demo-User": str(s["default_user_id"])}
    admin = {"X-Demo-User": str(next(a["id"] for a in s["accounts"] if a["role"] == "admin"))}
    return student, admin


def set_threshold(c: httpx.Client, admin: dict, value: float) -> None:
    s = c.get("/api/admin/settings", headers=admin).json()
    body = {"goal_regular": s["goal_regular"], "goal_extra": s["goal_extra"], "similarity_threshold": value,
            "recruit_deadline": s["recruit_deadline"], "group_threshold": s["group_threshold"]}
    r = c.put("/api/admin/settings", json=body, headers=admin)
    r.raise_for_status()


def run_queries(c: httpx.Client, student: dict) -> list[dict]:
    out = []
    for i, (text, gold) in enumerate(PROPOSALS):
        for attempt in range(3):
            r = c.get("/api/search", params={"q": text}, headers=student)
            body = r.json()
            if r.status_code == 200 and body.get("mode") == "semantic":
                break
            time.sleep(5)  # 한도에 걸렸거나 AI가 잠시 쉬는 중 → 조금 기다렸다 다시
        out.append({"text": text, "gold": set(gold), "mode": body.get("mode"),
                    "items": [(key_of(it), it.get("title") or it.get("name"), it["score"], bool(it.get("matched"))) for it in body.get("items", [])]})
        print(f"\r  {i + 1}/100", end="", flush=True)
        time.sleep(PACE)
    print()
    return out


def evaluate(rows: list[dict], t: float, subset=None, screen=False) -> tuple[float, float, int, int]:
    idx = range(len(rows)) if subset is None else subset
    have = [i for i in idx if rows[i]["gold"]]
    none = [i for i in idx if not rows[i]["gold"]]

    def shown(i):
        if screen:  # 화면 그대로 (그 기준값으로 받은 결과)
            return rows[i]["items"]
        above = sorted((x for x in rows[i]["items"] if x[2] >= t), key=lambda x: -x[2])
        return above

    hit = sum(any(k in rows[i]["gold"] for k, *_ in shown(i)[:TOP]) for i in have)
    wrong = sum(bool(shown(i)) for i in none)
    pct = lambda a, b: round(a * 100 / b, 1) if b else 0.0
    return pct(hit, len(have)), pct(wrong, len(none)), hit, wrong


def main() -> None:
    base = next((a for a in sys.argv[1:] if a.startswith("http")), "http://127.0.0.1:8000")
    chosen = next((float(a) for a in sys.argv[1:] if a.replace(".", "", 1).isdigit()), None)
    with httpx.Client(base_url=base, timeout=60) as c:
        student, admin = session(c)
        health = c.get("/api/health").json()
        print(f"주소 {base} · DB {health.get('db')}")
        set_threshold(c, admin, 0.10)
        print("1) 기준값 0.10 으로 100건 검색")
        rows = run_queries(c, student)
        modes = {r["mode"] for r in rows}
        print("검색 방식:", modes, "(semantic 이어야 의미 검색 측정)")
        dev = [i for i in range(len(rows)) if i % 2 == 0]
        test = [i for i in range(len(rows)) if i % 2 == 1]
        print("\n| 기준값 | 적중률(전체 70) | 오추천(전체 30) | 적중률(고르는 쪽) | 오추천(고르는 쪽) | 적중률(확인하는 쪽) | 오추천(확인하는 쪽) |")
        print("|---|---|---|---|---|---|---|")
        for t in [x / 100 for x in range(30, 81, 2)]:
            a, d, e = evaluate(rows, t), evaluate(rows, t, dev), evaluate(rows, t, test)
            print(f"| {t:.2f} | {a[0]}% | {a[1]}% | {d[0]}% | {d[1]}% | {e[0]}% | {e[1]}% |")
        demo = next(r for r in rows if "LLM" in r["text"]) if any("LLM" in r["text"] for r in rows) else None
        r = c.get("/api/search", params={"q": "LLM·챗봇·앱 개발"}, headers=student).json()
        print("\n시연 검색 'LLM·챗봇·앱 개발' (기준 0.10):", [(it.get("title") or it.get("name"), it["score"]) for it in r.get("items", [])])
        if chosen is not None:
            set_threshold(c, admin, chosen)
            print(f"\n2) 기준값 {chosen:.2f} 로 화면과 똑같이 100건 다시 검색")
            screen = run_queries(c, student)
            a = evaluate(screen, chosen, screen=True)
            print(f"화면의 검색 (기준 {chosen:.2f}): 상위 3개 적중률 {a[0]}% ({a[2]}/70), 오추천 {a[1]}% ({a[3]}/30)")
            misses = [s for s in screen if s["gold"] and not any(k in s["gold"] for k, *_ in s["items"][:TOP])]
            wrongs = [s for s in screen if not s["gold"] and s["items"]]
            for s in misses:
                print("  놓침:", s["text"], "→", [(n, sc) for _, n, sc, _ in s["items"][:3]])
            for s in wrongs:
                print("  오추천:", s["text"], "→", [(n, sc) for _, n, sc, _ in s["items"][:2]])
            r = c.get("/api/search", params={"q": "LLM·챗봇·앱 개발"}, headers=student).json()
            print("시연 검색 'LLM·챗봇·앱 개발':", [(it.get("title") or it.get("name"), it["score"]) for it in r.get("items", [])])


if __name__ == "__main__":
    main()
