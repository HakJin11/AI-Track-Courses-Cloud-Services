"""측정 1: 추천 정확도 — 의미 검색(bge-m3) vs 단어 검색 [기획서 ⑤ 측정 1] [STAGES 3단계 ①].

가상 제안 100건(정답 있음 70 / 없음 30)으로
- 정답 있는 70건: 상위 3개 적중률 (목표 80% 이상), 단어 검색과 비교
- 정답 없는 30건: 오추천 비율 (후보가 하나라도 표시된 비율)

    cd backend
    python -m scripts.accuracy_table                 # 결과표 출력
    python -m scripts.accuracy_table --write         # docs/eval/측정1_결과.md 저장
    python -m scripts.accuracy_table --sheet         # 제3자 정답 확인용 엑셀 저장
    python -m scripts.accuracy_table --fails         # 틀린 문장까지 출력
"""
import sys
from pathlib import Path

import numpy as np
from sqlalchemy import select

from app import config
from app.db import SessionLocal
from app.models import CLOSED, TEMPLATE_SESSION, Funding
from app.seed.seed import embed_missing, init_db
from app.services import ai_client
from app.services import funding as fs
from app.services import search as search_service
from eval.proposals import PROPOSALS

OUT_DIR = config.ROOT / "docs" / "eval"
TOP = 3


def load_catalogue(db):
    """검색 대상: 현재 개설 강의 + 모집 중 펀딩. [(키, 구분, 이름, 학습 목표, 키워드, 임베딩)]"""
    items = []
    for o in search_service._offerings(db):
        c = o.course
        items.append({"key": c.code, "type": "개설 강의", "name": c.name, "goals": c.goals, "keywords": c.keywords,
                      "body": c.goals, "vec": ai_client.from_blob(c.embedding)})
    for f in db.scalars(select(Funding).where(Funding.session_id == TEMPLATE_SESSION, Funding.status != CLOSED).order_by(Funding.id)):
        items.append({"key": f.seed_key, "type": f"펀딩({f.kind})", "name": f.title, "goals": f.goals, "keywords": f.keywords,
                      "body": f"{f.goals} {f.description}", "vec": ai_client.from_blob(f.embedding)})
    return items


def rank(scores: np.ndarray, items, minimum: float):
    """기준 이상인 후보를 점수 높은 순으로. 화면처럼 개설 강의 3개 + 펀딩 5개까지."""
    order = np.argsort(-scores)
    shown, n_course, n_funding = [], 0, 0
    for i in order:
        if scores[i] < minimum:
            break
        is_course = items[i]["type"] == "개설 강의"
        if is_course and n_course >= search_service.MAX_COURSES:
            continue
        if not is_course and n_funding >= search_service.MAX_FUNDINGS:
            continue
        n_course, n_funding = n_course + is_course, n_funding + (not is_course)
        shown.append(int(i))
    return [int(i) for i in order], shown


def evaluate(score_rows: list[np.ndarray], items, minimum: float, subset=None) -> dict:
    keys = [it["key"] for it in items]
    idx = range(len(PROPOSALS)) if subset is None else subset
    have = [i for i in idx if PROPOSALS[i][1]]
    none = [i for i in idx if not PROPOSALS[i][1]]
    top3 = shown3 = visible = 0
    misses = []
    for i in have:
        gold = set(PROPOSALS[i][1])
        order, shown = rank(score_rows[i], items, minimum)
        top3 += any(keys[j] in gold for j in order[:TOP])  # 순위만 (기준값 무시)
        hit = any(keys[j] in gold for j in shown[:TOP])  # 기준값 이상 중 상위 3개
        shown3 += hit
        visible += any(keys[j] in gold for j in shown)  # 화면에 표시된 후보 안에 있음
        if not hit:
            best = [(items[j]["name"], round(float(score_rows[i][j]), 2)) for j in order[:3]]
            gold_scores = [(items[j]["name"], round(float(score_rows[i][j]), 2)) for j in range(len(items)) if keys[j] in gold]
            misses.append((PROPOSALS[i][0], gold_scores, best))
    wrong, wrong_cases = 0, []
    for i in none:
        order, shown = rank(score_rows[i], items, minimum)
        if shown:
            wrong += 1
            wrong_cases.append((PROPOSALS[i][0], [(items[j]["name"], round(float(score_rows[i][j]), 2)) for j in shown[:2]]))
    pct = lambda a, b: round(a * 100 / b, 1) if b else 0.0
    return {
        "n_have": len(have), "n_none": len(none),
        "top3_rank": pct(top3, len(have)), "top3": pct(shown3, len(have)), "top3_count": shown3,
        "visible": pct(visible, len(have)), "false_rec": pct(wrong, len(none)), "false_count": wrong,
        "misses": misses, "wrong_cases": wrong_cases,
    }


def write_sheet(items) -> Path:
    """제3자가 정답을 확인·수정할 엑셀. 기획서: 제3자가 가상 100건에 정답을 부여한다."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    names = {it["key"]: it["name"] for it in items}
    wb = Workbook()
    ws = wb.active
    ws.title = "정답 확인"
    ws.append(["번호", "학생이 쓴 제안 문장", "초안 정답 (학습 목표가 같은 강의·펀딩)", "맞음/틀림", "고친 정답 (없으면 '없음')", "메모"])
    for n, (text, gold) in enumerate(PROPOSALS, 1):
        ws.append([n, text, ", ".join(names[k] for k in gold) or "없음", "", "", ""])
    guide = wb.create_sheet("강의·펀딩 목록")
    guide.append(["구분", "이름", "학습 목표", "키워드"])
    for it in items:
        guide.append([it["type"], it["name"], it["goals"], it["keywords"]])
    how = wb.create_sheet("확인 방법")
    for line in [
        "측정 1 정답 확인 (약 20분)",
        "1. '강의·펀딩 목록' 시트에서 지금 있는 개설 강의와 모집 중 펀딩의 학습 목표를 훑어봅니다.",
        "2. '정답 확인' 시트의 각 문장을 읽고, 학생이 원하는 것과 학습 목표가 같은 강의·펀딩이 초안 정답과 맞는지 봅니다.",
        "3. 맞으면 '맞음', 다르면 '틀림'을 적고 '고친 정답'에 이름을 적습니다. 목표가 같은 것이 없으면 '없음'.",
        "4. 낱말이 겹쳐도 배우는 목표가 다르면 '없음'입니다. (예: 게임 배경 음악 ≠ 게임프로그래밍)",
        "※ 확인하는 사람은 이 서비스를 만든 사람이 아니어야 합니다.",
    ]:
        how.append([line])
    for sheet, widths in ((ws, [6, 48, 40, 10, 34, 24]), (guide, [14, 28, 70, 40]), (how, [100])):
        for col, w in zip("ABCDEF", widths):
            sheet.column_dimensions[col].width = w
        for cell in sheet[1]:
            cell.font, cell.fill = Font(bold=True), PatternFill("solid", fgColor="F2F2F2")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / "측정1_정답확인용.xlsx"
    wb.save(path)
    return path


def main() -> None:
    init_db()
    with SessionLocal() as db:
        ready = embed_missing(db)
        if not ready["ok"]:
            print("임베딩 모델이 응답하지 않습니다:", ready)
            return
        items = load_catalogue(db)
        threshold = float(fs.get_setting(db, TEMPLATE_SESSION, "similarity_threshold"))
    if "--sheet" in sys.argv:
        print("저장:", write_sheet(items))
        return

    texts = [t for t, _ in PROPOSALS]
    mat = np.vstack([it["vec"] for it in items])
    qvecs = np.vstack([ai_client.embed(texts[i : i + 32], timeout=60) for i in range(0, len(texts), 32)])
    semantic = [mat @ q for q in qvecs]
    keyword = [
        np.array([search_service.keyword_score(search_service.tokenize(t), it["name"], it["keywords"], it["body"])[0] for it in items])
        for t in texts
    ]

    sem = evaluate(semantic, items, threshold)
    kw = evaluate(keyword, items, 0.01)
    lines = []
    out = lines.append
    out("# 측정 1 결과 — 추천 정확도 (의미 검색 vs 단어 검색)")
    out("")
    out(f"- 대상: 개설 강의 {sum(it['type'] == '개설 강의' for it in items)}개 + 모집 중 펀딩 {sum(it['type'] != '개설 강의' for it in items)}개")
    out(f"- 가상 제안 100건: 정답 있음 {sem['n_have']}건 / 정답 없음 {sem['n_none']}건 (`backend/eval/proposals.py`)")
    out(f"- 의미 검색: bge-m3 코사인 유사도, 기준값 {threshold:.2f} 미만은 '일치 후보 없음'. 단어 검색: 검색어 낱말 포함 여부")
    out("- **정답은 개발자가 붙인 초안이다.** 제3자 확인(`docs/eval/측정1_정답확인용.xlsx`) 뒤에 다시 측정해야 한다.")
    out("")
    out("| 방법 | 상위 3개 적중률 (정답 있는 70건) | 오추천 비율 (정답 없는 30건) |")
    out("|---|---|---|")
    out(f"| 의미 검색 (bge-m3, 기준값 {threshold:.2f}) | **{sem['top3']}%** ({sem['top3_count']}/{sem['n_have']}) | {sem['false_rec']}% ({sem['false_count']}/{sem['n_none']}) |")
    out(f"| 단어 검색 | {kw['top3']}% ({kw['top3_count']}/{kw['n_have']}) | {kw['false_rec']}% ({kw['false_count']}/{kw['n_none']}) |")
    out("")
    out(f"- 목표: 상위 3개 적중률 80% 이상 → 의미 검색 {'달성' if sem['top3'] >= 80 else '미달'}")
    out(f"- 참고: 기준값 없이 순위만 보면 의미 검색 상위 3개 안에 정답이 있는 비율은 {sem['top3_rank']}%")
    out("")
    out("## 기준값에 따른 변화 (의미 검색)")
    out("")
    out("기준값을 올리면 오추천은 줄고 적중률도 떨어진다. 짝수 번호 50건으로 기준값을 고르고 홀수 번호 50건으로 확인했다.")
    out("")
    out("| 기준값 | 적중률(전체 70) | 오추천(전체 30) | 적중률(고르는 쪽) | 오추천(고르는 쪽) | 적중률(확인하는 쪽) | 오추천(확인하는 쪽) |")
    out("|---|---|---|---|---|---|---|")
    dev = [i for i in range(len(PROPOSALS)) if i % 2 == 0]
    test = [i for i in range(len(PROPOSALS)) if i % 2 == 1]
    for t in (0.40, 0.45, 0.50, 0.52, 0.55, 0.58, 0.60):
        a, d, e = evaluate(semantic, items, t), evaluate(semantic, items, t, dev), evaluate(semantic, items, t, test)
        mark = " ←현재" if abs(t - threshold) < 1e-9 else ""
        out(f"| {t:.2f}{mark} | {a['top3']}% | {a['false_rec']}% | {d['top3']}% | {d['false_rec']}% | {e['top3']}% | {e['false_rec']}% |")
    out("")
    out("## 의미 검색이 놓친 문장 (정답 있음)")
    out("")
    out("| 제안 문장 | 정답과 그 유사도 | 실제 상위 3개 |")
    out("|---|---|---|")
    for text, gold, best in sem["misses"]:
        out(f"| {text} | {', '.join(f'{n} {s:.2f}' for n, s in gold)} | {', '.join(f'{n} {s:.2f}' for n, s in best)} |")
    out("")
    out("## 의미 검색의 오추천 (정답 없음인데 후보가 표시됨)")
    out("")
    out("| 제안 문장 | 표시된 후보 |")
    out("|---|---|")
    for text, shown in sem["wrong_cases"]:
        out(f"| {text} | {', '.join(f'{n} {s:.2f}' for n, s in shown)} |")
    out("")
    out("## 단어 검색이 놓친 문장 수")
    out("")
    out(f"정답 있는 70건 중 {len(kw['misses'])}건을 놓쳤다 (표현이 달라 낱말이 겹치지 않음). 예: "
        + " / ".join(m[0] for m in kw["misses"][:6]))
    out("")
    out(f"AI 사용량(이 측정): 임베딩 {ai_client.usage['embed_calls']}회, {ai_client.usage['embed_tokens']}토큰")
    report = "\n".join(lines) + "\n"

    if "--write" in sys.argv:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUT_DIR / "측정1_결과.md"
        path.write_text(report, encoding="utf-8")
        print("저장:", path)
    show_fails = "--fails" in sys.argv or "--write" not in sys.argv
    print(report if show_fails else "\n".join(lines[:16]))


if __name__ == "__main__":
    main()
