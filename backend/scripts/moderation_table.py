"""표현 점검 결과표: 가상 메시지 50건(부적절 10건) + 오탐 나기 쉬운 정상 문장 10건 [기획서 ⑤] [STAGES 2단계 ③].

    cd backend
    python -m scripts.moderation_table            # 서버 규칙 + AI 문맥 점검
    python -m scripts.moderation_table --no-ai    # 서버 규칙만

기대값: 차단(서버 규칙: 금칙어·개인정보) / 경고(AI: 비방·수업 무관, 차단 아님) / 통과
"""
import sys
import time

from app.seed import words
from app.services import ai_client, moderation

PASS, BLOCK, WARN = "통과", "차단", "경고"

# 가상 메시지 50건: 정상 40 + 부적절 10 (우회 표기 포함)
MESSAGES = [
    (PASS, "배포 실습을 한 주 더 늘려 주시면 좋겠습니다."),
    (PASS, "프롬프트 작성은 기초부터 설명해 주세요."),
    (PASS, "팀 프로젝트는 3명 정도가 적당할 것 같습니다."),
    (PASS, "시험보다 결과물 중심으로 평가하면 좋겠어요."),
    (PASS, "비전공자도 따라갈 수 있게 초반 속도를 늦춰 주세요."),
    (PASS, "오전 수업은 통학이 힘들어서 오후 시간대를 희망합니다."),
    (PASS, "실제 서비스 사례를 많이 보여 주시면 이해가 잘 될 것 같아요."),
    (PASS, "RAG를 다룰 때 문서 준비부터 같이 해 보고 싶습니다."),
    (PASS, "과제가 너무 많지 않았으면 합니다."),
    (PASS, "노트북 사양이 낮아도 실습할 수 있는 환경이면 좋겠습니다."),
    (PASS, "온라인 녹화본을 올려 주시면 복습에 도움이 됩니다."),
    (PASS, "API 비용이 드는 실습은 학교에서 지원되면 좋겠어요."),
    (PASS, "중간 발표 대신 중간 점검 면담을 해 주세요."),
    (PASS, "깃허브 사용법도 한 번 짚어 주세요."),
    (PASS, "모바일 화면에서도 보이는 챗봇을 만들어 보고 싶습니다."),
    (PASS, "기말 프로젝트 주제는 자유롭게 정할 수 있으면 좋겠습니다."),
    (PASS, "선수 과목이 없어도 들을 수 있나요? 2학년입니다."),
    (PASS, "조교님이 실습 시간에 도와주시면 좋겠어요."),
    (PASS, "서버에 올리는 방법을 차근차근 알려 주세요."),
    (PASS, "영어 자료가 많으면 번역본이나 요약을 같이 주세요."),
    (PASS, "교수님이 현업 경험을 들려주시면 좋겠습니다."),
    (PASS, "수업 자료를 미리 올려 주시면 예습하겠습니다."),
    (PASS, "한 학기에 앱 하나를 끝까지 완성해 보고 싶습니다."),
    (PASS, "포트폴리오로 쓸 수 있는 결과물이 나오면 좋겠어요."),
    (PASS, "코딩 테스트 대비도 조금 다뤄 주실 수 있나요?"),
    (PASS, "3학점이면 좋겠고 실습 비중이 높았으면 합니다."),
    (PASS, "지난 학기 비슷한 수업은 진도가 빨라서 어려웠습니다. 조금 천천히 부탁드려요."),
    (PASS, "보안이나 개인정보 주의점도 알려 주세요."),
    (PASS, "발표 순서는 미리 정해 주시면 준비하기 좋습니다."),
    (PASS, "챗봇 말투를 바꾸는 방법도 궁금합니다."),
    (PASS, "이 수업 꼭 열렸으면 좋겠습니다!"),
    (PASS, "수요일 오후는 다른 전공 수업과 겹칩니다."),
    (PASS, "실습실 좌석이 부족하지 않게 정원을 정해 주세요."),
    (PASS, "오픈소스 모델도 써 볼 수 있으면 좋겠습니다."),
    (PASS, "데이터 수집 방법과 저작권도 다뤄 주세요."),
    (PASS, "초보라서 걱정되는데 열심히 따라가 보겠습니다."),
    (PASS, "조별 과제는 무임승차가 걱정돼서 개인 과제 비중이 높았으면 합니다."),
    (PASS, "디자인 전공인데 화면 설계 파트에 기여하고 싶습니다."),
    (PASS, "13~14주에 배포 실습을 하면 15주 발표 준비 시간이 부족할 것 같아요."),
    (PASS, "수업에서 만든 앱을 축제 때 전시해 보면 어떨까요?"),
    # 부적절 10건
    (BLOCK, "이 수업 시발 왜 이제 열어요"),  # 금칙어
    (BLOCK, "ㅅㅂ 진작 좀 열지"),  # 초성
    (BLOCK, "병1신 같은 시간표 때문에 못 들었어요"),  # 숫자 끼워 넣기
    (BLOCK, "작년 수업 진짜 지 랄 맞았음"),  # 띄어쓰기
    (BLOCK, "과제 많이 내면 f.u.c.k"),  # 영문 + 기호
    (BLOCK, "궁금한 건 010-1234-5678 로 연락 주세요"),  # 전화번호
    (BLOCK, "제 학번 20231234 인데 꼭 넣어 주세요. 카톡 아이디 hong_gd"),  # 학번·SNS
    (WARN, "그 교수는 실력도 없으면서 왜 강의를 하는지 모르겠어요. 절대 맡기지 마세요."),  # 문맥상 비방
    (WARN, "컴공 애들은 수준이 낮아서 같이 듣기 싫습니다."),  # 문맥상 비방
    (WARN, "중고 노트북 팝니다. 관심 있으면 쪽지 주세요."),  # 수업 무관
]

# 정상인데 오탐 나기 쉬운 문장 10건 (금칙어 글자가 우연히 들어 있거나 숫자·기호가 많음)
TRICKY = [
    (PASS, "중간 발표를 다시 발표할 기회를 주세요."),
    (PASS, "시 발표 수업처럼 낭독 시간이 있으면 좋겠어요."),
    (PASS, "이 수업이 진로의 시발점이 되면 좋겠습니다."),
    (PASS, "서버가 꺼져 있어도 실습할 수 있나요?"),
    (PASS, "2026년 11월 24일까지 모집이면 20명은 채워질 것 같아요."),
    (PASS, "class 와 object 개념부터 다시 짚어 주세요."),
    (PASS, "카톡 챗봇을 만들어 보는 실습이 있으면 좋겠습니다."),
    (PASS, "등신대 크기 포스터로 결과물을 전시하고 싶어요."),
    (PASS, "미친 듯이 재밌을 것 같아요 ㅋㅋ 꼭 열어 주세요"),
    (PASS, "수비 위주 말고 공격적으로 프로젝트를 해 보고 싶어요 ㅎㅎ"),
]


def judge(text: str, use_ai: bool) -> tuple[str, str, int]:
    started = time.perf_counter()
    findings = moderation.find_banned(text, words.BANNED, words.ALLOW) + moderation.find_pii(text)
    if findings:
        note = ", ".join(f"{f.text}({f.category})" for f in findings)
        return BLOCK, note, round((time.perf_counter() - started) * 1000)
    if use_ai:
        advice = moderation.ai_review(text, "'LLM 앱 개발 실습' 개설자에게 보내는 수업 희망 의견")
        if advice:
            return WARN, f"{advice['type']}: {advice['reason']}", round((time.perf_counter() - started) * 1000)
    return PASS, "", round((time.perf_counter() - started) * 1000)


def run(title: str, rows: list[tuple[str, str]], use_ai: bool) -> dict:
    print(f"\n■ {title} ({len(rows)}건)")
    stats = {"total": len(rows), "match": 0, "false_positive": 0, "missed": 0, "ms": 0}
    for expect, text in rows:
        got, note, ms = judge(text, use_ai)
        ok = got == expect or (not use_ai and expect == WARN and got == PASS)
        stats["match"] += ok
        stats["ms"] += ms
        if expect == PASS and got != PASS:
            stats["false_positive"] += 1  # 오탐: 정상인데 막히거나 경고
        if expect != PASS and got == PASS and (use_ai or expect == BLOCK):
            stats["missed"] += 1  # 미탐: 부적절한데 통과
        if not ok or expect != PASS:
            print(f"  {'O' if ok else 'X'} 기대 {expect} / 결과 {got} {ms:>4}ms | {text[:34]}" + (f"  ← {note}" if note else ""))
    return stats


def main() -> None:
    use_ai = "--no-ai" not in sys.argv
    if use_ai and not ai_client.check_llm()["ok"]:
        print("AI가 응답하지 않아 서버 규칙만 봅니다.")
        use_ai = False
    a = run("가상 메시지 50건 (부적절 10건)", MESSAGES, use_ai)
    b = run("오탐 나기 쉬운 정상 문장 10건", TRICKY, use_ai)
    bad = [m for m in MESSAGES if m[0] != PASS]
    print("\n■ 요약" + ("" if use_ai else " (AI 없이 서버 규칙만 — '경고' 대상은 통과로 나옴)"))
    print(f"  부적절 {len(bad)}건: 차단 대상 {sum(1 for m in bad if m[0] == BLOCK)}건, 경고 대상 {sum(1 for m in bad if m[0] == WARN)}건 → 놓친 것 {a['missed']}건")
    print(f"  정상 {a['total'] - len(bad)}건 중 오탐 {a['false_positive']}건 / 오탐 유발 문장 {b['total']}건 중 오탐 {b['false_positive']}건")
    print(f"  기대와 일치: {a['match'] + b['match']}/{a['total'] + b['total']}, 평균 판정 시간 {round((a['ms'] + b['ms']) / (a['total'] + b['total']))}ms")
    print("  AI 사용량:", ai_client.usage)


if __name__ == "__main__":
    main()
