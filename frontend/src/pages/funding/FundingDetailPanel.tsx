import { useState } from 'react'
import type { CourseHit, DistRow, FundingDetail } from '../../api'
import { DDay, fmtDate, formLabel, KindText, Notice, SectionTitle, StatusText } from '../../components/ui'
import { MessageComposer } from './MessageComposer'

function Bars({ title, rows }: { title: string; rows: DistRow[] }) {
  return (
    <div className="min-w-[220px] flex-1">
      <p className="mb-1 text-[13px] font-bold">{title}</p>
      <ul className="m-0 list-none space-y-[5px] p-0">
        {rows.map((r) => (
          <li key={r.label} className="flex items-center gap-2 text-[13px]">
            <span className="w-[116px] shrink-0 truncate">{r.label}</span>
            <span className="h-[9px] flex-1 bg-[#e8e8e8]" aria-hidden>
              <span className="block h-full bg-point" style={{ width: `${r.percent}%` }} />
            </span>
            <span className="w-[76px] shrink-0 text-right">
              {r.count}명 ({r.percent}%)
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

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
  const [showMessage, setShowMessage] = useState(false)
  // 의견 메시지는 이 펀딩을 신청한 학생이 개설자에게 보낸다 (개설자 본인은 받는 쪽)
  const canMessage = canApplyRole && detail.applied && !detail.is_owner && detail.status !== 'closed'
  const messageHint = detail.is_owner
    ? "내가 연 펀딩입니다. 받은 메시지는 '의견 메시지' 탭에서 볼 수 있습니다."
    : '이 펀딩을 신청하면 개설자에게 익명으로 의견을 보낼 수 있습니다.'
  const percent = Math.min(100, Math.round((detail.count * 100) / detail.goal))
  const plan = detail.syllabus

  return (
    <section aria-label="펀딩 상세">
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
                <span className="text-[17px] font-extrabold text-brand" data-testid="detail-count">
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
                  <span className="block h-full rounded-full bg-brand" style={{ width: `${percent}%` }} />
                </span>
                <StatusText f={detail} />
                {detail.status === 'reached' && (
                  <span className="text-[13px] text-[#555]">· {detail.review_department} 검토 목록에 등록됨</span>
                )}
              </div>
              <div className="mt-[10px]">
                {detail.distribution.hidden ? (
                  <p className="m-0 text-[13px] text-[#666]">{detail.distribution.notice}</p>
                ) : (
                  <>
                    <div className="flex flex-wrap gap-x-10 gap-y-3">
                      <Bars title="학과별" rows={detail.distribution.by_department} />
                      <Bars title="학년별" rows={detail.distribution.by_grade} />
                    </div>
                    <p className="m-0 mt-[6px] text-[12px] text-[#777]">※ {detail.distribution.notice}</p>
                  </>
                )}
              </div>
            </td>
          </tr>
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
              </td>
            </tr>
          )}
        </tbody>
      </table>

      <Notice className="mt-[10px] text-[13px]">
        {detail.notices.map((n) => (
          <span key={n} className="block">
            ※ {n}
          </span>
        ))}
      </Notice>

      <div className="mt-[12px] flex flex-wrap justify-end gap-2">
        {plan && (
          <button type="button" className="dsu-btn plain lg" onClick={() => setShowPlan((v) => !v)} aria-expanded={showPlan}>
            {showPlan ? '계획서 접기' : 'AI 계획서 보기'}
          </button>
        )}
        <button
          type="button"
          className={`dsu-btn lg ${canMessage ? 'plain' : ''}`}
          disabled={!canMessage}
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
          <button type="button" className="dsu-btn done lg" disabled>
            신청 완료
          </button>
        ) : (
          <button
            type="button"
            className="dsu-btn red lg"
            onClick={onApply}
            disabled={busy || !detail.can_apply}
            title={!canApplyRole ? '신청은 학생 계정만 할 수 있습니다' : undefined}
          >
            신청
          </button>
        )}
      </div>
      {!canMessage && canApplyRole && detail.status !== 'closed' && (
        <p className="m-0 mt-[6px] text-right text-[12px] text-[#777]">※ {messageHint}</p>
      )}
      {canMessage && showMessage && <MessageComposer detail={detail} onClose={() => setShowMessage(false)} />}
    </section>
  )
}

/** 맞는 개설 강의를 골랐을 때: 수강신청 안내 [기획서 ③ 펀딩 신청] */
export function CourseGuidePanel({ course }: { course: CourseHit }) {
  return (
    <section aria-label="수강신청 안내">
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
