import { useState } from 'react'
import type { CourseHit, FundingDetail } from '../../api'
import { DDay, fmtDate, formLabel, KindText, Notice, SectionTitle, StatusText } from '../../components/ui'
import { SyllabusSheet } from '../../components/SyllabusSheet'
import { MessageComposer } from './MessageComposer'

/** 펀딩 상세: 학습 목표 · 계획서 초안 · 희망 교수 · 신청 현황 · 유의 사항 + 신청/취소 [기획서 ② ③] */
export function FundingDetailPanel({
  detail,
  canApplyRole,
  busy,
  onApply,
  onCancel,
}: {
  detail: FundingDetail
  canApplyRole: boolean
  busy: boolean
  onApply: () => void
  onCancel: () => void
}) {
  const [showPlan, setShowPlan] = useState(false)
  const [fullPlan, setFullPlan] = useState(false) // 자세히 보기: 학교 수업계획서와 같은 순서
  const [showMessage, setShowMessage] = useState(false)
  const [sendingMessage, setSendingMessage] = useState(false)
  // 의견 메시지는 이 펀딩을 신청한 학생이 개설자에게 보낸다 (개설자 본인은 받는 쪽)
  const canMessage = canApplyRole && detail.applied && !detail.is_owner && detail.status !== 'closed'
  const messageHint = detail.is_owner
    ? "내가 연 펀딩입니다. 받은 메시지는 '의견 메시지' 탭에서 볼 수 있습니다."
    : '이 펀딩을 신청하면 개설자에게 익명으로 의견을 보낼 수 있습니다.'
  const percent = Math.min(100, Math.round((detail.count * 100) / detail.goal))
  const plan = detail.syllabus
  // 진행 단계: 신청하면 그 뒤에 무슨 일이 생기는지 한눈에 [기획서 ② ③]
  const closedReached = detail.status === 'closed' && detail.status_label.includes('목표 도달')
  const closedShort = detail.status === 'closed' && !closedReached
  const stage = detail.status === 'recruiting' ? 0 : detail.status === 'reached' ? 1 : closedReached ? 2 : -1
  const resultPlace = detail.form === '비교과' ? 'MYDEX' : '수강신청'
  const left = Math.max(0, detail.goal - detail.count)
  const nextText = closedShort
    ? '목표 인원에 못 미친 채 모집이 끝났습니다. 신청 인원·학과는 보관되어, 같은 주제가 다시 열리면 이전 학기 수요로 함께 표시됩니다.'
    : stage === 0
      ? `목표까지 ${left}명 남았습니다. ${detail.goal}명이 모이면 ${detail.review_department} 검토 목록에 자동으로 올라갑니다.`
      : stage === 1
        ? `목표 인원을 채워 ${detail.review_department} 검토 목록에 올랐습니다. 모집이 끝나면(${fmtDate(detail.deadline)}) 학기말에 개설 여부를 검토합니다.`
        : `모집이 끝나 ${detail.review_department}에서 학기말에 개설 여부를 검토합니다.`
  const STAGES = ['모집 중', '목표 도달', '학기말 검토', '결과 안내']

  // 공유 링크: 친구에게 보내 같이 신청하게 한다. http 주소(학교 와이파이 시연)에서는 클립보드 API가 막혀 있어 예전 방식으로도 복사한다
  const [shareNote, setShareNote] = useState<{ id: number; text: string } | null>(null)
  const share = async () => {
    const url = `${window.location.origin}/funding?share=${encodeURIComponent(detail.title)}`
    const text = `[DSU 강의 펀딩] ${detail.title} · ${detail.count}/${detail.goal}명${left > 0 ? ` (목표까지 ${left}명)` : ''} — 같이 신청해 줘!\n${url}`
    let ok = false
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text)
        ok = true
      }
    } catch {
      /* 아래 방식으로 다시 시도 */
    }
    if (!ok) {
      const ta = document.createElement('textarea')
      ta.value = text
      ta.setAttribute('readonly', '')
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      try {
        ok = document.execCommand('copy')
      } catch {
        ok = false
      }
      ta.remove()
    }
    if (!ok) window.prompt('이 링크를 복사해 보내 주세요.', url)
    setShareNote(ok ? { id: detail.id, text: '링크를 복사했습니다. 카카오톡 등에 붙여 넣어 친구에게 보내 보세요.' } : null)
  }

  return (
    <section aria-label="펀딩 상세" className="funding-detail">
      <SectionTitle sub={`- ${detail.title} (선택됨)`}>펀딩 상세</SectionTitle>
      <table className="dsu-detail">
        <tbody>
          <tr>
            <th>키워드</th>
            <td>
              <span className="flex flex-wrap gap-[6px]">
                {detail.keywords.map((k) => (
                  <span key={k} className="dsu-chip">
                    {k}
                  </span>
                ))}
              </span>
            </td>
          </tr>
          <tr>
            <th>학습 목표</th>
            <td>
              <div className="border border-line bg-[#fafafa] px-3 py-[10px]">
                <p className="m-0 font-extrabold">
                  {detail.title} <span className="font-normal text-[#666]">· </span>
                  <KindText kind={detail.kind} />
                  {detail.proposer_role === 'professor' && <span className="dsu-badge ml-2">교수 제안</span>}
                </p>
                <p className="m-0 mt-1">{detail.goals}</p>
                <p className="m-0 mt-1 text-[13px] text-[#666]">개설자 설명: {detail.description}</p>
                {detail.revised_at && (
                  <p className="m-0 mt-1 text-[12px] text-[#777]" data-testid="detail-revised">
                    ※ 개설자가 {detail.revised_at.slice(5, 10).replace('-', '.')}에 설명·계획서를 고쳤습니다. (펀딩명·학습 목표는 그대로입니다)
                  </p>
                )}
              </div>
            </td>
          </tr>
          <tr>
            <th>희망 형태</th>
            <td>
              {formLabel(detail)}
              <span className="ml-2 text-[13px] text-[#666]">
                ({detail.target_semester} 개설 희망 · 검토 부서: {detail.review_department})
              </span>
            </td>
          </tr>
          <tr>
            <th>권장 학년</th>
            <td>{detail.grades}</td>
          </tr>
          <tr>
            <th>희망 교수</th>
            <td>
              {detail.professors.length > 0 ? (
                detail.professors.map((p) => (
                  <span key={p.name} className="mr-4 inline-block">
                    <b>{p.name}</b> <span className="text-[13px] text-[#666]">({p.field})</span>
                  </span>
                ))
              ) : (
                <span className="text-[#666]">후보 없음</span>
              )}
            </td>
          </tr>
          <tr>
            <th>모집 기간</th>
            <td>
              {fmtDate(detail.start_date)} ~ {fmtDate(detail.deadline)} <span className="ml-2" />
              <DDay f={detail} />
              <span className="ml-2 text-[13px] text-[#666]">({detail.recruit_semester} 모집)</span>
            </td>
          </tr>
          <tr>
            <th>신청 현황</th>
            <td>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="text-[20px] font-extrabold" data-testid="detail-count">
                  {detail.count}/{detail.goal}
                </span>
                <span
                  className="h-[9px] min-w-[120px] max-w-[420px] flex-1 rounded-full bg-[#e8e8e8]"
                  role="progressbar"
                  aria-valuenow={detail.count}
                  aria-valuemin={0}
                  aria-valuemax={detail.goal}
                  aria-label="신청 인원"
                >
                  <span className="block h-full rounded-full bg-tab" style={{ width: `${percent}%` }} />
                </span>
                <StatusText f={detail} />
                {detail.status === 'reached' && (
                  <span className="text-[13px] text-[#555]">· {detail.review_department} 검토 목록에 등록됨</span>
                )}
              </div>
              <p className="m-0 mt-[6px] text-[12px] text-[#777]">
                ※ 한 사람은 한 번만 셉니다. 학과·학년 분포는 개설자·교수·학교에만 보입니다.
              </p>
            </td>
          </tr>
          <tr>
            <th>진행 단계</th>
            <td>
              <ol className="funding-stages" aria-label="진행 단계">
                {STAGES.map((name, i) => (
                  <li key={name} className={i === stage ? 'now' : i < stage ? 'done' : ''} aria-current={i === stage ? 'step' : undefined}>
                    <span className="no">{i + 1}</span>
                    {name}
                  </li>
                ))}
              </ol>
              <p className="m-0 mt-[6px]" data-testid="detail-next">{nextText}</p>
              <p className="m-0 mt-[4px] text-[12px] text-[#777]">
                ※ 서비스화 후에는 검토 결과를 {resultPlace}에서 안내합니다(정규는 수강신청, 비교과는 MYDEX).
              </p>
            </td>
          </tr>
          {plan && plan.changes.length > 0 && (
            <tr>
              <th>
                의견 반영
                <br />
                <span className="text-[12px] font-normal">(계획서 갱신)</span>
              </th>
              <td data-testid="detail-changes">
                <ul className="m-0 list-none space-y-[3px] p-0">
                  {plan.changes.map((c) => (
                    <li key={c.label}>
                      <b>{c.label}</b> {c.before} → <b className="text-brand">{c.after}</b>
                      <span className="text-[13px] text-[#555]"> · 근거: {c.basis}</span>
                    </li>
                  ))}
                </ul>
                <p className="m-0 mt-1 text-[12px] text-[#777]">
                  ※ 익명 의견을 주제별로 세어 반영했습니다(원문 비공개). 계획서는 담당 교수와 학교가 확정합니다.
                </p>
              </td>
            </tr>
          )}
          {detail.history.length > 0 && (
            <tr>
              <th>
                이전 학기
                <br />
                같은 수요
              </th>
              <td>
                <ul className="m-0 list-none space-y-[3px] p-0">
                  {detail.history.map((h) => (
                    <li key={`${h.semester}-${h.title}`}>
                      <b>{h.semester}</b> 모집 · {h.title} ·{' '}
                      <b>
                        {h.count}/{h.goal}
                      </b>{' '}
                      <span className={h.result === '미달' ? 'text-[#777]' : 'text-point'}>({h.result})</span>
                      {h.departments.length > 0 && (
                        <span className="text-[13px] text-[#666]"> · 주요 학과: {h.departments.join(', ')}</span>
                      )}
                    </li>
                  ))}
                </ul>
                <p className="m-0 mt-1 text-[12px] text-[#777]">※ 미달로 끝난 학기의 신청 기록도 보관해 반복 수요를 확인합니다.</p>
              </td>
            </tr>
          )}
          {plan && showPlan && (
            <tr>
              <th>
                계획서 초안
                <br />
                <span className="text-[12px] font-normal">({plan.format})</span>
              </th>
              <td>
                <ol className="m-0 list-none gap-x-8 p-0 sm:columns-2">
                  {plan.items.map((it) => (
                    <li key={it.no} className="mb-[2px] flex break-inside-avoid gap-2">
                      <span className="w-[42px] shrink-0 font-bold text-[#555]">
                        {it.no}
                        {plan.unit === '주' ? '주' : '회'}
                      </span>
                      <span>{it.topic}</span>
                    </li>
                  ))}
                </ol>
                {plan.changes.map((c) => (
                  <p key={c.label} className="m-0 mt-2 text-[13px] text-brand">
                    갱신: {c.label} {c.before} → <b>{c.after}</b> (근거: {c.basis})
                  </p>
                ))}
                <p className="m-0 mt-2 text-[12px] text-[#777]">※ {plan.disclaimer}</p>
                <button type="button" className="dsu-btn dark mt-[8px]" aria-expanded={fullPlan} onClick={() => setFullPlan((v) => !v)}>
                  {fullPlan ? '자세히 보기 닫기' : '자세히 보기 (수업계획서 형식)'}
                </button>
              </td>
            </tr>
          )}
        </tbody>
      </table>

      {plan && showPlan && fullPlan && <SyllabusSheet detail={detail} />}

      <Notice className="mt-[10px] text-[13px]">
        {detail.notices.map((n) => (
          <span key={n} className="block">
            ※ {n}
          </span>
        ))}
      </Notice>

      {/* 휴대폰: 상세를 읽는 동안 신청 버튼이 화면 아래에 붙어 있다 (끝까지 내리지 않아도 된다) */}
      {canApplyRole && detail.status !== 'closed' && (
        <div className="apply-bar" data-testid="apply-bar">
          <span>
            <b className="text-[17px]">{detail.count}</b>/{detail.goal} · <DDay f={detail} />
          </span>
          <span className="apply-bar-buttons">
            <button type="button" className="dsu-btn plain" data-testid="bar-share" onClick={share}>
              {shareNote?.id === detail.id ? '복사됨' : '공유'}
            </button>
            {detail.applied ? (
              <button type="button" className="dsu-btn done apply-main" disabled>
                신청 완료
              </button>
            ) : (
              <button type="button" className="dsu-btn red apply-main" onClick={onApply} disabled={busy || !detail.can_apply}>
                신청
              </button>
            )}
          </span>
        </div>
      )}

      <div className={`detail-actions ${canApplyRole && detail.status !== 'closed' ? 'has-bar' : ''}`}>
        {plan && (
          <button
            type="button"
            className="dsu-btn plain lg"
            onClick={() => {
              setShowPlan((v) => !v)
              setFullPlan(false)
            }}
            aria-expanded={showPlan}
          >
            {showPlan ? '계획서 접기' : 'AI 계획서 보기'}
          </button>
        )}
        {canApplyRole && detail.status !== 'closed' && (
          <button type="button" className="dsu-btn plain lg" data-testid="share-link" onClick={share}>
            공유 링크 복사
          </button>
        )}
        <button
          type="button"
          className={`dsu-btn lg ${canMessage ? 'plain' : ''}`}
          disabled={!canMessage || sendingMessage}
          aria-expanded={showMessage}
          title={canMessage ? undefined : messageHint}
          onClick={() => setShowMessage((v) => !v)}
        >
          개설자에게 메시지
        </button>
        {detail.can_cancel && (
          <button type="button" className="dsu-btn line lg" onClick={onCancel} disabled={busy}>
            신청 취소
          </button>
        )}
        {detail.applied ? (
          <button type="button" className="dsu-btn done lg primary-apply" disabled>
            신청 완료
          </button>
        ) : (
          <button
            type="button"
            className="dsu-btn red lg primary-apply"
            onClick={onApply}
            disabled={busy || !detail.can_apply}
            title={!canApplyRole ? '신청은 학생 계정만 할 수 있습니다' : undefined}
          >
            신청
          </button>
        )}
      </div>
      {shareNote?.id === detail.id && (
        <p role="status" className="m-0 mt-[8px] border border-[#b9d7ef] bg-[#eef6fd] px-3 py-[7px] text-[13px] font-bold text-[#1d5f9f]">
          {shareNote.text}
        </p>
      )}
      {!canMessage && canApplyRole && detail.status !== 'closed' && (
        <p className="m-0 mt-[6px] text-right text-[12px] text-[#777]">※ {messageHint}</p>
      )}
      {canMessage && showMessage && <MessageComposer detail={detail} onClose={() => setShowMessage(false)} onSendingChange={setSendingMessage} />}
    </section>
  )
}

/** 맞는 개설 강의를 골랐을 때: 수강신청 안내 [기획서 ③ 펀딩 신청] */
export function CourseGuidePanel({ course }: { course: CourseHit }) {
  return (
    <section aria-label="수강신청 안내" className="funding-detail">
      <SectionTitle sub={`- ${course.name} (선택됨)`}>개설 강의 · 수강신청 안내</SectionTitle>
      <table className="dsu-detail">
        <tbody>
          <tr>
            <th>교과목</th>
            <td>
              <span className="dsu-badge mr-2">{course.code}</span>
              <b>{course.name}</b> · {course.section}분반 · {course.category} · {course.credits}학점
            </td>
          </tr>
          <tr>
            <th>학습 목표</th>
            <td>{course.goals}</td>
          </tr>
          <tr>
            <th>개설 정보</th>
            <td>
              {course.department} {course.grade}학년 · 담당교수 {course.professor ?? '미정'} · {course.schedule} · 가능인원{' '}
              {course.capacity}
            </td>
          </tr>
        </tbody>
      </table>
      <Notice className="mt-[10px]">
        이 과목은 이번 학기에 <b>이미 개설된 강의</b>입니다. 펀딩을 새로 열 필요 없이 수강신청 기간에 왼쪽{' '}
        <b>수강신청</b> 메뉴에서 신청할 수 있습니다.
        <br />※ 학습 목표가 찾는 내용과 다르면, 아래 유사 펀딩에 신청하거나 새 펀딩을 개설해 주세요.
      </Notice>
    </section>
  )
}
