"""DB 테이블.

- 공용 테이블(학과·계정·학기·과목·개설 강의): 시드 때 한 번 넣고 모든 방문자가 같이 읽는다.
- 방문자별 테이블(session_id 있음): 방문자마다 시드 복사본을 따로 가져서
  여러 사람이 동시에 써도 서로의 시연 데이터(19/20 등)를 건드리지 않는다. [설계]
"""
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

# 펀딩 상태 (화면 표기는 STATUS_LABEL)
RECRUITING = "recruiting"  # 모집 중
REACHED = "reached"  # 목표 도달 (마감 전까지 신청·취소 계속 가능)
CLOSED = "closed"  # 모집 종료

TEMPLATE_SESSION = "template"  # 시드 원본. 방문자 세션은 이걸 복사해서 만든다


# ---------- 공용 ----------
class Department(Base):
    """학과·검토 부서. kind: major(전공 학과) / liberal(교양 담당 부서) / extra(비교과 운영 부서)"""

    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    kind: Mapped[str] = mapped_column(String(10))


class User(Base):
    """가상 계정 (학생·교수·관리자). 실제 인물 데이터 아님 [신청서 서약 2]"""

    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(10))  # student / professor / admin
    name: Mapped[str] = mapped_column(String(30))
    student_no: Mapped[str | None] = mapped_column(String(12))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    grade: Mapped[int | None] = mapped_column(Integer)
    max_credits: Mapped[int | None] = mapped_column(Integer)
    field: Mapped[str | None] = mapped_column(String(200))  # 교수 전공 분야
    in_picker: Mapped[bool] = mapped_column(Boolean, default=False)  # 상단 가상 계정 선택에 노출
    picker_note: Mapped[str | None] = mapped_column(String(100))
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)  # 교수 프로필 벡터 (학기마다)

    department: Mapped[Department | None] = relationship()


class Semester(Base):
    __tablename__ = "semesters"
    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(30), unique=True)
    order: Mapped[int] = mapped_column(Integer)  # 시간 순서


class Course(Base):
    """교육과정 과목"""

    __tablename__ = "courses"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    category: Mapped[str] = mapped_column(String(10))  # 이수구분: 전공필수/전공선택/교양필수/교양선택/균형교양
    grade: Mapped[int] = mapped_column(Integer)
    credits: Mapped[int] = mapped_column(Integer)
    goals: Mapped[str] = mapped_column(Text)  # 학습 목표
    keywords: Mapped[str] = mapped_column(String(200))
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)

    department: Mapped[Department] = relationship()


class CourseOffering(Base):
    """학기 개설 강의 (현재 수강신청 사이트의 개설강좌 목록)"""

    __tablename__ = "course_offerings"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    semester_id: Mapped[int] = mapped_column(ForeignKey("semesters.id"))
    section: Mapped[str] = mapped_column(String(5))
    professor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    schedule: Mapped[str] = mapped_column(String(60))
    capacity: Mapped[int] = mapped_column(Integer)

    course: Mapped[Course] = relationship()
    professor: Mapped[User | None] = relationship()


# ---------- 방문자별 ----------
class DemoSession(Base):
    __tablename__ = "demo_sessions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime)
    seeded_on: Mapped[date | None] = mapped_column(Date)  # 시드를 복사한 날 (마감일 기준)
    needs_reset: Mapped[bool] = mapped_column(Boolean, default=False)  # 오래 쉬었다 돌아옴 → 다음 화면 열 때 초기화


class Setting(Base):
    """관리자 기준 설정: 정규·비교과별 목표 인원, 유사도 기준값 [기획서 ② ⑥]"""

    __tablename__ = "settings"
    __table_args__ = (UniqueConstraint("session_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    key: Mapped[str] = mapped_column(String(40))
    value: Mapped[str] = mapped_column(String(100))


class Funding(Base):
    """펀딩 = 학생(또는 교수)이 연 강의 개설 요청. 금전 없음 [기획서 ②]"""

    __tablename__ = "fundings"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    seed_key: Mapped[str | None] = mapped_column(String(40))  # 시드 펀딩 식별용
    title: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)
    goals: Mapped[str] = mapped_column(Text)  # 학습 목표
    keywords: Mapped[str] = mapped_column(String(200))
    form: Mapped[str] = mapped_column(String(10))  # 희망 형태: 정규 / 비교과
    category: Mapped[str | None] = mapped_column(String(10))  # 이수구분: 전공 / 교양 (비교과는 없음)
    kind: Mapped[str] = mapped_column(String(10))  # 신설 / 재개설 / 비교과 — 서버가 구분 [기획서 ④]
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id"))  # 재개설 대상 과목
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))  # 관련 학과
    review_department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))  # 검토 부서
    grade_min: Mapped[int] = mapped_column(Integer)  # 권장 학년
    grade_max: Mapped[int] = mapped_column(Integer)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))  # 개설자
    proposer_role: Mapped[str] = mapped_column(String(10), default="student")  # professor = 교수 제안
    recruit_semester_id: Mapped[int] = mapped_column(ForeignKey("semesters.id"))
    target_semester_id: Mapped[int] = mapped_column(ForeignKey("semesters.id"))
    goal_count: Mapped[int] = mapped_column(Integer)  # 목표 인원
    start_date: Mapped[date | None] = mapped_column(Date)
    deadline: Mapped[date | None] = mapped_column(Date)  # 이 날까지 모집
    deadline_offset: Mapped[int | None] = mapped_column(Integer)  # 시드: 복사한 날 + N일
    status: Mapped[str] = mapped_column(String(12), default=RECRUITING)
    reached_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)  # 게시 시 벡터화 [기획서 ④]
    plan_status: Mapped[str | None] = mapped_column(String(10))  # 계획서 갱신: pending / done / failed
    # 서비스화 후 지표용 기록 자리 (시연에서는 빈 값) [기획서 ⑤ ⑥]
    open_result: Mapped[str | None] = mapped_column(String(20))  # 개설 결과
    was_cancelled: Mapped[bool | None] = mapped_column(Boolean)  # 폐강 여부
    converted_count: Mapped[int | None] = mapped_column(Integer)  # 본수강신청·MYDEX 전환 인원

    owner: Mapped[User] = relationship(foreign_keys=[owner_id])
    course: Mapped[Course | None] = relationship()
    department: Mapped[Department | None] = relationship(foreign_keys=[department_id])
    review_department: Mapped[Department] = relationship(foreign_keys=[review_department_id])
    recruit_semester: Mapped[Semester] = relationship(foreign_keys=[recruit_semester_id])
    target_semester: Mapped[Semester] = relationship(foreign_keys=[target_semester_id])


class FundingProfessor(Base):
    """희망 교수 후보 (없으면 비어 있음)"""

    __tablename__ = "funding_professors"
    __table_args__ = (UniqueConstraint("funding_id", "professor_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    funding_id: Mapped[int] = mapped_column(ForeignKey("fundings.id", ondelete="CASCADE"), index=True)
    professor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    professor: Mapped[User] = relationship()


class Application(Base):
    """신청 = 참여 의향 표시. 펀딩별 1인 1표를 DB 제약으로 강제 [기획서 ②]"""

    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("funding_id", "student_id", name="uq_one_vote_per_funding"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    funding_id: Mapped[int] = mapped_column(ForeignKey("fundings.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime)

    student: Mapped[User] = relationship()


class Syllabus(Base):
    """계획서 (AI 초안. 담당 교수와 학교가 확정) — 정규 15주 / 비교과 회차형 [기획서 ③]"""

    __tablename__ = "syllabi"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    funding_id: Mapped[int] = mapped_column(ForeignKey("fundings.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    items: Mapped[list] = mapped_column(JSON)  # [{"no": 1, "topic": "...", "detail": "..."}]
    source: Mapped[str] = mapped_column(String(12), default="seed")  # seed/ai/template/owner/update/revised(개설자 수정)
    note: Mapped[str | None] = mapped_column(Text)  # 갱신 근거
    # 갱신 내용: [{"label": "13~14주", "before": "배포", "after": "배포 실습 확대", "basis": "배포 실습 요청 · 12명 언급"}]
    changes: Mapped[list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class ReviewItem(Base):
    """관리자 학기말 검토 목록. 목표 도달 시 자동 등록 [기획서 ③]"""

    __tablename__ = "review_items"
    __table_args__ = (UniqueConstraint("funding_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    funding_id: Mapped[int] = mapped_column(ForeignKey("fundings.id", ondelete="CASCADE"))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))  # 검토 부서
    registered_at: Mapped[datetime] = mapped_column(DateTime)

    funding: Mapped[Funding] = relationship()
    department: Mapped[Department] = relationship()


class DemandHistory(Base):
    """마감된 펀딩의 학기별 신청 인원·학과 기록 → 반복 수요 확인 [기획서 ② 미달 처리]"""

    __tablename__ = "demand_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    funding_id: Mapped[int | None] = mapped_column(Integer)  # 이 세션에서 마감된 펀딩 (이전 학기 시드는 없음)
    title: Mapped[str] = mapped_column(String(80))
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id"))
    semester_id: Mapped[int] = mapped_column(ForeignKey("semesters.id"))  # 모집한 학기
    applicant_count: Mapped[int] = mapped_column(Integer)
    goal_count: Mapped[int] = mapped_column(Integer)
    reached: Mapped[bool] = mapped_column(Boolean, default=False)
    dept_dist: Mapped[dict] = mapped_column(JSON)  # {"소프트웨어전공": 9, ...}
    grade_dist: Mapped[dict] = mapped_column(JSON)  # {"2": 7, ...}
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)
    seed_key: Mapped[str | None] = mapped_column(String(40))  # 시드: 같은 주제인 시드 펀딩

    semester: Mapped[Semester] = relationship()


class Message(Base):
    """신청자 → 개설자 익명 의견 메시지. 개설자에게는 발신자를 보여 주지 않는다 [기획서 ③]

    발신자는 저장해 두고, 신고된 메시지에 한해 관리자만 확인한다 [결정 12.8]
    """

    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    funding_id: Mapped[int] = mapped_column(ForeignKey("fundings.id", ondelete="CASCADE"), index=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="sent")
    ai_flag: Mapped[bool] = mapped_column(Boolean, default=False)  # AI 수정 권고를 받고도 그대로 보냄
    ai_reason: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime)

    funding: Mapped[Funding] = relationship()
    sender: Mapped[User] = relationship(foreign_keys=[sender_id])


class Report(Base):
    """개설자의 메시지 신고. 관리자는 신고된 원문과 그 발신자만 본다 [기획서 ③ 신고 처리] [결정 12.8]"""

    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("message_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    reporter_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="open")  # open / restricted / dismissed
    created_at: Mapped[datetime] = mapped_column(DateTime)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime)

    message: Mapped[Message] = relationship()


class ModerationLog(Base):
    """서버 규칙이 차단한 글의 기록(금칙어·개인정보·도배). 관리자가 확인하고, 작성자는 오탐 신고를 할 수 있다."""

    __tablename__ = "moderation_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    target: Mapped[str] = mapped_column(String(10))  # message / funding
    funding_id: Mapped[int | None] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)  # 차단된 원문
    category: Mapped[str] = mapped_column(String(10))  # 금칙어 / 개인정보 / 도배
    matched: Mapped[list] = mapped_column(JSON)  # 걸린 부분
    counted: Mapped[bool] = mapped_column(Boolean, default=True)  # 누적 위반에 셌는지
    fp_status: Mapped[str | None] = mapped_column(String(10))  # 오탐 신고: open / accepted / rejected
    created_at: Mapped[datetime] = mapped_column(DateTime)


class Sanction(Base):
    """단계별 제재 상태: 경고 → 일정 시간 메시지 제한 → 관리자 확인 대상 [기획서 ③] [결정]"""

    __tablename__ = "sanctions"
    __table_args__ = (UniqueConstraint("session_id", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    violations: Mapped[int] = mapped_column(Integer, default=0)
    restricted_until: Mapped[datetime | None] = mapped_column(DateTime)
    needs_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class DictionaryWord(Base):
    """관리자가 고치는 사전: banned(금칙어) / allow(예외 단어) / topic(학습 주제 키워드) [기획서 ⑥ 정확도 보정]"""

    __tablename__ = "dictionary_words"
    __table_args__ = (UniqueConstraint("session_id", "kind", "word"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    word: Mapped[str] = mapped_column(String(40))  # topic 이면 주제 이름
    extra: Mapped[str | None] = mapped_column(String(300))  # topic 이면 쉼표로 나눈 키워드


class TopicSummary(Base):
    """학교에 전달하는 메시지 요약: 주제 + 언급 인원 (원문 없음) [기획서 ③]"""

    __tablename__ = "topic_summaries"
    __table_args__ = (UniqueConstraint("funding_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), index=True)
    funding_id: Mapped[int] = mapped_column(ForeignKey("fundings.id", ondelete="CASCADE"))
    topics: Mapped[list] = mapped_column(JSON)  # [{"topic": "배포 실습", "count": 12}]
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    sender_count: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(10), default="keyword")  # ai / keyword / seed
    created_at: Mapped[datetime] = mapped_column(DateTime)


# 방문자별 테이블: 세션 초기화 때 지우는 순서(자식 → 부모)
SESSION_MODELS = [
    Report, Message, ModerationLog, Sanction, DictionaryWord, TopicSummary,
    ReviewItem, Syllabus, Application, FundingProfessor, DemandHistory, Funding, Setting,
]
