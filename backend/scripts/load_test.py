"""동시 접속 점검: 여러 방문자가 한꺼번에 시연 흐름을 돌려도 서로의 데이터가 섞이지 않고 버티는지 [STAGES 3단계 ③].

    cd backend
    python -m scripts.load_test                       # 방문자 30명, http://127.0.0.1:8000
    python -m scripts.load_test 60 https://주소       # 방문자 수와 주소 지정

방문자마다: 세션 만들기 → 목록 → 검색 → LLM 앱 개발 실습 신청(19→20) → 재신청(차단 확인) → 상세 → 내 신청 내역
→ 관리자 화면에서 계획서 갱신 완료까지. 모든 방문자가 자기 화면에서 19 → 20 과 갱신 결과를 봐야 하고, 5xx 오류가 없어야 한다.
"""
import statistics
import sys
import threading
import time

import httpx

TITLE = "LLM 앱 개발 실습"


def visitor(base: str, n: int, results: list, start: threading.Event) -> None:
    out = {"n": n, "ok": False, "errors": [], "times": {}}
    try:
        with httpx.Client(base_url=base, timeout=60) as c:
            def step(name, method, url, **kw):
                t = time.perf_counter()
                r = c.request(method, url, **kw)
                out["times"].setdefault(name, []).append((time.perf_counter() - t) * 1000)
                if r.status_code >= 500:
                    out["errors"].append(f"{name} {r.status_code}")
                return r

            start.wait()
            s = step("세션", "GET", "/api/demo/session").json()
            h = {"X-Demo-User": str(s["default_user_id"])}
            items = step("목록", "GET", "/api/fundings", headers=h).json()["items"]
            llm = next(f for f in items if f["title"] == TITLE)
            before = llm["count"]
            step("검색", "GET", "/api/search", params={"q": "LLM·챗봇·앱 개발"}, headers=h)
            intent = {"intend": True}  # 화면의 '개설되면 실제로 수강할 의사가 있습니다' 확인
            applied = step("신청", "POST", f"/api/fundings/{llm['id']}/applications", headers=h, json=intent)
            again = step("재신청", "POST", f"/api/fundings/{llm['id']}/applications", headers=h, json=intent)
            detail = step("상세", "GET", f"/api/fundings/{llm['id']}", headers=h).json()
            mine = step("내 신청", "GET", "/api/me/applications", headers=h).json()
            # 결선 시나리오 ③: 관리자 화면에서 계획서 갱신이 끝날 때까지 (신청 직후부터 잰다)
            admin = {"X-Demo-User": str(next(a["id"] for a in s["accounts"] if a["role"] == "admin"))}
            t_plan = time.perf_counter()
            plan = {"status": "pending"}
            while plan["status"] == "pending" and time.perf_counter() - t_plan < 120:
                plan = c.get(f"/api/admin/fundings/{llm['id']}", headers=admin).json()["plan"]
                if plan["status"] == "pending":
                    time.sleep(0.5)
            out["times"].setdefault("계획서 갱신 완료", []).append((time.perf_counter() - t_plan) * 1000)
            changed = [(ch["label"], ch["after"], ch["basis"]) for ch in plan.get("changes", [])]
            out["ok"] = (
                before == 19 and applied.status_code == 201 and again.status_code == 409
                and detail["count"] == 20 and detail["status_label"] == "목표 도달" and mine["total"] == 1
                and changed == [("13~14주", "배포 실습 확대", "배포 실습 요청 · 12명 언급")]
            )
            if changed != [("13~14주", "배포 실습 확대", "배포 실습 요청 · 12명 언급")]:
                out["errors"].append(f"계획서 갱신이 기대와 다름: {plan.get('status')} {changed}")
            if not out["ok"]:
                out["errors"].append(f"기대와 다름: before={before} apply={applied.status_code} again={again.status_code} count={detail.get('count')}")
    except Exception as exc:  # 연결 실패·시간 초과도 결과로 남긴다
        out["errors"].append(f"{type(exc).__name__}: {exc}")
    results.append(out)


def main() -> None:
    args = [a for a in sys.argv[1:]]
    count = int(args[0]) if args and args[0].isdigit() else 30
    base = next((a for a in args if a.startswith("http")), "http://127.0.0.1:8000")
    results: list = []
    start = threading.Event()
    threads = [threading.Thread(target=visitor, args=(base, i, results, start)) for i in range(count)]
    for t in threads:
        t.start()
    t0 = time.perf_counter()
    start.set()  # 모두 동시에 출발
    for t in threads:
        t.join()
    total = time.perf_counter() - t0

    ok = sum(r["ok"] for r in results)
    print(f"방문자 {count}명 동시 접속 ({base}) — 전체 {total:.1f}초")
    print(f"자기 화면에서 19 → 20 과 계획서 갱신(13~14주 배포 실습 확대 · 12명)을 정상으로 본 방문자: {ok}/{count}")
    names = ["세션", "목록", "검색", "신청", "재신청", "상세", "내 신청", "계획서 갱신 완료"]
    print("| 단계 | 평균(ms) | 가장 느린 요청(ms) |")
    print("|---|---|---|")
    for name in names:
        values = [v for r in results for v in r["times"].get(name, [])]
        if values:
            print(f"| {name} | {statistics.mean(values):.0f} | {max(values):.0f} |")
    errors = [e for r in results for e in r["errors"]]
    print("오류:", errors[:10] if errors else "없음")


if __name__ == "__main__":
    main()
