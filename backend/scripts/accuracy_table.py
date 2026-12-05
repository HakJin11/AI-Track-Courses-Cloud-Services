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
    order = np.argsort(-scores, kind="stable")  # 동점이면 목록 순서 그대로 (결과가 실행마다 달라지지 않게)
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


SHEET = OUT_DIR / "측정1_정답확인용.xlsx"


def write_sheet(items) -> Path:
    """제3자가 정답을 '부여'할 엑셀. 초안 정답은 보여 주지 않는다 (보고 따라 적지 않게). [기획서 ⑤: 제3자가 정답 부여]"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "정답 부여"
    ws.append(["번호", "학생이 쓴 제안 문장", "정답 (학습 목표가 같은 강의·펀딩 이름. 둘이면 쉼표로, 없으면 '없음')", "메모"])
    for n, (text, _) in enumerate(PROPOSALS, 1):
        ws.append([n, text, "", ""])
    guide = wb.create_sheet("강의·펀딩 목록")
    guide.append(["구분", "이름", "학습 목표", "키워드"])
    for it in items:
        guide.append([it["type"], it["name"], it["goals"], it["keywords"]])
    how = wb.create_sheet("하는 방법")
    for line in [
        "측정 1 정답 부여 (약 30분) — 이 서비스를 만든 사람이 아닌 분이 해 주세요.",
        "1. '강의·펀딩 목록' 시트에서 지금 있는 개설 강의와 모집 중 펀딩의 학습 목표를 훑어봅니다.",
        "2. '정답 부여' 시트의 각 문장을 읽고, 그 학생이 원하는 것과 학습 목표가 같은 강의·펀딩의 이름을 '정답' 칸에 적습니다.",
        "3. 목표가 같은 것이 둘이면 쉼표로 둘 다 적습니다. 같은 것이 없으면 '없음'이라고 적습니다.",
        "4. 낱말이 겹쳐도 배우는 목표가 다르면 '없음'입니다. (예: 게임 배경 음악 ≠ 게임프로그래밍)",
        "5. 이름은 '강의·펀딩 목록'의 이름을 그대로 복사해 적어 주세요.",
        "다 적은 파일로 다시 재려면: python -m scripts.accuracy_table --labels (파일 경로)",
    ]:
        how.append([line])
    for sheet, widths in ((ws, [6, 52, 60, 24]), (guide, [14, 28, 70, 40]), (how, [110])):
        for col, w in zip("ABCDEF", widths):
            sheet.column_dimensions[col].width = w
        for cell in sheet[1]:
            cell.font, cell.fill = Font(bold=True), PatternFill("solid", fgColor="F2F2F2")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    wb.save(SHEET)
    return SHEET


def read_labels(path: str, items) -> tuple[list[list[str]], dict]:
    """제3자가 채운 엑셀에서 정답을 읽는다. 초안 정답과 얼마나 같은지도 센다."""
    from openpyxl import load_workbook

    by_name = {fs.norm_name(it["name"]): it["key"] for it in items}
    ws = load_workbook(path)["정답 부여"]
    labels, unknown, blank = [], [], 0
    for n, row in enumerate(ws.iter_rows(min_row=2, max_row=len(PROPOSALS) + 1, values_only=True), 1):
        raw = str(row[2] or "").strip()
        if not raw:
            blank += 1
        keys = []
        for name in [x.strip() for x in raw.replace("/", ",").split(",") if x.strip() and x.strip() != "없음"]:
            key = by_name.get(fs.norm_name(name))
            if key is None:
                unknown.append((n, name))
            else:
                keys.append(key)
        labels.append(keys)
    same = sum(1 for (_, draft), got in zip(PROPOSALS, labels) if bool(set(draft) & set(got)) or (not draft and not got))
    return labels, {"same": same, "unknown": unknown, "blank": blank}

def main() -> None:
    init_db()
    with SessionLocal() as db:
        ready = embed_missing(db)
        if not ready["ok"]:
            print("임베딩 모델이 응답하지 않습니다:", ready)
            return
        items = load_catalogue(db)
        threshold = float(fs.get_setting(db, TEMPLATE_SESSION, "similarity_threshold"))
        # 화면의 검색과 똑같이 '같은 말 묶음' 사전을 거친다 (ChatGPT → LLM, 챗봇). 의미 검색·단어 검색 모두에 적용
        expanded = [search_service.expand_query(db, TEMPLATE_SESSION, t) for t, _ in PROPOSALS]
    if "--sheet" in sys.argv:
        print("저장:", write_sheet(items))
        return

    label_note = "- **정답은 개발자가 붙인 초안이다.** 제3자가 정답을 부여한 뒤(`docs/eval/측정1_정답확인용.xlsx`) 다시 측정해야 한다."
    if "--labels" in sys.argv:  # 제3자가 채운 엑셀의 정답으로 잰다
        path = sys.argv[sys.argv.index("--labels") + 1] if len(sys.argv) > sys.argv.index("--labels") + 1 else str(SHEET)
        labels, info = read_labels(path, items)
        if info["blank"]:
            print(f"정답 칸이 빈 문장이 {info['blank']}개 있습니다. 다 채운 뒤 다시 실행해 주세요.")
            return
        if info["unknown"]:
            print("목록에 없는 이름이 있습니다 (번호, 적힌 이름):", info["unknown"][:10])
            return
        PROPOSALS[:] = [(text, labels[i]) for i, (text, _) in enumerate(PROPOSALS)]  # 아래 계산이 이 정답을 쓰게 한다
        label_note = f"- 정답: 제3자가 부여 (`{Path(path).name}`). 개발자 초안과 같은 문장은 {info['same']}/100건이다."

    texts = [q for q, _ in expanded]
    n_expanded = sum(1 for _, added in expanded if added)
    mat = np.vstack([it["vec"] for it in items])
    qvecs = np.vstack([ai_client.embed(texts[i : i + 32], timeout=60) for i in range(0, len(texts), 32)])
    semantic = [mat @ q for q in qvecs]
    keyword, keyword2 = [], []
    for t in texts:
        tokens = search_service.tokenize(t)
        need = min(2, len(tokens))  # 낱말이 하나뿐인 검색어는 그 하나가 맞아야 한다
        scores, strict = [], []
        for it in items:
            score, matched = search_service.keyword_score(tokens, it["name"], it["keywords"], it["body"])
            scores.append(score)
            strict.append(score if len(matched) >= need else 0.0)
        keyword.append(np.array(scores))
        keyword2.append(np.array(strict))

    sem = evaluate(semantic, items, threshold)
    # 화면의 검색: 기준값 미만이라도 검색어의 낱말이 전부 이름·키워드에 들어 있으면 기준 이상 후보 뒤에 붙인다 (search.name_match)
    screen, n_named = [], 0
    for (t, added), row in zip(expanded, semantic):
        tokens = search_service.match_tokens(t, added)
        adj = row.copy()
        for j, it in enumerate(items):
            if row[j] < threshold and search_service.name_match(tokens, it["name"], it["keywords"]):
                adj[j] = threshold + max(float(row[j]), 0.0) * 1e-6  # 기준 이상 후보보다는 뒤, 표시는 된다
                n_named += 1
        screen.append(adj)
    scr = evaluate(screen, items, threshold)
    kw = evaluate(keyword, items, 0.01)
    kw2 = evaluate(keyword2, items, 0.01)
    lines = []
    out = lines.append
    out("# 측정 1 결과 — 추천 정확도 (의미 검색 vs 단어 검색)")
    out("")
    out(f"- 대상: 개설 강의 {sum(it['type'] == '개설 강의' for it in items)}개 + 모집 중 펀딩 {sum(it['type'] != '개설 강의' for it in items)}개")
    out(f"- 가상 제안 100건: 정답 있음 {sem['n_have']}건 / 정답 없음 {sem['n_none']}건 (`backend/eval/proposals.py`)")
    out(f"- 의미 검색: bge-m3 코사인 유사도, 기준값 {threshold:.2f} 미만은 '일치 후보 없음' (화면의 검색은 아래 '단어 일치' 예외가 있다). 단어 검색: 검색어 낱말 포함 여부")
    out("- 단어 검색은 두 가지로 쟀다: 낱말이 하나만 겹쳐도 후보로 보여 주는 방식(화면의 대체 검색과 같음)과, "
        "**낱말이 2개 이상 겹칠 때만** 보여 주는 방식(비교군을 일부러 약하게 두지 않으려고 추가)")
    out(f"- 검색어는 화면과 같이 '같은 말 묶음' 사전을 거친다. 100건 중 {n_expanded}건이 넓혀졌다 (의미 검색·단어 검색 모두 같은 검색어)")
    out("- 적중: 기준값 이상인 후보를 점수순(개설 강의·펀딩 합쳐서)으로 세웠을 때 상위 3개 안에 정답이 있음. 정답이 둘인 문장은 하나만 맞아도 적중")
    out("- 오추천: 정답이 없는 문장인데 후보가 하나라도 표시됨")
    out(label_note)
    out("")
    out("| 방법 | 상위 3개 적중률 (정답 있는 70건) | 오추천 비율 (정답 없는 30건) |")
    out("|---|---|---|")
    out(f"| 의미 검색 (bge-m3, 기준값 {threshold:.2f}) | **{sem['top3']}%** ({sem['top3_count']}/{sem['n_have']}) | {sem['false_rec']}% ({sem['false_count']}/{sem['n_none']}) |")
    out(f"| 화면의 검색 (의미 검색 + 이름·키워드 단어 일치 보탬) | **{scr['top3']}%** ({scr['top3_count']}/{scr['n_have']}) | {scr['false_rec']}% ({scr['false_count']}/{scr['n_none']}) |")
    out(f"| 단어 검색 (낱말 1개 이상 일치) | {kw['top3']}% ({kw['top3_count']}/{kw['n_have']}) | {kw['false_rec']}% ({kw['false_count']}/{kw['n_none']}) |")
    out(f"| 단어 검색 (낱말 2개 이상 일치) | {kw2['top3']}% ({kw2['top3_count']}/{kw2['n_have']}) | {kw2['false_rec']}% ({kw2['false_count']}/{kw2['n_none']}) |")
    out("")
    out(f"- 화면의 검색은 기준값 미만이라도 검색어의 낱말이 **전부** 이름·키워드에 들어 있는 후보를 '단어 일치'로 뒤에 붙인다 "
        f"('AI'처럼 짧은 검색어용). 100건에서 이렇게 붙은 후보는 {n_named}개다. "
        "**100건이 모두 문장으로 쓴 제안이라, 짧은 검색어에서 이 보탬의 효과와 오추천은 이 표로 확인되지 않는다.**")
    out(f"- 목표: 상위 3개 적중률 80% 이상 → 의미 검색 {'달성' if sem['top3'] >= 80 else '미달'}")
    out(f"- 참고: 기준값 없이 순위만 보면 의미 검색 상위 3개 안에 정답이 있는 비율은 {sem['top3_rank']}%")
    out("")
    out("## 기준값에 따른 변화 (의미 검색)")
    out("")
    out("기준값을 올리면 오추천은 줄고 적중률도 떨어진다. 짝수 번호 50건으로 기준값을 고르고 홀수 번호 50건으로 확인했다.")
    out("**위 표의 숫자는 기준값을 고르는 데 쓴 50건까지 포함한 100건 전체 기준이다.** 고르는 데 쓰지 않은 50건만 보면 아래 표의 '확인하는 쪽' 칸이다.")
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
    none_idx = [i for i, (_, gold) in enumerate(PROPOSALS) if not gold]
    if "--labels" not in sys.argv and len(none_idx) == 30:  # 초안 구성: 앞 20건은 목록에 없는 주제, 뒤 10건은 낱말만 겹침
        far, near = evaluate(semantic, items, threshold, none_idx[:20]), evaluate(semantic, items, threshold, none_idx[20:])
        out(f"정답 없는 30건의 구성: 목록에 없는 주제 20건 중 오추천 {far['false_count']}건, "
            f"낱말은 겹치지만 학습 목표가 다른 10건 중 오추천 {near['false_count']}건.")
        out("")
    out("| 제안 문장 | 표시된 후보 |")
    out("|---|---|")
    for text, shown in sem["wrong_cases"]:
        out(f"| {text} | {', '.join(f'{n} {s:.2f}' for n, s in shown)} |")
    out("")
    out("## 단어 검색이 놓친 문장 수")
    out("")
    out(f"낱말 1개 이상 일치: 정답 있는 70건 중 {len(kw['misses'])}건을 놓쳤다 (표현이 달라 낱말이 겹치지 않음). 예: "
        + " / ".join(m[0] for m in kw["misses"][:6]))
    out("")
    out(f"낱말 2개 이상 일치: {len(kw2['misses'])}건을 놓쳤다. 후보를 엄격하게 보여 주면 오추천은 줄지만 표현이 다른 제안을 더 많이 놓친다.")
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
