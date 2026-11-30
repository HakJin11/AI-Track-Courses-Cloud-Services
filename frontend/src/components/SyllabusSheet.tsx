import type { FundingDetail } from '../api'
import { formLabel, SectionTitle } from './ui'

const DECIDED_LATER = '개설이 확정되면 학교와 담당 교수가 정합니다.'

/**
 * AI 계획서를 학교 수업계획서와 같은 순서로 보여 준다 [결정 11.30] [기획서 ③ 계획서].
 * 위쪽 기본 정보 표 → 수업목표 · 수업개요 → 주별(회차별) 강의계획서 표.
 * 학점 · 평가 · 시험 · 교재처럼 학교가 정하는 칸은 비워 두지 않고 "확정되면 정한다"고 적는다 [기획서 ③ 유의 사항].
 */
export function SyllabusSheet({ detail }: { detail: FundingDetail }) {
  const plan = detail.syllabus
  if (!plan) return null
  const unit = plan.unit === '주' ? '주' : '회'
  // 갱신된 주차: 갱신 내용의 '갱신 뒤 주제'와 같은 줄에 근거를 붙인다
  const basisOf = (topic: string) => plan.changes.find((c) => c.after === topic)
  return (
    <section aria-label="수업계획서 (AI 초안)" className="mt-[14px]">
      <SectionTitle sub={`· ${detail.target_semester} ${detail.title}`}>수업계획서 (AI 초안)</SectionTitle>
      <table className="dsu-detail">
        <tbody>
          <tr>
            <th>과목구분</th>
            <td>
              {formLabel(detail)} · {detail.kind}
              <span className="ml-2 text-[13px] text-[#666]">({plan.format})</span>
            </td>
          </tr>
          <tr>
            <th>권장 학년</th>
            <td>{detail.grades}</td>
          </tr>
          <tr>
            <th>담당교수</th>
            <td>
              {detail.professors.length > 0 ? (
                <>
                  희망 교수 후보: <b>{detail.professors.map((p) => p.name).join(', ')}</b>
                </>
              ) : (
                '희망 교수 후보 없음'
              )}
              <span className="ml-2 text-[13px] text-[#666]">(담당 교수는 학교가 정합니다)</span>
            </td>
          </tr>
          <tr>
            <th>
              학점 · 평가
              <br />
              시험 · 교재
            </th>
            <td className="text-[#666]">{DECIDED_LATER}</td>
          </tr>
          <tr>
            <th>수업목표</th>
            <td>{detail.goals}</td>
          </tr>
          <tr>
            <th>수업개요</th>
            <td>
              {detail.description}
              <span className="mt-[4px] flex flex-wrap gap-[6px]">
                {detail.keywords.map((k) => (
                  <span key={k} className="dsu-chip">
                    {k}
                  </span>
                ))}
              </span>
            </td>
          </tr>
          <tr>
            <th>검토 부서</th>
            <td>
              {detail.review_department}
              <span className="ml-2 text-[13px] text-[#666]">(목표 인원에 도달하면 학기말에 개설 여부를 검토합니다)</span>
            </td>
          </tr>
        </tbody>
      </table>

      <SectionTitle total={plan.items.length}>{unit === '주' ? '주별 강의계획서' : '회차별 강의계획서'}</SectionTitle>
      <div className="dsu-table-wrap">
        <table className="dsu-table">
          <thead>
            <tr>
              <th className="w-[64px]">{unit === '주' ? '주순' : '회차'}</th>
              <th>강의범위 및 내용</th>
              <th className="w-[38%]">갱신 근거 (의견 메시지 요약)</th>
            </tr>
          </thead>
          <tbody>
            {plan.items.map((it) => {
              const change = basisOf(it.topic)
              return (
                <tr key={it.no}>
                  <td>{it.no}</td>
                  <td className={`left ${change ? 'font-bold text-brand' : ''}`}>{it.topic}</td>
                  <td className="left text-[13px]">
                    {change ? (
                      <>
                        <span className="dsu-badge mr-1 !bg-brand">갱신</span>
                        {change.before} → {change.after} · {change.basis}
                      </>
                    ) : (
                      ''
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="m-0 mt-[7px] text-[12px] text-[#777]">
        ※ {plan.disclaimer} 학점 인정 · 수강 대상 · 담당 교수는 학교가 정합니다.
      </p>
    </section>
  )
}
