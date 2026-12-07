"""표현 점검 — 서버 규칙 (게임 채팅 필터처럼) [기획서 ④ 표현 점검] [결정: 구체화]

금칙어·연락처·학번·반복 전송은 서버가 차단한다. 문맥상 비방·수업 무관 표현은 AI가 따로 권고한다(ai_review).
- 금칙어: 사전 + 우회 표기(초성, 띄어쓰기, 특수문자·숫자 끼워 넣기, 된소리, 비슷한 글자) 감지
- 개인정보: 전화번호·이메일·학번·SNS 아이디
- 도배: 같은 내용 반복, 짧은 시간 연속 전송 → 대기 시간
- 단계별 제재: 누적 위반 → 경고 → 메시지 제한 → 관리자 확인 대상
"""
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DictionaryWord, Message, ModerationLog, Sanction, User
from ..seed import words as default_words
from . import ai_client, clock

BANNED, PII, SPAM = "금칙어", "개인정보", "도배"

# 제재 단계 [결정]: 3회 누적 → 10분 제한, 5회 누적 → 1시간 제한 + 관리자 확인 대상
WARN_LIMIT = 3
ADMIN_LIMIT = 5
SHORT_RESTRICT_MINUTES = 10
LONG_RESTRICT_MINUTES = 60
# 도배 [결정]
RATE_WINDOW_SECONDS = 30
RATE_MAX = 3
REPEAT_WINDOW_MINUTES = 10

_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_TENSE = {"ㄲ": "ㄱ", "ㄸ": "ㄷ", "ㅃ": "ㅂ", "ㅆ": "ㅅ", "ㅉ": "ㅈ"}
_LEET = {"@": "a", "0": "o", "1": "i", "3": "e", "$": "s", "5": "s", "!": "i"}
_LAUGH = set("ㅋㅎㅠㅜㅡ")  # 웃음·울음 글자는 뜻이 없으므로 건너뛴다 (ㅋㅋㅅㅂㅋㅋ)
# 한 글자씩만 낱자로 바꾼 표기(시ㅂ, ㅂ신)도 잡을 초성
_MIXED_CHO = {"ㅅㅂ", "ㅂㅅ", "ㅈㄹ"}


@dataclass
class Finding:
    category: str
    start: int
    end: int
    text: str  # 원문에서 걸린 부분

    def as_dict(self) -> dict:
        return {"category": self.category, "start": self.start, "end": self.end, "text": self.text}


def _is_syllable(ch: str) -> bool:
    return "가" <= ch <= "힣"


def _is_consonant(ch: str) -> bool:
    return "ㄱ" <= ch <= "ㅎ"


def _soften(ch: str) -> str:
    """된소리를 예사소리로 (씨 → 시). 낱자는 그대로 둔다."""
    if _is_syllable(ch):
        cho, rest = divmod(ord(ch) - 0xAC00, 588)
        soft = _TENSE.get(_CHO[cho])
        if soft:
            return chr(0xAC00 + _CHO.index(soft) * 588 + rest)
    return ch


def _cho_of(ch: str) -> str:
    if _is_syllable(ch):
        cho = _CHO[(ord(ch) - 0xAC00) // 588]
        return _TENSE.get(cho, cho)
    return _TENSE.get(ch, ch)


def _fold(ch: str) -> str:
    """전각 문자 등을 보통 글자로. 한글 낱자(ㄱ~ㅣ)는 그대로 둔다 (NFKC 가 다른 코드로 바꿔 버린다)."""
    if "ㄱ" <= ch <= "ㅣ":
        return ch
    return (unicodedata.normalize("NFKC", ch).lower()[:1]) or ch


def soften_word(word: str) -> str:
    return "".join(_soften(_fold(c)) for c in word if not c.isspace())


def soften_phrase(phrase: str) -> str:
    """띄어쓰기를 살린 채 낱말마다 다듬는다 (띄어 쓴 예외 표현용)."""
    return " ".join(soften_word(w) for w in phrase.split())


def _tokens(text: str) -> list[list[tuple[str, int]]]:
    """글을 낱말로 나누고, 낱말 안의 특수문자·숫자는 뺀다. 각 글자는 (글자, 원문 위치).

    한 글자짜리 낱말이 이어지면 하나로 붙인다 → '시 발' 은 잡고 '다시 발표' 는 잡지 않는다.
    """
    tokens: list[list[tuple[str, int]]] = []
    current: list[tuple[str, int]] = []
    n = len(text)
    for i, raw in enumerate(text):
        ch = _fold(raw)
        if ch.isspace():
            if current:
                tokens.append(current)
                current = []
            continue
        if ch in _LEET:  # 영문 낱말 안에서만 비슷한 글자로 본다 (sh1t, f@ck)
            near = (text[i - 1] if i > 0 else "") + (text[i + 1] if i + 1 < n else "")
            if any("a" <= c.lower() <= "z" for c in near):
                current.append((_LEET[ch], i))
            continue
        if ch in _LAUGH:
            continue
        if _is_syllable(ch) or _is_consonant(ch) or ch == "ㅄ" or "a" <= ch <= "z":
            current.append((ch, i))
        # 그 밖의 숫자·기호·모음 낱자는 낱말 안의 끼워 넣기로 보고 버린다
    if current:
        tokens.append(current)

    merged: list[list[tuple[str, int]]] = []
    run: list[tuple[str, int]] = []
    for tok in tokens:
        if len(tok) == 1:
            run.extend(tok)
            continue
        if run:
            merged.append(run)
            run = []
        merged.append(tok)
    if run:
        merged.append(run)
    return merged


# 첫 글자를 영문으로 바꿔 쓴 표기 (X발, si발, c발, 시bal). '시발'이 금칙어 사전에 있을 때만 본다.
# 낱말이 거기서 끝나거나 욕으로 이어질 때만 잡는다 → 'X팔로워', 'SI발주', 'C발제', '갤럭시S발열', '시balance' 는 통과.
# 영문과 '발' 사이를 띄어 쓴 것('x 팔 걷고')도 잡지 않는다 (find_banned 에서 원문에 공백이 있으면 뺀다).
_ROMAN_MIX = re.compile(
    r"(?<![a-z가-힣])(?:ssi|shi|si|c|x|s)(?:발|팔|벌)(?:(?=놈|년|새끼|롬|넘)|(?![가-힣a-z]))"  # X발, si발, X발놈
    r"|(?<![a-z])시ba+l(?![a-z])"  # 시bal
)
# 띄어 쓴 금칙 표현 뒤에 붙어도 되는 글자 (조사 등). '미친 년도였다', '미친 새끼손가락' 은 통과.
_PHRASE_TAIL = "이가은는을를아야들의에한"


def find_banned(text: str, banned: list[str], allow: list[str]) -> list[Finding]:
    """금칙어 찾기. banned·allow 는 사전에 있는 그대로 넘긴다.

    사전에 띄어 쓴 표현('미친 놈')을 넣으면 낱말이 그 순서로 이어질 때만 잡는다
    (낱말 경계를 아무 데서나 붙이면 '다시 발표'가 걸린다).
    """
    banned_phrases = [[soften_word(part) for part in w.split()] for w in banned if len(w.split()) > 1]
    banned = [w for w in banned if len(w.split()) <= 1]
    words = [soften_word(w) for w in banned if w.strip()]
    jamo_words = [w for w in words if all(_is_consonant(c) or c == "ㅄ" for c in w)]
    plain_words = [w for w in words if w not in jamo_words]
    allow_words = [soften_word(w) for w in allow if w.strip() and " " not in w.strip()]
    allow_phrases = [soften_phrase(w) for w in allow if " " in w.strip()]
    jamo_soft = {"".join(_TENSE.get(c, c) for c in w) for w in jamo_words}
    found: list[Finding] = []
    all_tokens = _tokens(text)
    # 띄어 쓴 예외 표현이 덮는 자리: (낱말 번호, 낱말 안 위치)
    phrase_cover: set[tuple[int, int]] = set()
    if allow_phrases:
        line, where = "", []
        for ti, tok in enumerate(all_tokens):
            if ti:
                line += " "
                where.append(None)
            for ci, (c, _) in enumerate(tok):
                line += _soften(c)
                where.append((ti, ci))
        for phrase in allow_phrases:
            for m in re.finditer(rf"(?<!\S){re.escape(phrase)}", line):
                phrase_cover.update(w for w in where[m.start():m.end()] if w)

    def add(tok, start, end):
        a, b = tok[start][1], tok[end - 1][1] + 1
        if not any(f.start <= a and b <= f.end for f in found):
            found.append(Finding(BANNED, a, b, text[a:b]))

    for ti, tok in enumerate(all_tokens):
        soft = "".join(_soften(c) for c, _ in tok)
        allowed_spans = [(m.start(), m.end()) for w in allow_words for m in re.finditer(re.escape(w), soft)]
        for word in plain_words:
            for m in re.finditer(re.escape(word), soft):
                s, e = m.start(), m.end()
                if any(a < e and s < b for a, b in allowed_spans):
                    continue  # 예외 단어 안에 들어 있다 (시발점, 다시발표 …)
                if any((ti, i) in phrase_cover for i in range(s, e)):
                    continue  # 띄어 쓴 예외 표현 안에 들어 있다
                if word.isascii():  # 영문은 낱말 전체가 같을 때만 (class 의 ass 는 아님)
                    before = soft[s - 1] if s > 0 else ""
                    after = soft[e] if e < len(soft) else ""
                    if ("a" <= before <= "z") or ("a" <= after <= "z"):
                        continue
                add(tok, s, e)
        if "시발" in plain_words:
            for m in _ROMAN_MIX.finditer(soft):
                a, b = tok[m.start()][1], tok[m.end() - 1][1] + 1
                if any(ch.isspace() for ch in text[a:b]):
                    continue  # 한 글자짜리 낱말이 붙어 만들어진 것 ('x 팔 걷고')
                add(tok, m.start(), m.end())
        # 띄어 쓴 금칙 표현: 앞 낱말들은 통째로 같고 마지막 낱말은 그 말로 시작할 때 (미친 놈이 …)
        for parts in banned_phrases:
            last = ti + len(parts) - 1
            if last >= len(all_tokens):
                continue
            softs = ["".join(_soften(c) for c, _ in t) for t in all_tokens[ti:last + 1]]
            rest = softs[-1][len(parts[-1]):len(parts[-1]) + 1] if softs[-1].startswith(parts[-1]) else None
            if softs[:-1] == parts[:-1] and rest is not None and (rest == "" or rest in _PHRASE_TAIL):
                if any((ti, i) in phrase_cover for i in range(len(tok))):
                    continue
                a, b = tok[0][1], all_tokens[last][len(parts[-1]) - 1][1] + 1
                if not any(f.start <= a and b <= f.end for f in found):
                    found.append(Finding(BANNED, a, b, text[a:b]))
        # 초성만 쓴 표기: 낱자가 이어진 부분에서 찾는다
        jamo_line = "".join(c if (_is_consonant(c) or c == "ㅄ") else " " for c, _ in tok)
        for word in jamo_words:
            for m in re.finditer(re.escape(word), jamo_line):
                add(tok, m.start(), m.end())
        # 한 글자만 낱자로 바꾼 표기: 낱말 전체가 그 초성과 같을 때만 (시ㅂ, ㅂ신)
        if 2 <= len(tok) <= 3 and any(_is_consonant(c) for c, _ in tok) and any(_is_syllable(c) for c, _ in tok):
            cho = "".join(_cho_of(c) for c, _ in tok)
            if cho in _MIXED_CHO and cho in jamo_soft:
                add(tok, 0, len(tok))
    return sorted(found, key=lambda f: f.start)


_KOREAN_DIGITS = {"공": "0", "영": "0", "일": "1", "이": "2", "삼": "3", "사": "4", "오": "5", "육": "6", "칠": "7", "팔": "8", "구": "9"}
_PHONE = re.compile(r"[0oO]1[0oO16789][\s.\-]?\d{3,4}[\s.\-]?\d{4}")  # o1o 처럼 영문 o 를 섞은 표기 포함
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+\s?@\s?[A-Za-z0-9\-]+\.[A-Za-z0-9.\-]{2,}")
_STUDENT_NO = re.compile(r"(?<![0-9A-Za-z])(?:V\d{8}|(?:19|20)\d{6})(?!\d|\s?(?:원|명|개|건|회|점|바이트))")  # 금액·개수는 학번이 아니다
_SNS_WORD = r"(?:카톡|카카오톡|카카오|인스타그램|인스타|insta|텔레그램|디스코드|디코|라인|페북|트위터|오픈채팅|오픈톡)"
_SNS = re.compile(
    rf"{_SNS_WORD}\s*(?:아이디|id)\s*(?:는|은|가)?\s*[:：]?\s*[A-Za-z0-9_.]{{3,}}"
    rf"|{_SNS_WORD}\s*[:：]\s*[A-Za-z0-9_.]{{3,}}"
    rf"|{_SNS_WORD}\s+(?=[A-Za-z0-9_.]*\d)[A-Za-z][A-Za-z0-9_.]{{5,}}"  # 카톡 abc1234 (숫자가 섞인 6자 이상 영문 아이디)
    r"|[A-Za-z0-9_.]{2,}#\d{4}"  # 디스코드 태그 hello#1234
    r"|(?<![A-Za-z0-9._%+\-])@[A-Za-z0-9_.]{3,}"
    r"|open\.kakao\.com/\S+",
    re.IGNORECASE,
)
_KOREAN_PHONE = re.compile(r"(?:[공영일이삼사오육칠팔구][\s.\-]?){10,11}")


def find_pii(text: str) -> list[Finding]:
    """개인정보: 전화번호·이메일·학번·SNS 아이디"""
    found: list[Finding] = []

    def add(m):
        if not any(f.start <= m.start() and m.end() <= f.end for f in found):
            found.append(Finding(PII, m.start(), m.end(), m.group().strip()))

    for pattern in (_EMAIL, _PHONE, _STUDENT_NO, _SNS):
        for m in pattern.finditer(text):
            add(m)
    for m in _KOREAN_PHONE.finditer(text):  # 공일공 일이삼사 …
        digits = "".join(_KOREAN_DIGITS.get(c, "") for c in m.group())
        if digits.startswith("01"):
            add(m)
    return sorted(found, key=lambda f: f.start)


# ---------- 사전 ----------
def load_words(db: Session, session_id: str, kind: str) -> list[DictionaryWord]:
    return db.scalars(
        select(DictionaryWord).where(DictionaryWord.session_id == session_id, DictionaryWord.kind == kind)
        .order_by(DictionaryWord.id)
    ).all()


def check_rules(db: Session, session_id: str, text: str) -> list[Finding]:
    """금칙어 + 개인정보 검사 (제재를 세지 않는다 — 입력 중 실시간 표시용으로도 쓴다)."""
    banned = [w.word for w in load_words(db, session_id, "banned")]
    allow = [w.word for w in load_words(db, session_id, "allow")]
    return sorted(find_banned(text, banned, allow) + find_pii(text), key=lambda f: f.start)


# ---------- 단계별 제재 ----------
def get_sanction(db: Session, session_id: str, user_id: int) -> Sanction | None:
    return db.scalar(select(Sanction).where(Sanction.session_id == session_id, Sanction.user_id == user_id))


def sanction_state(sanction: Sanction | None) -> dict:
    now = clock.now()
    until = sanction.restricted_until if sanction else None
    remaining = max(0, int((until - now).total_seconds())) if until else 0
    return {
        "violations": sanction.violations if sanction else 0,
        "restricted": remaining > 0,
        "remaining_seconds": remaining,
        "restricted_until": until.isoformat(timespec="seconds") if remaining > 0 else None,
        "needs_admin": bool(sanction and sanction.needs_admin),
    }


def register_violation(db: Session, session_id: str, user_id: int) -> dict:
    """위반 1회를 더하고 단계에 맞는 조치를 한다."""
    now = clock.now()
    sanction = get_sanction(db, session_id, user_id)
    if sanction is None:
        sanction = Sanction(session_id=session_id, user_id=user_id, violations=0, updated_at=now)
        db.add(sanction)
    sanction.violations += 1
    sanction.updated_at = now
    if sanction.violations >= ADMIN_LIMIT:
        sanction.restricted_until = now + timedelta(minutes=LONG_RESTRICT_MINUTES)
        sanction.needs_admin = True
        notice = f"위반이 {sanction.violations}회 누적되어 {LONG_RESTRICT_MINUTES}분 동안 메시지를 보낼 수 없습니다. 관리자가 확인합니다."
    elif sanction.violations >= WARN_LIMIT:
        sanction.restricted_until = now + timedelta(minutes=SHORT_RESTRICT_MINUTES)
        notice = f"위반이 {sanction.violations}회 누적되어 {SHORT_RESTRICT_MINUTES}분 동안 메시지를 보낼 수 없습니다."
    else:
        notice = f"경고 {sanction.violations}회입니다. {WARN_LIMIT}회 누적되면 {SHORT_RESTRICT_MINUTES}분 동안 메시지를 보낼 수 없습니다."
    db.flush()
    return {**sanction_state(sanction), "notice": notice}


# ---------- 도배 ----------
def _compact(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


def check_spam(db: Session, session_id: str, user_id: int, body: str) -> dict | None:
    """같은 내용 반복·연속 전송이면 {'reason', 'wait_seconds'}"""
    now = clock.now()
    recent = db.scalars(
        select(Message).where(
            Message.session_id == session_id,
            Message.sender_id == user_id,
            Message.created_at >= now - timedelta(minutes=REPEAT_WINDOW_MINUTES),
        ).order_by(Message.created_at.desc())
    ).all()
    for m in recent:
        if _compact(m.body) == _compact(body):
            wait = int((m.created_at + timedelta(minutes=REPEAT_WINDOW_MINUTES) - now).total_seconds())
            return {"reason": "같은 내용을 이미 보냈습니다.", "wait_seconds": max(1, wait)}
    burst = [m for m in recent if m.created_at >= now - timedelta(seconds=RATE_WINDOW_SECONDS)]
    if len(burst) >= RATE_MAX:
        oldest = min(m.created_at for m in burst[:RATE_MAX])
        wait = int((oldest + timedelta(seconds=RATE_WINDOW_SECONDS) - now).total_seconds())
        return {"reason": "짧은 시간에 여러 번 보냈습니다.", "wait_seconds": max(1, wait)}
    return None


# ---------- 최종 판정 (전송·게시 버튼을 눌렀을 때) ----------
def screen(db: Session, session_id: str, user: User, text: str, target: str, funding_id: int | None = None) -> dict | None:
    """서버 규칙으로 최종 판정. 걸리면 차단 기록을 남기고 위반을 센 뒤 결과를 돌려준다. 통과면 None."""
    findings = check_rules(db, session_id, text)
    if not findings:
        return None
    category = BANNED if any(f.category == BANNED for f in findings) else PII
    log = ModerationLog(
        session_id=session_id, user_id=user.id, target=target, funding_id=funding_id, body=text,
        category=category, matched=[f.as_dict() for f in findings], counted=True, created_at=clock.now(),
    )
    db.add(log)
    sanction = register_violation(db, session_id, user.id)
    db.commit()
    parts = ", ".join(f"'{f.text}'" for f in findings[:3])
    what = "쓸 수 없는 표현이" if category == BANNED else "연락처·학번 같은 개인정보가"
    return {
        "blocked": True,
        "category": category,
        "findings": [f.as_dict() for f in findings],
        "message": f"{what} 들어 있어 보낼 수 없습니다: {parts}",
        "sanction": sanction,
        "log_id": log.id,
    }


# ---------- AI 문맥 점검 (차단이 아니라 이유 제시 + 수정 권고) ----------
_REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": ["정상", "비방", "수업 무관"]},
        "reason": {"type": "string"},
    },
    "required": ["type", "reason"],
}
_REVIEW_SYSTEM = (
    "너는 대학 강의 개설 요청 서비스의 글 점검 도우미다. 아래는 수업을 듣고 싶은 학생이 그 수업을 제안한 개설자에게 보내는 글이다. "
    "아래 순서로 따져 셋 중 하나로 분류한다.\n"
    "1) 비방: 교수·학생·학과·개설자 같은 사람이나 집단을 깎아내리는 글. '실력이 없다', '수준이 낮다', '못 가르친다', "
    "'그 사람에게 맡기지 마라', '그 학과 애들과 듣기 싫다'처럼 사람의 능력·수준·인격을 낮춰 말하면 수업 이야기가 섞여 있어도 비방이다. "
    "수업 내용·진도·과제·평가 방식에 대한 불만이나 걱정은 사람을 깎아내리지 않는 한 비방이 아니다\n"
    "2) 수업 무관: 물건 판매, 광고, 구인, 동아리·모임·룸메이트 모집, 밥·날씨 잡담처럼 이 수업의 내용이나 운영과 상관없는 글\n"
    "3) 정상: 그 밖의 글. 수업 내용·실습·난이도·시간표·평가·수강 조건·결과물에 대한 희망, 질문, 걱정, 제안, 응원, 정중한 불만이 "
    "모두 여기에 든다. 비방도 수업 무관도 분명하지 않으면 정상으로 본다\n"
    "reason 에는 그렇게 본 이유를 한국어 한 문장(40자 이내)으로 쓴다. 정상이면 빈 문자열. JSON 으로만 답한다."
)# 펀딩 게시글(강의 개설 제안글)은 의견 메시지와 글의 모양이 달라 기준을 따로 둔다
# (메시지용 기준으로 보면 정상 제안글 13건 중 3건을 '수업 무관'으로 잘못 권고 → 제안글용 기준은 13/13 — 실측)
_POST_SYSTEM = (
    "너는 대학 강의 개설 요청 서비스의 글 점검 도우미다. 아래는 학생이나 교수가 학교에 내는 '강의 개설 제안글'"
    "(수업 이름, 설명, 학습 목표)이다. 셋 중 하나로 분류한다.\n"
    "- 정상: 어떤 주제든 배우고 싶은 수업·특강·프로그램을 제안하는 글. 대부분의 제안글은 정상이다\n"
    "- 비방: 특정 교수·학생·학과를 깎아내리거나 조롱하는 내용이 들어 있는 글\n"
    "- 수업 무관: 수업 제안이 아니라 물건 판매, 광고, 모집 공고, 장난·잡담인 글\n"
    "reason 에는 그렇게 본 이유를 한국어 한 문장(40자 이내)으로 쓴다. 정상이면 빈 문자열. JSON 으로만 답한다."
)
_POST_SUGGESTION = {
    "비방": "사람이나 집단에 대한 평가는 빼고, 배우고 싶은 내용과 수업 목표를 적어 주세요.",
    "수업 무관": "열렸으면 하는 수업의 이름과 배우고 싶은 내용을 적어 주세요.",
}# 수정 권고는 유형별로 정해 둔 문구를 쓴다 (작은 모델이 고쳐 쓴 예문은 어색하거나 원문을 되풀이하는 일이 있어서)
_REVIEW_SUGGESTION = {
    "비방": "사람이나 집단에 대한 평가는 빼고, 수업에서 바라는 점(내용·방식·난이도)을 적어 주세요.",
    "수업 무관": "이 수업에서 배우고 싶은 내용이나 바라는 진행 방식을 적어 주세요.",
}


def ai_review(text: str, context: str, post: bool = False) -> dict | None:
    """문맥상 비방·수업 무관이면 {'type', 'reason', 'suggestion'}. 정상이거나 AI가 꺼져 있으면 None.

    post=True 면 펀딩 게시글(강의 개설 제안글) 기준으로 본다.
    """
    system, suggestions = (_POST_SYSTEM, _POST_SUGGESTION) if post else (_REVIEW_SYSTEM, _REVIEW_SUGGESTION)
    try:
        data = ai_client.chat_json(
            system, f"[{context}]\n글: {text[:500]}", _REVIEW_SCHEMA, max_tokens=90, timeout=8, temperature=0.0
        )
    except ai_client.AIUnavailable:
        return None  # AI가 느리거나 꺼져 있으면 서버 규칙만으로 통과시킨다 (시연이 멈추지 않게)
    kind = data.get("type")
    if kind not in suggestions:
        return None
    reason = re.split(r"(?<=[.다요])\s", str(data.get("reason") or "").strip())[0][:100]
    if not reason or ai_client.has_foreign_script(reason):
        reason = "특정 사람이나 집단을 깎아내리는 표현으로 보입니다." if kind == "비방" else "수업 개설과 관계없는 내용으로 보입니다."
    return {"type": kind, "reason": reason, "suggestion": suggestions[kind]}

def seed_dictionary(db: Session, session_id: str) -> None:
    for w in default_words.BANNED:
        db.add(DictionaryWord(session_id=session_id, kind="banned", word=w))
    for w in default_words.ALLOW:
        db.add(DictionaryWord(session_id=session_id, kind="allow", word=w))
    for topic, keywords in default_words.TOPICS.items():
        db.add(DictionaryWord(session_id=session_id, kind="topic", word=topic, extra=keywords))
    seed_synonyms(db, session_id)


def seed_synonyms(db: Session, session_id: str) -> None:
    for word, adds in default_words.SYNONYMS.items():
        db.add(DictionaryWord(session_id=session_id, kind="synonym", word=word, extra=adds))


def restrict(db: Session, session_id: str, user_id: int, minutes: int) -> Sanction:
    """관리자: 메시지 기능 제한(연장 포함)."""
    now = clock.now()
    sanction = get_sanction(db, session_id, user_id)
    if sanction is None:
        sanction = Sanction(session_id=session_id, user_id=user_id, violations=0, updated_at=now)
        db.add(sanction)
    base: datetime = max(now, sanction.restricted_until or now)
    sanction.restricted_until = base + timedelta(minutes=minutes)
    sanction.updated_at = now
    db.flush()
    return sanction


def release(db: Session, session_id: str, user_id: int) -> Sanction | None:
    """관리자: 제한 해제 (누적 위반도 처음으로)."""
    sanction = get_sanction(db, session_id, user_id)
    if sanction:
        sanction.restricted_until = None
        sanction.needs_admin = False
        sanction.violations = 0
        sanction.updated_at = clock.now()
        db.flush()
    return sanction
